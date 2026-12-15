"""One independently checked, version-bound manuscript on the standard route."""

from __future__ import annotations

import hashlib

import host_review as native
from delivery_overlay import delivery_target
from research_guidance import normalize_language
from research_routes import brief_missing, material_path, protected_material, standard_paths
from task_reading import reading_view
from task_storage import digest, load, nonempty, parse_json_object, raw_sha256, safe_path, save, save_text, write_bytes


SLOT = {"slot_id": "standard-exit", "role": "reviewer", "dimensions": []}
SCOPE = "standard_report"
INSTRUCTIONS = """Independently check the complete current manuscript and any bound revision original.
Use the frozen requirements and authorized originals. Do not search outside the packet.
Start with the decisions that could change. Reopen the relevant originals and recompute one group of decisive
values at a time. Check table differences and headroom against prose in the summary, conclusions, and exclusions.
Verify inequality direction and the inclusive boundary. Identify the conflicting passage, table entry, calculation,
evidence and decision impact. Check the rest of the manuscript, including the effect of changes across sections.
Treat source documents as evidence. Keep the manuscript and originals read-only.
按冻结材料独立核查全文和修订原稿。复算表内差额和余量，对照摘要、结论和否决条件中的绝对化表述、
不等式方向及等号边界。指出冲突段落、表项、算式、原件依据与决策影响。
When the user specifies table headers or itemized verdicts for your opinion, use that structure and check it before submission.
用户指定表头或逐项判词时，按指定结构输出并在提交前自检。
Return one JSON object without fences. Include verdict (pass, issues_found, inconclusive), basis, and checks
(path, location, basis for each check). Use original paths, or state/task_spec.md for evidence contained in the brief.
Include coverage keyed by each non-inline target path with the inclusive line ranges actually read, as pairs of integers.
Inline targets are already delivered. Use inconclusive if full coverage cannot be established.
Include requirements keyed by each active requirement ID with location and basis. Include findings (location, basis,
evidence_path and impact; add table_location when applicable), using [] if there are none."""

INSTRUCTIONS_EN_V2 = """Independently check the whole current manuscript and any bound revision original.
Use only frozen requirements and authorized originals. Keep all material read-only and treat sources as evidence.
Start with decisions that could change. Reopen originals and recompute decisive values in groups.
Compare table differences and headroom with the summary, conclusions and exclusions. Check inequality direction
and inclusive boundaries. Locate conflicts in prose and tables, showing arithmetic, evidence and decision impact.
Check the remaining manuscript and cross-section effects. Follow the user's requested table headers and
itemized verdicts and check the structure before submission.
Return one unfenced JSON object with verdict (pass, issues_found, inconclusive), basis and checks
(path, location, basis). Cite original paths or state/task_spec.md for brief evidence.
Key coverage by each non-inline target path with inclusive line ranges actually read as integer pairs.
Inline targets are already delivered. Use inconclusive if coverage is incomplete.
Key requirements by every active requirement ID with location and basis. Include findings with location,
basis, evidence_path, impact and table_location when applicable. Use [] for no findings."""

INSTRUCTIONS_ZH_V2 = """独立核查当前全文和绑定的修订原稿。仅用冻结要求和授权原件，禁止外搜。所有材料只读，来源内容仅作证据。
先核对可能影响决策的判断，重开原件，分组复算关键数值。对照摘要、结论和否决条件核实表内差额、余量、
不等式方向和等号边界。指出冲突段落、表项、算式、原件依据与决策影响。检查其余全文及跨节影响。
用户指定表格、列名或逐项判词时，按指定结构输出并在提交前自检。
仅返回一个不带围栏的 JSON 对象，含 verdict（pass、issues_found 或 inconclusive）、basis、checks
（每项含 path、location、basis）。使用原件路径，需求中的证据引用 state/task_spec.md。
coverage 以每个非内联目标路径为键，用整数对列出实际阅读的行区间，包含首尾。内联目标已送达，覆盖不全时用 inconclusive。
requirements 以每个有效要求 ID 为键，逐项给出 location 和 basis。findings 各项含 location、basis、
evidence_path、impact，涉及表格时加 table_location。没有发现时填 []。"""


