#!/usr/bin/env python3
"""Offline CLI workflow contracts using synthetic manuscripts and agent replies."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

import cli_spec
import research_workflow as workflow
from check_delivery import sha256_file
from check_research_workflow import BRIEF, SyntheticRunner
from host_review import expand_assignment, load_assignment
from task_storage import file_io_path

SCRIPTS = Path(__file__).resolve().parent
PACKAGED = SCRIPTS.parent / "plugins/research-toolkit/scripts"
REVIEW = {"task": "case", "evidence_paths": [], "domains": ["shipment and financial metric interpretation"],
          "include_assignment": True}
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
           RESEARCH_TOOLKIT_REVIEW_CONFIG="", RESEARCH_TOOLKIT_REVIEW_BACKEND="")

# Keep the real CLI and exact output comparisons. Fix only the page and clock inputs.
OFFLINE_CLOCK = """
import runpy, sys
from pathlib import Path
sys.argv = sys.argv[1:]
sys.path.insert(0, str(Path(sys.argv[0]).parent))
if sys.argv[1] == "check-draft":
    import verify_draft
    verify_draft.perf_counter = iter((1.0, 1.001)).__next__
else:
    import release_updates
    release_updates.now = lambda: "2026-01-02T00:00:00Z"
    release_updates.fetch_log = lambda url: "## v1.0 - 2026-01-01\\nRelease body.\\n"
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def cli(script, *arguments, request=None, expected_exit=0, cwd=None, packaged=False):
    command = [sys.executable, "-B", "-X", "utf8"]
    if arguments[0] in ("check-updates", "check-draft"):
        command.extend(["-c", OFFLINE_CLOCK])
    command.extend([str((PACKAGED if packaged else SCRIPTS) / script), *map(str, arguments)])
    if isinstance(request, dict):
        request = json.dumps(request, ensure_ascii=False).encode("utf-8")
    # Deliberately invalid stdin catches accidental reads in file and short modes.
    result = subprocess.run(command, input=request if request is not None else b"not JSON",
                            capture_output=True, cwd=cwd, env=ENV, timeout=60)
    assert result.returncode == expected_exit, (arguments, result.returncode, result.stderr, result.stdout[:600])
    if expected_exit == 2:
        assert not result.stdout and b"error:" in result.stderr, result.stderr
        assert json.loads(result.stderr)["ok"] is False
        return result.stderr.decode()
    assert not result.stderr, result.stderr
    return json.loads(result.stdout)


def call(workspace, action, request=None, *flags, **options):
    return cli("research_workflow.py", action, "--workspace", workspace, *flags, request=request,
               cwd=workspace.parent, **options)


