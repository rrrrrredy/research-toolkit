"""Deterministic Contract 4 policy. No model calls or task writes."""
from task_storage import digest
import verify_draft


CONTRACT4_GROUPS = {
    "evidence_and_argument": ["requirements", "evidence", "adversarial_reasoning", "structure_and_depth"],
    "usefulness_and_expression": ["reader_usefulness", "process_language", "natural_expression"],
}
HIGH_IMPACT = {"upstream_material_changed", "global_context_changed", "hub_or_preamble_changed"}
COMPLEX = {"mixed_units", "ambiguous_operands", "column_mismatch"}


def preflight(report, root, artifact, *, rule_version=None):
    checked = verify_draft.verify_draft(report, root=root, artifact=artifact, mode="enforce",
                                        rule_version=rule_version)
    counts = checked["counts"]
    ledger = checked["calc_ledger"]
    stale = bool(ledger and not ledger["ok"]) or any(
        note["rule"] == "ledger_unavailable" for note in checked["tier_b"])
    return dict(rule_version=checked["rule_version"], blocked=checked["blocked"],
                tier_a_count=counts["tier_a"], unsupported_count=counts["unsupported"],
                unsupported_reasons=counts["unsupported_reasons"], calc_ledger_stale=stale), checked["tier_a"]


def frozen_rule(plan):
    receipt = plan.get("preflight")
    rule = receipt.get("rule_version") if isinstance(receipt, dict) else None
    if rule not in verify_draft.SUPPORTED_RULE_VERSIONS:
        raise ValueError("Missing or unknown Contract 4 preflight rule version.")
    return rule


def historical_preflight(plan):
    return frozen_rule(plan) != verify_draft.RULE_VERSION


def require_current(root, progress, plan, *, current=None):
    """Recheck an authenticated old plan before new work, never reissue a sealed receipt."""
    if not historical_preflight(plan):
        return
    if progress.get("stage") == "final" and progress.get("status") == "complete":
        return
    if current is None:
        from task_storage import load
        packet = load(root, plan["input"]["path"])
        current, _ = preflight(packet["report"], root, plan["artifact"])
    if current["blocked"]:
        raise ValueError(f'{current["rule_version"]} Tier A blocks delivery. Correct the draft and '
                         'submit a new frozen review plan.')


def escalation(triggers):
    return dict(layer=2 if triggers else 1, triggers=triggers, audit_required=bool(triggers))


def static_decision(receipt, domains, audit_requested, fallbacks):
    triggers = []
    if domains:
        triggers.append("explicit_domains_requested")
    if audit_requested:
        triggers.append("explicit_audit_requested")
    if (receipt["unsupported_count"] >= 3 or COMPLEX.intersection(receipt["unsupported_reasons"])
            or receipt["calc_ledger_stale"]):
        triggers.append("layer0_complex_unsupported_tables")
    if HIGH_IMPACT.intersection(fallbacks):
        triggers.append("high_impact_revision_fallback")
    return escalation(triggers)


def acceptance_defect(value):
    return (value["result"] == "fail" or bool(value["open_issues"])
            or any(item["result"] == "defect" for item in value["sample_checks"]))


def dynamic_decision(reviews, acceptance):
    # The original judgments drive escalation. Never infer it from a saved summary.
    triggers = []
    if any(value["report_verdict"] != "pass" or
           any(f["severity"] != "optional" for f in value["findings"]) for value in reviews):
        triggers.append("layer1_defect_or_needs_revision")
    if len({value["report_verdict"] for value in reviews}) > 1:
        triggers.append("layer1_reviewer_disagreement")
    if acceptance and acceptance_defect(acceptance):
        triggers.append("acceptance_defect_or_fail")
    return escalation(triggers)


def slots(plan, decision):
    if plan["preflight"]["blocked"]:
        return []
    result = []
    for name, lenses in CONTRACT4_GROUPS.items():
        dimensions = [d for d in lenses if d in plan["perspectives"]]
        if dimensions:
            result.append({"slot_id": name, "role": "reviewer", "dimensions": dimensions})
    result.extend({"slot_id": f"domain-{i}", "role": "reviewer", "dimensions": ["domain"], "domain": d}
                  for i, d in enumerate(plan["domains"], 1))
    if decision["audit_required"]:
        result.append({"slot_id": "audit", "role": "auditor"})
    result.append({"slot_id": "acceptance", "role": "acceptance"})
    return result


def initial_version(plan, packet, decision):
    # No circular dependency on the results. Every sibling signs the same
    # original version even when an earlier sibling has already escalated.
    fields = {k: plan.get(k) for k in (
        "contract_version", "scope", "purpose", "artifact", "artifact_sha256", "route",
        "perspectives", "domains", "audit_requested", "instruction_version", "language",
        "preflight", "bindings", "revision_context", "producer_contexts", "author_id")}
    return digest(dict(fields, packet=packet, review_groups=CONTRACT4_GROUPS, escalation=decision))


def apply_decision(plan, decision, *, promoted=False):
    version = plan["review_version"]
    if promoted:
        version = digest({"review_version": version, "escalation": decision})
    return dict(plan, escalation=decision, audit_required=decision["audit_required"],
                slots=slots(plan, decision), input_version=version)


def dispatch_plan(plan, slot):
    """Recover the exact original Layer 1 plan for already-issued requests."""
    if (plan["contract_version"] == 4 and plan["review_version"] != plan["input_version"]
            and (slot["role"] == "reviewer" or slot.get("phase") == "direct")):
        return apply_decision(plan, escalation([]))
    return plan
