"""Frozen review inputs, versioned methods, revision history and escalation plans."""
from __future__ import annotations

import json

import review_layers as layers
from research_guidance import normalize_language
from review_layers import CONTRACT4_GROUPS
from section_graph import compute_revision_delta, line_changes as report_changes, report_alias
from task_context import current_work, prepare_work, research_outputs, task_inputs
from task_storage import digest, load, nonempty, parse_json_object, safe_path, save

DIMENSIONS = ["requirements", "evidence", "adversarial_reasoning", "structure_and_depth",
              "reader_usefulness", "process_language", "natural_expression"]
REVIEW_GROUPS = {
    "requirements_and_usefulness": ["requirements", "structure_and_depth", "reader_usefulness"],
    "evidence_and_reasoning": ["evidence", "adversarial_reasoning"],
    "process_and_expression": ["process_language", "natural_expression"],
}
NATIVE_CONTRACTS = {2, 3, 4}
# digest({role: methods(role) ...}) from the release trees, never a job-supplied
# checksum. Pin complete bundles so prefixes cannot be swapped between releases.
PRE_BE49E6B_METHODS = frozenset({
    "be9a43450db2366be5c3abc7d329114fc8b36176dca80f62a6d86c170557afca",  # v2.0.0
    "5a1d226fb843f3722390bac9609ca8257fab7b2fb5e7cb8e645e8c1ec291b4ab",  # v2.2.0
    "111ee8952de9e4ac7a0c053d19199609a7c1736559e60bc95aa89e4714a59dc4",  # v2.3.2
    "803956279daff26141039ec38524ab50967ab8920f531826e984c857a765cd33",  # v2.3.4
    "f8f1703f3e3f6f30d7b61a7bf201033ecd1e0824c0990f3e650042a2f39af3a6",  # v2.4.0–v2.5.8
    "24dbe3ea49cc0928f8a0ba4e52203b0c7275c5922ca812305848c8df843b578b",  # v3.0.0
    "26e20ea65e754518b6c54585c0533d14db4761d44bcdb9ede3656733c1e98d4f",  # v3.1.0
    "23525870f7cb82da7f356950e38fd5cf4e59542675b1409484509a4ea127c512",  # v3.1.1
    "408b8c813467b914a023070009a91759012f0131b35505c69e737d2df89e5012",  # v3.2.0
    "c82ff460b03cec7ef37e73326238ec6b65d8bc868e9cb5577a394953a98d4257",  # v3.3.0
})
V340_METHODS = "4590ebcd22d5a86c7df0ada95dd0fa45b4da97a6545f90db5bf606fe713bd369"
V4_EN_METHODS = "2b9195a9a436a8bb436bd2bd76f26f618b4094697cacb0017a59c90775b34801"
V4_ZH_METHODS = "ddd8c1687735dfd5f387c494699bf302f1d9d94e92ecc0d96ead9473e2f05c32"
GENERATED_REGISTRIES = {"data/source_registry.csv", "data/claims_registry.csv"}
SAMPLING = ("Read the whole current report and original evidence. Check every effective requirement, "
    "decisive claim, important number/citation, counterexample, required finding and consequential "
    "no-change decision. Independently choose additional passed/no-issue passages and transformations "
    "from branch analysis to report; record selection reasons and locations. If a defect is found, "
    "extend to its shared source, metric, branch or failure pattern and record what was examined. "
    "Do not use a fixed first/last/hash sample or an author's selection as the audit population.")
SAMPLING_ZH = ("通读当前报告和证据原件，核查全部有效要求、关键主张、重要数字和引文、反例、必要问题及影响决策的不修改结论。"
    "独立加抽已通过或未发现问题的段落及从分支分析转入报告的内容，记录选取理由和位置。发现缺陷时，"
    "扩查共用来源、指标、分支或同类错误，记录查验内容。禁止仅按首尾、哈希或作者指定的样本抽查。")


def run_prefix(version):
    # Keep task paths usable on Windows. The complete digest stays in every
    # assignment and frozen() rejects a conflicting retained directory.
    return "reviews/host/" + version[:20]