def files(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def check_completion(root, expected_exit=0):
    before = files(root)
    result = cli("check_delivery.py", root, "--require-complete", "--json", expected_exit=expected_exit)
    assert before == files(root)
    return result


def packaged_workflow(workspace):
    for pause in (False, True):
        task = "paused" if pause else "shipment-note"
        owner = "synthetic-example-author"
        started = call(workspace, "start", {"task": task, "brief": BRIEF, "route": "deep"}, packaged=True)
        assert started["ready_for_collection"]
        root = Path(started["task_directory"])
        assert root == file_io_path(workspace / task)
        assert call(workspace, "guide", {"stage": "draft", "language": "en"}, packaged=True)["guidance"]
        (root / "source.md").write_bytes(b"Twelve shipments.\n")
        saved = call(workspace, "save", {
            "task": task,
            "sources": [{"title": "Shipments", "url": "https://example.org", "source_type": "primary",
                         "read_scope": "full_text", "read_evidence": "source.md"}],
            "claims": [{"claim": "Twelve shipments", "claim_type": "verified_fact", "supporting_sources": ["S1"]}],
            "draft": {"path": "final.md", "content": "Twelve shipments.\n", "main": True, "host_task": owner},
        }, packaged=True)
        assert saved["ok"]
        status = call(workspace, "status", {"task": task, "stage": "draft"}, packaged=True)
        assert status["progress"]["route"] == "deep"
        assert status["progress"]["stage"] == "draft"
        progress = json.loads((root / "state/progress.json").read_bytes())
        assert progress["current_artifact"]["owner"] == owner
        assert progress["current_artifact"]["path"] == "final.md"
        assert not (root / "state/final_delivery.json").exists()
        review = {"task": task, "evidence_paths": ["source.md"], "include_assignment": False}
        if pause:
            assert not progress.get("review_plan")
            assert not list(root.glob("reviews/**/jobs/*.json"))
            # Resume from the saved directory and request alone, with a new CLI process.
            path = workspace / "resume.json"
            path.write_bytes(json.dumps(review).encode())
            pending = call(workspace, "review", None, "--request", path, packaged=True)
        else:
            pending = call(workspace, "review", review, packaged=True)
        assert not pending.get("delivery_ready")
        assert pending["action_required"] == "host_agents"
        assert {job["slot_id"] for job in pending["assignments"]} == {
            "requirements_and_usefulness", "evidence_and_reasoning", "process_and_expression"}
        assert not (root / "state/final_delivery.json").exists()


def standard_route(workspace):
    standard = call(workspace, "start", {"task": "limited-route", "route": "standard",
        "brief": {"question": "Recompute the supplied terms", "output": "Markdown memo"}})
    assert standard["ready_for_collection"] and standard["routing"]["source_paths"] == []
    assert standard["next_command"].endswith("--stdin-fields --enforce-draft")
    short = {"task": "short-brief"}
    incomplete = call(workspace, "start", {**short, "route": "standard", "brief": {"question": "Terms?"}})
    assert incomplete["next_command"].endswith("--stdin-fields")
    ready = call(workspace, "save", {**short, "brief": {"output": "Memo"}})
    assert ready["next_command"].endswith("--stdin-fields --enforce-draft")
    summary = call(workspace, "status", {**short, "view": "summary"})
    assert summary["next_command"] == ready["next_command"]
    implicit = call(workspace, "save", {**short, "draft": {"path": "final.md", "content": "Memo.",
                    "host_task": "writer"}, "enforce_draft": True})
    assert "review --workspace" in implicit["next_command"]
    saved_standard = call(workspace, "status", {"task": "limited-route", "stage": "draft"})
    assert saved_standard["progress"]["route"] == "standard"
    rejected = call(workspace, "start", {"task": "limited-route", "brief": {}, "route": "deep"}, expected_exit=1)
    assert "route is fixed" in rejected["error"]
    assert call(workspace, "status", {"task": "limited-route"})["progress"]["route"] == "standard"


def opinion_only(workspace):
    topic = "opinion-only"
    review_start = call(workspace, "start", {"task": topic, "brief": BRIEF, "language": "zh",
        "route": "review_only"})
    assert "review --workspace" in review_start["next_command"]
    review_root = Path(review_start["task_directory"])
    original = b"# Terms\r\nA positive addition necessarily exceeds the cap.\r\n"
    (review_root/"subject.md").write_bytes(original)
    (review_root/"cost.md").write_text("| Cap | Current | Headroom |\n| --- | --- | --- |\n| 200000 | 198000 | 2000 |\n",
                                       encoding="utf-8")
    pure = {"task": topic, "artifact": "subject.md", "evidence_paths": ["cost.md"], "purpose": "review_only",
            "include_assignment": True}
    wrong = call(workspace, "review", {**pure, "purpose": "report_delivery"}, expected_exit=1)
    assert "review_only" in wrong["error"]
    prepared = call(workspace, "review", pure)
    assert "review --workspace" in prepared["next_command"] and "subject.md" in prepared["next_command"]
    assert prepared["completed"] is False and len(prepared["assignments"]) == 1
    job = prepared["assignments"][0]
    request = expand_assignment(prepared, job)
    assert request == job["assignment"] == load_assignment(review_root, job["assignment_ref"]["path"])
    assert "不等式" in request["instructions"] and "列名" in request["instructions"]
    assert request["assignment"]["report"].encode("utf-8") == original
    opinion = "| 位置 | 判词 | 依据 |\r\n| --- | --- | --- |\r\n| 签约建议 | 有误 | 200000 − 198000 = 2000 元。 |\r\n\r\n"
    response = {"input_version": request["input_version"], "assignment_version": request["assignment_version"],
                "report_verdict": "needs_revision", "opinion": opinion}
    (review_root/"review.json").write_text(json.dumps(response), encoding="utf-8")
    execution = {"host_task": "independent-opinion", "status": "completed",
                 "assignment_version": request["assignment_version"]}
    (review_root/"execution.json").write_text(json.dumps(execution), encoding="utf-8")
    submitted = {**pure, "host_result": {"slot_id": job["slot_id"], "host_task": "independent-opinion",
                 "response_path": "review.json", "execution_path": "execution.json"}}
    (review_root/"subject.md").write_bytes(original.replace(b"\r\n", b"\n"))
    changed = call(workspace, "review", submitted, expected_exit=1)
    assert "input changed" in changed["error"]
    (review_root/"subject.md").write_bytes(original)
    forged = {**submitted["host_result"], "host_task": "author:" + topic}
    rejected = call(workspace, "review", {**submitted, "host_result": forged}, expected_exit=1)
    assert "production/assembly" in rejected["error"]
    result = call(workspace, "review", submitted)
    assert result["completed"] and result["verdict"] == "needs_revision" and not result["assignments"]
    assert result["next_command"].endswith("--require-complete")
    status = call(workspace, "status", {"task": topic, "view": "summary"})
    assert status["next_command"] == result["next_command"], status["next_command"]
    sealed = Path(result["artifact"])
    assert sealed.read_bytes() == opinion.encode("utf-8") and (review_root/"subject.md").read_bytes() == original
    assert cli("check_delivery.py", review_root, "--require-complete", "--json")["ok"]
    resume = call(workspace, "review", pure, "--request", "-", packaged=True)
    assert resume["completed"] and resume["opinion_ref"] == result["opinion_ref"]
    blocked = call(workspace, "save", {"task": topic, "draft": {"path": "subject.md", "content": "replace original"}},
                   expected_exit=1)
    assert blocked["ok"] is False and (review_root/"subject.md").read_bytes() == original
    sealed.write_bytes(opinion.replace("\r\n", "\n").encode("utf-8"))
    assert cli("check_delivery.py", review_root, "--require-complete", "--json", expected_exit=1)["ok"] is False
    assert call(workspace, "status", {"task": topic})["progress"]["status"] == "stale"
    sealed.write_bytes(opinion.encode("utf-8"))
    (review_root/"subject.md").write_bytes(original.replace(b"\r\n", b"\n"))
    assert (call(workspace, "status", {"task": topic}))["progress"]["status"] == "stale"
    assert cli("check_delivery.py", review_root, "--require-complete", "--json", expected_exit=1)["ok"] is False


def removed_profile(workspace):
    for action, arguments in (("start", {"task": "removed-mode", "brief": BRIEF}),
                              ("guide", {"stage": "collect"})):
        request = {**arguments, "profile": "lite"}
        result = call(workspace, action, request, expected_exit=1)
        assert "unknown fields profile" in result["error"]
        assert call(workspace, action, request, "--request", "-", packaged=True, expected_exit=1) == result
    assert not (workspace / "removed-mode").exists()


def bilingual_guidance(workspace):
    for language, suffix in (("en", ".md"), ("zh", ".zh-CN.md")):
        for stage in ("brief", "collect", "draft", "revise", "final"):
            guide = call(workspace, "guide", {"stage": stage, "language": language})
            assert guide["guidance"]
            assert all(item["path"].endswith(suffix) for item in guide["guidance"])
            assert all(item["content"].strip() for item in guide["guidance"])
            if stage in {"brief", "collect"}:
                assert "artifact_sha256" not in guide["guidance"][0]["content"]
            if stage == "final":
                assert [item["path"] for item in guide["guidance"]] == ["references/quality-gates"+suffix]
            if stage in {"draft", "revise"}:
                assert "\n## Worked Choices in Research Prose" not in guide["guidance"][0]["content"]
                assert "\n## 研究段落的取舍示范" not in guide["guidance"][0]["content"]


def in_progress(workspace):
    rejected = call(workspace, "start", {"task": "../outside", "brief": BRIEF}, expected_exit=1)
    assert rejected["ok"] is False and not (workspace.parent / "outside").exists()
    first = call(workspace, "start", {"task": "case", "brief": {"question": "What changed?"}})
    assert not first["ready_for_collection"] and "profile" not in first
    ready = call(workspace, "start", {"task": "case", "brief": BRIEF})
    assert ready["ready_for_collection"] and ready["review_readiness"]["status"] == "host_native"
    root = Path(ready["task_directory"])
    progress_path = root / "state/progress.json"
    progress = json.loads(progress_path.read_text(encoding="utf-8"))
    assert progress["review_contract"] == 3
    # Keep the existing eight-role transcript as a saved v2 continuation.
    # The native host scenario covers new v3 report delivery.
    progress["review_contract"] = 2
    progress_path.write_text(json.dumps(progress), encoding="utf-8")
    # Consistency and terminal delivery have separate exit criteria.
    ordinary = cli("check_delivery.py", root, "--json")
    assert ordinary["ok"] and not ordinary["terminal_state"]
    incomplete = check_completion(root, expected_exit=1)
    assert not incomplete["ok"] and "incomplete_task" in incomplete["flags"], incomplete
    unfinished_args = {"task": "case", "message": "Complete."}
    unfinished = call(workspace, "finish", unfinished_args, expected_exit=1)
    assert unfinished["completed"] is False and unfinished["action_required"] == "host_agents"
    assert call(workspace, "finish", None, "--task", "case", "--message", "Complete.", expected_exit=1) == unfinished
    assert call(workspace, "finish", {"task": "case", "delivery_message": "Complete."}, expected_exit=1) == unfinished


def records(workspace):
    root = workspace / "case"
    (root/"source.md").write_text("Company A reports twelve shipments in 2026. No revenue figure is supplied.\n", encoding="utf-8")
    (root/"counter.md").write_text("The product catalog lists delivery options, not booked or recognized revenue.\n", encoding="utf-8")
    (root/"final.md").write_text("The source reports twelve shipments.\n\nRevenue is twelve.\n\nA revenue estimate requires prices and revenue recognition evidence.\n", encoding="utf-8")
    (root/"data/source_registry.csv").write_text("source_id,title,url,source_type,read_scope,read_evidence\nS1,,,,,\n", encoding="utf-8")
    unowned = call(workspace, "review", {"task": "case", "evidence_paths": []}, expected_exit=1)
    assert "actual producer" in unowned["error"]
    # Pass the producer gate first so a review must actually inspect the corrupt registry.
    draft = {"path": "final.md", "main": True, "host_task": "synthetic-author", "complete": True}
    assert call(workspace, "save", {"task": "case", "draft": draft})["ok"]
    for action, request in (("status", {"stage": "draft"}), ("review", {"evidence_paths": []})):
        blocked = call(workspace, action, {"task": "case", **request}, expected_exit=1)
        assert "source_registry.csv" in blocked["error"], blocked
    saved = call(workspace, "save", {"task": "case", "replace": ["sources"],
        "sources": [{"source_id": "S1", "title": "Shipments", "url": "https://example.org/source", "source_type": "primary",
                     "read_scope": "full_text", "read_evidence": "source.md"},
                    {"source_id": "S2", "title": "Catalog", "url": "https://example.org/catalog", "source_type": "primary",
                     "read_scope": "full_text", "read_evidence": "counter.md"}],
        "claims": [{"claim_id": "C1", "claim": "Twelve shipments", "claim_type": "verified_fact",
                    "supporting_sources": ["S1"], "counter_evidence": "S2"}],
        "requirements": [{"requirement_id": "R1", "summary": "Distinguish shipment counts from revenue and explain the missing evidence.",
                          "status": "satisfied", "evidence": "final.md paragraphs 1–3",
                          "length_constraint": {"unit": "whitespace_words", "scope": "whole_artifact", "min": 10, "max": 150}}],
        "draft": draft})
    assert saved["ok"] and saved["saved_ids"]["sources"] == ["S1", "S2"]
    untouched = call(workspace, "save", {"task": "case", "sources": [{"source_id": "S1"}]})
    assert untouched["updated_files"] == [] and untouched["changes"]["records"]["sources"]["unchanged"] == ["S1"]
    bad = call(workspace, "save", {"task": "case", "sources": [{"source_id": "S1", "title": 42}]}, expected_exit=1)
    assert not bad["ok"] and "sources[0].title" in bad["errors"][0]
    pending_req = {"requirement_id": "R1", "status": "pending", "evidence": ""}
    call(workspace, "save", {"task": "case", "requirements": [pending_req]})
    before = files(root)
    checked = call(workspace, "check-draft", {"task": "case"}, expected_exit=1)
    assert not checked["ok"] and checked["length_checks"][0]["bounds_met"]
    assert before == files(root)
    call(workspace, "save", {"task": "case", "requirements": [{"requirement_id": "R1", "status": "satisfied", "evidence": "final.md paragraphs 1–3"}]})
    checked = call(workspace, "check-draft", {"task": "case"})
    assert checked["ok"] and checked["semantic_quality"] == checked["delivery_status"] == "not_assessed"
    # A separate unfinished branch must not block selected, already-read work.
    (root/'unread.md').write_text('The separate depot reports two test routes. This supplies no Company A revenue evidence.\n', encoding='utf-8')
    call(workspace, 'save', {'task': 'case',
        'sources': [{'source_id': 'S3', 'title': 'Independent branch', 'url': 'https://example.org/other-depot',
                     'source_type': 'primary', 'read_scope': 'not_read', 'evidence_path': 'unread.md'}],
        'claims': [{'claim_id': 'C2', 'claim': 'The separate depot reports two test routes.',
                    'claim_type': 'verified_fact', 'supporting_sources': ['S3']}]})
    blocked = call(workspace, "status", {"task": "case", "stage": "draft"}, expected_exit=1)
    assert "S3" in blocked["error"], blocked
    selected = call(workspace, 'status', {'task': 'case', 'stage': 'draft',
        'work': {'question': 'What can the already-read Company A records establish?', 'claim_ids': ['C1']}})
    assert selected['progress']['stage'] == 'draft'
    assert {row['source_id'] for row in selected['work_context']['sources']} == {'S1', 'S2'}
    assert 'unread.md' not in selected['work_context']['files']
    assert (root/selected['reading_ref']['path']).is_file()
    # Reading navigation is supplementary; actual selected input and originals remain.
    assert 'input_version' in (root/selected['reading_ref']['path']).read_text(encoding='utf-8')
    call(workspace, 'save', {'task': 'case',
        'sources': [{'source_id': 'S3', 'read_scope': 'full_text', 'read_evidence': 'unread.md'}]})
    call(workspace, 'status', {'task': 'case', 'stage': 'draft'})


def saved_assignments(workspace):
    root = workspace / "case"
    rejected = call(workspace, "review", {**REVIEW, "reviewer": "self"}, expected_exit=1)
    assert "self-review" in rejected["error"]
    pending = call(workspace, "review", REVIEW)
    assert len(pending["assignments"]) == 8 and pending["action_required"] == "host_agents"
    prepared = call(workspace, "review", REVIEW, packaged=True)
    assert prepared["action_required"] == "host_agents" and not prepared["reviews_complete"]
    assert [item["assignment_ref"] for item in prepared["assignments"]] == [
        item["assignment_ref"] for item in pending["assignments"]]
    assert len(pending["shared_inputs"]) == 1 and prepared["shared_inputs"] == pending["shared_inputs"]
    for item in pending["assignments"]:
        envelope = item["assignment"]
        assert "assignment" not in envelope and envelope["shared_input"]["sha256"] in pending["shared_inputs"]
        request = expand_assignment(pending, item)
        frozen = load_assignment(root, item["assignment_ref"]["path"])
        assert json.dumps(request, ensure_ascii=False).encode() == json.dumps(frozen, ensure_ascii=False).encode()
        assert "counter.md" in request["assignment"]["sources"]
    stored = [json.loads((root / item["assignment_ref"]["path"]).read_text(encoding="utf-8"))
              for item in pending["assignments"]]
    assert all("assignment" not in item for item in stored)
    assert all(item["shared_input"] == stored[0]["shared_input"] for item in stored)
    # The same task can resume assignments stored by the previous version.
    old_job = pending["assignments"][0]
    old_path = root / old_job["assignment_ref"]["path"]
    original = expand_assignment(pending, old_job)
    old_bytes = json.dumps(original, ensure_ascii=False, indent=2).encode("utf-8")
    old_path.write_bytes(old_bytes)
    pending = call(workspace, "review", REVIEW)
    assert expand_assignment(pending, pending["assignments"][0]) == original
    assert old_path.read_bytes() == old_bytes
    return pending


def submit(workspace, pending, *, malformed=False, producer=False, review_args=REVIEW, summary=False):
    task_root = workspace / review_args["task"]
    folder = Path(tempfile.mkdtemp(dir=task_root, prefix="capture-"))
    item = pending["assignments"][0]
    request = expand_assignment(pending, item)
    reading = task_root/item['reading_ref']['path']
    assert reading.is_file() and 'assignment_version' in reading.read_text(encoding='utf-8')
    assert sha256_file(reading) == item['reading_ref']['sha256']
    assert load_assignment(task_root, item['assignment_ref']['path']) == request
    (folder/"request.json").write_text(json.dumps(request, ensure_ascii=False, indent=2), encoding="utf-8")
    command = [sys.executable, "-B", "-X", "utf8", str(Path(__file__).resolve()), "--worker"]
    if malformed:
        command.append("--malformed")
    process = subprocess.run(command, input=(folder / "request.json").read_bytes(),
                             capture_output=True, env=ENV, timeout=60)
    (folder/"stdout.json").write_bytes(process.stdout)
    (folder/"stderr.txt").write_bytes(process.stderr)
    (folder/"command.json").write_text(json.dumps(command), encoding="utf-8")
    assert process.returncode == 0, process.stderr
    result = json.loads(process.stdout)
    identity = "synthetic-author" if producer else item.get("resume_host_task", result["execution_id"])
    (folder/"response.json").write_text(result["content"], encoding="utf-8")
    (folder/"execution.json").write_text(json.dumps({"host_task": identity, "status": "completed",
        "assignment_version": request["assignment_version"], "synthetic": True, "returncode": process.returncode}), encoding="utf-8")
    submission = {**review_args, "host_result": {"slot_id": item["slot_id"], "host_task": identity,
        "response_path": (folder/"response.json").relative_to(task_root).as_posix(),
        "execution_path": (folder/"execution.json").relative_to(task_root).as_posix()}}
    flags = ["--summary"] if summary else []
    return call(workspace, "review", submission, *flags, expected_exit=1 if malformed or producer else 0)


def execution(workspace, pending):
    root = workspace / "case"
    forged = submit(workspace, pending, producer=True)
    assert "production/assembly" in forged["error"]
    malformed = submit(workspace, pending, malformed=True)
    assert "Original agent result retained" in malformed["error"]
    while pending["assignments"]:
        job = pending["assignments"][0]
        if job["role"] == "auditor":
            flags = ("--scaffold-audit", "--task", "case")
            template = call(workspace, "review", None, *flags)
            assert template == call(workspace, "review", None, *flags, "--scope", "full_report")
            assert template["assignment_version"] == job["assignment_version"]
            assert template["input_version"] == pending["input_version"] and template["result"] == ""
        pending = submit(workspace, pending)
    assert pending["reviews_complete"] and not pending["delivery_ready"] and pending["open_issues"]
    rows = [json.loads(line) for line in (root/"logs/review.jsonl").read_text(encoding="utf-8").splitlines()]
    negatives = [row for row in rows if row.get("record_type") == "model_review" and row.get("status") == "completed"]
    assert len(negatives) == 8 and all(row["report_verdict"] == "needs_revision" for row in negatives)
    incomplete = [row for row in rows if row.get("status") == "incomplete"]
    assert len(incomplete) == 1 and incomplete[0]["failure"]
    for key in ("execution", "response"):
        ref = incomplete[0][key]
        assert sha256_file(root / ref["path"]) == ref["sha256"]
    for original in negatives:
        with (root/"logs/review.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps({"record_type": "finding_disposition", "attempt_id": original["attempt_id"],
                "schema_version": 2, "decision_actor": {"id": "author:case", "role": "author"},
                "artifact_sha256": original["artifact_sha256"], "response_sha256": original["response"]["sha256"],
                "finding_id": "F1", "decision": "no_change", "reason": "Synthetic author tries to waive the defect.",
                "evidence": "final.md paragraph 2"})+"\n")
    blocked = call(workspace, "finish", {"task": "case", "message": "Complete."}, expected_exit=1)
    assert blocked["completed"] is False


