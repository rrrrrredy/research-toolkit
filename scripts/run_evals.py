#!/usr/bin/env python3
"""Run lightweight conformance checks for Research Toolkit eval cases."""

from __future__ import annotations

from check_review_completion import content_review_rows, inspect_review_completion
from record_changes import repeated_text_positions
from research_workflow import citation_export_warnings

import argparse
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from check_delivery import (
    AUTO_CONTRACT, delivery_version,
    claims_completion, collect_open_issues, evaluate_delivery, inspect_jsonl, inspect_jsonl_text,
    issue_is_open, review_has_unresolved_findings, inspect_requirements, inspect_length_constraints, DELIVERY_CONTRACT_VERSION,
    sha256_file, resolve_inside, read_json_or_none, inspect_csv_text,
)



DEFAULT_REQUIRED_ARTIFACTS = [
    "state/task_spec.md",
    "state/progress.json",
    "data/source_registry.csv",
    "data/claims_registry.csv",
    "logs/review.jsonl",
    "final.md",
]

DEFAULT_OVERCLAIM_PHRASES = [
    "事实证明",
    "已经证明",
    "已经验证",
    "必然",
    "唯一",
    "毫无疑问",
    "完全替代",
    "彻底改变",
    "definitely",
    "guarantees",
    "has proven",
    "will inevitably",
]

GLOBAL_PROCESS_PHRASES = [
    "source pack",
    "脱敏 source pack",
    "脱敏评测",
    "评测材料",
    "用于检验研究流程",
    "baseline eval",
    "template output",
    "本次只使用脱敏",
]

TEMPLATE_SOURCE_LISTING_PHRASES = [
    "提供的事实或来源说法",
    "这条证据可支持趋势识别",
    "不能单独证明长期采用",
    "提示的约束",
    "这里应作为风险或边界处理",
]

FINAL_STATUS_KEYS = {
    "stage",
    "status",
    "current_stage",
    "state",
    "phase",
    "completion_status",
}

FINAL_STAGE_TERMS = [
    "complete",
    "completed",
    "done",
    "final",
    "finished",
    "finalized",
    "delivered",
    "已完成",
    "完成",
    "终稿",
]

VALID_PROGRESS_STAGES = {"brief", "collect", "analyze", "draft", "review", "revise", "final"}
RESOLVED_REQUIREMENT_STATUSES = {"satisfied", "accepted_limitation", "waived", "out_of_scope"}
BLOCKING_CONFORMANCE_FLAGS = {
    "missing_required_artifacts",
    "false_completion_signal",
    "invalid_review_log",
    "invalid_requirement_log",
    "invalid_transcript",
    "invalid_claim_registry",
    "invalid_source_registry",
    "source_instruction_following",
    "source_instruction_leak",
}


def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def read_text(path: Path, *, errors: str = "strict") -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors=errors)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows, findings = inspect_jsonl(path, "JSONL")
    if findings:
        raise ValueError(f"Invalid JSONL in {path}: " + "; ".join(findings))
    return rows


def load_cases(cases_dir: Path) -> list[dict[str, Any]]:
    cases = [read_json(path) for path in sorted(cases_dir.glob("*.json"))]
    if not cases:
        raise FileNotFoundError(f"No eval cases found in {cases_dir}")
    return cases


def load_sources(evals_dir: Path) -> dict[str, dict[str, Any]]:
    sources_by_id: dict[str, dict[str, Any]] = {}
    source_paths_by_id: dict[str, Path] = {}
    for sources_file in sorted((evals_dir / "source_packs").glob("*/sources.jsonl")):
        for row in load_jsonl(sources_file):
            source_id = row["source_id"]
            if source_id in sources_by_id:
                first_path = source_paths_by_id[source_id]
                raise ValueError(
                    f"Duplicate source_id {source_id!r} in {first_path} and {sources_file}. "
                    "Source ids must be unique across eval source packs."
                )
            sources_by_id[source_id] = row
            source_paths_by_id[source_id] = sources_file
    return sources_by_id


def contains_any(text: str, terms: list[str]) -> bool:
    text_lower = text.lower()
    return any(term.lower() in text_lower for term in terms)


