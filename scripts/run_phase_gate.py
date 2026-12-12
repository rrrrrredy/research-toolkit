#!/usr/bin/env python3
"""P1 standard-route gate. Each author or exit step has one durable transmission."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import tempfile
import time

import host_review
import reasoning_guard
import research_workflow as workflow
import run_benchmark as p0
from benchmark_metrics import ANCHORS, aggregate, assess, ratio
from benchmark_transport import (Halt, Ledger, LIMITS, MODELS, PROVIDERS, UnitLimit, canonical, endpoint,
                                 guard, model_matches, read, save, sha, strict, totals)
from review_runner import ReviewFailure
from task_lock import task_lock
from task_storage import parse_json_object

V1_RUN = p0.EVAL / "runs/p1-dev-slice"
RUN = p0.EVAL / "runs/p1-dev-slice-v2"
SUMMARY = p0.EVAL / "p1_dev_slice_summary.json"
V1_STATUS = "e8bda21d956cf216dd281a77ccc01eaecb715e61122ab04825b1e023eeb6fe71"
V1_SUMMARY = "ad9bd00facc8ad484f9bc88c486967cf658062b31436d5c7e082a5fb727860dd"
PHASE_LIMIT = 1_000_000
B0_SUMMARY = "52554b097d179eabbf328c7d65bfa241e107741356e83e7e11d2fd8546a7dbef"
V6_CALLS = "75569c07faf26b7c400bcf1b58af123d1c400101d1257056e6ee95ac5dfdb8e8"
B0_UNITS = "d6113206e5f298c90dcda3f713c929b9ea4757eabf409b265b4ae88ad7fe1690"
MATCHED = tuple(m for m in MODELS if m != "LongCat-2.5")
METRICS = ("planned", "delivered", "DCR", "APS", "TPD", "P50_sec", "P95_sec", "known_tokens", "unknown_billing")


def checked(path):
    row = read(path)
    guard(canonical(row))
    digest = row.pop("record_sha256", None)
    if digest != sha(canonical(row)):
        raise Halt("record_integrity")
    return row, digest


def frozen_inputs():
    protocol, baseline = read(p0.PROTOCOL), read(p0.SUMMARY)
    if (sha(canonical(baseline)) != B0_SUMMARY or sha(canonical(protocol)) != baseline["protocol_sha256"]
            or protocol["anchors"] != ANCHORS or protocol["max_output_tokens"] != p0.CAPS
            or protocol["common_prompt"] != p0.COMMON or protocol["auxiliary_prompts"]["revise"] != sha(p0.REVISE)
            or protocol["budgets"] != LIMITS or protocol["version"] != "P0.3b-5"):
        raise Halt("protocol_drift")
    for name, digest in protocol["implementation_sha256"].items():
        if hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() != digest:
            raise Halt("frozen_script_changed")
    cases = p0.inputs()
    manifest = [dict(path="evals/" + rel, case_id=c["case_id"], pack=c["source_pack"],
                     case_sha256=sha(canonical(c)), common_input_sha256=sha(canonical(packet)))
                for rel, (c, packet) in zip(p0.CASES, cases)]
    if len(cases) != 4 or manifest != protocol["dev_slice"]:
        raise Halt("case_drift")
    return baseline, cases


def history(baseline):
    """Read all six generations. Never acquire a write lock or save in a baseline directory."""
    prior = Ledger(p0.RUN, baseline["protocol_sha256"], previous=p0.v5_ledger())
    status = read(p0.RUN / "status.json")
    if (not status["complete"] or status["completed_units"] != 60 or status["budget"] != baseline["budget"]
            or prior.summary() != baseline["budget"] or LIMITS["author"] - prior.summary()["author"]["reserved_or_used"] != 6_481_820
            or sha(canonical({k: r["record_sha256"] for k, r in prior.rows.items()})) != V6_CALLS):
        raise Halt("p0_ledger_drift")
    hashes, units = {}, []
    for root in (p0.V4_RUN, p0.V5_RUN, p0.RUN):
        for path in (root / "units").glob("unit_*_*_0.json"):
            data, digest = checked(path)
            if path.stem in hashes or data["method"] != "B0" or data["commit"] != p0.B0:
                raise Halt("b0_unit_identity")
            # Earlier protocols reused unit names. Only attribute the generation that delivered this record.
            usage = unit_usage([r for r in prior.pool("author")
                                if r["unit"] == path.stem and r["protocol"] == data["protocol"]])
            if any(data[k] != usage[k] for k in totals([])):
                raise Halt("b0_call_drift")
            data.update(usage)
            hashes[path.stem] = digest
            units.append(data)
    if len(units) != 20 or sha(canonical(hashes)) != B0_UNITS:
        raise Halt("b0_unit_drift")
    return units


def v1_history(baseline):
    """Pin the completed private checkpoint, including all call and unit digests, without locking it."""
    status = read(V1_RUN / "status.json")
    if (sha(canonical(status)) != V1_STATUS or not status["complete"] or status["completed_units"] != 20
            or status["budget"]["p0"] != baseline["budget"]):
        raise Halt("p1_v1_status_drift")
    prior = Ledger(V1_RUN, status["protocol_sha256"])
    used = totals(prior.rows.values())
    if (status["settled"] != {k: r["record_sha256"] for k, r in prior.rows.items()}
            or prior.pool("judge") or any(status["budget"]["p1"][k] != v for k, v in used.items())):
        raise Halt("p1_v1_ledger_drift")
    units = []
    for path in sorted((V1_RUN / "units").glob("*.json")):
        data, digest = checked(path)
        usage = unit_usage(prior.unit(path.stem))
        if (status["units"].get(path.stem) != digest or data["protocol"] != prior.fingerprint
                or any(data[k] != v for k, v in usage.items() if k in data)):
            raise Halt("p1_v1_unit_drift")
        units.append({**data, **usage})
    if len(units) != 20 or sum(u["attempts"] for u in units) != used["attempts"]:
        raise Halt("p1_v1_incomplete")
    return units, used


def budget(base, book):
    used = totals(book.rows.values())
    result = {"p0": {p: base[p] for p in ("author", "judge")}, "p1_v1": base["p1_v1"],
              "p1": {**used, "limit": PHASE_LIMIT, "remaining": PHASE_LIMIT - used["reserved_or_used"]}}
    for pool in ("author", "judge"):
        combined = {k: v + (base["p1_v1"][k] + used[k] if pool == "author" else 0) for k, v in base[pool].items()}
        result[pool] = {**combined, "limit": LIMITS[pool],
                        "reserved_unknown": combined["reserved_or_used"] - combined["known_tokens"],
                        "remaining": LIMITS[pool] - combined["reserved_or_used"]}
    return result


def guarded_call(book, base, unit, name, model, until, *, request=None, messages=None, response_check=None):
    """Use the production body and caps. Only the frozen transport may reserve and send."""
    cap = p0.CAPS["exit" if request is not None else "author"]
    host, path, _ = endpoint(model)
    url = "https://" + host + path
    is_exit = request is not None
    config = {"model": model, "reasoning_guard": {"max_steps": 2 if is_exit else 1, "final_max_tokens": cap}}
    body = {"model": model}
    if messages is not None:
        body["messages"] = messages

    step = 0

    def exchange(_, payload):
        nonlocal step
        call_id = name if not step else f"{name}_step{step}"
        step += 1
        field = PROVIDERS[model][2]
        # FOCUS may lower effort on supported hosts. This benchmark freezes the wire to three fields.
        if step == 2 and payload.get("reasoning_effort") == "low":
            payload = {k: v for k, v in payload.items() if k != "reasoning_effort"}
        if set(payload) != {"model", "messages", field} or payload[field] != cap:
            raise UnitLimit("context_limit")
        if call_id not in book.rows:
            available = budget(base, book)
            reservation = len(guard(canonical(payload)).encode("utf-8")) + 512 + cap
            if reservation > min(available["p1"]["remaining"], available["author"]["remaining"]):
                raise Halt("author_budget")
        # With a unit, probe only delegates content/finish classification to the guard. HTTP,
        # identity, usage, deadline and author reservations remain enforced by the frozen ledger.
        row = book.call(call_id, model, payload["messages"], cap, unit=unit, until=until, probe=is_exit)
        if row["error"]:
            raise UnitLimit(row["error"])
        if not model_matches(model, row["actual_model"]):
            raise Halt("model_mismatch")
        return canonical(row["response"]), call_id, 200

    try:
        return reasoning_guard.execute(config, request or {}, body, exchange, url, response_check=response_check)
    except ReviewFailure as exc:
        raise UnitLimit(exc.capture["status"]) from None


def review(book, base, unit, name, model, until, packet, draft, language):
    """Prepare, submit and seal a real independent standard review against the current scripts."""
    with tempfile.TemporaryDirectory(prefix="rt-p1-") as folder:
        home, task = Path(folder), "sample"
        root = home / task
        root.mkdir()
        names = []
        for item in packet["sources"]:
            path = item["id"] + ".txt"
            (root / path).write_bytes(item["text"].encode())
            names.append(path)
        brief = dict(question=packet["brief"], output="Complete Markdown report in the requested language",
                     scope="Closed synthetic records only", evidence_standard="Check against the supplied records.")
        workflow.start(home, task, brief, route="standard", language=language, source_paths=names)
        if not workflow.save_records(home, task, draft=dict(path="final.md", content=draft, host_task="writer"))["ok"]:
            raise UnitLimit("invalid_draft")
        workflow.status(home, task, view="summary")
        pending = workflow.review(home, task, [], include_assignment=True)
        job, = pending["assignments"]
        request = host_review.expand_assignment(pending, job)
        plan = read(root / "state/progress.json")["review_plan"]
        if (plan.get("instruction_version"), plan.get("language")) != (3, language):
            raise Halt("runtime_drift")

        def response_check(returned):
            try:
                host_review.validate_result(parse_json_object(returned["content"]), request)
            except (ValueError, TypeError, KeyError, AttributeError) as exc:
                return str(exc) or "Invalid review object."
            return None

        reply = guarded_call(book, base, unit, name, model, until, request=request, response_check=response_check)
        raw = reply["content"]
        attempts = reply["capture"]["attempts"]
        recovery = attempts[0]["classification"] if len(attempts) == 2 else None
        execution = name + "_step1" if recovery else name
        try:
            (root / "reply.txt").write_bytes(raw.encode())
            save(root / "execution.json", dict(status="completed", host_task=execution,
                                               assignment_version=request["assignment_version"]))
            result = workflow.review(home, task, [], host_result=dict(
                slot_id=job["slot_id"], host_task=execution, response_path="reply.txt", execution_path="execution.json"))
            sealed = result["delivery_ready"] and workflow.finish(home, task, "See final.md.")["completed"]
            if sealed and not workflow.status(home, task, compact=True)["delivery_summary"]["ok"]:
                raise Halt("delivery_drift")
        except (ValueError, TypeError, KeyError, AttributeError):
            raise UnitLimit("invalid_exit") from None
        return result["verdict"], sealed, raw, recovery


def unit_usage(rows):
    usage = [r.get("usage", {}) for r in rows]
    reasoning = [reasoning_guard.counts(u)[2] for u in usage]
    cached = [reasoning_guard.cached_prompt_tokens(u) for u in usage]
    return {**totals(rows), "prompt_tokens": sum(u.get("prompt_tokens", 0) for u in usage),
            "completion_tokens": sum(u.get("completion_tokens", 0) for u in usage),
            "reasoning_tokens": sum(n for n in reasoning if n is not None) if any(n is not None for n in reasoning) else None,
            "reasoning_reporting_calls": sum(n is not None for n in reasoning),
            "cached_prompt_tokens": sum(n for n in cached if n is not None) if any(n is not None for n in cached) else None,
            "cache_reporting_calls": sum(n is not None for n in cached)}


def author(book, base, unit, model, case, packet, system):
    path = book.root / "units" / (unit + ".json")
    identity = dict(protocol=book.fingerprint, model=model, method="P1", case=case["case_id"])
    if path.exists():
        data, _ = checked(path)
        expected = {**identity, **unit_usage(book.unit(unit))}
        if any(data[k] != v for k, v in expected.items()):
            raise Halt("unit_drift")
        return data
    started = min((r["started"] for r in book.unit(unit)), default=time.time())
    until = started + LIMITS["unit_seconds"]
    messages = p0.chat(system, packet)
    error, completed, draft, exits, recovered = None, False, "", [], 0
    formats = truncations = 0
    try:
        for attempt in range(2):
            prefix = f"{unit}_{attempt}"
            draft = guarded_call(book, base, unit, prefix + "_write", model, until, messages=messages)["content"]
            verdict, completed, raw, recovery = review(book, base, unit, prefix + "_exit", model, until,
                                                       packet, draft, case["language"])
            exits.append(verdict)
            recovered += int(raw.strip().removeprefix("\ufeff").lstrip().startswith("```"))
            formats += int(recovery == "format_error")
            truncations += int(recovery in ("reasoning_truncated", "length_without_output"))
            if completed or verdict != "issues_found" or attempt:
                break
            messages = p0.chat(system, dict(**packet, previous_draft=draft, review=raw, instruction=p0.REVISE))
        if not completed:
            error = "exit_not_passed"
    except UnitLimit as exc:
        if str(exc) == "unit_budget":
            raise Halt("unit_budget") from None
        error = str(exc)
    if time.time() >= until:
        error, completed = "timeout", False
    metrics = assess(case, draft, completed)
    if not metrics["delivered"] and not error:
        error = "delivery_floor"
    calls = book.unit(unit)
    elapsed = max(.000001, time.time() - started)
    data = {**identity, **metrics, **unit_usage(calls), "seconds": elapsed, "error": error,
            "exit_rounds": sum(r["id"].endswith("_exit") for r in calls), "verdicts": exits,
            "format_repair_recoveries": formats, "truncation_recoveries": truncations,
            "fenced_json_recovered": bool(recovered), "fenced_json_count": recovered}
    Ledger.persist(path, data)
    return data


def stats(units):
    metrics = aggregate(units)
    result = {k: metrics[k] for k in METRICS}
    result["known_tokens_per_delivery"] = ratio(result["known_tokens"], result["delivered"])
    for key in ("attempts", "prompt_tokens", "completion_tokens", "reasoning_reporting_calls", "cache_reporting_calls",
                "format_repair_recoveries", "truncation_recoveries", "fenced_json_count"):
        result[key] = sum(u.get(key, 0) for u in units)
    for key in ("reasoning_tokens", "cached_prompt_tokens"):
        counts = [u[key] for u in units if u.get(key) is not None]
        result[key] = sum(counts) if counts else None
    return result


def tpd_change(current, before):
    return current["TPD"] / before["TPD"] - 1 if current["TPD"] is not None and before["TPD"] else None


def summary(commit, book, base, history_units, v1_units, units):
    groups = {}
    for name, models in [*((m, (m,)) for m in MODELS), ("overall", MODELS),
                         ("domestic", MODELS[:-1]), ("matched", MATCHED)]:
        current, v1, before = (stats([u for u in rows if u["model"] in models])
                               for rows in (units, v1_units, history_units))
        groups[name] = dict(P1=current, P1_v1=v1, B0=before, TPD_change=tpd_change(current, before),
                            TPD_change_vs_v1=tpd_change(current, v1))
    matched = groups["matched"]["TPD_change"]
    gates = {"DCR": groups["overall"]["P1"]["delivered"] >= 18,
             "domestic_DCR": groups["domestic"]["P1"]["delivered"] >= 14,
             "matched_TPD": matched is not None and matched <= -.40}
    results = []
    for unit in units:
        row = {k: unit[k] for k in ("model", "case", "delivered", "prompt_tokens", "completion_tokens",
               "reasoning_tokens", "reasoning_reporting_calls", "cached_prompt_tokens", "cache_reporting_calls",
               "attempts", "exit_rounds", "format_repair_recoveries", "truncation_recoveries",
               "verdicts", "fenced_json_recovered", "fenced_json_count", "known_tokens", "unknown_billing",
               "reserved_or_used")}
        row.update(aps=unit["APS"], elapsed_seconds=unit["seconds"], failure_reason=unit["error"],
                   total_tokens=None if unit["unknown_billing"] else unit["known_tokens"])
        results.append(row)
    repairs = []
    for model in MODELS:
        case = "model_company_pipeline_long_horizon_zh"
        row = dict(model=model, case=case)
        for label, rows in (("B0", history_units), ("P1_v1", v1_units), ("P1", units)):
            unit, = [u for u in rows if (u["case"], u["model"]) == (case, model)]
            row[label] = dict(delivered=unit["delivered"], failure=unit["error"], aps=unit["APS"])
        repairs.append(row)
    return dict(phase="P1-v2", commit=commit, protocol_sha256=book.fingerprint, B0=p0.B0,
                baseline_sha256=B0_SUMMARY, p1_v1_summary_sha256=V1_SUMMARY, matched_models=list(MATCHED), judge_calls=0,
                scope="P1 denotes v2. One independent exit per draft, at most one format or empty-length recovery "
                      "per exit and one rewrite for issues_found. Token breakdowns cover reported usage only.",
                thresholds=dict(DCR=.9, domestic_DCR=.875, matched_TPD_change=-.4),
                budget=budget(base, book), metrics=groups, units=results,
                long_horizon_rechecks=repairs, gates=gates, passed=all(gates.values()))


def source_commit():
    if p0.git("status", "--porcelain", "--untracked-files=normal").strip():
        raise Halt("unclean_checkout")
    return p0.git("rev-parse", "HEAD").decode().strip()


def stage(max_new_units, root=RUN, output=SUMMARY):
    if type(max_new_units) is not int or max_new_units < 1:
        raise Halt("invalid_batch_size")
    commit = source_commit()
    baseline, cases = frozen_inputs()
    history_units = history(baseline)
    v1_units, v1_used = v1_history(baseline)
    system = p0.methods(p0.ROOT)["B0"]
    protocol = dict(phase="P1-v2", commit=commit, author_prompt_sha256=sha(system), p1_v1_status_sha256=V1_STATUS,
                    instruction_version=3, exit_max_steps=2, author_max_steps=1,
                    baseline_sha256=B0_SUMMARY, phase_limit=PHASE_LIMIT, max_infra_errors=2,
                    author_models=MODELS, caps={k: p0.CAPS[k] for k in ("author", "exit")})
    fingerprint = sha(canonical(protocol))
    base = {**baseline["budget"], "p1_v1": v1_used}
    if (root.is_symlink() or root.resolve() != root.absolute() or output.is_symlink()
            or root.is_relative_to(V1_RUN) or output.resolve().is_relative_to(V1_RUN)):
        raise Halt("unsafe_run_path")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    with task_lock(root):
        if any(p.is_symlink() for p in root.rglob("*")):
            raise Halt("unsafe_run_path")
        book = Ledger(root, fingerprint)
        status_path = root / "status.json"
        previous = strict(guard(status_path.read_text(encoding="utf-8"))) if status_path.exists() else {}
        if previous and (previous["protocol_sha256"] != fingerprint or previous.get("halt")):
            raise Halt("previous_halt_or_drift")
        if output.exists() and sha(canonical(read(output))) != V1_SUMMARY and not previous.get("complete"):
            raise Halt("existing_summary")
        for name, digest in previous.get("settled", {}).items():
            if book.rows.get(name, {}).get("record_sha256") != digest:
                raise Halt("lost_call")
        for name, digest in previous.get("units", {}).items():
            path = root / "units" / (name + ".json")
            if not path.is_file() or checked(path)[1] != digest:
                raise Halt("lost_unit")
        status = dict(protocol_sha256=fingerprint, commit=commit, complete=False, units={})
        units, infra, fresh = [], 0, 0
        try:
            if budget(base, book)["author"]["remaining"] != 5_954_367 - totals(book.rows.values())["reserved_or_used"]:
                raise Halt("historical_budget_drift")
            for row in book.rows.values():
                book.check(row)
            for model in MODELS:
                host, path, _ = endpoint(model)
                if "https://" + host + path not in reasoning_guard.PROVIDERS[model].endpoints:
                    raise Halt("unapproved_endpoint")
            for m, model in enumerate(MODELS):
                for c, (case, packet) in enumerate(cases):
                    unit = f"unit_{m}_{c}"
                    new = not (root / "units" / (unit + ".json")).exists()
                    if new and fresh == max_new_units:
                        status["paused"] = True
                        return status
                    result = author(book, base, unit, model, case, packet, system)
                    units.append(result)
                    status["units"][unit] = result.get("record_sha256") or sha(canonical(result))
                    fresh += new
                    failed = result["error"] in p0.INFRA_ERRORS or result["unknown_billing"]
                    infra = infra + 1 if failed else 0
                    if infra >= 2:
                        raise Halt("consecutive_infra_failures")
            if len(units) != 20 or sum(u["attempts"] for u in units) != len(book.rows):
                raise Halt("incomplete_accounting")
            if source_commit() != commit:
                raise Halt("head_changed")
            report = summary(commit, book, base, history_units, v1_units, units)
            if output.exists() and sha(canonical(read(output))) != V1_SUMMARY and read(output) != report:
                raise Halt("existing_summary")
            save(output, report)
            status.update(complete=True, gates=report["gates"])
        except Halt as exc:
            status["halt"] = str(exc)
            raise
        finally:
            status.update(completed_units=len(units), new_units=fresh, budget=budget(base, book),
                          settled={name: r["record_sha256"] for name, r in book.rows.items()})
            save(status_path, status)
        return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", required=True, choices=["p1"])
    parser.add_argument("--max-new-units", type=int, required=True)
    args = parser.parse_args()
    try:
        status = stage(args.max_new_units)
        print(guard(canonical({k: v for k, v in status.items() if k not in ("settled", "units")})))
    except Halt as exc:
        print(guard(canonical({"halt": str(exc)})))
        return 2
    except Exception:
        # Never send provider content, local paths or configuration through a traceback.
        print('{"halt":"local_control_failure"}')
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