def revisions(workspace):
    root = workspace / "case"
    first_report = (root/"final.md").read_bytes()
    (root/"first-draft.md").write_bytes(first_report)
    first_log = (root/"logs/review.jsonl").read_bytes()
    (root/"first-review-log.jsonl").write_bytes(first_log)
    # An input-only revision must carry unresolved findings even when prose is identical.
    call(workspace, "save", {"task": "case", "sources": [{"source_id": "S2", "title": "Catalog and delivery terms"}],
        "requirements": [{"requirement_id": "R1", "summary": "Distinguish shipment counts from revenue, explain missing evidence, and preserve the source's reporting period."}]})
    input_revision = call(workspace, "review", {**REVIEW, "revision": True})
    assert (root/"final.md").read_bytes() == first_report
    carried = expand_assignment(input_revision, input_revision["assignments"][0])["assignment"]["prior_required_findings"]
    content_findings = [item for item in carried if item['slot_id'] != 'audit']
    assert len(content_findings) == 8 and all(item['finding']['finding_id'] == 'F1' for item in content_findings), carried
    assert {item['finding']['finding_id'] for item in carried if item['slot_id'] == 'audit'} == {
        'critical_checks/1', 'sample_checks/0', 'open_issues/0'}, carried
    for item in input_revision['assignments']:
        previous = item['assignment']['revision_context']['reviews'][item['slot_id']]
        assert item['resume_host_task'] == previous['execution_id']
    # Only one reviewer answers this intermediate version; the others must
    # still recover their own earlier work after another manuscript change.
    assert input_revision["assignments"][0]["slot_id"] == "requirements"
    input_revision = submit(workspace, input_revision)
    corrected = "The source reports twelve shipments.\n\nRevenue is not reported. A shipment count cannot establish recognized revenue without prices and recognition terms.\n\nThe catalog adds product details but no financial evidence, so it does not resolve the gap.\n"
    changed = call(workspace, "save", {"task": "case", "draft": {"path": "final.md", "content": corrected,
        "host_task": "synthetic-author", "complete": True}})
    assert changed["ok"] and changed["backups"]
    pending = call(workspace, "review", {**REVIEW, "revision": True})
    for item in pending['assignments']:
        context = item['assignment']['revision_context']
        previous = context['reviews'][item['slot_id']]
        assert item['resume_host_task'] == previous['execution_id']
        old = load_assignment(root, previous['input']['path'])
        assert context['report_changes'] == [
            {'change': 'replace', 'previous_lines': [line, line], 'current_lines': [line, line],
             'previous_text': old['assignment']['report'].splitlines()[line - 1],
             'current_text': corrected.splitlines()[line - 1]} for line in (3, 5)]
        if item['slot_id'] == 'requirements':
            assert previous['input_version'] == input_revision['input_version']
            assert 'requirements' not in context['changed_context']
            assert {'section': 'sources', 'path': 'data/source_registry.csv'} not in context['changed_materials']
        else:
            assert previous['input_version'] != input_revision['input_version']
            assert 'requirements' in context['changed_context']
            assert {'section': 'sources', 'path': 'data/source_registry.csv'} in context['changed_materials']
    blocked = call(workspace, "finish", {"task": "case", "message": "Not yet confirmed."}, expected_exit=1)
    assert blocked["completed"] is False
    while pending["assignments"]:
        pending = submit(workspace, pending)
    assert pending["delivery_ready"] and pending["completion_check"]["completed_slots"] == 10, pending
    return first_report, first_log, corrected