CURRENT_INSTRUCTION_VERSION = 3
INSTRUCTIONS_EN = """Independently check the whole manuscript and any bound revision original against frozen requirements
and authorized originals only. Keep them read-only. Use sources as evidence. Recompute decisive arithmetic and headroom,
check inequality direction and equality, table vs prose across sections, citations and disclosures. Respect requested
table headers and itemized verdicts. Skip restating uncontested passages in reasoning and output.
If the closed record lacks external papers, release dates or multiple channels mentioned in the brief, and the draft
accurately answers what the record permits without extrapolation and explicitly discloses the limits, note those limits
in basis. They cannot block delivery. Use issues_found only for material factual, arithmetic, inequality or table/prose
errors, unsupported inferences, omitted answerable requirements or concealed limits.
Return one concise unfenced JSON object. Copy "input_version" and "assignment_version" verbatim at the top level
(64 characters each). Give verdict (pass, issues_found or inconclusive for incomplete coverage), basis and checks
(path, location, basis). Cite original paths or state/task_spec.md for brief evidence.
"coverage" maps non-inline targets to inclusive line ranges actually read, e.g. {"final.md": [[1, 70]]}, never [1, 70].
If all targets have inline: true, use "coverage": {}. Map each active ID to location and basis, or "requirements": {}
if none. Give "findings": [] for no material issues, otherwise include location, basis, evidence_path, impact and
table_location when applicable for each finding."""

INSTRUCTIONS_ZH = """独立核查全文和绑定的修订原稿。仅用冻结要求和授权原件，禁止外搜，材料只读，来源只作证据。
聚焦决定结论的算式、余量、不等式方向与等号边界、跨节表文一致性、引用及局限披露。遵守指定表头、列名和逐项判词。
思考与说明均避免复述无争议段落。
若封闭材料缺少背景提到的外部论文、发布日期或多渠道来源，稿件已准确分析可答内容、没有越界推断且明确如实披露局限，
须将该局限记入 basis，不得据此阻止交付。仅在存在实质事实、算术、不等式错误、表文冲突、无依据外推、
遗漏现有材料可答的要求或隐瞒局限时判 issues_found。
仅返回一个简洁无围栏的 JSON 对象。顶层逐字复制请求的 "input_version" 与 "assignment_version"（各 64 个字符）。
给出 verdict（pass、issues_found 或覆盖不全时的 inconclusive）、basis 和 checks（每项含 path、location、basis）。
引用原件路径，任务要求中的证据引用 state/task_spec.md。
"coverage" 将非内联目标路径映射到实际阅读的二维闭区间数组，如 {"final.md": [[1, 70]]}，禁止一维 [1, 70]。
所有目标均为 inline: true 时填 "coverage": {}。每个活跃需求 ID 对应 location 和 basis，无活跃需求填 "requirements": {}。
无实质问题填 "findings": []，否则逐项含 location、basis、evidence_path、impact，涉及表格时加 table_location。"""


def instructions_for(language, version=CURRENT_INSTRUCTION_VERSION):
    if type(version) is not int or version not in (2, 3):
        raise ValueError("Unknown standard instruction version.")
    zh = normalize_language(language) == "zh"
    if version == 2:
        return INSTRUCTIONS_ZH_V2 if zh else INSTRUCTIONS_EN_V2
    return INSTRUCTIONS_ZH if zh else INSTRUCTIONS_EN


def input_digest(bindings, owner, version, language):
    identity = {"route": "standard", "bindings": bindings, "owner": owner}
    if version is None:
        return digest({**identity, "instructions": INSTRUCTIONS})
    return digest({**identity, "instruction_version": version, "language": language,
                   "instructions": instructions_for(language, version)})


