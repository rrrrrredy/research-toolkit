"""Validate and record review results, recheck retained evidence and inspect completion."""
from __future__ import annotations

import csv
import hashlib
import json
import re
import uuid

import review_layers as layers
from review_assignment import (
    assessment_steps, assignment, current_findings, effective_audit, response_text, result_key,
)
from review_plan import (
    DIMENSIONS, GENERATED_REGISTRIES, NATIVE_CONTRACTS, REVIEW_GROUPS, append, check_layered_plan,
    historical_methods, history, producers, reference, run_prefix,
)
from run_observation import now
from task_context import research_outputs
from task_snapshot import current_snapshot
from task_storage import digest, load, nonempty, parse_json_object, raw_sha256, safe_path, write_bytes


def selected_results(root, plan):
    # Resolve the validation hooks through the public facade at call time.
    from host_review import _selected_results
    return _plan_check(root, plan, _selected_results)


def _plan_check(root, plan, check):
    snapshot = current_snapshot(root)
    if snapshot is None:
        return check(root, plan)

    from host_review import _selected_results

    def validate():
        # safe_path records every file reached by the actual checks, including
        # retained jobs, shared inputs and Contract 4 calculation materials.
        result = check(root, plan)
        try:
            safe_path(root, "state/progress.json")
            if check is _selected_results:
                # A reviewer can be selected before its originals are opened by
                # checked_files. Invalidate even that selection on any change.
                from record_changes import input_path
                for name in plan.get("bindings", {}):
                    input_path(root, name)
                for ref in (plan.get("input"), plan.get("blind_input")):
                    if ref:
                        safe_path(root, ref["path"])
                for row in result.values():
                    for field in ("input", "response", "execution"):
                        safe_path(root, row[field]["path"])
        except (KeyError, TypeError, ValueError, OSError):
            # Auxiliary tracking must not add acceptance criteria to selection.
            snapshot.uncacheable()
        return result

    return snapshot.validated((check, digest(plan), csv.field_size_limit()), validate)


def _selected_results(root, plan):
    historical = historical_methods(plan)
    selected = {}
    for row in history(root):
        if (row.get("contract_version") == plan["contract_version"] and row.get("scope") == plan["scope"]
                and row.get("status") == "completed" and row.get("input_version") == layers.dispatch_plan(plan, row)["input_version"]):
            if "instruction_version" in plan and not nonempty(row.get("response_raw_sha256")):
                raise ValueError("Missing original review response digest.")
            selected[result_key(row)] = row
    # Reject dependent work whose review, blind, audit or verification inputs changed.
    for slot in assessment_steps(plan, selected):
        key = result_key(slot)
        if key not in selected:
            continue
        if slot["role"] == "reviewer":
            # Validate legacy inputs before handing retained work to a dependent role.
            if historical:
                _, expected = assignment(root, plan, slot, selected, persist=False)
                if selected[key]["input"] != expected:
                    raise ValueError(f"Retained input changed for {key}.")
            continue
        try:
            _, expected = assignment(root, plan, slot, selected, persist=False)
            if selected[key]["input"] != expected:
                selected.pop(key)
        except (KeyError, TypeError):
            selected.pop(key)
    return {key: selected[key] for slot in assessment_steps(plan, selected)
            if (key := result_key(slot)) in selected}


def check_samples(value):
    if not isinstance(value, list) or not value:
        raise ValueError("sample_checks must retain independently selected locations and reasons.")
    for item in value:
        if not isinstance(item, dict) or not all(nonempty(item.get(k)) for k in ("location", "selection_reason", "evidence")):
            raise ValueError("Each sample needs location, selection_reason and evidence.")
        if item.get("result") not in {"clear", "defect"}:
            raise ValueError("Sample result must be clear or defect.")
        if item["result"] == "defect" and not item.get("expansion"):
            raise ValueError("sample_checks entries with result 'defect' need expansion describing the related locations examined and the outcome.")