def reference(root, path):
    from check_delivery import sha256_file
    return {"path": path, "sha256": sha256_file(safe_path(root, path))}


def history(root):
    from research_workflow import rows_for
    return rows_for(root)


def append(root, row):
    from research_workflow import append_row
    append_row(root, row)


def frozen(root, name, value):
    if safe_path(root, name).exists():
        if load(root, name) != value:
            raise ValueError(f"Retained assignment changed: {name}; preserve the original.")
    else:
        save(root, name, value)
    return reference(root, name)


def producers(root, progress):
    ids = {progress.get("author_id"), progress.get("current_artifact", {}).get("owner")}
    for event in history_activity(root):
        if event.get("host_task"):
            ids.add(event["host_task"])
    return sorted(x for x in ids if nonempty(x))


def history_activity(root):
    path = safe_path(root, "logs/activity.jsonl")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if path.exists() else []


def required_findings(row):
    """Read necessary criticism from its original result, without a second issue ledger."""
    if row.get('record_type') == 'model_review':
        return [finding for finding in row.get('findings', []) if finding.get('severity') != 'optional']
    if row.get('record_type') not in {'review_audit', 'final_blind_review', 'final_acceptance'}:
        return []
    value = row.get('result_data', {})
    findings = []
    fields = (('critical_checks', 'sample_checks', 'open_issues') if row['record_type'] == 'review_audit'
              else ('sample_checks', 'open_issues'))
    for field in fields:
        for index, item in enumerate(value.get(field, [])):
            if field != 'open_issues' and item.get('result') != 'defect':
                continue
            pointer = f'{field}/{index}'
            findings.append({'finding_id': pointer, 'severity': 'required',
                'location': item.get('location', pointer) if isinstance(item, dict) else pointer,
                'basis': item, 'original_location': row['response']['path'] + '#/' + pointer})
    # A negative overall judgment without a structured new defect must not
    # disappear either. Do not duplicate findings already identified by the
    # audit's current or historical dispositions.
    negative = value.get('report_verdict') == 'needs_revision' or value.get('result') == 'fail'
    expanded = row.get('expanded_decisions', value)
    already_identified = (any(d.get('decision') != 'no_change' for d in expanded.get('dispositions', {}).values())
                          or any(d.get('decision') == 'unresolved' for d in expanded.get('prior_findings', {}).values()))
    if negative and not findings and not already_identified:
        findings.append({'finding_id': 'basis', 'severity': 'required', 'location': 'basis',
            'basis': value['basis'], 'original_location': row['response']['path'] + '#/basis'})
    return findings


def revision_context(root, previous_plan, packet, bindings):
    """Point the next review agent to retained work; never reuse its approval."""
    from review_assignment import effective_audit
    from review_validation import selected_results
    if previous_plan.get("contract_version") not in NATIVE_CONTRACTS:
        raise ValueError("A historical author review cannot supply independent revision context.")
    previous = load(root, previous_plan["input"]["path"])
    selected = selected_results(root, previous_plan)
    audits = effective_audit(selected).get("result_data", {}).get("review_checks", {})
    reviews = {}
    for slot in previous_plan["slots"]:
        row = selected.get(slot["slot_id"])
        if slot["slot_id"] == "audit":
            row = effective_audit(selected) or None
        validity = audits.get(slot["slot_id"], {}).get("result")
        if slot["role"] == "reviewer" and validity == "invalid":
            continue
        if row:
            reviews[slot["slot_id"]] = {"attempt_id": row["attempt_id"], "response": row["response"],
                "input": row["input"], "execution": row["execution"], "execution_id": row["execution_id"],
                "role": slot["role"],
                "report_verdict": row.get("report_verdict", row.get("result_data", {}).get("report_verdict",
                    row.get("result_data", {}).get("result"))),
                "review_validity": validity or "not_separately_audited"}
        else:
            retained = previous_plan.get("revision_context", {}).get("reviews", {}).get(slot["slot_id"])
            if retained:
                reviews[slot["slot_id"]] = dict(retained)
        if slot["slot_id"] in reviews:
            retained = reviews[slot["slot_id"]]
            original = load(root, retained["input"]["path"])
            # Read the actual earlier responsibility, including across versions
            # prepared without a reply. Do not relabel it after a domain change.
            retained.update(input_version=original["input_version"],
                            dimensions=original["dimensions"], domain=original.get("domain"))
    old_bindings = previous_plan.get("bindings", {})
    names = sorted(set(old_bindings) | set(bindings))
    return {"historical_only": True, "input": previous_plan["input"],
            "input_version": previous_plan["input_version"], "reviews": reviews,
            "changed_inputs": [{"path": name, "previous_sha256": old_bindings.get(name),
                                "current_sha256": bindings.get(name)} for name in names
                               if old_bindings.get(name) != bindings.get(name)],
            "unchanged_inputs": [name for name in names if old_bindings.get(name) == bindings.get(name)],
            "report_changes": report_changes(previous["report"], packet["report"])}