def delivery(workspace, first_report, first_log, corrected):
    root = workspace / "case"
    done = call(workspace, "finish", {"task": "case", "message": "The requested report is complete."})
    assert done["completed"], done
    short = call(workspace, "finish", None, "--task", "case", "--artifact", "final.md",
                 "--message", "The requested report is complete.")
    assert short == done
    assert done["delivery_message"].encode() == (root / "delivery_message.md").read_bytes()
    assert cli("check_delivery.py", root, "--require-complete", "--actual-message",
               root / "delivery_message.md", "--json")["actual_message_status"] == "matched"
    print("PASS bound final.md, omitted and explicit, verbatim capture")
    current = call(workspace, "status", {"task": "case"})
    assert current["progress"]["status"] == "complete" and current["delivery_check"]["ok"]
    assert (root/"first-draft.md").read_bytes() == first_report
    assert (root/"first-review-log.jsonl").read_bytes() == first_log
    accepted = check_completion(root)
    assert accepted["ok"] and accepted["terminal_state"] and accepted["review_completion"]["ok"], accepted
    historical = cli("check_delivery.py", root, "--require-complete", "--contract-version", "2", "--json", expected_exit=1)
    assert "invalid_delivery_contract_version" in historical["flags"], historical
    # Both prose changes and source-only changes invalidate the retained delivery.
    report_bytes = (root/"final.md").read_bytes()
    receipt = (root/"state/final_delivery.json").read_bytes()
    progress_bytes = (root/"state/progress.json").read_bytes()
    (root/"final.md").write_text(corrected+"\nRevenue is twelve.\n", encoding="utf-8")
    changed_report = check_completion(root, expected_exit=1)
    assert "stale_delivery_receipt" in changed_report["flags"], changed_report
    assert any("final.md" in finding for finding in changed_report["findings"]), changed_report
    assert call(workspace, "status", {"task": "case"})["progress"]["status"] == "stale"
    assert (root/"state/final_delivery.json").read_bytes() == receipt
    assert (root/"state/progress.json").read_bytes() == progress_bytes
    (root/"final.md").write_bytes(report_bytes)
    (root/"counter.md").write_text("Changed after delivery.\n", encoding="utf-8")
    changed_input = check_completion(root, expected_exit=1)
    assert "stale_delivery_receipt" in changed_input["flags"], changed_input
    assert any("counter.md" in finding for finding in changed_input["findings"]), changed_input
    stale = call(workspace, "status", {"task": "case"})
    assert stale["progress"]["status"] == "stale" and not stale["delivery_check"]["ok"]
    assert (root/"state/final_delivery.json").read_bytes() == receipt
    assert (root/"state/progress.json").read_bytes() == progress_bytes