def decision_map(value, field, expected, choices, group_field=None):
    decisions = value.get(field, {})
    if not isinstance(decisions, dict):
        raise ValueError(f"{field} must map finding IDs to evidenced decisions.")
    decisions = dict(decisions)
    if group_field:
        groups = value.get(group_field, [])
        if not isinstance(groups, list):
            raise ValueError(f"{group_field} must list explicitly accepted groups.")
        for group in groups:
            ids = group.get("finding_ids") if isinstance(group, dict) else None
            if not isinstance(ids, list) or not ids or any(not nonempty(key) for key in ids):
                raise ValueError(f"{group_field} needs at least one canonical ID per group.")
            for key in ids:
                if key in decisions:
                    raise ValueError(f"{field} cannot repeat a decision for {key}.")
                decisions[key] = {k: group.get(k) for k in ("decision", "reason", "evidence")}
    if set(decisions) != set(expected):
        raise ValueError(f"{field} must account for every canonical ID exactly once.")
    for item in decisions.values():
        if (not isinstance(item, dict) or item.get("decision") not in choices
                or not all(nonempty(item.get(k)) for k in ("reason", "evidence"))):
            raise ValueError(f"{field} needs an independent decision with reasons and evidence.")
    return decisions


def validate_verification_requests(value, request):
    requests = value.get("verification_requests", [])
    if not isinstance(requests, list):
        raise ValueError("verification_requests must list consequential unresolved questions.")
    if requests and (request.get("phase") != "initial" or value["result"] != "valid"
                     or value["report_verdict"] != "needs_revision"):
        raise ValueError("Only a valid initial audit with unresolved report issues can request blind verification.")
    packet = request["assignment"]
    paths = (set(packet["sources"]) | set(packet["source_files"])) - GENERATED_REGISTRIES
    seen = set()
    for item in requests:
        if (not isinstance(item, dict) or not all(nonempty(item.get(k)) for k in
                ("request_id", "question", "location", "decision_impact"))
                or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,31}", item["request_id"])
                or item["request_id"] in seen):
            raise ValueError("Each blind request needs a unique ID, neutral question, location and material decision impact.")
        chosen = item.get("evidence_paths")
        if (not isinstance(chosen, list) or not chosen or any(not nonempty(name) for name in chosen)
                or len(set(chosen)) != len(chosen) or not set(chosen).issubset(paths)):
            raise ValueError("Blind verification needs distinct originals from the current frozen evidence.")
        seen.add(item["request_id"])


class InvalidReviewResponse(ValueError):
    """A completed provider response failed the version or structural contract."""