def prior_final_for_correction(root, old, packet, bindings, producers):
    from review_assignment import load_assignment, response_text
    from review_validation import selected_results, validate_result
    previous = load(root, old["input"]["path"])
    if (packet["report"] == previous["report"]
            or any(packet[key] != previous[key] for key in ("task", "report_path", "source_files", "scope_decisions"))
            or bindings["record:requirements:effective"] != old["bindings"]["record:requirements:effective"]):
        return None
    if (previous["sources"].keys() != packet["sources"].keys()
            or any(previous["sources"][name] != text for name, text in packet["sources"].items()
                   if name != "data/claims_registry.csv")):
        return None
    selected = selected_results(root, old)
    continuation = old.get("final_continuation", {})
    failed = selected.get("acceptance") or continuation.get("failed")
    blind = selected.get("acceptance_blind") or continuation.get("blind")
    if (not failed or failed["result_data"]["result"] != "fail" or not blind
            or blind["execution_id"] != failed["execution_id"] or failed["execution_id"] in producers):
        return None
    for row in (blind, failed):
        for field in ("input", "response", "execution"):
            ref = row[field]
            if reference(root, ref["path"]) != ref:
                raise ValueError("Retained final review evidence changed: " + ref["path"])
        request = load_assignment(root, row["input"]["path"])
        original = parse_json_object(response_text(root, row))
        execution = json.loads(safe_path(root, row["execution"]["path"]).read_text(encoding="utf-8-sig"))
        if (request["role"] != "acceptance" or request["phase"] != row["phase"] or original != row["result_data"]
                or request["input_version"] != row["input_version"] or execution.get("host_task") != row["execution_id"]
                or execution.get("status") != "completed" or execution.get("assignment_version") != request["assignment_version"]):
            raise ValueError("Retained final review identity or version does not match its original inputs.")
        validate_result(original, request)
    if blind["phase"] != "blind" or failed["phase"] not in {"reconcile", "correction_review"}:
        return None
    return {"blind": blind, "failed": failed}


