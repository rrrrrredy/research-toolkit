"""Coordinate host review, bounded backend calls and serial commits under the task lock."""
from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass
import uuid

import review_layers as layers
from legacy_contract_v1 import preserve_receipt
from research_guidance import normalize_language
from review_assignment import (
    assignment, audit_response_template, effective_audit, final_result, load_assignment, next_slots,
)
from review_plan import (
    CONTRACT4_GROUPS, DIMENSIONS, NATIVE_CONTRACTS, REVIEW_GROUPS, append, blind_input, current_plan,
    check_layered_plan, frozen, historical_methods, history, layered_plan, methods, packet_for, prior_final_for_correction,
    producers, reference, retained_plan_path, revision_context, run_prefix,
)
from review_validation import InvalidReviewResponse, checked_files, inspect, selected_results, validate_result
from task_context import research_outputs
from task_storage import digest, load, nonempty, parse_json_object, safe_path, save, save_text


def review(workflow, root, progress, evidence_paths, artifact, purpose, revision, include_assignment,
           host_result=None, scope="full_report", perspectives=None, domains=None, audit=None, *,
           fresh_final=False, allow_final_continuation=True, additional_results=None):
    from check_delivery import sha256_file
    layered = progress.get("review_contract") == 4
    if layered and (progress.get("route") in ("review_only", "standard") or purpose == "review_only"):
        raise ValueError("Contract 4 cannot be replaced by a single-review route.")
    if progress.get("route") == "review_only" and purpose != "review_only":
        raise ValueError('Use purpose="review_only" for this route and select the supplied manuscript.')
    if progress.get("route") == "standard":
        from standard_review import review as review_standard
        if (purpose != "report_delivery" or scope != "full_report" or (audit is not None and audit is not False)
                or perspectives is not None or domains not in (None, [])):
            raise ValueError("Standard uses one report_delivery exit review. Omit additional perspectives, domains and audit.")
        return review_standard(root, progress, evidence_paths, artifact, include_assignment, host_result)
    if purpose == "review_only":
        from review_opinion import review_opinion
        if (scope != "full_report" or perspectives is not None or domains not in (None, [])
                or audit is not None and audit is not False or fresh_final):
            raise ValueError("Use full_report with purpose=review_only and omit report review or audit options.")
        return review_opinion(root, progress, evidence_paths, artifact, revision, include_assignment, host_result)
    if scope == "full_report":
        workflow.require_current_artifact(progress, artifact)
        current = progress.get("current_artifact", {})
        if current.get("path") != artifact or not nonempty(current.get("owner")):
            raise ValueError("Register the main draft's actual producer before independent review: "
                "save draft.path, draft.main=true and draft.host_task with the real producing agent task/session. "
                "Historical files and results remain readable.")
    else:
        units = [x for x in research_outputs(root, [], progress) if x.get("unit_id") == scope and x.get("path") == artifact]
        if not units:
            raise ValueError("scope must identify the registered unit_id and its actual artifact.")
    if any(not nonempty(progress.get("brief", {}).get(k)) for k in workflow.BRIEF_FIELDS):
        raise ValueError("Complete the actual research brief before review.")
    if purpose not in {"report_delivery", "evaluation"}:
        raise ValueError("purpose must be report_delivery, evaluation or review_only.")
    previous = progress.get("review_plan") if scope == "full_report" else progress.get("unit_review_plans", {}).get(scope)
    # A v1 self-review is archival evidence only. Never inherit its slots or instructions.
    old = previous if previous and previous.get("contract_version") in NATIVE_CONTRACTS else None
    if previous and layered != (previous.get("contract_version") == 4):
        raise ValueError("The saved task and review plan disagree on Contract 4.")
    historical = layered and old and layers.historical_preflight(old)
    if historical:
        check_layered_plan(root, old, prior_revision=True)
        if scope == "full_report" and current.get("sha256") != sha256_file(safe_path(root, artifact)):
            raise ValueError("Contract 4 manuscript changed outside the recorded revision.")
    elif old:
        historical_methods(old)
        if layered and (not safe_path(root, retained_plan_path(old)).is_file()
                        or digest(load(root, retained_plan_path(old))) != digest(old)):
            raise ValueError("The saved Contract 4 plan differs from its frozen version.")
    version_number = 2
    if layered:
        version_number = 4
    elif scope == "full_report":
        if old:
            version_number = old["contract_version"]
        elif previous or progress.get("review_contract") == 3:
            version_number = workflow.CURRENT_REVIEW_CONTRACT
    if audit is not None and type(audit) is not bool:
        raise ValueError("audit must be true or false when supplied.")
    audit_required = scope == "full_report" or bool(old and old.get("audit_required")) or audit is True
    if layered:
        audit_required = audit is True or bool(old and old["audit_requested"])
    if audit is False and audit_required:
        raise ValueError("audit cannot disable whole-report audit or an already declared unit audit.")
    default_dimensions = ([s["slot_id"] for s in (old or {}).get("slots", [])
                           if s["role"] == "reviewer" and s.get("dimensions") != ["domain"]]
                          or ["evidence", "adversarial_reasoning", "structure_and_depth"])
    dimensions = DIMENSIONS if scope == "full_report" else (default_dimensions if perspectives is None else perspectives)
    if layered and scope != "full_report" and perspectives is None:
        dimensions = old["perspectives"] if old else DIMENSIONS
    if not isinstance(dimensions, list) or not dimensions or len(set(dimensions)) != len(dimensions) or any(d not in DIMENSIONS for d in dimensions):
        raise ValueError("perspectives must select distinct existing review perspectives.")
    if scope == "full_report" and perspectives not in (None, DIMENSIONS):
        raise ValueError("Whole-report review requires all seven distinct perspectives.")
    default_domains = ["domain"] if scope == "full_report" and version_number == 2 else []
    domains = (old.get("domains", default_domains) if old else default_domains) if domains is None else domains
    if not isinstance(domains, list) or any(not nonempty(d) for d in domains) or len(set(domains)) != len(domains):
        raise ValueError("domains must list the needed domain perspectives.")
    groups = REVIEW_GROUPS if version_number == 3 else {dimension: [dimension] for dimension in dimensions}
    if layered:
        groups = CONTRACT4_GROUPS
        if old and not set(old["domains"]).issubset(domains):
            raise ValueError("Contract 4 cannot discard a requested domain review.")
    same_selection = (old and old.get('contract_version') == version_number and old.get('domains') == domains
        and old.get('purpose') == purpose
        and [s['slot_id'] for s in old['slots'] if s['role'] == 'reviewer' and s.get('dimensions') != ['domain']] == list(groups))
    packet, bindings = packet_for(root, progress, evidence_paths, artifact, scope, old if same_selection or layered else None)
    deep = progress.get("route") == "deep"
    if layered:
        receipt, tier_a = layers.preflight(packet["report"], root, artifact)
        seed = dict(contract_version=4, purpose=purpose, artifact=artifact, bindings=bindings, scope=scope,
                    artifact_sha256=bindings[artifact], author_id=progress["author_id"], producer_contexts=producers(root, progress),
                    perspectives=dimensions, domains=domains, audit_requested=audit_required, instruction_version=2,
                    language=normalize_language(progress.get("language", "en")), **({"route": "deep"} if deep else {}))
        if old:
            previous_packet = load(root, old["input"]["path"])
            if not historical:
                # A forged switch to the current rule must not become a new
                # revision. Check the signed identity even if the ledger changed.
                original = layered_plan(root, old, previous_packet, old["preflight"])
                if digest(original) != digest(old):
                    raise ValueError("Contract 4 review version or assignments changed.")
            if previous_packet != packet:
                seed["revision_context"] = revision_context(root, old, packet, bindings)
            else:
                if old.get("revision_context"):
                    seed["revision_context"] = old["revision_context"]
                if historical:
                    layers.require_current(root, progress, old, current=receipt)
                    # Reuse the exact assignment identity only for unchanged,
                    # admissible evidence. A formerly blocked plan has no slots.
                    if not old["preflight"]["blocked"] and all(old.get(k) == v for k, v in seed.items()):
                        receipt = old["preflight"]
                        tier_a = []
                    elif old["preflight"]["blocked"] and not receipt["blocked"]:
                        seed["revision_context"] = revision_context(root, old, packet, bindings)
                        revision = True
        seed = layered_plan(root, seed, packet, receipt)
        version = seed["input_version"]
    else:
        version = digest({"packet": packet, "perspectives": dimensions, "domains": domains, "purpose": purpose,
                          **({"route": "deep"} if deep else {}),
                          **({"review_groups": groups} if version_number == 3 else {})})
    if fresh_final and (not old or old["input_version"] != version or not old.get("final_continuation")
                        or host_result is not None or "acceptance" in selected_results(root, old)):
        raise ValueError("Only an unfinished final correction review can switch to a fresh blind assessment.")
    if previous and previous.get("input_version") != version and not (
            layered and old["review_version"] == seed["review_version"]):
        if deep and host_result is None:
            revision = True
        elif not revision or deep:
            raise ValueError("The assignment changed; use revision=true for the current draft. Earlier originals remain retained.")
    if old and old.get("input_version") == version:
        instruction_fields = {key: old[key] for key in ("instructions", "instruction_version", "language") if key in old}
    else:
        lang = normalize_language(progress.get("language", "en"))
        instruction_fields = {"instruction_version": 2, "language": lang,
                              "instructions": {r: methods(r, lang) for r in ("reviewer", "auditor", "acceptance")}}
        historical_methods(instruction_fields)
    prefix = run_prefix(seed["review_version"] if layered else version)
    input_ref = frozen(root, f"{prefix}/input.json", packet)
    if layered:
        plan = dict(seed, reviewer="independent", input=input_ref, instructions=instruction_fields["instructions"])
    else:
        slots = [{"slot_id": name, "role": "reviewer", "dimensions": lenses} for name, lenses in groups.items()]
        slots += [{"slot_id": "domain-" + str(i + 1), "role": "reviewer", "dimensions": ["domain"], "domain": d} for i, d in enumerate(domains)]
        if audit_required:
            slots.append({"slot_id": "audit", "role": "auditor"})
        if scope == "full_report":
            slots.append({"slot_id": "acceptance", "role": "acceptance"})
        plan = {"contract_version": version_number, "purpose": purpose, "reviewer": "independent", "audit_required": audit_required,
                "author_id": progress["author_id"], "producer_contexts": producers(root, progress),
                "scope": scope, "artifact": artifact, "artifact_sha256": sha256_file(safe_path(root, artifact)),
                "input_version": version, "input": input_ref, "bindings": bindings, "domains": domains, "slots": slots,
                **instruction_fields}
        if deep:
            plan["route"] = "deep"
    if version_number in (3, 4):
        plan["blind_input"] = frozen(root, f"{prefix}/blind-input.json", blind_input(packet))
    if not layered and old and old.get("contract_version") == version_number:
        if old.get("input_version") == version:
            if old.get("revision_context"):
                plan["revision_context"] = old["revision_context"]
            if old.get("final_continuation") and not fresh_final:
                plan["final_continuation"] = old["final_continuation"]
        else:
            plan["revision_context"] = revision_context(root, old, packet, bindings)
            if version_number == 3 and purpose == "report_delivery" and same_selection and allow_final_continuation:
                retained = prior_final_for_correction(root, old, packet, bindings, plan["producer_contexts"])
                if retained:
                    plan["final_continuation"] = retained
    if previous != plan:
        if previous:
            frozen(root, "reviews/plans/" + digest(previous) + ".json", previous)
            preserve_receipt(root, previous, scope, native=bool(old))
        frozen(root, "reviews/plans/" + digest(plan) + ".json", plan)
        if scope == "full_report":
            progress.update(review_plan=plan, stage="review", status="in_progress")
        else:
            progress.setdefault("unit_review_plans", {})[scope] = plan
        if progress.get("review_contract") not in (3, 4):
            progress["review_contract"] = version_number
        save(root, "state/progress.json", progress)
    selected = selected_results(root, plan)
    submissions = [host_result, *(additional_results or [])] if host_result is not None else []
    for index, supplied in enumerate(submissions):
        try:
            available = {s["slot_id"]: s for s in next_slots(plan, selected)}
            sid = supplied.get("slot_id") if isinstance(supplied, dict) else None
            if sid not in available:
                raise ValueError("host_result.slot_id is not a currently outstanding assignment.")
            request, request_ref = assignment(root, plan, available[sid], selected)
            from host_review import accept_result
            accept_result(root, progress, plan, available[sid], request, request_ref, supplied, selected)
            if layered:
                promoted = layered_plan(root, plan, packet, receipt)
                if promoted != plan:
                    plan = promoted
                    version = plan["input_version"]
                    frozen(root, retained_plan_path(plan), plan)
                    if scope == "full_report":
                        progress["review_plan"] = plan
                    else:
                        progress["unit_review_plans"][scope] = plan
                    save(root, "state/progress.json", progress)
            selected = selected_results(root, plan)
        except (ValueError, OSError, TypeError, KeyError) as exc:
            if additional_results is None:
                raise
            reason = exc.__cause__ if isinstance(exc, InvalidReviewResponse) else exc
            raise ValueError(f"host_results[{index}] rejected, batch rolled back: {reason}") from exc
    pending = next_slots(plan, selected)
    requests = []
    shared = {}
    for slot in pending:
        request, request_ref = assignment(root, plan, slot, selected)
        from task_reading import reading_view
        extra = {}
        if slot["role"] == "auditor":
            # This writing aid is outside the signed assignment, including when resuming a saved v2/v3 task.
            template = audit_response_template(request)
            name = request_ref["path"].removesuffix(".json") + "-template-" + digest(template)[:12] + ".json"
            extra["response_template_ref"] = frozen(root, name, template)
        # Project only after freezing and rendering the complete request. Verifiers
        # have individual, evidence-only packets and must never see the full input.
        reading_ref = reading_view(root, {**request, **extra})
        if include_assignment and len(pending) > 1 and slot["role"] != "verifier":
            ref = plan["blind_input"] if slot.get("phase") == "blind" else plan["input"]
            shared.setdefault("shared_inputs", {}).setdefault(ref["sha256"], request["assignment"])
            request = {k: v for k, v in request.items() if k != "assignment"}
            request["shared_input"] = ref
            if slot["role"] == "reviewer":
                prefix = plan["instructions"]["reviewer"]
                shared["shared_instruction_prefix"] = prefix
                request["instructions"] = request["instructions"].removeprefix(prefix)
                request = {("instruction_suffix" if k == "instructions" else k): v for k, v in request.items()}
        requests.append({"slot_id": slot["slot_id"], "role": slot["role"], **extra,
                         "reading_ref": reading_ref,
                         "assignment_ref": request_ref, "assignment_version": request["assignment_version"],
                         **({"review_version": request["input_version"]} if layered and request["input_version"] != version else {}),
                         **({"phase": request["phase"]} if "phase" in request else {}),
                         **({"route": request["route"]} if "route" in request else {}),
                         **({"resume_host_task": request["resume_host_task"]} if "resume_host_task" in request else {}),
                         **({"assignment": request} if include_assignment else {})})
    evaluation = purpose == "evaluation"
    result = inspect(root, progress, artifact, plan=plan, require_report_ready=not evaluation)
    unit_ready = scope != "full_report" and not evaluation and result["ok"]
    if scope != "full_report":
        progress.setdefault("unit_reviews", {})[scope] = {
            "artifact_sha256": plan["artifact_sha256"], "input_version": version, "ok": unit_ready,
            "reviewers": [r["execution_id"] for r in selected.values()], "record_path": plan["input"]["path"]}
        save(root, "state/progress.json", progress)
    if scope == "full_report" and not evaluation and result["ok"]:
        summary = {"stage": "review" if version_number in (3, 4) else "final", "scope": "global_final_delivery", "result": "pass",
                   "basis": final_result(selected)["result_data"]["basis"], "open_issues": [],
                   "artifact_sha256": plan["artifact_sha256"], "contract_version": version_number,
                   "review_evidence": {k: r["response"] for k, r in selected.items()}}
        rows = history(root)
        previous_summary = rows[-1] if rows else {}
        if version_number in (3, 4):
            # Previously stored summaries can carry extra metadata. An unchanged
            # approval keeps its original review log and any receipt bound to it.
            previous_summary = {key: previous_summary.get(key) for key in summary}
        if previous_summary != summary:
            append(root, summary)
    evaluation_result = {}
    if evaluation:
        evaluation_result["evaluation_complete"] = result["ok"]
        if result["ok"]:
            from check_review_completion import content_review_issues
            audit_result = effective_audit(selected).get("result_data")
            acceptance_result = (final_result(selected) or {}).get("result_data")
            if audit_result is not None:
                needs_revision = audit_result["report_verdict"] == "needs_revision"
            else:
                needs_revision = any(content_review_issues(row, {}) for row in selected.values() if row["role"] == "reviewer")
            if acceptance_result is not None:
                needs_revision = needs_revision or acceptance_result["result"] == "fail"
            evaluation_result["evaluation_verdict"] = "needs_revision" if needs_revision else "pass"
    action = "host_agents" if pending else None
    if not action and not result["ok"]:
        action = "repair_review" if evaluation else "revise"
    delivery_ready = scope == "full_report" and not evaluation and result["ok"]
    return {"task_directory": str(root), "input_version": version, "scope": scope,
            **({"preflight": receipt, "tier_a": tier_a, "escalation": plan["escalation"]} if layered else {}),
            "assignments": requests, **shared,
            "reviews_complete": bool(plan["slots"]) and all(s["slot_id"] in selected for s in plan["slots"] if s["role"] == "reviewer"),
            "delivery_ready": delivery_ready,
            **({"submission_recorded": True} if host_result is not None else {}),
            "unit_ready": unit_ready, "completion_check": result,
            "action_required": action, "open_issues": result["findings"], **evaluation_result}