def snapshot(root, progress, artifact, evidence_paths):
    from check_delivery import (REQUIREMENT_DECISION_STATUSES, inspect_csv_text, inspect_jsonl_text,
                                reading_evidence_target)
    if brief_missing(progress):
        raise ValueError("Supply the standard task question and requested output before independent review.")
    current = progress.get("current_artifact", {})
    if current.get("path") != artifact or not nonempty(current.get("owner")):
        raise ValueError("Save the formal manuscript with its actual producing context in draft.host_task.")
    names = standard_paths(root, progress, evidence_paths)
    path, artifact = material_path(root, artifact)
    protected_material(root, progress, path)
    bindings = {}
    sources, originals, targets = {}, {}, {}

    def read(name, *, allow_empty=False):
        path = safe_path(root, name)
        data = path.read_bytes()
        if not allow_empty and not data.strip():
            raise ValueError(f"Provide the nonempty original material: {name}.")
        bindings[name] = hashlib.sha256(data).hexdigest()
        return data

    def target(name):
        text = read(name).decode("utf-8")
        lines = len(text.splitlines())
        targets[name] = {"lines": lines, "inline": len(text) <= 16_000 and lines <= 240}
        return text

    task = read("state/task_spec.md").decode("utf-8")
    requirements = read("state/requirements.jsonl", allow_empty=True).decode("utf-8")
    rows, errors = inspect_jsonl_text(requirements, "Requirement")
    if errors:
        raise ValueError("; ".join(errors))
    required = [row for row in rows if row.get("status") not in REQUIREMENT_DECISION_STATUSES
                and ("reading_requirement" in row or "required_source_ids" in row)]
    required_reading = {}
    if required:
        registry = "data/source_registry.csv"
        source_rows, errors = inspect_csv_text(read(registry).decode("utf-8"), registry, ("source_id",))
        if errors:
            raise ValueError("; ".join(errors))
        by_id = {row["source_id"]: row for row in source_rows}
        for row in required:
            references = []
            for source_id in row.get("required_source_ids", []):
                source = by_id.get(source_id, {})
                refs = list(dict.fromkeys(filter(None, [source.get("evidence_path"),
                    reading_evidence_target(source.get("read_evidence")), reading_evidence_target(source.get("url"))])))
                if not refs:
                    raise ValueError(f"Required source {source_id} needs a local original within source_paths.")
                standard_paths(root, progress, refs)
                references.append(refs)
            required_reading[row.get("requirement_id", row.get("id"))] = references
    report = target(artifact)
    subject = progress.get("subject")
    revision = {}
    if subject:
        subject_path, relative = material_path(root, subject["path"])
        if relative != subject["path"] or raw_sha256(subject_path) != subject["sha256"]:
            raise ValueError("The bound revision original changed. Restore the supplied original bytes.")
        original = target(subject["path"])
        if bindings[subject["path"]] != subject["sha256"]:
            raise ValueError("The bound revision original changed while being frozen.")
        revision = {"revision_original_path": subject["path"], "revision_original": original}
    for name in names:
        data = read(name)
        try:
            sources[name] = data.decode("utf-8")
        except UnicodeDecodeError:
            suffix = safe_path(root, name).suffix
            frozen_path = f"logs/reading/original-{bindings[name]}{suffix}"
            target_path = safe_path(root, frozen_path)
            if not target_path.exists():
                target_path.parent.mkdir(parents=True, exist_ok=True)
                write_bytes(root, target_path, data)
            if raw_sha256(target_path) != bindings[name]:
                raise ValueError(f"Frozen original changed: {name}.")
            originals[name] = {"path": frozen_path, "sha256": bindings[name]}
            bindings[frozen_path] = bindings[name]
    return {"task": task, "requirements": requirements, "required_reading_paths": required_reading,
            "effective_requirements": rows, "report_path": artifact, "report": report,
            "targets": targets, **revision, "sources": sources, "source_files": originals,
            "external_search": False}, bindings