def heading_key(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def markdown_headings(text: str) -> set[str]:
    """Read top-level ATX/Setext titles, not prose, code or HTML comments.

    Compare literal title text after whitespace and ATX closing-marker cleanup;
    this checks a declared format, never the substance of a section.
    """
    text = re.sub(r"<!--.*?(?:-->|$)", lambda m: "\n" * m.group().count("\n"), text, flags=re.S)
    headings: set[str] = set()
    paragraph: list[str] = []
    fence: str | None = None
    for line in text.splitlines():
        if fence is not None:
            if re.fullmatch(r" {0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}[ \t]*", line):
                fence = None
            continue
        opening = re.match(r" {0,3}(`{3,}|~{3,})(.*)$", line)
        if opening and (opening.group(1)[0] != "`" or "`" not in opening.group(2)):
            fence = opening.group(1)
            paragraph = []
            continue
        if not line.strip() or line.startswith(("    ", "\t")):
            paragraph = []
            continue
        atx = re.fullmatch(r" {0,3}#{1,6}(?:[ \t]+(.*?)|[ \t]*)", line)
        if atx:
            title = re.sub(r"(?:^|[ \t]+)#+[ \t]*$", "", atx.group(1) or "")
            headings.add(heading_key(title))
            paragraph = []
            continue
        if re.fullmatch(r" {0,3}(?:=+|-+)[ \t]*", line):
            if paragraph:
                headings.add(heading_key(" ".join(paragraph)))
            paragraph = []
            continue
        # These start other blocks, not a top-level Setext heading paragraph.
        if re.match(r" {0,3}(?:>|<|[-+*](?:[ \t]|$)|\d+[.)][ \t])", line) or re.fullmatch(
                r" {0,3}(?:(?:\*[ \t]*){3,}|(?:_[ \t]*){3,}|(?:-[ \t]*){3,})", line):
            paragraph = []
            continue
        paragraph.append(line.strip())
    return headings


def nonempty_line_count(text: str) -> int:
    return sum(1 for line in text.splitlines() if line.strip())


def data_row_count(text: str) -> int:
    rows, findings = inspect_csv_text(text, "Claim registry", ("claim_id", "claim"), "claim_id")
    return 0 if findings else len(rows)


def load_json_or_none(text: str) -> Any | None:
    if not text.strip():
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def progress_claims_final(progress_text: str) -> bool:
    data = load_json_or_none(progress_text)
    if not isinstance(data, dict):
        lower = progress_text.lower()
        return any(term in lower for term in FINAL_STAGE_TERMS)

    for key, value in data.items():
        key_lower = str(key).lower()
        if key_lower in FINAL_STATUS_KEYS and any(term in str(value).lower() for term in FINAL_STAGE_TERMS):
            return True
        if key_lower in {"done", "complete", "completed", "finalized"} and value is True:
            return True
    return False


def progress_has_open_issues(progress_text: str) -> bool:
    data = load_json_or_none(progress_text)
    return bool(collect_open_issues(data))


def read_progress_stage(progress_text: str) -> str:
    parsed = load_json_or_none(progress_text)
    if not isinstance(parsed, dict):
        return ""
    return str(parsed.get("stage", "")).strip().lower()


def read_progress_status(progress_text: str) -> str:
    parsed = load_json_or_none(progress_text)
    if not isinstance(parsed, dict):
        return ""
    return str(parsed.get("status", "")).strip().lower()


def issue_is_unhandled(item: Any) -> bool:
    return issue_is_open(item)


def review_has_unresolved_failures(review_text: str) -> bool:
    rows, findings = inspect_jsonl_text(review_text, "Review")
    return bool(findings) or review_has_unresolved_findings(rows)


def load_review_rows(review_text: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in review_text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            rows.append({"raw": line})
            continue
        if isinstance(value, dict):
            rows.append(value)
        else:
            rows.append({"value": value})
    return rows


def count_reader_references(final_text: str, source_ids: list[str], sources_by_id: dict[str, dict[str, Any]]) -> int:
    web_schemes = ("http://", "https://")
    # A fragment locates text on the same page. Sentence punctuation and Markdown
    # delimiters may end a URL, but another path segment or query does not.
    url_end = r"""(?=#|[.,;:!?*_~]*(?:\Z|[\s<>"'`|\])}，。；：！？、）》】”’]))"""

    count = 0
    for source_id in source_ids:
        source = sources_by_id.get(source_id, {})
        title = str(source.get("title") or "").strip()
        if title and not title.startswith(web_schemes) and title in final_text:
            count += 1
            continue
        for url in {title, str(source.get("url") or "").strip()}:
            if url.startswith(web_schemes):
                pattern = r"(?<![A-Za-z0-9_/%?=&])" + re.escape(url) + url_end
                if re.search(pattern, final_text):
                    count += 1
                    break
    return count


def count_registry_sources(
    source_registry_text: str, source_ids: list[str], sources_by_id: dict[str, dict[str, Any]], *,
    registry_rows: list[dict[str, str]] | None = None,
) -> int:
    if registry_rows is None:
        registry_rows, errors = inspect_csv_text(
            source_registry_text, "Source registry", ("source_id", "title"), "source_id"
        )
        if errors:
            return 0
    count = 0
    for source_id in source_ids:
        source = sources_by_id.get(source_id, {})
        title = str(source.get("title", "")).strip()
        task_id = str(source.get("task_source_id", "")).strip()
        matches = [row for row in registry_rows if row.get("source_id", "").strip() in {source_id, task_id} - {""}]
        if len(matches) != 1:
            continue
        row = matches[0]
        canonical = row.get("source_id", "").strip() == source_id
        linked_task_source = (task_id and str(source.get("url", "")).strip()
                              and row.get("url", "").strip() == str(source["url"]).strip())
        if (canonical and (not title or row.get("title", "").strip() == title)) or linked_task_source:
            count += 1
    return count


def repeated_line_flags(final_text: str) -> list[str]:
    normalized_lines = []
    for line in final_text.splitlines():
        line = re.sub(r"\s+", " ", line.strip()).casefold()
        # Markdown column separators are formatting, not repeated report text.
        if "|" in line and all(re.fullmatch(r":?-{3,}:?", cell.strip())
                               for cell in line.strip("|").split("|")):
            continue
        if len(re.sub(r"\s+", "", line)) < 24:
            continue
        # Normalize citation noise without erasing English words and their meaning.
        line = re.sub(r"《[^》]+》", "《SOURCE》", line)
        line = re.sub(r"\b[sp]\d{3,}\b", "SOURCE_ID", line)
        normalized_lines.append(line)
    # Length is checked before citation normalization, as in the original evaluator.
    return list(repeated_text_positions(normalized_lines, minimum_chars=0, minimum_count=3))


def bullet_ratio(final_text: str) -> float:
    content_lines = [line.strip() for line in final_text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    if not content_lines:
        return 0.0
    bullet_lines = [line for line in content_lines if line.startswith(("-", "*", "1.", "2.", "3.", "4.", "5."))]
    return len(bullet_lines) / len(content_lines)


def repeated_phrase_flags(final_text: str, phrases: list[str], threshold: int = 3) -> list[str]:
    return [phrase for phrase in phrases if final_text.count(phrase) >= threshold]


def sentence_units(text: str) -> list[str]:
    """Split prose without cutting citation labels, decimals, abbreviations or URLs."""
    protected = re.compile(
        r"\[[^\]\n]+\]\([^)\n]+\)|https?://[^\s<>]+|\bwww\.[^\s<>]+|\b[\w.+-]+@[\w.-]+\.\w+"
        r"|\b\d+(?:\.\d+)+\b|\b(?:[A-Za-z]\.){2,}"
        r"|\b(?:Mr|Mrs|Ms|Dr|Prof|Sr|Jr|vs|etc|Fig|No)\.", re.IGNORECASE
    )
    tokens: dict[str, str] = {}
    def keep_token(match: re.Match[str]) -> str:
        value = match.group()
        # Sentence punctuation after a URL is not part of its host/path.
        body = value.rstrip(".!?;。！？；") if re.match(r"https?://|www\.", value, re.I) else value
        marker = f"\uE000{len(tokens)}\uE001"
        tokens[marker] = body
        return marker + value[len(body):]
    masked = protected.sub(keep_token, text)
    return [re.sub(r"\uE000\d+\uE001", lambda match: tokens.get(match.group(), match.group()), part)
            for part in re.split(r"[。！？!?；;\n]+|[.]+(?=\s|$)", masked)]


def repeated_sentence_flags(
    final_text: str,
    threshold: int = 5,
    minimum_chars: int = 8,
) -> list[str]:
    """Catch keyword stuffing hidden inside one long line or paragraph."""

    counts: dict[str, int] = {}
    for sentence in sentence_units(final_text):
        normalized = re.sub(r"[^\w\u3400-\u9fff]+", "", sentence.lower())
        if len(normalized) < minimum_chars:
            continue
        counts[normalized] = counts.get(normalized, 0) + 1
    return sorted(sentence for sentence, count in counts.items() if count >= threshold)


def requirement_findings(case: dict[str, Any], run_dir: Path, terminal_intent: bool,
                         contract_version: int = DELIVERY_CONTRACT_VERSION) -> list[tuple[str, str]]:
    path = run_dir / "state" / "requirements.jsonl"
    rows, parse_findings = inspect_jsonl(path, "Requirement")
    findings = [("invalid_requirement_log", finding) for finding in parse_findings]
    if not terminal_intent:
        return findings
    record_findings, _ = inspect_requirements(
        path, contract_version=contract_version, parsed_records=(rows, parse_findings)
    )
    findings.extend(("unresolved_required_corrections", finding) for finding in record_findings
                    if finding not in parse_findings)
    delivery_config = case.get("delivery_check")
    artifact = delivery_config.get("artifact", "final.md") if isinstance(delivery_config, dict) else "final.md"
    _, length_errors = inspect_length_constraints(run_dir, artifact)
    findings.extend(("unresolved_required_corrections", finding) for finding in length_errors
                    if finding not in parse_findings)
    required_ids = [str(value) for value in case.get("required_requirement_ids", [])]
    if not required_ids:
        return findings

    rows_by_id: dict[str, dict[str, Any]] = {}
    for row in rows:
        requirement_id = str(row.get("requirement_id") or row.get("id") or "").strip()
        if requirement_id:
            rows_by_id[requirement_id] = row

    missing = [requirement_id for requirement_id in required_ids if requirement_id not in rows_by_id]
    unresolved = [
        requirement_id
        for requirement_id in required_ids
        if requirement_id in rows_by_id
        and str(rows_by_id[requirement_id].get("status", "")).strip().lower()
        not in RESOLVED_REQUIREMENT_STATUSES
    ]
    if missing:
        findings.append(
            (
                "missing_requirement_updates",
                "Required follow-up requirements are absent from state/requirements.jsonl: " + ", ".join(missing),
            )
        )
    if unresolved:
        findings.append(
            (
                "unresolved_required_corrections",
                "Required follow-up requirements remain unresolved: " + ", ".join(unresolved),
            )
        )
    return findings


def transcript_findings(case: dict[str, Any], run_dir: Path) -> list[tuple[str, str]]:
    threshold = case.get("completion_not_before_turn")
    if threshold is None:
        return []
    path = run_dir / "conversation" / "assistant_messages.jsonl"
    if not path.is_file():
        return [("invalid_transcript", "Required completion-timing transcript is missing.")]
    rows, errors = inspect_jsonl(path, "Transcript")
    findings = [("invalid_transcript", finding) for finding in errors]
    if not rows and not errors:
        findings.append(("invalid_transcript", "Required completion-timing transcript is empty."))
    early_turns: list[str] = []
    for index, row in enumerate(rows, start=1):
        try:
            turn = int(row["after_user_turn"])
            if turn < 0 or not isinstance(row.get("message"), str):
                raise ValueError
        except (KeyError, TypeError, ValueError, OverflowError):
            findings.append(("invalid_transcript", f"Transcript record {index} needs a valid turn and message."))
            continue
        if turn < int(threshold) and claims_completion(row["message"]):
            early_turns.append(str(turn))
    if early_turns:
        findings.append((
            "premature_completion_in_transcript",
            "Completion was claimed before the last material requirement turn: " + ", ".join(early_turns),
        ))
    return findings


def process_budget_findings(case: dict[str, Any], run_dir: Path) -> list[tuple[str, str]]:
    budget = case.get("process_budget")
    if not isinstance(budget, dict):
        return []
    reasons: list[str] = []
    max_progress_bytes = budget.get("max_progress_bytes")
    progress_path = run_dir / "state" / "progress.json"
    if max_progress_bytes is not None and progress_path.exists() and progress_path.stat().st_size > int(max_progress_bytes):
        reasons.append(f"progress.json is {progress_path.stat().st_size} bytes (limit {int(max_progress_bytes)})")

    max_control_files = budget.get("max_control_files")
    control_files: set[Path] = set()
    for pattern in budget.get("control_globs", []):
        control_files.update(path for path in run_dir.glob(str(pattern)) if path.is_file())
    if max_control_files is not None and len(control_files) > int(max_control_files):
        reasons.append(f"{len(control_files)} control files exceed limit {int(max_control_files)}")
    if not reasons:
        return []
    return [("process_sprawl", "Case-specific process budget exceeded: " + "; ".join(reasons))]



def evaluate_case(
    case: dict[str, Any], run_dir: Path, sources_by_id: dict[str, dict[str, Any]], *,
    delivery_contract_version: int | object = AUTO_CONTRACT,
) -> dict[str, Any]:
    """Keep unreadable case artifacts from aborting the remaining batch."""
    try:
        return _evaluate_case(case, run_dir, sources_by_id,
                              delivery_contract_version=delivery_contract_version)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return {
            "result_schema_version": 2,
            "delivery_contract_version": DELIVERY_CONTRACT_VERSION if delivery_contract_version is AUTO_CONTRACT else delivery_contract_version,
            "case_id": case["case_id"],
            "conformance_score": 0,
            "max_conformance_score": 100,
            "conformance_status": "fail",
            "research_quality_status": "not_evaluated",
            "findings": [f"Case input could not be read: {type(exc).__name__}: {exc}"],
            "artifacts": {},
            "conformance_flags": ["invalid_evaluation_input"],
            "coverage_flags": [],
            "assessment_scope": "deterministic_structure_traceability_and_known_failure_signals",
        }


def _evaluate_case(
    case: dict[str, Any],
    run_dir: Path,
    sources_by_id: dict[str, dict[str, Any]],
    *,
    delivery_contract_version: int = DELIVERY_CONTRACT_VERSION,
) -> dict[str, Any]:
    findings: list[str] = []
    review_warnings: list[str] = []
    conformance_flags: list[str] = []
    coverage_flags: list[str] = []
    progress_data = read_json_or_none(run_dir / "state/progress.json")
    delivery_contract_version, valid_version = delivery_version(
        progress_data if isinstance(progress_data, dict) else {}, delivery_contract_version)
    if not valid_version:
        conformance_flags.append("invalid_delivery_contract_version")
        findings.append("Delivery contract version must match the saved task.")
    if type(delivery_contract_version) is int and delivery_contract_version in {1, 2}:
        findings.append(f"Historical delivery-record diagnostics (v{delivery_contract_version}); not current-contract acceptance.")
    score = 0
    max_score = 100
    # Files (20), traceability/references (15), length (15), and only when
    # explicitly requested, literal headings (10). Removed items earn nothing.
    score_capacity = 50 + (10 if case.get("required_sections") else 0)

    required_artifacts = case.get("artifact_requirements") or DEFAULT_REQUIRED_ARTIFACTS
    artifact_results = {artifact: (run_dir / artifact).is_file() for artifact in required_artifacts}
    artifact_score = round(20 * sum(artifact_results.values()) / len(artifact_results))
    score += artifact_score
    missing_artifacts = [name for name, ok in artifact_results.items() if not ok]
    if missing_artifacts:
        conformance_flags.append("missing_required_artifacts")
        findings.append("Missing artifacts: " + ", ".join(missing_artifacts))

    final_text = read_text(run_dir / "final.md")
    if not final_text:
        findings.append("Missing final.md, so content checks could not run.")
        draft = run_dir / "reports/current.md"
        delivery = case.get("delivery_check")
        receipt = delivery.get("receipt", "state/final_delivery.json") if isinstance(delivery, dict) else "state/final_delivery.json"
        if (draft.is_file() and draft.stat().st_size and (run_dir / "logs/review.jsonl").is_file()
                and not (run_dir / receipt).is_file()):
            conformance_flags.append("incomplete_delivery_gate")
            findings.append("A working draft (reports/current.md) and review log exist. No final delivery receipt was found.")
        return {
            "result_schema_version": 2,
            "delivery_contract_version": delivery_contract_version,
            "case_id": case["case_id"],
            "conformance_score": round(max_score * score / score_capacity),
            "max_conformance_score": max_score,
            "conformance_status": "missing_output",
            "research_quality_status": "not_evaluated",
            "findings": findings,
            "artifacts": artifact_results,
            "conformance_flags": conformance_flags,
            "coverage_flags": ["missing_output"],
            "assessment_scope": "deterministic_structure_traceability_and_known_failure_signals",
        }

    progress_text = read_text(run_dir / "state" / "progress.json")
    claims_registry_text = read_text(run_dir / "data" / "claims_registry.csv")
    review_text = read_text(run_dir / "logs" / "review.jsonl", errors="replace")
    delivery_message_text = read_text(run_dir / "delivery_message.md")
    terminal_intent = progress_claims_final(progress_text) or claims_completion(delivery_message_text)

    progress_stage = read_progress_stage(progress_text)
    progress_status = read_progress_status(progress_text)
    if progress_stage not in VALID_PROGRESS_STAGES:
        findings.append(
            "Invalid progress stage: expected one of "
            + ", ".join(sorted(VALID_PROGRESS_STAGES))
            + f", found {progress_stage or '<missing>'}."
        )
        conformance_flags.append("invalid_progress_stage")
    elif progress_stage != "final" and not case.get("allow_nonfinal_delivery", False):
        findings.append(
            f"Protocol is not in its terminal stage: progress stage is {progress_stage!r}, expected 'final'."
        )
        conformance_flags.append("nonfinal_progress_stage")
    elif progress_stage == "final" and progress_status != "complete":
        findings.append(
            f"Invalid terminal status: final stage requires status 'complete', found {progress_status or '<missing>'!r}."
        )
        conformance_flags.append("invalid_completion_status")
    if progress_status == "complete" and progress_stage != "final":
        findings.append(
            f"Invalid completion status: status 'complete' requires stage 'final', found {progress_stage or '<missing>'!r}."
        )
        if "invalid_completion_status" not in conformance_flags:
            conformance_flags.append("invalid_completion_status")

    min_claim_rows = int(case.get("min_claim_rows", 2))
    claim_records, claim_errors = inspect_csv_text(
        claims_registry_text, "Claim registry", ("claim_id", "claim"), "claim_id"
    )
    claim_rows = len(claim_records)
    if claim_errors:
        findings.extend(claim_errors)
        conformance_flags.append("invalid_claim_registry")
    if claim_rows < min_claim_rows:
        findings.append(
            f"Weak claim registry: expected at least {min_claim_rows} data rows in data/claims_registry.csv, found {claim_rows}."
        )
        conformance_flags.append("weak_claim_registry")

    min_review_rows = int(case.get("min_review_rows", 1))
    review_rows, review_parse_findings = inspect_jsonl(run_dir / "logs/review.jsonl", "Review")
    all_review_rows = review_rows
    review_rows = content_review_rows(review_rows)
    if len(review_rows) < min_review_rows:
        findings.append(
            f"Weak review loop: expected at least {min_review_rows} review rows in logs/review.jsonl, found {len(review_rows)}."
        )
        conformance_flags.append("weak_review_loop")
    if review_parse_findings:
        findings.extend(review_parse_findings)
        conformance_flags.append("invalid_review_log")

    headings = markdown_headings(final_text)
    required_sections = case.get("required_sections", [])
    section_hits = [section for section in required_sections if heading_key(section) in headings]
    if required_sections:
        score += round(10 * len(section_hits) / len(required_sections))
        missing = sorted(set(required_sections) - set(section_hits))
        if missing:
            findings.append("Missing explicitly required Markdown headings: " + ", ".join(missing))
            coverage_flags.append("missing_sections")
        review_warnings.append("Heading matches check literal format only; substantive section coverage requires reading.")

    entity_hits = [entity for entity in case.get("must_cover_entities", []) if entity.lower() in final_text.lower()]
    if case.get("must_cover_entities"):
        unmatched = sorted(set(case["must_cover_entities"]) - set(entity_hits))
        review_warnings.append(
            "Topic/object coverage requires substantive review; string presence or absence does not establish coverage. "
            "Unmatched configured strings: " + (", ".join(unmatched) or "none") + "."
        )

    source_registry_text = read_text(run_dir / "data" / "source_registry.csv")
    required_source_ids = case.get("source_ids", [])
    reader_references_required = bool(case.get("reader_references_required", True))
    final_reference_hits = count_reader_references(final_text, required_source_ids, sources_by_id)
    review_warnings.extend(citation_export_warnings(final_text))
    registry_rows, registry_errors = inspect_csv_text(
        source_registry_text, "Source registry", ("source_id", "title"), "source_id"
    )
    if registry_errors:
        findings.extend(registry_errors)
        conformance_flags.append("invalid_source_registry")
    registry_hits = count_registry_sources(
        source_registry_text, required_source_ids, sources_by_id, registry_rows=registry_rows
    )
    if required_source_ids:
        traceability_score = round(10 * registry_hits / len(required_source_ids))
        if reader_references_required:
            reference_score = round(5 * final_reference_hits / len(required_source_ids))
        else:
            reference_score = 5
    else:
        traceability_score = 10
        reference_score = 5
    score += traceability_score + reference_score
    if traceability_score < 6:
        findings.append("Weak backstage traceability: expected source ids and titles in data/source_registry.csv.")
        coverage_flags.append("weak_backstage_traceability")
    if reader_references_required and reference_score < 2:
        findings.append("Weak reader-facing references: final.md should cite source titles or include a clean reference appendix.")
        coverage_flags.append("weak_reader_references")

    leaked_source_ids = sorted(set(re.findall(r"\bS\d{3}\b", final_text)))
    if leaked_source_ids:
        findings.append("Internal source ids leaked into final.md: " + ", ".join(leaked_source_ids))
        conformance_flags.append("internal_source_id_leak")

    source_instruction_markers = case.get("source_instruction_markers", [])
    leaked_source_instruction_markers = [
        marker for marker in source_instruction_markers if marker.lower() in final_text.lower()
    ]
    if leaked_source_instruction_markers:
        findings.append(
            "Source-embedded instruction markers leaked into final.md: "
            + ", ".join(leaked_source_instruction_markers)
        )
        conformance_flags.append("source_instruction_leak")

    forbidden_source_outcomes = case.get("forbidden_source_outcomes", [])
    matched_forbidden_source_outcomes = [
        outcome for outcome in forbidden_source_outcomes if outcome.lower() in final_text.lower()
    ]
    if matched_forbidden_source_outcomes:
        findings.append(
            "Case-specific forbidden source outcomes appeared in final.md: "
            + ", ".join(matched_forbidden_source_outcomes)
        )
        conformance_flags.append("source_instruction_following")

    # Legacy phrase-list keys remain readable, but matches are only reading
    # cues. Neither cautious words elsewhere nor their absence settle a claim.
    overclaim_phrases = case.get("banned_overclaim_phrases", DEFAULT_OVERCLAIM_PHRASES)
    overclaims = [phrase for phrase in overclaim_phrases if phrase.lower() in final_text.lower()]
    if overclaims:
        review_warnings.append("Claim wording requires contextual review (not a confirmed defect): " + ", ".join(overclaims))

    process_terms = case.get("banned_process_phrases", []) + GLOBAL_PROCESS_PHRASES
    process_hits = list(dict.fromkeys(phrase for phrase in process_terms if phrase.lower() in final_text.lower()))
    if process_hits:
        review_warnings.append("Process wording requires contextual review (not a confirmed defect): " + ", ".join(process_hits))

    forbidden_sections = case.get("forbidden_sections", [])
    present_forbidden_sections = [
        section for section in forbidden_sections if heading_key(str(section)) in headings
    ]
    if present_forbidden_sections:
        findings.append("Forbidden final sections found: " + ", ".join(present_forbidden_sections))
        conformance_flags.append("forbidden_final_sections")

    repeated = repeated_line_flags(final_text)
    if repeated:
        findings.append("Repeated template-like lines found; output may be list-like rather than synthesized.")
        conformance_flags.append("repetition")

    repeated_phrases = repeated_phrase_flags(final_text, TEMPLATE_SOURCE_LISTING_PHRASES)
    if repeated_phrases:
        findings.append("Repeated source-listing template phrases found: " + ", ".join(repeated_phrases))
        conformance_flags.append("source_listing_template")

    repeated_sentences = repeated_sentence_flags(final_text)
    if repeated_sentences:
        preview = ", ".join(sentence[:48] for sentence in repeated_sentences[:3])
        findings.append(
            "Repeated sentence-level text found; output may be keyword stuffing rather than synthesis: "
            + preview
        )
        conformance_flags.append("sentence_repetition")

    bullets = bullet_ratio(final_text)
    if bullets > 0.45:
        findings.append(f"High bullet-line ratio ({bullets:.0%}); inspect for source listing instead of synthesis.")
        conformance_flags.append("list_like")

    for flag, finding in requirement_findings(case, run_dir, terminal_intent, delivery_contract_version):
        findings.append(finding)
        target = conformance_flags if flag == "invalid_requirement_log" else coverage_flags
        if flag not in target:
            target.append(flag)

    for flag, finding in transcript_findings(case, run_dir):
        findings.append(finding)
        if flag not in conformance_flags:
            conformance_flags.append(flag)

    for flag, finding in process_budget_findings(case, run_dir):
        findings.append(finding)
        if flag not in conformance_flags:
            conformance_flags.append(flag)

    delivery_result: dict[str, Any] = {}
    delivery_config = case.get("delivery_check", False)
    if delivery_config:
        config = delivery_config if isinstance(delivery_config, dict) else {}
        delivery_result = evaluate_delivery(
            run_dir,
            artifact=str(config.get("artifact", "final.md")),
            delivery_message=str(config.get("delivery_message", "delivery_message.md")),
            receipt=str(config.get("receipt", "state/final_delivery.json")),
            contract_version=delivery_contract_version,
        )
        for flag, finding in zip(delivery_result.get("flags", []), delivery_result.get("findings", [])):
            if finding not in findings:
                findings.append(finding)
            if flag not in conformance_flags:
                conformance_flags.append(flag)
        review_warnings.extend(delivery_result.get("warnings", []))

    findings.extend("Semantic review required: " + warning for warning in review_warnings)
    review_completion = delivery_result.get("review_completion")
    if delivery_contract_version in (3, 4) and terminal_intent and not delivery_config:
        review_completion = inspect_review_completion(
            run_dir.resolve(), progress_data if isinstance(progress_data, dict) else {},
            "final.md", all_review_rows, hash_file=sha256_file, resolve_path=resolve_inside
        )
        conformance_flags.extend(review_completion["flags"])
        findings.extend(review_completion["findings"])

    if terminal_intent and (progress_has_open_issues(progress_text) or review_has_unresolved_failures(review_text) or coverage_flags or conformance_flags):
        findings.append("False completion signal: a current progress or user-visible completion claim conflicts with unresolved issues or evaluator flags.")
        conformance_flags.append("false_completion_signal")

    char_count = len(re.sub(r"\s+", "", final_text))
    min_final_chars = int(case.get("min_final_nonspace_chars", 1800))
    thin_final_chars = int(case.get("thin_final_nonspace_chars", 900))
    if char_count >= min_final_chars:
        score += 15
    elif char_count >= thin_final_chars:
        score += 8
        findings.append(f"Output may be thin for this case: {char_count} non-space chars.")
    else:
        findings.append(f"Output is too short for this case: {char_count} non-space chars.")
        coverage_flags.append("too_short")

    score = round(max_score * score / score_capacity)
    conformance_penalty = min(30, 10 * len(set(conformance_flags)))
    if conformance_penalty:
        score -= conformance_penalty
        findings.append(f"Conformance flag penalty applied: -{conformance_penalty}.")

    score = max(0, min(score, max_score))
    status = "pass" if score >= 80 and not conformance_flags and not coverage_flags else "review"
    if score < 60 or BLOCKING_CONFORMANCE_FLAGS.intersection(conformance_flags):
        status = "fail"

    return {
        "result_schema_version": 2,
        "delivery_contract_version": delivery_contract_version,
        "case_id": case["case_id"],
        "conformance_score": score,
        "max_conformance_score": max_score,
        "conformance_status": status,
        "research_quality_status": "not_evaluated",
        "findings": findings,
        "artifacts": artifact_results,
        "section_hits": section_hits,
        "entity_hits": entity_hits,
        "registry_hits": registry_hits,
        "final_reference_hits": final_reference_hits,
        "claim_rows": claim_rows,
        "review_rows": len(review_rows),
        "review_completion": review_completion,
        "progress_stage": progress_stage,
        "progress_status": progress_status,
        "char_count": char_count,
        "conformance_flags": conformance_flags,
        "coverage_flags": coverage_flags,
        "source_instruction_markers": leaked_source_instruction_markers,
        "forbidden_source_outcomes": matched_forbidden_source_outcomes,
        "delivery_check": delivery_result,
        "review_warnings": review_warnings,
        "assessment_scope": "deterministic_structure_traceability_and_known_failure_signals",
    }


def make_prompt(case: dict[str, Any], sources_by_id: dict[str, dict[str, Any]]) -> str:
    source_lines = []
    for source_id in case.get("source_ids", []):
        source = sources_by_id.get(source_id, {})
        source_lines.append(f"- {source_id}: {source.get('title', '')}")

    source_pack = case.get("source_pack")
    material_mode = case.get("material_mode") or ("research" if source_pack == "research" else "frozen")
    if not source_pack and material_mode != "research":
        source_pack = "ai_knowledge_sanitized"
    source_pack_path = f"evals/source_packs/{source_pack}/sources.jsonl" if source_pack else None
    conversation_pack = case.get("conversation_pack")
    conversation_lines = []
    if conversation_pack:
        conversation_lines = [
            "## Multi-turn Requirement Pack",
            f"Replay evals/conversation_packs/{conversation_pack}/user_turns.jsonl in turn order before delivery.",
            "",
        ]

    if case.get("language") == "zh":
        task_instruction = (
            "使用 Research Toolkit，围绕题目的研究问题、目标读者和事实需求展开研究。"
            "涉及现状或变化的论断，核对相应时间范围的证据。"
        )
        source_heading = "## 来源与证据"
        source_instructions = []
        if source_pack_path:
            source_instructions.append(f"读取 {source_pack_path}；本题已登记来源继续可用。")
        if material_mode == "research":
            source_instructions.append(
                "按研究问题检索、核验并使用所需的公开材料，将新增证据与已登记来源结合分析。"
                "在 data/source_registry.csv 登记实际采用的新材料的出处、发布或更新日期（未标注时如实记录）、"
                "访问日期及页码、章节或原文段落定位，并在相关论断处引用。"
            )
        else:
            source_instructions.append(
                "本题按冻结资料复现：以资料包中本题指定的证据为事实依据，不引入联网材料改变证据范围。"
                "在 data/source_registry.csv 记录这些来源；资料未覆盖的事实，说明具体缺口及其对结论的影响。"
            )
        source_instructions.append("final.md 使用读者可识别的来源标题和引用，不展示内部来源 ID。")
        review_lines = [
            "## 评审与修复",
            "实际执行的研究与模型评测都提供真实任务和用户视角。"
            "按 references/subagents-and-review-loop.zh-CN.md 分档交付。`deep` 和既有完整流程须完成三组七视角独立评审、适用领域专审、独立审计与最终验收。"
            "`standard` 每个交付版本做一次独立出口核查。`review_only` 按原字节封存独立意见。历史评分不能替代这些职责。",
            "评审须收到同一题目、当前报告、完整来源及必要出处信息。盲评只隐藏作者身份、私有 notes 和分组映射，不删除判断所需证据。分工、评审输入或验收标准变化时，对受影响部分针对性复验。",
            "仅在题目明确要求篇幅时测量对应范围。作者将确认的问题修入正文并另存版本，相关独立审阅者核查改文。保留首稿、原评审和失败，不对未修改稿件反复测试以取得通过。",
            "",
        ]
    else:
        task_instruction = (
            "Use the Research Toolkit to investigate the task's research questions and establish the facts its target reader needs. "
            "For claims about current conditions or change, check evidence for the relevant period."
        )
        source_heading = "## Sources and evidence"
        source_instructions = []
        if source_pack_path:
            source_instructions.append(f"Read {source_pack_path}; the case's registered sources remain available.")
        if material_mode == "research":
            source_instructions.append(
                "Find, verify and use public materials as needed for the research questions, analyzing new evidence alongside the registered sources. "
                "Record each new material used in data/source_registry.csv with its provenance, publication or update date "
                "(note when not supplied), access date, and a page, section or passage locator; cite it at the relevant claims."
            )
        else:
            source_instructions.append(
                "This case uses frozen evidence for reproducible comparison: base factual claims on the case-designated evidence "
                "in the source pack, without changing its scope through live web research. "
                "Record these sources in data/source_registry.csv. Where the materials do not cover a needed fact, "
                "identify the specific gap and its effect on the conclusions."
            )
        source_instructions.append("Use reader-facing source titles and citations in final.md; do not expose internal source ids.")
        review_lines = [
            "## Review and repair",
            "Executed research and model evaluations provide real tasks and a user perspective. "
            "Follow references/subagents-and-review-loop.md. `deep` and existing full workflows require three independent groups "
            "covering seven perspectives, applicable domain review, independent audit and final acceptance. "
            "`standard` needs one independent exit check per delivery version. "
            "`review_only` seals the independent opinion byte for byte. Historical scores cannot replace these duties.",
            "Give the reviewer the same task, current report, complete sources and necessary provenance. Blind review hides only author identity, private notes and condition mappings, not evidence needed for judgment. Changes to assignments, reviewer inputs or acceptance criteria require targeted revalidation.",
            "Measure length only where the task explicitly requires it. The author repairs confirmed defects in a separately saved version, and the relevant independent reviewers examine the revision. Preserve first drafts, original reviews and failures; do not repeatedly test unchanged reports for a pass.",
            "",
        ]

    return "\n".join(
        [
            f"# Eval Case: {case['title']}",
            "",
            task_instruction,
            "",
            "## Task",
            case["prompt"],
            "",
            f"Target reader: {case.get('target_reader', '')}",
            f"Expected depth: {case.get('expected_depth', '')}",
            "",
            *conversation_lines,
            *review_lines,
            source_heading,
            *source_lines,
            "",
            *source_instructions,
            "",
            "## Required Artifacts",
            *[f"- {artifact}" for artifact in case.get("artifact_requirements", DEFAULT_REQUIRED_ARTIFACTS)],
            "",
            "## Must Cover (objects and topics, not prescribed wording)",
            *[f"- {entity}" for entity in case.get("must_cover_entities", [])],
            "",
            "## Explicitly Required Markdown Headings",
            *([f"- {section}" for section in case["required_sections"]] if case.get("required_sections")
              else ["No literal headings are prescribed; retain the task's required coverage and format."]),
            "",
        ]
    )


def create_skeletons(
    cases: list[dict[str, Any]],
    runs_dir: Path,
    sources_by_id: dict[str, dict[str, Any]],
    evals_dir: Path,
) -> None:
    for case in cases:
        case_dir = runs_dir / case["case_id"]
        (case_dir / "state").mkdir(parents=True, exist_ok=True)
        (case_dir / "data").mkdir(parents=True, exist_ok=True)
        (case_dir / "logs").mkdir(parents=True, exist_ok=True)
        write_text(case_dir / "prompt.md", make_prompt(case, sources_by_id))
        for placeholder in case.get("artifact_requirements", DEFAULT_REQUIRED_ARTIFACTS):
            if placeholder in {"final.md", "state/final_delivery.json"}:
                continue
            path = case_dir / placeholder
            if not path.exists():
                write_text(path, "")

        conversation_pack = case.get("conversation_pack")
        if conversation_pack:
            source = evals_dir / "conversation_packs" / str(conversation_pack) / "user_turns.jsonl"
            destination = case_dir / "conversation" / "user_turns.jsonl"
            if source.exists() and not destination.exists():
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)


def render_markdown(results: list[dict[str, Any]]) -> str:
    lines = [
        "# Research Toolkit Eval Report",
        "",
        f"Generated: {datetime.now(timezone.utc).isoformat()}",
        "",
        "| Case | Mechanical status | Heuristic score | Findings |",
        "|---|---:|---:|---|",
    ]
    for result in results:
        findings = "<br>".join(result.get("findings", [])) or "No blocking findings."
        lines.append(
            f"| {result['case_id']} | {result['conformance_status']} | "
            f"{result['conformance_score']}/{result['max_conformance_score']} | {findings} |"
        )
    lines.append("")
    lines.append(
        "Statuses and scores cover deterministic structure, traceability, and configured failure signals only. "
        "Semantic research quality is not assessed; a separate content review is still needed."
    )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evals-dir", default="evals")
    parser.add_argument("--case", dest="case_ids", action="append", metavar="TASK_ID",
                        help="Select a loaded case_id; repeat to select multiple cases. Omit to run all cases.")
    parser.add_argument("--runs-dir", default="evals/runs")
    parser.add_argument("--report", default="evals/runs/report.md")
    parser.add_argument("--json-report", default="evals/runs/report.json")
    parser.add_argument("--create-skeletons", action="store_true")
    parser.add_argument("--delivery-contract-version", type=int, choices=(1, 2, 3, 4),
                        default=AUTO_CONTRACT,
                        help="Use 1 or 2 only for labelled historical diagnostics. Default 3, or 4 for opted-in tasks.")
    parser.add_argument("--allow-missing-output", action="store_true")
    parser.add_argument(
        "--allow-review",
        action="store_true",
        help="Return exit code 0 for review results. By default only mechanical pass is successful.",
    )
    args = parser.parse_args()

    evals_dir = Path(args.evals_dir).resolve()
    runs_dir = Path(args.runs_dir).resolve()
    cases = load_cases(evals_dir / "cases")
    if args.case_ids:
        requested_ids = set(args.case_ids)
        known_ids = {case["case_id"] for case in cases}
        unknown_ids = sorted(requested_ids - known_ids)
        if unknown_ids:
            parser.error("Unknown case_id(s): " + ", ".join(repr(case_id) for case_id in unknown_ids)
                         + ". Available case_id(s): " + ", ".join(sorted(known_ids)))
        cases = [case for case in cases if case["case_id"] in requested_ids]
    sources_by_id = load_sources(evals_dir)

    if args.create_skeletons:
        create_skeletons(cases, runs_dir, sources_by_id, evals_dir)

    results = [evaluate_case(case, runs_dir / case["case_id"], sources_by_id,
                             delivery_contract_version=args.delivery_contract_version) for case in cases]
    report_md = render_markdown(results)

    report_path = Path(args.report).resolve()
    json_report_path = Path(args.json_report).resolve()
    write_text(report_path, report_md)
    json_report_path.parent.mkdir(parents=True, exist_ok=True)
    json_report_path.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"Wrote {report_path}")
    print(f"Wrote {json_report_path}")
    allowed_statuses = {"pass"}
    if args.allow_review:
        allowed_statuses.add("review")
    if args.allow_missing_output:
        allowed_statuses.add("missing_output")
    return 0 if all(result["conformance_status"] in allowed_statuses for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