def retain_backend_result(root, prefix, returned, request):
    response_path, execution_path = prefix + "/response.txt", prefix + "/execution.json"
    save_text(root, response_path, returned["content"], newline="")
    save(root, execution_path, {**returned["capture"], "host_task": returned["execution_id"],
        "status": "completed", "assignment_version": request["assignment_version"]})
    return {"slot_id": request["slot_id"], "host_task": returned["execution_id"],
            "response_path": response_path, "execution_path": execution_path}


@dataclass(frozen=True, eq=False)
class ConfiguredJob:
    job: dict
    request: dict
    plan_digest: str
    entry: dict
    provider: tuple
    group: tuple
    prefix: str
    instruction_version: int | None = None
    blind_paths: frozenset[str] | None = None


def check_configured_binding(root, scope, task, returned):
    """Read-only, repeated under the coordinator's task lock before any submission."""
    latest = load(root, "state/progress.json")
    plan = current_plan(latest, scope)
    request, job = task.request, task.job
    ref = job["assignment_ref"]
    dispatched = layers.dispatch_plan(plan, job)
    if (digest(dispatched) != task.plan_digest
            or any(request.get(field) != dispatched[field] for field in
                   ("contract_version", "scope", "artifact_sha256", "input_version"))
            or any(request.get(field) != job.get(field) for field in
                   ("slot_id", "role", "phase", "assignment_version"))
            or reference(root, ref["path"]) != ref
            or load_assignment(root, ref["path"]) != request
            or digest({k: v for k, v in request.items() if k != "assignment_version"}) != job["assignment_version"]):
        raise ValueError("The frozen review assignment changed.")
    identity = returned.get("execution_id")
    if (not nonempty(identity) or identity in plan.get("producer_contexts", ())
            or identity in producers(root, latest)
            or any(returned["capture"].get(key, identity) != identity for key in ("execution_id", "host_task"))):
        raise ValueError("Missing, conflicting or non-independent execution identity.")
    checked_files(root, plan)
    return latest, plan