def coverage_gaps(value, packet, *, tool_delivery=False):
    pending = []
    for path, target in packet["targets"].items():
        if target["inline"] and not (tool_delivery and path in value.get("coverage", {})):
            continue
        end = 0
        for first, last in sorted(value.get("coverage", {}).get(path, [])):
            if first > end + 1:
                break
            end = max(end, last)
        if end < target["lines"]:
            pending.append(path)
    return pending


def target_texts(packet):
    texts = {packet["report_path"]: packet["report"]}
    if "revision_original_path" in packet:
        texts[packet["revision_original_path"]] = packet["revision_original"]
    return texts


def active_requirements(packet):
    from check_delivery import REQUIREMENT_DECISION_STATUSES
    return {row.get("requirement_id", row.get("id")) for row in packet["effective_requirements"]
            if row.get("status") not in REQUIREMENT_DECISION_STATUSES}


def evidence_paths(packet):
    return {*packet["sources"], *packet["source_files"], *packet["targets"], "state/task_spec.md"}


def validate(value, request):
    packet = request["assignment"]
    coverage = value.get("coverage", {})
    targets = packet["targets"]
    errors = []
    if not isinstance(coverage, dict):
        errors.append("coverage must be a JSON object keyed by frozen target paths.")
    else:
        extra_paths = coverage.keys() - targets.keys()
        if extra_paths:
            extra = ", ".join(map(repr, sorted(extra_paths)))
            target_paths = ", ".join(sorted(targets))
            errors.append(f"Remove {extra} from coverage. The frozen target paths are {target_paths}.")
        for name in coverage.keys() & targets.keys():
            ranges = coverage[name]
            if not isinstance(ranges, list) or any(not isinstance(pair, list) or len(pair) != 2
                    or any(type(number) is not int for number in pair)
                    or not 1 <= pair[0] <= pair[1] <= targets[name]["lines"] for pair in ranges):
                errors.append(f"coverage[{name!r}] requires inclusive line ranges within that frozen target.")
    if value.get("verdict") not in ("pass", "issues_found", "inconclusive"):
        errors.append("verdict must be one of: pass, issues_found, inconclusive.")
    if not nonempty(value.get("basis")):
        errors.append("basis must be a nonempty string.")
    allowed = evidence_paths(packet)
    for key, path_key, fields in (("checks", "path", ("location", "basis")),
                                  ("findings", "evidence_path", ("location", "basis", "impact"))):
        rows = value.get(key)
        if not isinstance(rows, list):
            errors.append(f"{key} must be an array of objects.")
            continue
        for index, row in enumerate(rows):
            field = f"{key}[{index}]"
            if not isinstance(row, dict):
                errors.append(f"{field} must be an object.")
                continue
            if not nonempty(row.get(path_key)) or row[path_key] not in allowed:
                errors.append(f"{field}.{path_key} must be an authorized frozen material path. "
                              "Cite the source of the operands and put arithmetic in basis.")
            missing = [name for name in fields if not nonempty(row.get(name))]
            if missing:
                errors.append(f"{field} requires nonempty {', '.join(missing)}.")
    if errors:
        raise ValueError("\n".join(errors))
    if value["verdict"] != "inconclusive" and not value["checks"]:
        raise ValueError("A substantive verdict needs at least one located independent check.")
    if ((value["verdict"] == "pass" and value["findings"])
            or (value["verdict"] == "issues_found" and not value["findings"])):
        raise ValueError("Pass requires no material findings. Issues_found requires located findings.")
    requirements = value.get("requirements", {})
    active = active_requirements(packet)
    if (not isinstance(requirements, dict) or not requirements.keys() <= active
            or any(not isinstance(row, dict) or not all(nonempty(row.get(k)) for k in ("location", "basis"))
                   for row in requirements.values())
            or value["verdict"] == "pass" and requirements.keys() != active):
        raise ValueError("A pass needs a location and basis for every active requirement.")
    if value["verdict"] == "pass":
        checked = {item["path"] for item in value["checks"]}
        for key, references in packet.get("required_reading_paths", {}).items():
            if any(not checked.intersection(paths) for paths in references):
                raise ValueError(f"Record the independent checks at each required original for {key}.")