def units_and_evaluations(workspace, first_report, corrected):
    root = workspace / "case"
    # The same saved research task continues a selected unit review without
    # copying its perspective/domain configuration into every result call.
    call(workspace, 'save', {'task': 'case', 'draft': {
        'path': 'analysis/outline.md', 'kind': 'analysis', 'unit_id': 'outline',
        'host_task': 'synthetic-outline-author', 'complete': True,
        'content': 'Explain shipments and their reporting period. Separate the missing revenue evidence from the observed shipment count.'}})
    unit_args = {'task': 'case', 'artifact': 'analysis/outline.md', 'scope': 'outline', 'evidence_paths': []}
    unit = call(workspace, 'review', {**unit_args,
        'perspectives': ['requirements', 'structure_and_depth'], 'domains': ['reporting measures']})
    resumed = call(workspace, 'review', unit_args)
    assert resumed['input_version'] == unit['input_version']
    assert [x['slot_id'] for x in resumed['assignments']] == ['requirements', 'structure_and_depth', 'domain-1']
    changed = call(workspace, 'review', {**unit_args, 'perspectives': ['evidence'], 'revision': True})
    assert [x['slot_id'] for x in changed['assignments']] == ['evidence', 'domain-1']

    # Evaluation preserves a frozen negative sample, while delivery above
    # still requires revision and passing independent final acceptance.
    for label, manuscript, verdict in (
            ('evaluation-positive', corrected, 'pass'),
            ('evaluation-negative', first_report.decode('utf-8'), 'needs_revision')):
        task = call(workspace, 'start', {'task': label, 'brief': BRIEF})
        evaluation_root = Path(task['task_directory'])
        (evaluation_root/'source.md').write_bytes((root/'source.md').read_bytes())
        saved = call(workspace, 'save', {'task': label,
            'sources': [{'source_id': 'S1', 'title': 'Shipments', 'url': 'https://example.org/source',
                         'source_type': 'primary', 'read_scope': 'full_text', 'read_evidence': 'source.md'}],
            'claims': [{'claim_id': 'C1', 'claim': 'Twelve shipments', 'claim_type': 'verified_fact',
                        'supporting_sources': ['S1']}],
            'draft': {'path': 'final.md', 'main': True, 'host_task': 'synthetic-author',
                      'complete': True, 'content': manuscript}})
        assert saved['ok'], saved
        sample = (evaluation_root/'final.md').read_bytes()
        evaluation_args = {**REVIEW, 'task': label, 'purpose': 'evaluation'}
        evaluation = call(workspace, 'review', evaluation_args)
        assert not evaluation['evaluation_complete']
        if label == 'evaluation-positive':
            summary = submit(workspace, evaluation, review_args=evaluation_args, summary=True)
            assert summary['submission_recorded'] and not summary['delivery_ready'], summary
            assert summary['action_required'] == 'host_agents', summary
            assert summary['pending_assignments'] == len(evaluation['assignments']) - 1, summary
            assert not {'assignments', 'open_issues', 'completion_check'}.intersection(summary), summary
            cli_summary = call(workspace, "review", evaluation_args, "--summary", packaged=True)
            assert summary == {**cli_summary, 'submission_recorded': True}, summary
            evaluation = call(workspace, 'review', evaluation_args)
        while evaluation['assignments']:
            evaluation = submit(workspace, evaluation, review_args=evaluation_args)
        assert evaluation['evaluation_complete'] and evaluation['evaluation_verdict'] == verdict, evaluation
        assert evaluation['action_required'] is None and not evaluation['delivery_ready'], evaluation
        assert evaluation['completion_check']['completed_slots'] == 6, evaluation
        cli_evaluation = call(workspace, 'review', evaluation_args, packaged=True)
        assert evaluation.get('submission_recorded') is True
        assert cli_evaluation == {key: value for key, value in evaluation.items() if key != 'submission_recorded'}
        summary = call(workspace, "review", evaluation_args, "--summary")
        assert summary == {
            "next_command": evaluation["next_command"],
            "input_version": evaluation["input_version"], "scope": "full_report", "reviews_complete": True,
            "delivery_ready": False, "unit_ready": False, "evaluation_complete": True, "evaluation_verdict": verdict,
            "action_required": None, "completed_slots": 6, "required_slots": 6,
            "completed_steps": evaluation["completion_check"]["completed_steps"],
            "required_steps": evaluation["completion_check"]["required_steps"],
            "pending_assignments": 0, "open_issue_count": len(evaluation["open_issues"]),
        }, summary
        finish = call(workspace, 'finish', {'task': label, 'message': 'Report is complete.'}, expected_exit=1)
        assert 'report_delivery' in finish['error'], finish
        assert cli('check_review_completion.py', evaluation_root)['ok']
        assert (evaluation_root/'final.md').read_bytes() == sample
        assert not (evaluation_root/'state/final_delivery.json').exists()