def packet_for(root, progress, evidence_paths, artifact, scope, previous_plan=None):
    from research_workflow import required_source_inputs
    from check_delivery import sha256_file
    if not isinstance(evidence_paths, list) or not all(nonempty(x) for x in evidence_paths):
        raise ValueError('Use evidence_paths: ["sources/S1.md"] for local UTF-8 extracts or [] for registered originals.')
    shared = task_inputs(root)
    all_outputs = research_outputs(root, [], progress)
    if scope == "full_report":
        names, binaries = required_source_inputs(root)
        files = sorted(set([*names, *evidence_paths, "data/source_registry.csv", "data/claims_registry.csv"]))
        sources = {}
        for name in files:
            try:
                sources[name] = safe_path(root, name).read_text(encoding="utf-8")
                if name in evidence_paths and not sources[name].strip():
                    raise ValueError("Empty source text.")
            except (OSError, ValueError) as exc:
                if name not in evidence_paths:
                    raise
                raise ValueError(f'Cannot read {name} in evidence_paths. Supply local UTF-8 extracts '
                                 'such as ["sources/S1.md"] inside the task directory.') from exc
        outputs = all_outputs
        bindings = {name: sha256_file(safe_path(root, name)) for name in
                    [artifact, "state/task_spec.md", *files]}
        # Recording actual fulfilment after audit/acceptance must not invalidate
        # those results. Requirement meaning/scope remains version-bound; the
        # frozen packet retains the original rows and finish hashes current rows.
        from record_changes import input_digest
        bindings['record:requirements:effective'] = input_digest(root, 'record:requirements:effective')
    else:
        work_packet = prepare_work(root, progress, {"unit_id": scope, "paths": evidence_paths})
        sources, binaries = work_packet["files"], work_packet["source_files"]
        outputs = [work_packet["unit"], *work_packet["upstream_outputs"]]
        bindings = dict(work_packet["inputs"])
        # Retain the actual selected registry records, without binding unrelated rows.
        sources = {**sources, "selected_source_records": json.dumps(work_packet["sources"], ensure_ascii=False),
                   "selected_claim_records": json.dumps(work_packet["claims"], ensure_ascii=False)}
    # Readiness is a derived view, not part of the evidence being reviewed.
    outputs = [{k: v for k, v in item.items() if k in {"path", "sha256", "kind", "complete", "unit_id",
        "depends_on", "dependency_versions", "host_task", "contributors", "question", "based_on", "handoff",
        "artifact_snapshot", "history", "previous_version"}}
        for item in outputs if item]
    # Freeze just the selected production history. Binding the live activity log
    # would invalidate an assignment when review itself appends an observation.
    artifact_paths = {item['path'] for item in outputs}
    production_history = [{k: v for k, v in row.items() if k in {
        'operation_id', 'started_at', 'finished_at', 'artifact', 'artifact_sha256',
        'artifact_kind', 'unit_id', 'unit_complete', 'complete_draft', 'question',
        'depends_on', 'dependency_versions', 'host_task', 'handoff',
        'artifact_snapshot', 'previous_version'}}
        for row in history_activity(root)
        if row.get('outcome') == 'saved' and row.get('artifact') in artifact_paths]
    for row in production_history:
        for key in ('artifact_snapshot', 'previous_version'):
            ref = row.get(key)
            if ref:
                if reference(root, ref['path']) != ref:
                    raise ValueError('Retained production version changed: ' + ref['path'])
                bindings[ref['path']] = ref['sha256']
    if any(not value.strip() for value in sources.values()):
        raise ValueError("A required evidence file is empty.")
    report = safe_path(root, artifact).read_text(encoding="utf-8")
    if not report.strip():
        raise ValueError("Provide the actual substantive draft before independent review.")
    analyses = {}
    for item in outputs:
        name = item.get("path")
        if name and safe_path(root, name).is_file():
            analyses[name] = safe_path(root, name).read_text(encoding="utf-8")
    work = current_work(root, progress)
    packet = {"task": shared["task"], "requirements": shared["requirements"],
              "effective_requirements": work["effective_requirements"],
              "scope_decisions": work["scope_decisions"], "report_path": artifact,
              "report": report, "sources": sources, "source_files": binaries,
              "research_outputs": outputs, "production_history": production_history,
              "analyses": analyses, "scope": scope}
    if scope != "full_report":
        packet["applicable_requirements"] = work_packet["applicable_requirements"]
        packet["requirement_unit_ids"] = work_packet["requirement_unit_ids"]
    # Keep earlier required criticism visible after revision; do not turn a new
    # version into an opportunity to silently lose an unresolved finding.
    previous_packet = load(root, previous_plan['input']['path']) if previous_plan else None
    if previous_packet and packet == {k: v for k, v in previous_packet.items() if k != 'prior_required_findings'}:
        # Receiving another response to this same assignment must not change its
        # inputs. Earlier criticism remains exactly as supplied at preparation.
        packet['prior_required_findings'] = previous_packet.get('prior_required_findings', [])
    else:
        # Evidence or requirements can change while the prose stays identical.
        # Retain those earlier findings too, for independent current adjudication.
        packet["prior_required_findings"] = [
            {"attempt_id": r["attempt_id"], "slot_id": r["slot_id"],
             "artifact_sha256": r["artifact_sha256"], "response": r["response"],
             "input": r["input"], "execution": r["execution"], "finding": f}
            for r in history(root) if r.get("contract_version") in NATIVE_CONTRACTS
            and r.get("scope") == scope and r.get("status") == "completed"
            for f in required_findings(r)]
    for finding in packet['prior_required_findings']:
        # Old frozen packets keep their original contract. New packets bind all
        # three retained originals on every call, including result ingestion.
        if 'input' not in finding:
            continue
        for key in ('input', 'response', 'execution'):
            ref = finding[key]
            if reference(root, ref['path']) != ref:
                raise ValueError('Retained finding original changed: ' + ref['path'])
            bindings[ref['path']] = ref['sha256']
    bindings.update({name: sha256_file(safe_path(root, name)) for name in [artifact, *analyses]})
    bindings.update(binaries)
    return packet, bindings