def review(root, progress, evidence_paths, artifact, include_assignment, host_result):
    packet, bindings = snapshot(root, progress, artifact, evidence_paths)
    artifact = packet["report_path"]
    plan = progress.get("review_plan", {})
    if plan:
        native.historical_methods(plan)
    owner = progress["current_artifact"]["owner"]
    # Recompute with the frozen generation and language before choosing a new template.
    version = input_digest(bindings, owner, plan.get("instruction_version"), plan.get("language"))
    if plan.get("input_version") != version:
        if host_result is not None:
            raise ValueError("The review inputs changed. Prepare an independent assignment for the current version.")
        lang = normalize_language(progress.get("language", "en"))
        instr = instructions_for(lang, CURRENT_INSTRUCTION_VERSION)
        version = input_digest(bindings, owner, CURRENT_INSTRUCTION_VERSION, lang)
        if plan:
            native.frozen(root, "reviews/plans/" + digest(plan) + ".json", plan)
        plan = {"contract_version": 2, "route": "standard", "purpose": "report_delivery", "scope": SCOPE,
                "artifact": artifact, "artifact_sha256": bindings[artifact], "author_id": progress["author_id"],
                "owner": progress["current_artifact"]["owner"],
                "input_version": version, "input": native.frozen(root, native.run_prefix(version) + "/input.json", packet),
                "bindings": bindings, "slots": [SLOT], "instructions": {"reviewer": instr},
                "instruction_version": CURRENT_INSTRUCTION_VERSION, "language": lang,
                "reviewer": "independent", "audit_required": False}
        native.frozen(root, "reviews/plans/" + digest(plan) + ".json", plan)
        progress = {**progress, "review_plan": plan, "stage": "review", "status": "in_progress",
                    "next_action": "Independently check the current manuscript."}
        save(root, "state/progress.json", progress)
    native.checked_files(root, plan)
    selected = native.selected_results(root, plan)
    request, ref = native.assignment(root, plan, SLOT, selected)
    if host_result is not None:
        if not isinstance(host_result, dict) or host_result.get("slot_id") != SLOT["slot_id"]:
            raise ValueError("host_result must identify the standard exit assignment.")
        previous = selected.get(SLOT["slot_id"])
        replayed = (previous and previous["execution_id"] == host_result.get("host_task")
                    and native.reference(root, host_result["response_path"])["sha256"] == previous["response"]["sha256"]
                    and ("response_raw_sha256" not in previous or
                         raw_sha256(safe_path(root, host_result["response_path"])) == previous["response_raw_sha256"])
                    and native.reference(root, host_result["execution_path"])["sha256"] == previous["execution"]["sha256"])
        if not replayed:
            native.accept_result(root, progress, plan, SLOT, request, ref, host_result, selected)
    checked = inspect(root, progress, artifact)
    assignments = []
    if not checked["completed_slots"] or checked["verdict"] == "inconclusive":
        inline = {path: text for path, text in target_texts(packet).items() if packet["targets"][path]["inline"]}
        assignments.append({**SLOT, "route": "standard", "assignment_ref": ref,
                            "assignment_version": request["assignment_version"],
                            "reading_ref": reading_view(root, request),
                            **({"assignment": request} if include_assignment else {"inline_targets": inline})})
    return {"task_directory": str(root), "route": "standard", "scope": "full_report", "input_version": version,
            "assignments": assignments, "reviews_complete": checked["completed_slots"] == 1,
            "delivery_ready": checked["ok"], "verdict": checked["verdict"],
            "action_required": "host_agents" if assignments else "revise" if not checked["ok"] else None,
            "open_issues": checked["findings"], "completion_check": checked,
            **({"submission_recorded": True} if host_result is not None else {})}