def bound_delivery_and_batches(workspace):
    import shlex
    task = "batch"
    root = file_io_path(workspace / task)
    params = {"task": task, "evidence_paths": [], "include_assignment": True}
    started = call(workspace, "start", {"task": task, "route": "deep", "brief": {"question": BRIEF["question"]}})
    first = started["next_command"]
    assert not started["ready_for_collection"] and task in first and "save --workspace" in first
    assert first.endswith("--stdin-fields")
    for stage in ("brief", "collect"):
        wrong = call(workspace, "save", {"task": task, "brief": BRIEF}, "--enforce-draft", expected_exit=1)
        assert first in wrong["error"] and stage in wrong["error"], wrong
        if stage == "brief":
            updated = call(workspace, "save", {"task": task, "brief": BRIEF})
            assert updated["next_command"] == first
            collect = call(workspace, "status", {"task": task, "stage": "collect", "view": "summary"})
            assert collect["next_command"] == first
    missing = call(workspace, "save", {"task": task, "draft": {"path": "report.md", "main": True}},
                   "--enforce-draft", expected_exit=1)
    assert "draft.host_task" in missing["error"] and "{path, content, main, host_task}" in missing["error"]
    assert not (root / "report.md").exists()
    (root / "source.md").write_bytes(b"Twelve shipments.\n")
    draft = {"path": "report.md", "main": True, "host_task": "writer", "content": "14+28=72"}
    data = {"task": task, "sources": [{"source_id": "S1", "title": "Log", "url": "https://example.org",
            "source_type": "primary", "read_scope": "full_text", "read_evidence": "source.md"}],
            "claims": [{"claim_id": "C1", "claim": "Twelve shipments", "claim_type": "verified_fact",
                        "supporting_sources": ["S1"]}], "draft": draft}
    collected = call(workspace, "save", {k: v for k, v in data.items() if k != "draft"})
    assert collected["next_command"].endswith("--enforce-draft"), collected
    draft_stage = call(workspace, "status", {"task": task, "stage": "draft", "view": "summary"})
    assert draft_stage["next_command"] == first + " --enforce-draft"
    denied = call(workspace, "save", {k: v for k, v in data.items() if k != "task"},
                  "--task", task, "--stdin-fields", "--enforce-draft", expected_exit=1)
    assert denied["saved"] and denied["preflight"]["blocked"] and not denied["ok"]
    assert denied["next_command"] == draft_stage["next_command"]
    invalid = call(workspace, "check-draft", None, "--task", task, "--enforce", expected_exit=1)
    assert invalid["next_command"] == draft_stage["next_command"]
    revise = call(workspace, "status", {"task": task, "stage": "revise", "view": "summary"})
    assert revise["next_command"] == draft_stage["next_command"]
    draft["content"] = "The source reports twelve shipments.\n\nRevenue is unknown.\n"
    saved = call(workspace, "save", {"task": task, "draft": draft}, "--request", "-", "--enforce-draft")
    assert saved["ok"] and saved["preflight"]["ok"] and not saved["preflight"]["blocked"], saved
    size = len(json.dumps(saved, ensure_ascii=False, separators=(",", ":")).encode())
    assert size <= 3000
    print(f"PASS save --enforce-draft {size} B including next_command")
    assert saved["preflight"]["artifact_sha256"] == sha256_file(root / "report.md")
    checked = call(workspace, "check-draft", None, "--task", task, "--enforce")
    assert checked["ok"] and checked["artifact"] == "report.md"
    assert "report.md" in checked["next_command"] and "review" in saved["next_command"]
    for action, req in (("check-draft", {"task": task}), ("review", params), ("finish", {"task": task, "message": "Done."})):
        rejected = call(workspace, action, {**req, "artifact": "final.md"}, expected_exit=1)
        assert "registered main draft" in rejected["error"], rejected
    for fields in ({}, {"evidence_paths": ["missing.md"]}, {"evidence_paths": ["https://example.org"]}):
        error = call(workspace, "review", {"task": task, **fields}, expected_exit=1)
        assert "sources/S1.md" in error["error"] and "UTF-8" in error["error"], error
    if os.name != "nt":
        flags = shlex.split(checked["next_command"])
        pending = cli("research_workflow.py", *flags[2:], request={"evidence_paths": [], "include_assignment": True})
    else:
        pending = call(workspace, "review", params)
    def replies(pending):
        batch = []
        for job in pending["assignments"]:
            req = expand_assignment(pending, job)
            slot = job["slot_id"]
            identity = "reader-" + slot
            base = slot + "-" + req.get("phase", "content")
            reply = base + ".json"
            execution = base + "-execution.json"
            (root / reply).write_bytes(json.dumps(SyntheticRunner().current_contract(req)).encode())
            (root / execution).write_bytes(json.dumps({"host_task": identity, "status": "completed",
                "assignment_version": req["assignment_version"], "synthetic": True}).encode())
            batch.append(dict(slot_id=slot, host_task=identity, response_path=reply, execution_path=execution))
        return batch

    initial = replies(pending)
    assert len(initial) == 3 and "host_results: [...]" in pending["batch_hint"]
    originals = files(root)
    for bad in ({"host_task": "writer"}, {"execution_path": initial[0]["execution_path"]},
                {"response_path": initial[0]["response_path"]}):
        failed = call(workspace, "review", {**params, "host_results": [initial[0], {**initial[1], **bad}]}, expected_exit=1)
        assert "host_results[1]" in failed["error"] and files(root) == originals, failed
    conflict = call(workspace, "review", {**params, "host_results": initial, "host_result": initial[0]}, expected_exit=1)
    assert "never both" in conflict["error"] and files(root) == originals
    with subprocess.Popen([sys.executable, "-B", str(SCRIPTS / "research_workflow.py"), "review",
                           "--workspace", str(workspace), "--stream"], stdin=subprocess.PIPE,
                           stdout=subprocess.PIPE, env=ENV) as proc:
        groups = []
        try:
            for _ in range(4):
                batch = replies(pending)
                groups.append(len(batch))
                proc.stdin.write(json.dumps({**params, "host_results": batch}).encode() + b"\n")
                proc.stdin.flush()
                pending = json.loads(proc.stdout.readline())
                assert pending.get("submissions_recorded") == len(batch), pending
            proc.stdin.close()
            assert proc.wait(timeout=30) == 0
        finally:
            if proc.poll() is None:
                proc.kill()
    assert groups == [3, 1, 1, 1] and pending["delivery_ready"], pending
    assert "finish" in pending["next_command"]
    assert [row["slot_id"] for row in workflow.rows_for(root)[:3]] == [x["slot_id"] for x in initial]
    sealed = call(workspace, "finish", {"task": task, "message": "Sent the report.\nRead the limits."})
    assert sealed["completed"] and "check_delivery.py" in sealed["next_command"]
    assert "report.md" in sealed["next_command"] and sealed["delivery_handoff"] == "verbatim"
    assert "--require-complete" in sealed["next_command"]
    print("PASS next_command: deep brief, collect, draft, revise, review, finish and final check")
    detailed = call(workspace, "finish", {"task": task, "message": sealed["message"]}, "--details")
    assert len(detailed["delivery_check"]["review_completion"]["selected_attempts"]) == 6
    approved = sealed["delivery_message"]
    assert approved.encode() == (root / "delivery_message.md").read_bytes()
    state = call(workspace, "status", None, "--task", task, "--view", "summary")
    assert state["delivery_summary"]["delivery_message"] == approved
    assert check_completion(root)["ok"]
    wrong = cli("check_delivery.py", root, "--artifact", "final.md", "--json", expected_exit=1)
    assert "delivery_receipt_artifact_mismatch" in wrong["flags"]
    capture = workspace / "reply.txt"
    for status, text in (("matched", approved), ("expanded", approved + " More."),
                         ("expanded", approved + " "), ("truncated", approved[:8]),
                         ("paraphrased", "The report was sent."), ("unreadable", None)):
        if text is None:
            capture.unlink()
        else:
            capture.write_bytes(text.encode())
        seen = cli("check_delivery.py", root, "--actual-message", capture, "--require-complete", "--json",
                   expected_exit=0 if status == "matched" else 1)
        assert seen["actual_message_status"] == status
        if status not in ("matched", "unreadable"):
            assert "actual_delivery_mismatch" in seen["flags"]
    print("PASS bound report.md, exact handoff and mismatch classes, atomic rollback, 6 receipts in 4 batches / 1 process")