def blind_input(packet):
    return {"task": packet["task"], "report_path": packet["report_path"], "report": packet["report"],
            "sources": {path: content for path, content in packet["sources"].items() if path not in GENERATED_REGISTRIES},
            "source_files": packet["source_files"],
            "effective_requirements": [{k: v for k, v in row.items() if k not in {"status", "evidence"}}
                                       for row in packet["effective_requirements"]]}


def methods(role, language="en"):
    from research_guidance import guidance
    names = {"reviewer": ["review"], "auditor": ["audit"], "acceptance": ["acceptance"]}
    return "\n\n".join(x["content"] for x in guidance(
        "review", language=normalize_language(language), methods=names[role])["guidance"])


def historical_methods(plan):
    """Validate the entire frozen bundle. Only pre-be49e6b jobs need the older suffix."""
    instructions = plan.get("instructions")
    versioned = "instruction_version" in plan
    lang = plan.get("language")
    standard = plan.get("route") == "standard"
    if versioned:
        version = plan["instruction_version"]
        if type(version) is not int or version not in ((2, 3) if standard else (2,)) or lang not in ("en", "zh"):
            raise ValueError("Unrecognized frozen instruction version or language.")
    if standard:
        from standard_review import INSTRUCTIONS, input_digest, instructions_for
        expected = instructions_for(lang, version) if versioned else INSTRUCTIONS
        if "input_version" in plan and plan["input_version"] != input_digest(
                plan["bindings"], plan["owner"], plan.get("instruction_version"), lang):
            raise ValueError("The standard instruction identity differs from its frozen input version.")
    elif plan.get("purpose") == "review_only":
        from review_opinion import INSTRUCTIONS, instructions_for
        expected = instructions_for(lang) if versioned else INSTRUCTIONS
    else:
        bundle = digest(instructions)
        if versioned:
            if bundle != (V4_ZH_METHODS if lang == "zh" else V4_EN_METHODS):
                raise ValueError("Unrecognized frozen review instructions for the plan language.")
            return False
        if bundle in PRE_BE49E6B_METHODS:
            return True
        if bundle == V340_METHODS:
            return False
        raise ValueError("Unrecognized frozen review instructions.")
    if instructions != {"reviewer": expected}:
        raise ValueError("Unrecognized single-review instructions.")
    return False


def input_changes(before, packet):
    sections = ("sources", "source_files", "analyses")
    return dict(
        report_changes=report_changes(before["report"], packet["report"]),
        changed_materials=[
            {"section": section, "path": name} for section in sections
            for name in sorted(set(before.get(section, {})) | set(packet.get(section, {})))
            if before.get(section, {}).get(name) != packet.get(section, {}).get(name)],
        changed_context=[name for name in sorted(set(before) | set(packet))
                         if name not in {*sections, "report"} and before.get(name) != packet.get(name)])


def section_changes(before, packet, context, verdict):
    # packet_for also lists the main report under analyses. Ignore only a
    # verified mirror, never an independent analysis.
    materials = context["changed_materials"]
    mirror = report_alias(packet)
    if mirror and mirror == report_alias(before):
        materials = [m for m in materials if m != {"section": "analyses", "path": mirror}]
    delta = compute_revision_delta(before["report"], packet["report"], report_changes=context["report_changes"],
                                   changed_materials=materials, changed_context=context["changed_context"],
                                   prior_verdict=verdict)
    return dict(context, changed_materials=materials, section_delta=delta)