def validate_result(value, request):
    from research_workflow import checked_review
    if not isinstance(value, dict):
        raise ValueError("The original response must be a JSON object.")
    # Bind the actual returned response, not merely the caller's receipt.
    mismatches = [key for key in ("input_version", "assignment_version") if value.get(key) != request[key]]
    if mismatches:
        details = [f"{key}: expected {len(request[key])} characters, received "
                   + (str(len(value[key])) if isinstance(value.get(key), str) else "no string")
                   for key in mismatches]
        raise ValueError("The response must quote this assignment's input_version and assignment_version. "
                         "Mismatched fields: " + ", ".join(details) + ".")
    role = request["role"]
    if request.get("route") == "standard":
        from standard_review import validate
        return validate(value, request)
    if request.get("purpose") == "review_only":
        if value.get("report_verdict") not in ("pass", "needs_revision") or not nonempty(value.get("opinion")):
            raise ValueError("Independent review needs a pass/needs_revision verdict and a nonempty final opinion.")
        return
    if role == "reviewer":
        checked_review(value, request["dimensions"], allow_required=request.get("contract_version") == 4)
        return
    if role == "verifier":
        paths = set(request["assignment"]["sources"]) | set(request["assignment"]["source_files"])
        evidence = value.get("evidence")
        if (value.get("result") not in {"supported", "contradicted", "insufficient"} or not nonempty(value.get("basis"))
                or not isinstance(evidence, list) or not evidence or any(
                    not isinstance(item, dict) or not all(nonempty(item.get(k)) for k in ("path", "locator", "observation"))
                    or item["path"] not in paths for item in evidence)):
            raise ValueError("Blind verification needs an independent judgment with actual locations in the supplied originals.")
        return
    if not nonempty(value.get("basis")):
        raise ValueError("basis must be nonempty text explaining the judgment at an identifiable location.")
    if not isinstance(value.get("open_issues"), list):
        raise ValueError("open_issues must be a list. Use [] when clear, or list the remaining issues with their locations and necessary corrections.")
    check_samples(value.get("sample_checks"))
    if role == "acceptance":
        if value.get("result") not in {"pass", "fail"}:
            raise ValueError("Acceptance result must be pass or fail.")
        checked_review({"report_verdict": "not_assessed", "coverage": value.get("coverage"), "findings": []}, DIMENSIONS)
        if request.get("phase") == "direct" and request["contract_version"] == 4:
            prior = request["assignment"]["prior_required_findings"]
            if prior:
                ids = [f['attempt_id'] + '/' + f['finding']['finding_id'] for f in prior]
                decisions = decision_map(value, "prior_findings", ids, {"resolved", "no_change", "unresolved"})
                if value["result"] == "pass" and any(d["decision"] == "unresolved" for d in decisions.values()):
                    raise ValueError("The direct acceptance did not resolve previous required findings.")
            # A claimed pass with a defect is itself a mandatory escalation.
            return
        if value["result"] == "pass" and (value["open_issues"] or any(x["result"] == "defect" for x in value["sample_checks"])):
            raise ValueError("Acceptance cannot pass while a current defect remains.")
        if request.get("phase") == "reconcile":
            reconciliation = decision_map(value, "blind_reconciliation", request["blind_issue_ids"],
                                          {"no_change", "confirmed_defect", "unresolved"})
            if value["result"] == "pass" and any(item["decision"] != "no_change" for item in reconciliation.values()):
                raise ValueError("Acceptance cannot pass with an unresolved or confirmed blind finding.")
        if request.get("phase") == "correction_review":
            reconciliation = decision_map(value, "prior_final_reconciliation", request["prior_final_issue_ids"],
                                          {"resolved", "no_change", "unresolved"})
            if value["result"] == "pass" and any(item["decision"] == "unresolved" for item in reconciliation.values()):
                raise ValueError("Final correction review cannot pass with an unresolved earlier finding.")
        return
    if value.get("result") not in {"valid", "invalid"} or value.get("report_verdict") not in {"pass", "needs_revision"}:
        raise ValueError("Audit must distinguish review validity and current report readiness.")
    reviews = request["reviews"]
    checks = value.get("review_checks")
    if not isinstance(checks, dict) or set(checks) != set(reviews) or any(
            not isinstance(c, dict) or c.get("result") not in {"valid", "invalid"} or not nonempty(c.get("basis")) for c in checks.values()):
        raise ValueError("Audit must assess every independent review.")
    if value["result"] == "valid" and any(c["result"] != "valid" for c in checks.values()):
        raise ValueError("Audit cannot be valid while a required review is invalid.")
    expected = current_findings(reviews)
    grouped = request["contract_version"] in (3, 4)
    if not grouped and "dispositions" not in value:
        raise ValueError("Audit dispositions must cover every actual current finding exactly once.")
    dispositions = decision_map(value, "dispositions", expected, {"confirmed_defect", "no_change", "unresolved"},
                                "disposition_groups" if grouped else None)
    critical = value.get("critical_checks")
    if not isinstance(critical, list) or not critical or any(not isinstance(c, dict)
            or c.get("result") not in {"clear", "defect"} or not all(nonempty(c.get(k)) for k in ("location", "evidence")) for c in critical):
        raise ValueError("Audit critical_checks needs actual located checks.")
    requirements = request["assignment"].get("applicable_requirements", request["assignment"]["effective_requirements"])
    ids = {r.get("requirement_id") for r in requirements}
    if not ids.issubset({c.get("requirement_id") for c in critical}):
        raise ValueError("Audit omitted a currently effective requirement.")
    prior = request["assignment"]["prior_required_findings"]
    wanted = {f['attempt_id'] + '/' + f['finding']['finding_id'] for f in prior}
    decisions = decision_map(value, "prior_findings", wanted, {"resolved", "no_change", "unresolved"},
                              "prior_finding_groups" if grouped else None)
    verification_decisions = {}
    if grouped:
        validate_verification_requests(value, request)
        if request.get("phase") == "adjudicate":
            verification_decisions = decision_map(value, "verification_decisions", request["verifications"],
                                                  {"resolved", "unresolved"})
    required_open = any(f.get("severity") != "optional" and dispositions[k]["decision"] != "no_change" for k, f in expected.items())
    from check_review_completion import content_review_issues
    unresolved_review = any(content_review_issues(v['record'], {
        f['finding_id']: dispositions[key + '/' + f['finding_id']]
        for f in v['record'].get('findings', [])}) for key, v in reviews.items())
    if value["report_verdict"] == "pass" and (value["open_issues"] or required_open or unresolved_review
            or any(d["decision"] == "unresolved" for d in decisions.values())
            or any(d["decision"] == "unresolved" for d in verification_decisions.values())
            or any(c["result"] == "defect" for c in [*critical, *value["sample_checks"]])):
        raise ValueError("Report readiness cannot pass with unresolved required findings or actual failed checks.")
    if grouped:
        return {"dispositions": dispositions, "prior_findings": decisions}