def configured_response_check(root, task, scope, access, *, concurrent):
    """A pool thread may retain a bad answer locally, never in the task review log."""
    from review_runner import ReviewFailure

    def check(returned):
        with nullcontext() if concurrent else access():
            try:
                latest, plan = check_configured_binding(root, scope, task, returned)
            except (KeyError, TypeError, OSError, ValueError) as exc:
                raise ReviewFailure(str(exc), {**returned["capture"], "status": "stale_review_input"}) from exc
            try:
                validate_result(parse_json_object(returned["content"]), task.request)
            except (ValueError, TypeError, AttributeError) as exc:
                number = len(returned["capture"]["attempts"])
                submission = retain_backend_result(root, f"{task.prefix}/format-{number:04d}", returned, task.request)
                if concurrent:
                    return str(exc)
                # Preserve serial workflows' existing incomplete-attempt audit trail.
                try:
                    from host_review import accept_result
                    accept_result(root, latest, plan, task.job, task.request, task.job["assignment_ref"],
                                  submission, selected_results(root, plan))
                except InvalidReviewResponse:
                    return str(exc)
                raise RuntimeError("The invalid response unexpectedly passed the retained result check.")
        return None

    return check


def run_configured(workflow, root, progress, evidence_paths, artifact, purpose, revision,
                   include_assignment, host_result, scope, perspectives, domains, config, runner, audit=None, *,
                   access=nullcontext, budget=None):
    """Freeze one dependency layer, run isolated I/O, then commit on the caller."""
    from reasoning_guard import BudgetError, TokenBudget
    from review_concurrency import ReviewConcurrency, provider_key
    from review_runner import backend_kind, ReviewFailure, run_reviewer
    if any(backend_kind(c) == "self" for c in config["reviewers"]):
        raise ValueError("Author self-review cannot satisfy independent assignments. Use native agents.")
    # Legacy serial configurations apply total_tokens to one review window.
    # Explicit shared budgets cover every window, including serial execution.
    per_window = budget is None and config.get("max_concurrency", 1) == 1
    if budget is None:
        entries = config["reviewers"] + [config[k] for k in ("auditor", "acceptance") if k in config]
        limits = [c["reasoning_guard"].get("total_tokens") for c in entries
                  if backend_kind(c) == "generic" and isinstance(c.get("reasoning_guard"), dict)]
        budget = TokenBudget(min((n for n in limits if n is not None), default=None))
    control = ReviewConcurrency(config, budget)
    concurrent = control.limit > 1

    def prepare(revision, submission, **options):
        return review(workflow, root, load(root, "state/progress.json"), evidence_paths, artifact, purpose,
                      revision, False, submission, scope, perspectives, domains, audit, **options)

    def freeze(job, plan):
        plan = layers.dispatch_plan(plan, job)
        ref = job["assignment_ref"]
        request = load_assignment(root, ref["path"])
        if (reference(root, ref["path"]) != ref or request["input_version"] != plan["input_version"]
                or request["assignment_version"] != job["assignment_version"]
                or digest({k: v for k, v in request.items() if k != "assignment_version"}) != job["assignment_version"]):
            raise ValueError("Frozen assignment changed before dispatch.")
        default = config["reviewers"][0]
        role = job["role"]
        entry = (config.get(role, default) if role in ("auditor", "acceptance") else
                 next((c for c in config["reviewers"] if c["id"] == job["slot_id"]), default))
        key = provider_key(entry)
        group = (key, request["input_version"], role, request.get("phase"), digest(request["assignment"]))
        prefix = f"{run_prefix(request['input_version'])}/backend/{uuid.uuid4().hex[:16]}"
        blind_paths = None
        if (request.get("phase") == "blind" and backend_kind(entry) == "generic"
                and (entry.get("reasoning_guard") or {}).get("tools")
                and any(r.get("reading_requirement") == "full_text"
                        for r in request["assignment"].get("effective_requirements", ()))):
            # The blind reviewer may see required paths, never the registry or other reviews.
            from reasoning_guard import full_text_paths
            packet = load(root, plan["input"]["path"])
            if blind_input(packet) != request["assignment"] or reference(root, plan["input"]["path"]) != plan["input"]:
                raise ValueError("The blind assignment differs from the frozen review packet.")
            blind_paths = full_text_paths(packet)
            if not blind_paths.issubset(request["assignment"]["sources"]):
                raise ValueError("A required source is unavailable in this blind assignment.")
        return ConfiguredJob(job, request, digest(plan), entry, key, group, prefix, plan.get("instruction_version"),
                             blind_paths)

    def perform(task):
        cwd = safe_path(root, task.prefix)
        cwd.mkdir(parents=True, exist_ok=False)
        try:
            if runner is run_reviewer and backend_kind(task.entry) == "generic":
                check = configured_response_check(root, task, scope, access, concurrent=concurrent)
                return runner(task.entry, task.request, cwd, budget=None if per_window else budget,
                              concurrency=None if per_window else control,
                              response_check=check, task_root=root, instruction_version=task.instruction_version,
                              blind_paths=task.blind_paths)
            with control.permit(control.gate(task.provider)):
                return runner(task.entry, task.request, cwd)
        except ReviewFailure as exc:
            control.stop()
            exc.retained_execution = task.prefix + "/execution.json"
            save(root, exc.retained_execution, exc.capture)
            raise

    def commit(task, returned):
        nonlocal result
        with access():
            _, plan = check_configured_binding(root, scope, task, returned)
            selected = selected_results(root, plan)
            # Standard permits a new attempt after an inconclusive answer.
            slots = plan["slots"] if plan.get("route") == "standard" else next_slots(plan, selected)
            slot = next((s for s in slots if all(s.get(k) == task.job.get(k)
                         for k in ("slot_id", "role", "phase"))), None)
            if slot is None or assignment(root, plan, slot, selected, persist=False) != (
                    task.request, task.job["assignment_ref"]):
                raise ValueError("This review is no longer an outstanding assignment.")
            value = parse_json_object(returned["content"])
            # A backend need not echo the whole envelope, but cannot contradict it.
            expected = {k: task.request.get(k) for k in ("contract_version", "scope", "artifact_sha256",
                        "input_version", "slot_id", "role", "phase", "assignment_version")}
            expected["execution_id"] = returned["execution_id"]
            if any(k in source and source[k] != v for source in (value, returned, returned["capture"])
                   for k, v in expected.items()):
                raise ValueError("The returned review identity conflicts with this assignment.")
            validate_result(value, task.request)
            submission = retain_backend_result(root, task.prefix, returned, task.request)
            result = prepare(False, submission)

    with access():
        result = prepare(revision, host_result, allow_final_continuation=False)
    if result["assignments"] and budget.limit is not None:
        # A killed process cannot run finally. Its durable in-flight marker
        # remains uncertain for this input, even in a new interpreter.
        backend = safe_path(root, run_prefix(result["input_version"]) + "/backend")
        receipts = (load(root, path.relative_to(root).as_posix())
                    for path in backend.glob("*/requests/*.json"))
        budget.recover_unknown([r.get("reserved_tokens") for r in receipts
                                if r.get("budget_limit") is not None
                                and (r.get("state") == "in_flight" or r.get("unknown_billing"))])
        if budget.unknown:
            control.stop()
            result.update(failure="Unresolved billing under the hard review allowance.", budget=budget.report())
            return result
    while result["assignments"]:
        with access():
            if any(job.get("phase") == "correction_review" for job in result["assignments"]):
                result = prepare(False, None, fresh_final=True)
            plan = current_plan(load(root, "state/progress.json"), scope)
            if plan["input_version"] != result["input_version"]:
                raise ValueError("The review plan changed before dispatch.")
            checked_files(root, plan)
            wave = [freeze(job, plan) for job in result["assignments"]]
        try:
            control.wave(wave, perform, commit)
        except (ReviewFailure, BudgetError) as exc:
            result.update(failure=str(exc))
            if hasattr(exc, "retained_execution"):
                result["retained_execution"] = exc.retained_execution
            if result.get("route") == "standard":
                result["verdict"] = "inconclusive"
            return result
        if result.get("route") == "standard" and result["verdict"] == "inconclusive":
            return result
        if wave[0].job["role"] == "auditor" and any(item["role"] == "reviewer" for item in result["assignments"]):
            result["action_required"] = "repair_review"
            result["recovery"] = ("The audit identified incomplete or invalid review work. Repair that assignment "
                                  "before continuing; its original result is retained.")
            return result
        # A completed negative assessment ends here. No automatic reroll for a pass.
        if result.get("action_required") != "host_agents":
            break
    return result