def public_fields(workspace):
    # Independent inventory. Both the minimal and complete request must bind to the public handler.
    expected = {
        "start": ("start", "task brief", "language route source_paths subject_ref review_contract"),
        "status": ("status", "task", "language stage methods work compact view"),
        "guide": ("guidance", "stage", "language methods role"),
        "review": ("review", "task evidence_paths", "artifact purpose revision reviewer self_review "
                   "include_assignment host_result host_results scope perspectives domains audit"),
        "finish": ("finish", "task", "message delivery_message artifact"),
        "save": ("save_records", "task", "sources claims requirements draft replace brief check_draft enforce_draft"),
        "check-draft": ("check_draft", "task", "artifact enforce"),
        "check-reviewer": ("review_readiness", "", ""),
        "check-updates": ("check_updates", "task source_id", ""),
    }
    assert set(cli_spec.ACTIONS) == set(expected)
    for action, (handler, required, optional) in expected.items():
        spec = cli_spec.ACTIONS[action]
        assert set(spec.required) == set(required.split()), action
        assert set(spec.optional) == set(optional.split()), action
        assert spec.one_of == (("message", "delivery_message") if action == "finish" else ()), action
        minimal = dict.fromkeys(required.split(), "value")
        if action == "finish":
            minimal["delivery_message"] = "value"
        positional = () if action in {"guide", "check-reviewer"} else (workspace,)
        with patch.object(workflow, handler, autospec=True) as function:
            full = {**minimal, **dict.fromkeys(optional.split(), "value")}
            if action == "review":
                full.pop("host_results")
            for request in (minimal, full):
                workflow._dispatch(action, request, workspace)
                function.assert_called_once_with(*positional, **request)
                function.reset_mock()
            for field in minimal:
                try:
                    workflow._dispatch(action, {k: v for k, v in minimal.items() if k != field}, workspace)
                except ValueError as exc:
                    assert "missing " in str(exc) and field in str(exc) and "Allowed fields:" in str(exc)
                else:
                    raise AssertionError((action, field))
            function.assert_not_called()
        rejected = call(workspace, action, {**minimal, "workspace": "other"}, "--request", "-", expected_exit=1)
        assert "unknown fields workspace" in rejected["error"] and "Allowed fields:" in rejected["error"]
    assert call(workspace, "check-reviewer")["status"] == "host_native"

    before = files(workspace / "shipment-note")
    for field, value in (("config", {"command": ["untrusted"]}), ("runner", "untrusted"), ("budget", 1)):
        request = {"task": "shipment-note", "evidence_paths": [], field: value}
        failed = call(workspace, "review", request, expected_exit=1)
        assert failed["ok"] is False and f"unknown fields {field}" in failed["error"]
        allowed = failed["error"].split("Allowed fields: ")[1].rstrip(".").split(", ")
        assert not {"config", "runner", "budget", "profile", "workspace"}.intersection(allowed)
        assert call(workspace, "review", request, "--request", "-", packaged=True, expected_exit=1) == failed
    assert files(workspace / "shipment-note") == before