def accept_result(root, progress, plan, slot, request, request_ref, supplied, selected):
    if not isinstance(supplied, dict) or any(not nonempty(supplied.get(k)) for k in ("slot_id", "host_task", "response_path", "execution_path")):
        raise ValueError("host_result needs slot_id, actual host_task, response_path and execution_path.")
    identity = supplied["host_task"]
    if identity in producers(root, progress):
        raise ValueError("A production/assembly context cannot perform independent review, audit or acceptance.")
    phase = slot.get("phase")
    # Stateless providers issue a new execution ID for each call. Reconciliation
    # is bound to the exact blind original and may use that context or a fresh one.
    fresh_reconciliation = (plan["contract_version"] == 4 and phase == "reconcile"
                            and identity != request["resume_host_task"])
    if phase == "correction_review" and identity != request["resume_host_task"]:
        raise ValueError("Final correction review must resume its original independent context.")
    for row in history(root):
        if row.get("contract_version") not in NATIVE_CONTRACTS or row.get("execution_id") != identity:
            continue
        if row.get("slot_id") != slot["slot_id"]:
            raise ValueError("Different review groups, audit, verification and acceptance need different agent contexts.")
        if (phase == "blind" or slot["role"] == "verifier" or fresh_reconciliation) and row.get("status") == "completed":
            raise ValueError("A blind assessment or verification needs a fresh agent context.")
        if plan.get("route") == "standard" and row.get("input_version") != plan["input_version"]:
            raise ValueError("A new standard version needs a fresh independent context.")
    previous = selected.get(result_key(slot))
    if previous:
        audit = effective_audit(selected).get("result_data", {})
        invalid = audit.get("review_checks", {}).get(slot["slot_id"], {}).get("result") == "invalid"
        retry = False
        if plan.get("route") == "standard":
            from standard_review import inspect
            retry = inspect(root, progress, plan["artifact"])["verdict"] == "inconclusive"
        if not invalid and not retry:
            raise ValueError("This assignment already has a completed result. Retain valid negative results; revise the draft instead of rerunning it.")
    attempt = uuid.uuid4().hex
    prefix = f"{run_prefix(request['input_version'])}/results/{attempt[:16]}"
    raw = safe_path(root, supplied["response_path"]).read_bytes()
    execution_raw = safe_path(root, supplied["execution_path"]).read_bytes()
    for name, content in (("response.txt", raw), ("execution.json", execution_raw)):
        target = safe_path(root, prefix + "/" + name)
        target.parent.mkdir(parents=True, exist_ok=True)
        write_bytes(root, target, content)
    record_type = {"reviewer": "model_review", "auditor": "review_audit", "acceptance": "final_acceptance",
                   "verifier": "blind_verification"}[slot["role"]]
    if phase == "blind":
        record_type = "final_blind_review"
    row = {"record_type": record_type, "contract_version": plan["contract_version"],
           "attempt_id": attempt, "slot_id": slot["slot_id"], "role": slot["role"],
           **({"phase": phase} if phase else {}),
           "scope": plan["scope"], "input_version": request["input_version"], "artifact_sha256": plan["artifact_sha256"],
           "input": request_ref, "execution_id": identity, "response": reference(root, prefix + "/response.txt"),
           "execution": reference(root, prefix + "/execution.json"), "recorded_at": now()}
    if "instruction_version" in plan:
        # The existing text reference normalizes line endings. Bind the captured bytes as well.
        row["response_raw_sha256"] = hashlib.sha256(raw).hexdigest()
    try:
        execution = json.loads(execution_raw.decode("utf-8-sig"))
        if (execution.get("host_task") != identity or execution.get("status") != "completed"
                or execution.get("assignment_version") != request["assignment_version"]):
            raise ValueError("execution_path must retain the actual completed agent identity and assignment_version.")
        value = parse_json_object(raw.decode("utf-8"))
        expanded = validate_result(value, request)
        row.update(status="completed", result_data=value)
        if expanded is not None:
            row["expanded_decisions"] = expanded
        if request.get("route") == "standard":
            row["report_verdict"] = value["verdict"]
        elif request.get("purpose") == "review_only":
            row["report_verdict"] = value["report_verdict"]
        elif slot["role"] == "reviewer":
            row.update({k: value[k] for k in ("report_verdict", "coverage", "findings")})
    except (ValueError, UnicodeError, AttributeError, TypeError) as exc:
        row.update(status="incomplete", failure=str(exc))
        append(root, row)
        raise InvalidReviewResponse(f"Original agent result retained at {prefix}; {exc}") from exc
    append(root, row)