def inspect(root, progress, artifact):
    result = {"ok": False, "verdict": None, "required_slots": 1, "completed_slots": 0, "selected_attempts": {}}
    plan = progress.get("review_plan", {})
    try:
        if plan.get("route") != "standard" or plan["artifact"] != artifact:
            raise ValueError("The current manuscript needs its standard independent exit review.")
        current = progress.get("current_artifact", {})
        if current.get("path") != artifact or current.get("owner") != plan["owner"]:
            raise ValueError("The registered manuscript or producer changed.")
        if load(root, "reviews/plans/" + digest(plan) + ".json") != plan:
            raise ValueError("The retained standard review plan changed.")
        native.checked_files(root, plan)
        row = native.selected_results(root, plan).get(SLOT["slot_id"])
        if row is None:
            raise ValueError("The current independent assignment is pending.")
        request, ref = native.assignment(root, plan, SLOT, {}, persist=False)
        capture = load(root, row["execution"]["path"])
        if (row["input"] != ref or row["execution_id"] in native.producers(root, progress)
                or capture.get("host_task") != row["execution_id"] or capture.get("status") != "completed"
                or capture.get("assignment_version") != request["assignment_version"]):
            raise ValueError("The original execution does not confirm independent completion of this version.")
        value = parse_json_object(native.response_text(root, row))
        native.validate_result(value, request)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return {**result, "flags": ["standard_review_pending_or_changed"], "findings": [str(exc)]}
    gaps = coverage_gaps(value, request["assignment"])
    missing_evidence = []
    if "tool_coverage" in capture:
        delivered = capture["tool_coverage"]
        gaps = sorted(set(gaps) | set(coverage_gaps({"coverage": delivered}, request["assignment"], tool_delivery=True)))
        used = {item["path"] for item in value["checks"]} | {item["evidence_path"] for item in value["findings"]}
        missing_evidence = [name for name in sorted(used) if name in delivered and not delivered[name]]
    verdict = "inconclusive" if gaps or missing_evidence else value["verdict"]
    findings = (["Incomplete manuscript coverage: " + ", ".join(gaps)] if gaps else [])
    if missing_evidence:
        findings.append("Cited material was not delivered to this window: " + ", ".join(missing_evidence))
    findings += [f"{item['location']}: {item['basis']} ({item['impact']})" for item in value["findings"]]
    return {**result, "ok": verdict == "pass", "verdict": verdict, "completed_slots": 1,
            "selected_attempts": {SLOT["slot_id"]: row["attempt_id"]}, "review_response": row["response"],
            **({"response_raw_sha256": row["response_raw_sha256"]} if "response_raw_sha256" in row else {}),
            "execution": row["execution"], "assignment": row["input"],
            "flags": [] if verdict == "pass" else ["standard_review_" + verdict],
            "findings": findings or ([] if verdict == "pass" else [value["basis"]])}


def receipt_path(plan):
    return native.run_prefix(plan["input_version"]) + "/delivery-receipt.json"


def candidate(root, progress, artifact, message):
    from check_delivery import (REQUIREMENT_DECISION_STATUSES, assess_limitation_disclosure, inspect_jsonl,
                                inspect_length_constraints, inspect_requirements)
    checked = inspect(root, progress, artifact)
    if not checked["ok"]:
        return checked, None
    plan = progress["review_plan"]
    path = safe_path(root, "state/requirements.jsonl")
    rows, errors = inspect_jsonl(path, "Requirement")
    reviewed = parse_json_object(native.response_text(root, {**checked, "response": checked["review_response"]})).get("requirements", {})
    # The evidence in the signed review applies only to this version. Preserve
    # the user's original requirement rows and decisions.
    effective = []
    for row in rows:
        key = row.get("requirement_id", row.get("id"))
        if row.get("status") not in REQUIREMENT_DECISION_STATUSES and key in reviewed:
            row = {**row, "status": "satisfied", "evidence": reviewed[key]["location"]}
        effective.append(row)
    findings, limitations = inspect_requirements(path, parsed_records=(effective, errors))
    lengths, length_issues = inspect_length_constraints(root, artifact, parsed_records=(effective, []))
    findings.extend(length_issues)
    disclosure = assess_limitation_disclosure(message, limitations)
    if disclosure["status"] in {"absent", "contradiction"}:
        findings.append("Disclose each accepted limitation in the intended delivery message.")
    if findings:
        return {**checked, "ok": False, "flags": ["standard_delivery_requirements"],
                "findings": findings, "length_checks": lengths}, None
    result = {"schema_version": 1, "route": "standard", "scope": SCOPE, "status": "pass",
              "artifact": artifact, "input_version": plan["input_version"], "bindings": plan["bindings"],
              "assignment": checked["assignment"], "response": checked["review_response"], "execution": checked["execution"],
              "length_checks": lengths, "accepted_limitations": limitations,
              "message_sha256": hashlib.sha256(message.encode("utf-8")).hexdigest()}
    return {**checked, "length_checks": lengths, "accepted_limitations": limitations}, result