def revision_fallbacks(root, plan, packet):
    from review_assignment import load_assignment
    retained = plan.get("revision_context")
    if not retained:
        return []
    # A skipped round can leave different reviewers on different originals.
    originals = {retained["input_version"]: load(root, retained["input"]["path"])}
    for row in retained["reviews"].values():
        if row["input_version"] not in originals:
            originals[row["input_version"]] = load_assignment(root, row["input"]["path"])["assignment"]
    reasons = set()
    for before in originals.values():
        diff = section_changes(before, packet, input_changes(before, packet), None)
        reasons.update(layers.HIGH_IMPACT.intersection(diff["section_delta"]["fallback_reasons"]))
    return sorted(reasons)


def layered_plan(root, plan, packet, receipt):
    """Derive both versions from the evidence, without trusting the saved layer or slots."""
    from review_assignment import response_text
    plan = dict(plan, preflight=receipt)
    static = layers.static_decision(receipt, plan["domains"], plan["audit_requested"],
                                    revision_fallbacks(root, plan, packet))
    plan["review_version"] = layers.initial_version(plan, packet, static)
    if static["audit_required"] or receipt["blocked"]:
        return layers.apply_decision(plan, static)
    reviews, direct = [], None
    for row in history(root):
        if row.get("input_version") != plan["review_version"] or row.get("status") != "completed":
            continue
        if row.get("role") != "reviewer" and row.get("phase") != "direct":
            continue
        original = parse_json_object(response_text(root, row))
        if original != row["result_data"] or original["input_version"] != plan["review_version"]:
            raise ValueError("Layer 1 judgment differs from its original response.")
        if row.get("phase") == "direct":
            if direct is not None:
                raise ValueError("A completed direct acceptance cannot be rerolled.")
            direct = original
        else:
            if any(row[k] != original[k] for k in ("report_verdict", "findings", "coverage")):
                raise ValueError("Layer 1 review summary differs from the signed judgment.")
            reviews.append(original)
    decision = layers.dynamic_decision(reviews, direct)
    return layers.apply_decision(plan, decision, promoted=decision["audit_required"])


def retained_plan_path(plan):
    return "reviews/plans/" + digest(plan) + ".json"


def check_layered_plan(root, plan, *, prior_revision=False):
    from hashlib import sha256
    rule = layers.frozen_rule(plan)
    historical_methods(plan)
    packet = load(root, plan["input"]["path"])
    receipt, _ = layers.preflight(packet["report"], root, plan["artifact"], rule_version=rule)
    rebuilt = layered_plan(root, plan, packet, receipt)
    if (plan.get("contract_version") != 4 or plan.get("reviewer") != "independent"
            or digest(rebuilt) != digest(plan) or plan.get("final_continuation") or
            plan.get("instruction_version") != 2 or type(plan["audit_requested"]) is not bool
            or (plan["scope"] == "full_report" and plan["perspectives"] != DIMENSIONS)):
        raise ValueError("Contract 4 preflight, escalation, version or required assignments changed.")
    prefix = run_prefix(rebuilt["review_version"])
    if (plan["input"] != reference(root, prefix + "/input.json") or packet["scope"] != plan["scope"]
            or packet["report_path"] != plan["artifact"]
            or plan["blind_input"] != reference(root, prefix + "/blind-input.json")
            or load(root, plan["blind_input"]["path"]) != blind_input(packet)):
        raise ValueError("Contract 4 input or independent blind scope changed.")
    # The previous revision may be superseded on disk. Its retained manuscript
    # must still match both recorded hashes before it can inform a new review.
    original = sha256(packet["report"].encode("utf-8")).hexdigest()
    if (original != plan["artifact_sha256"] or original != plan["bindings"][plan["artifact"]]
            or (not prior_revision and reference(root, plan["artifact"])["sha256"] != original)):
        raise ValueError("Contract 4 frozen manuscript changed.")
    path = retained_plan_path(plan)
    if not safe_path(root, path).is_file() or digest(load(root, path)) != digest(plan):
        raise ValueError("Contract 4 frozen plan is missing or changed.")
    return path


def current_plan(progress, scope):
    return progress["review_plan"] if scope == "full_report" else progress["unit_review_plans"][scope]