def checked_files(root, plan):
    from host_review import _checked_files
    return _plan_check(root, plan, _checked_files)


def _checked_files(root, plan):
    from record_changes import input_digest
    files = {name for name in plan["bindings"] if not name.startswith("record:")}
    for name, expected in plan["bindings"].items():
        raw = plan.get("purpose") == "review_only" or plan.get("route") == "standard"
        actual = raw_sha256(safe_path(root, name)) if raw else input_digest(root, name)
        if actual != expected:
            raise ValueError(f"Reviewed input changed: {name}.")
    files.add(plan["input"]["path"])
    if reference(root, plan["input"]["path"]) != plan["input"]:
        raise ValueError("Frozen review input changed.")
    if plan["contract_version"] == 4:
        files.add(check_layered_plan(root, plan))
    if plan["contract_version"] in (3, 4):
        blinded = plan["blind_input"]
        if reference(root, blinded["path"]) != blinded:
            raise ValueError("Frozen blind assessment input changed.")
        files.add(blinded["path"])
    retained = plan.get("revision_context", {})
    previous_refs = [retained["input"]] if retained else []
    previous_refs.extend(row[key] for row in retained.get("reviews", {}).values()
                         for key in ("input", "response", "execution"))
    for row in plan.get("final_continuation", {}).values():
        previous_refs.extend(row[key] for key in ("input", "response", "execution"))
        envelope = load(root, row["input"]["path"])
        if "shared_input" in envelope:
            previous_refs.append(envelope["shared_input"])
    for ref in previous_refs:
        if reference(root, ref["path"]) != ref:
            raise ValueError("Retained revision context changed: " + ref["path"])
        files.add(ref["path"])
    for row in selected_results(root, plan).values():
        for key in ("input", "response", "execution"):
            if reference(root, row[key]["path"]) != row[key]:
                raise ValueError(f"Retained {key} changed for {row['slot_id']}.")
            files.add(row[key]["path"])
    return files