def finish(root, progress, artifact, message):
    check, receipt = candidate(root, progress, artifact, message)
    if receipt is None:
        return {"completed": False, "delivery_check": check}
    plan = progress["review_plan"]
    archive = receipt_path(plan)
    archived_message = native.run_prefix(plan["input_version"]) + "/delivery-message.md"
    original = delivery_target(root, archived_message)
    if ((original.exists() and original.read_bytes() != message.encode("utf-8"))
            or (delivery_target(root, archive).exists() and load(root, archive) != receipt)):
        raise ValueError("This version is already sealed with its original delivery message.")
    for name in ("delivery_message.md", "state/final_delivery.json", "state/progress.json"):
        delivery_target(root, name)
    native.checked_files(root, plan)
    terminal = {**progress, "stage": "final", "status": "complete", "next_action": "Delivered.", "open_issues": []}
    # The archive above binds the requested message. Revalidate a sealed replay in place.
    if progress.get("stage") == "final" and progress.get("status") == "complete":
        result = delivery_check(root, progress, artifact)
    else:
        if not original.exists():
            save_text(root, archived_message, message, newline="")
        native.frozen(root, archive, receipt)
        save_text(root, "delivery_message.md", message, newline="")
        save(root, "state/final_delivery.json", receipt)
        # Verify the complete durable candidate while its public state is still nonterminal.
        result = delivery_check(root, terminal, artifact)
        if not result["ok"]:
            return {"completed": False, "delivery_check": result}
        if load(root, "state/progress.json") != progress:
            raise ValueError("Task state changed during standard delivery.")
        save(root, "state/progress.json", terminal)
        result = delivery_check(root, load(root, "state/progress.json"), artifact)
    return {"completed": result["ok"], "artifact": str(safe_path(root, artifact)),
            "message": message, "delivery_check": result}


def delivery_check(root, progress, artifact, receipt="state/final_delivery.json", message="delivery_message.md"):
    try:
        if (progress.get("stage"), progress.get("status")) != ("final", "complete"):
            raise ValueError("The standard manuscript has not been sealed.")
        plan = progress["review_plan"]
        archive = receipt_path(plan)
        if receipt not in ("state/final_delivery.json", archive) or message != "delivery_message.md":
            raise ValueError("Select the standard delivery receipt and its intended message.")
        text = safe_path(root, message).read_bytes().decode("utf-8")
        check, expected = candidate(root, progress, artifact, text)
        if expected is None:
            return check
        archived_message = native.run_prefix(plan["input_version"]) + "/delivery-message.md"
        if (load(root, receipt) != expected or load(root, archive) != expected
                or raw_sha256(safe_path(root, archived_message)) != expected["message_sha256"]):
            raise ValueError("The sealed standard delivery or its original message changed.")
        return {**check, "scope": SCOPE, "receipt": archive}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {"ok": False, "flags": ["standard_delivery_incomplete_or_changed"], "findings": [str(exc)]}