def short_options(workspace):
    # A literal file named "-" must never win over stdin, including a BOM-prefixed stream.
    (workspace.parent / "-").write_bytes(b'{"task":"wrong"}')
    start = {"task": "flags", "brief": {**BRIEF, "audience": "运营负责人"}, "route": "deep"}
    started = call(workspace, "start", json.dumps(start, ensure_ascii=False).encode("utf-8-sig"), "--request", "-")
    root = workspace / "flags"
    assert Path(started["task_directory"]) == file_io_path(root)
    assert json.loads((root / "state/progress.json").read_bytes())["brief"] == start["brief"]
    (root / "log.md").write_bytes(b"## v1.0 - 2026-01-01\nRelease body.\n")
    saved = call(workspace, "save", {
        "task": "flags",
        "sources": [{"source_id": "S1", "title": "Log", "url": "https://example.org/changelog",
                     "source_type": "official_release", "evidence_path": "log.md",
                     "read_scope": "full_text", "read_evidence": "log.md"}],
        "claims": [{"claim": "First release", "claim_type": "verified_fact", "supporting_sources": ["S1"]}],
        "draft": {"path": "final.md", "main": True, "host_task": "writer", "content": "First release.\n"},
    }, "--request", "-")
    assert saved["ok"]
    options = ("--stage", "draft", "--language", "zh", "--method", "write", "--method", "evidence")
    request = {"stage": "draft", "language": "zh", "methods": ["write", "evidence"]}
    path = workspace / "guide.json"
    path.write_bytes(json.dumps(request).encode("utf-8-sig"))
    guide = call(workspace, "guide", None, *options)
    assert guide == call(workspace, "guide", request) == call(workspace, "guide", None, "--request", path)
    assert guide == call(workspace, "guide", request, "--request", "-")
    assert [g["methods"] for g in guide["guidance"]] == [["write"], ["evidence"]]
    for lang, cap in (("zh", 3200), ("en", 3600)):
        writer = call(workspace, "guide", None, "--stage", "draft", "--role", "writer", "--language", lang)
        assert writer == call(workspace, "guide", dict(stage="draft", role="writer", language=lang), packaged=True)
        assert writer["bytes"] == len(writer["prompt"].encode()) <= cap and writer["guidance"]
    for flags in (("--stage", "brief", "--role", "writer"), ("--stage", "draft", "--role", "reader"),
                  ("--stage", "draft", "--role", "writer", "--method", "write")):
        assert "writer" in call(workspace, "guide", None, *flags, expected_exit=1)["error"]
    status = call(workspace, "status", None, "--task", "flags", "--compact", *options)
    assert status == call(workspace, "status", {**request, "task": "flags", "compact": True})
    compact = call(workspace, "status", None, "--task", "flags", "--compact")
    assert compact == call(workspace, "status", {"task": "flags", "compact": True})
    assert compact["guidance"] == []
    assert compact == call(workspace, "status", None, "--task", "flags", "--view", "summary", packaged=True)
    for view in ("delta", "full"):
        assert call(workspace, "status", None, "--task", "flags", "--view", view) == call(
            workspace, "status", {"task": "flags", "view": view})
    draft = call(workspace, "check-draft", None, "--task", "flags", "--artifact", "final.md")
    assert draft["ok"] and draft == call(workspace, "check-draft", {"task": "flags", "artifact": "final.md"})
    assert call(workspace, "check-draft", None, "--task", "flags", "--enforce", packaged=True) == call(
        workspace, "check-draft", {"task": "flags", "enforce": True})
    updates = call(workspace, "check-updates", None, "--task", "flags", "--source-id", "S1")
    assert updates["ok"] and updates["status"] == "unchanged"
    assert updates == call(workspace, "check-updates", {"task": "flags", "source_id": "S1"})
    # Successful and premature short finish are compared on the actual delivery in groups 11 and 6.
    for action, flags, missing in (
            ("status", ["--compact"], "task"), ("guide", ["--language", "zh"], "stage"),
            ("finish", ["--task", "flags"], "message"), ("finish", ["--message", "Done."], "task"),
            ("check-draft", ["--artifact", "final.md"], "task"),
            ("check-updates", ["--task", "flags"], "source_id"), ("check-updates", ["--source-id", "S1"], "task")):
        error = call(workspace, action, None, *flags, expected_exit=1)
        assert "missing " + missing in error["error"], error
    scaffold = ["--scaffold-audit", "--task", "flags"]
    conflicts = [
        ("status", "--request", "-", "--task", "flags"),
        ("status", "--view", "unknown"), ("guide", "--view", "summary"),
        ("guide", "--stage", "draft", "--request", path),
        ("guide", "--task", "flags"), ("status", "--message", "Done."), ("finish", "--compact"),
        ("status", "--scope", "full_report"), ("check-updates", "--stage", "draft"),
        ("check-draft", "--method", "write"), ("guide", "--summary"), ("review", "--scope", "outline"),
        ("status", "--enforce"),
        ("review", *scaffold, "--summary"), ("review", *scaffold, "--request", "-"),
        ("review", *scaffold, "--stage", "draft"), ("status", *scaffold), ("review", "--scaffold-audit"),
        *((action, "--task", "flags") for action in ("start", "save", "review", "check-reviewer")),
    ]
    for action, *flags in conflicts:
        call(workspace, action, {}, *flags, expected_exit=2)
    print(f"PASS CLI: 5 short/JSON actions, stdin/file/BOM and --request -, 7 missing arguments, "
          f"{len(conflicts)} conflicting options.")


def main():
    if not __debug__:
        raise SystemExit("Run this checker without -O. The optimization checker covers optimized CLIs.")
    if sys.argv[1:2] == ["--worker"]:
        request = json.load(sys.stdin)
        runner = SyntheticRunner(negative="Revenue is twelve." in request["assignment"]["report"],
                                 bad_review=int("--malformed" in sys.argv))
        print(json.dumps(runner({}, request, None)))
        return

    with tempfile.TemporaryDirectory(prefix="rt-cli-") as folder:
        workspace = Path(folder).resolve() / "tasks"

        def check(number, group, *args):
            value = group(workspace, *args)
            print(f"PASS {number:02}/12 {group.__name__}", flush=True)
            return value

        check(1, packaged_workflow)
        check(2, standard_route)
        check(3, opinion_only)
        check(4, removed_profile)
        check(5, bilingual_guidance)
        check(6, in_progress)
        check(7, records)
        pending = check(8, saved_assignments)
        check(9, execution, pending)
        first, log, corrected = check(10, revisions)
        check(11, delivery, first, log, corrected)
        check(12, units_and_evaluations, first, corrected)
        public_fields(workspace)
        bound_delivery_and_batches(workspace)
        print("PASS security: 9 public actions, workspace rejected for all, config/runner/budget rejected on both CLIs.")
        short_options(workspace)


if __name__ == "__main__":
    main()