def inspect(root, progress, artifact, *, plan=None, require_report_ready=True):
    if (progress.get("route") == "standard" and progress.get("review_contract") != 4
            and progress.get("review_plan", {}).get("contract_version") != 4):
        from standard_review import inspect as inspect_standard
        return inspect_standard(root, progress, artifact)
    # Shared upstreams need one complete inspection per call, never a cached
    # approval across calls that could conceal changed files or review records.
    return _inspect(root, progress, artifact, plan=plan, require_report_ready=require_report_ready,
                    walk={"outputs": None, "completed": {}})


def _inspect(root, progress, artifact, *, plan, require_report_ready, walk):
    plan = plan or progress.get("review_plan", {})
    key = (artifact, digest(plan), require_report_ready)
    if key in walk["completed"]:
        return walk["completed"][key]
    findings = []
    selected = {}
    steps = []
    version = plan.get("contract_version")
    if version not in NATIVE_CONTRACTS or plan.get("artifact") != artifact:
        findings.append("The current artifact needs the independent agent review contract.")
    elif (version == 4) != (progress.get("review_contract") == 4):
        findings.append("The saved Contract 4 selection and review plan disagree.")
    else:
        try:
            if version == 4:
                if (progress.get("route") in ("standard", "review_only") or
                        plan["purpose"] not in ("report_delivery", "evaluation") or
                        (plan == progress.get("review_plan") and plan["scope"] != "full_report")):
                    raise ValueError("Contract 4 requires its frozen scope and purpose.")
            content = [s for s in plan["slots"] if s["role"] == "reviewer"]
            if plan.get("audit_required") and not any(s["slot_id"] == "audit" and s["role"] == "auditor" for s in plan["slots"]):
                raise ValueError("The declared independent audit assignment is missing.")
            if version != 4 and plan["scope"] == "full_report":
                if any(not any(s['slot_id'] == sid and s['role'] == role for s in plan['slots'])
                       for sid, role in [('audit', 'auditor'), ('acceptance', 'acceptance')]):
                    raise ValueError("Every full report requires separate independent audit and final acceptance assignments.")
                expected = REVIEW_GROUPS if version == 3 else {dimension: [dimension] for dimension in DIMENSIONS}
                if any(not any(s['slot_id'] == name and s.get('dimensions') == lenses for s in content)
                       for name, lenses in expected.items()):
                    raise ValueError("All seven perspectives must retain their assigned independent roles.")
                if len([s for s in content if s.get('dimensions') == ['domain']]) != len(plan.get('domains', [])):
                    raise ValueError("Declared domain reviews are incomplete.")
            checked_files(root, plan)
            if version == 4:
                layers.require_current(root, progress, plan)
            if version == 4 and plan["preflight"]["blocked"]:
                raise ValueError("Tier A preflight defects must be corrected before independent review.")
            selected = selected_results(root, plan)
            steps = assessment_steps(plan, selected)
            if walk["outputs"] is None:
                walk["outputs"] = research_outputs(root, [], progress)
            contribution = next((x for x in walk["outputs"] if x['path'] == artifact), None)
            if contribution and contribution.get('unit_id'):
                if not contribution['complete']:
                    raise ValueError('The registered research unit is still incomplete: ' + contribution['unit_id'])
                issues = [issue for issue in contribution.get('readiness_issues', []) if issue != 'independent_review_pending']
                if issues:
                    raise ValueError('Research dependencies are not ready: ' + ', '.join(issues))
                for dependency in contribution.get('depends_on', []):
                    unit_plan = progress.get('unit_review_plans', {}).get(dependency)
                    if not unit_plan:
                        raise ValueError('Missing independent review of upstream research: ' + dependency)
                    upstream = _inspect(root, progress, unit_plan['artifact'], plan=unit_plan,
                                        require_report_ready=True, walk=walk)
                    if not upstream['ok']:
                        findings.extend('Upstream ' + dependency + ': ' + f for f in upstream['findings'])
            identities = {}
            producer_contexts = producers(root, progress)
            effective_audit_id = effective_audit(selected).get("attempt_id")
            for slot in steps:
                step = result_key(slot)
                row = selected.get(step)
                if row is None:
                    findings.append("Incomplete independent assignment: " + step)
                    continue
                request, request_ref = assignment(root, plan, slot, selected, persist=False)
                if row["input"] != request_ref:
                    raise ValueError("Dependent review/audit/acceptance inputs changed: " + slot["slot_id"])
                original = parse_json_object(response_text(root, row))
                if original != row["result_data"]:
                    raise ValueError("Stored judgment differs from the original response.")
                capture = json.loads(safe_path(root, row['execution']['path']).read_text(encoding="utf-8-sig"))
                if (capture.get('host_task') != row['execution_id'] or capture.get('status') != 'completed'
                        or capture.get('assignment_version') != request['assignment_version']):
                    raise ValueError("Execution identity/version differs from the retained execution capture.")
                expanded = validate_result(original, request)
                if expanded != row.get("expanded_decisions"):
                    raise ValueError("Expanded audit decisions differ from the original response.")
                identity = row["execution_id"]
                if version == 4:
                    if (row["role"] != slot["role"] or row.get("phase") != slot.get("phase")
                            or row["artifact_sha256"] != plan["artifact_sha256"]):
                        raise ValueError("Contract 4 role, phase or manuscript binding changed.")
                    if (slot.get("phase") == "reconcile" and identity != request["resume_host_task"]
                            and identity in identities):
                        raise ValueError("Reconciliation reused a different review context.")
                    if slot.get("phase") == "direct" and layers.acceptance_defect(original) and require_report_ready:
                        findings.append("The direct acceptance found a defect. Correct and review the revised artifact.")
                if slot.get("phase") == "correction_review" and identity != request["resume_host_task"]:
                    raise ValueError("The final correction review did not resume its original independent context.")
                if identity in producer_contexts:
                    raise ValueError("An author/producer performed independent review.")
                if identities.setdefault(identity, slot["slot_id"]) != slot["slot_id"]:
                    raise ValueError("Review groups, audit, blind verification and acceptance need distinct agent contexts.")
                if slot["role"] == "auditor" and original["result"] != "valid":
                    findings.append("Independent audit did not establish valid review work.")
                elif require_report_ready:
                    if slot["role"] == "reviewer" and (version == 4 or plan["scope"] != "full_report") and not plan.get("audit_required"):
                        from check_review_completion import content_review_issues
                        findings.extend(content_review_issues(original, {}))
                    elif (slot["role"] == "auditor" and row["attempt_id"] == effective_audit_id
                          and original["report_verdict"] != "pass"):
                        findings.extend(original["open_issues"] or ["Independent audit has unresolved findings."])
                    elif slot["role"] == "acceptance" and slot.get("phase") != "blind" and original["result"] != "pass":
                        findings.extend(original["open_issues"] or ["Independent final acceptance did not pass."])
        except (ValueError, OSError, KeyError, TypeError, AttributeError, StopIteration) as exc:
            findings.append(str(exc))
    role_steps = {}
    for slot in steps or plan.get("slots", []):
        role_steps.setdefault(slot["slot_id"], []).append(result_key(slot))
    result = {"ok": not findings, "flags": ["incomplete_independent_review"] if findings else [],
            "findings": findings, "required_slots": len(role_steps),
            "completed_slots": sum(all(step in selected for step in slots) for slots in role_steps.values()),
            **({"required_steps": len(steps), "completed_steps": len(selected)} if version in (3, 4) else {}),
            "selected_attempts": {k: r["attempt_id"] for k, r in selected.items()},
            "independent_review": True, "record_consistency_checked": True,
            "reviewer": "independent", "review_strength": "independent"}
    walk["completed"][key] = result
    return result
