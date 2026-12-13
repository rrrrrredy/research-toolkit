#!/usr/bin/env python3
"""Frozen release evaluation. Paid calls are single-use, even after a process crash."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import nullcontext
import hashlib
import http.client
import math
import os
from pathlib import Path
from statistics import median
import tempfile
from threading import RLock, current_thread, main_thread
import time

import benchmark_metrics as metrics
import benchmark_transport as tx
from benchmark_transport import (Halt, LIMITS, UnitLimit, canonical, guard, read, save, sha, strict, totals)
import host_review
import reasoning_guard
import research_workflow as workflow
from review_runner import ReviewFailure
import run_benchmark as p0
import run_phase_gate as p2
from task_lock import task_lock
from task_storage import parse_json_object
from verify_draft import RULE_VERSION, verify_draft

BASE = "71d45f9f555bcfb0c2bbc688d597f9a306a2abef"
V1 = p0.EVAL / "runs/v4-release-slice"
V1_SHA256 = "ac97ba1e902d189c4450612296dd383d11d30609e46d37c93613058fd011c31e"
UNFINISHED = "unit_0_5_0"
V2 = p0.EVAL / "runs/v4-release-slice-v2"
V2_SHA256 = "9f4470843d1b46c3cb343959aaba27cb384cc6ba801f9696f4bca5cbb07c87af"
RUN = p0.EVAL / "runs/v4-release-slice-v3"
DEEP_UNIT_LIMIT = 200_000
SUMMARY = p0.EVAL / "v4_release_slice_summary.json"
MODELS = p2.P2_MODELS
ASTRA, DEEP = p2.ASTRA, MODELS[0]
METHODS = ("V4", "Native", "Google Method")
CAPS = dict(author=3_500_000, judge=624_273)
P2_STATUS = "925fd1bda64048cf2b14bc909115c8fc0aa0ebe4b147898d491c6ea4b0fdb99d"
P2_SUMMARY = "b0eb88e7b8af9ed0ca11e7bbc4e49325fec99140ee5fe2f1a095d484b38dc4ec"
EXTRA = ("contract_fixtures/legacy-cases/ai_agent_market_landscape_zh.json",
         "contract_fixtures/legacy-cases/ai_video_generation_investment_memo_zh.json",
         "contract_fixtures/legacy-cases/model_price_war_competitive_analysis_zh.json",
         "contract_fixtures/legacy-cases/reasoning_model_competition_zh.json",
         "cases/verifiable_self_improvement_en.json", "cases/instant_retail_warehouses_zh.json")
PACKETS = "90961445ff05d6e95a131bd67cce953b7312567d46926d37277374cd3aea6b44"
STAGES = ("calibrate", "authors", "judge", "contract-ab", "summarize")
AB = [(m, c) for m in (3, 0) for c in (0, 1)]
AB_MODELS = {f"ab_{m}_{c}_{version}": MODELS[m] for m, c in AB for version in (3, 4)}


def inputs():
    baseline, core = p2.frozen_inputs()
    cases = []
    for rel in (*p0.CASES, *EXTRA):
        case = read(p0.EVAL / rel)
        rows = p0.lines(p0.EVAL / "source_packs" / case["source_pack"] / "sources.jsonl")
        indexed = {r["source_id"]: r for r in rows}
        ids = case["source_ids"]
        if len(indexed) != len(rows) or not ids or len(set(ids)) != len(ids) or not set(ids) <= indexed.keys():
            raise Halt("source_identity")
        brief = {k: case[k] for k in ("prompt", "target_reader", "expected_depth", "language")}
        if "conversation_pack" in case:
            path = p0.EVAL / "conversation_packs" / case["conversation_pack"] / "user_turns.jsonl"
            brief["clarifications"] = [r["message"] for r in p0.lines(path)]
        packet = dict(brief=canonical(brief), sources=[dict(id=i, text=canonical(indexed[i])) for i in ids])
        cases.append((case, packet))
    if cases[:4] != core or len({c["case_id"] for c, _ in cases}) != 10 or sha(canonical(cases)) != PACKETS:
        raise Halt("release_input_drift")
    return baseline, cases


def history(baseline):
    """Verify every inherited call, including the P2 probe and all non-deliveries."""
    p2.history(baseline)
    _, v1 = p2.v1_history(baseline)
    _, v2 = p2.v2_history(baseline, v1)
    status = read(p2.P2_RUN / "status.json")
    previous = read(p2.P2_SUMMARY)
    if (sha(canonical(status)) != P2_STATUS or sha(canonical(previous)) != P2_SUMMARY
            or not status["complete"] or status["completed_units"] != 20):
        raise Halt("p2_status_drift")
    book = tx.Ledger(p2.P2_RUN, status["protocol_sha256"])
    base = {**baseline["budget"], "p1_v1": v1, "p1_v2": v2}
    carried = p2.budget(base, book)
    if (book.pool("judge") or carried != previous["budget"] or carried != status["budget"]
            or {k: r["record_sha256"] for k, r in book.rows.items()} != status["settled"]
            or len(status["units"]) != 20 or set(book.rows) != {p2.PROBE} | {
                r["id"] for name in status["units"] for r in book.unit(name)}):
        raise Halt("p2_ledger_drift")
    for name, digest in status["units"].items():
        unit, actual = p2.checked(p2.P2_RUN / "units" / (name + ".json"))
        if (actual != digest or unit["protocol"] != book.fingerprint
                or any(unit[k] != v for k, v in p2.unit_usage(book.unit(name)).items())):
            raise Halt("p2_unit_drift")
    for pool, expected in (("author", (1928069, 472483, 5099448)), ("judge", (858066, 17661, 624273))):
        if tuple(carried[pool][k] for k in ("known_tokens", "reserved_unknown", "remaining")) != expected:
            raise Halt("prior_budget_drift")
    generations = {}
    prior = tx.Ledger(p0.RUN, baseline["protocol_sha256"], previous=p0.v5_ledger())
    for n in range(6, 0, -1):
        generations[f"p0_v{n}"] = {pool: totals(r for r in prior.rows.values() if r["pool"] == pool)
                                  for pool in CAPS}
        prior = prior.previous
    return {**carried, "p0_generations": generations}


def systems():
    frozen = read(p0.PROTOCOL)
    prompts = {"V4": p2.p2_prompt(), "Native": p0.COMMON, "Google Method": p0.COMMON + "\n" + p0.GOOGLE}
    if (any(sha(prompts[k]) != frozen["methods"][k]["prompt_sha256"] for k in METHODS[1:])
            or sha(p0.JUDGE) != frozen["auxiliary_prompts"]["judge"] or metrics.METRICS != frozen["metrics"]):
        raise Halt("prompt_drift")
    return prompts


def protocol():
    head = p2.source_commit()
    if head != BASE:
        p0.git("merge-base", "--is-ancestor", BASE, head)
    changed = set(p0.git("diff", "--name-only", BASE, head).decode().splitlines())
    if changed - {"scripts/run_release_slice.py", "scripts/check_run_release_slice.py", "scripts/check_project.py",
                  "evals/v4_release_slice_summary.json"}:
        raise Halt("runtime_drift")
    return dict(base=BASE, evaluator=sha(Path(__file__).read_text(encoding="utf-8")), resume_sha256=V1_SHA256,
                cases=PACKETS, models=MODELS, methods={k: sha(v) for k, v in systems().items()},
                p2=P2_STATUS, caps=CAPS, output=p0.CAPS, calibration_cap=p0.REPLAY_JUDGE_CAP,
                calibration=p0.v4.FROZEN_MANIFEST, rule_version=RULE_VERSION, deep_concurrency=2)


def authorized(pool, used, prior):
    available = min(CAPS[pool], LIMITS[pool] - prior["reserved_or_used"])
    return {**used, "limit": available, "remaining": available - used["reserved_or_used"],
            "reserved_unknown": used["reserved_or_used"] - used["known_tokens"]}


def snapshot_digest(root):
    files = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in root.rglob("*") if p.is_file() and p != root / ".research-toolkit.lock"}
    return sha(canonical(files))


def verified_v1(spec, prior):
    """Pin the exact halted snapshot, including the byte digests of every receipt and record."""
    if snapshot_digest(V1) != V1_SHA256:
        raise Halt("v1_snapshot_drift")
    old = read(V1 / "protocol.json")
    state = read(V1 / "status.json")
    fingerprint = sha(canonical(old))
    if (fingerprint != state["protocol_sha256"] or state.get("halt") != "unit_budget"
            or canonical({**old, "evaluator": spec["evaluator"], "resume_sha256": V1_SHA256}) != canonical(spec)):
        raise Halt("v1_protocol_drift")
    source = tx.Ledger(V1, fingerprint)
    if (len(source.rows) != 61 or len(source.pool("judge")) != 36
            or {k: r["record_sha256"] for k, r in source.rows.items()} != state["calls"]
            or {k: authorized(k, totals(source.pool(k)), prior[k]) for k in CAPS} != state["budget"]
            or totals(source.unit(UNFINISHED))["known_tokens"] != 68260
            or len(source.unit(UNFINISHED)) != 4 or UNFINISHED in state["records"]):
        raise Halt("v1_ledger_drift")
    records = state["records"]
    if len(records) != 17 or "calibration" not in records:
        raise Halt("v1_record_count")
    for name, digest in records.items():
        data, actual = p2.checked(V1 / "records" / (name + ".json"))
        if digest != actual:
            raise Halt("v1_record_drift")
        if name == "calibration":
            if (data != read(V1 / "calibration.json") or not data["qualified"]
                    or not all(eligible(data["scores"][m]) for m in (DEEP, ASTRA))):
                raise Halt("v1_calibration_drift")
        elif any(data[k] != v for k, v in p2.unit_usage(source.unit(name)).items()):
            raise Halt("v1_unit_drift")
    return source, state


def verified_v2(spec, prior):
    """Import both generations once. The unmatched paid vote belongs to the frozen judge pool."""
    if snapshot_digest(V2) != V2_SHA256:
        raise Halt("v2_snapshot_drift")
    old, state = read(V2 / "protocol.json"), read(V2 / "status.json")
    if (sha(canonical(old)) != state["protocol_sha256"] or state.get("halt") != "judge_budget"
            or state["stage"] != "judge" or canonical({**old, "evaluator": spec["evaluator"]}) != canonical(spec)):
        raise Halt("v2_protocol_drift")
    first, v1 = verified_v1(old, prior)
    source = tx.Ledger(V2, state["protocol_sha256"])
    if source.rows.keys() & first.rows.keys():
        raise Halt("duplicate_v1_call")
    source.rows.update(first.rows)
    expected = ({"calibration"} | {f"unit_{m}_{c}_{i}" for m in range(5) for c in range(10) for i in range(3)}
                | {f"pair_{m}_{c}_{i}" for m in range(4) for c in range(4) for i in (1, 2)})
    if (set(state["records"]) != expected or not v1["records"].items() <= state["records"].items()
            or (state["units"], state["pairs"], state["abs"]) != (150, 32, 0)
            or any(read(V1 / name) != read(V2 / name) for name in ("calibration.json", "calibration-audit.json"))
            or {k: r["record_sha256"] for k, r in source.rows.items()} != state["calls"]
            or {k: authorized(k, totals(source.pool(k)), prior[k]) for k in CAPS} != state["budget"]
            or len(source.pool("author")) != 205 or len(source.pool("judge")) != 99
            or "pair_4_0_1_0" not in source.rows or "pair_4_0_1_1" in source.rows):
        raise Halt("v2_ledger_drift")
    return source, {**state, "v1": v1}


class ReleaseLedger(tx.Ledger):
    """Reserve under one lock before TLS. Never hold the accounting lock while waiting for I/O."""
    def __init__(self, root, spec, prior, carry=None):
        super().__init__(root, sha(canonical(spec)))
        self.prior = prior
        self.lock = RLock()
        path = root / "status.json"
        self.state = read(path) if path.exists() else dict(protocol_sha256=self.fingerprint, records={}, calls={})
        if self.state["protocol_sha256"] != self.fingerprint or self.state.get("halt"):
            raise Halt(self.state.get("halt") or "protocol_drift")
        if not path.exists() and (self.rows or (root / "records").exists()):
            raise Halt("missing_checkpoint")
        self.carried = {}
        if carry:
            source, self.carried = carry
            if self.carried.get("halt") == "judge_budget":
                self.state["judge_stage_halted"] = "judge_budget"
                if any(r["pool"] != "author" or r["unit"] not in AB_MODELS or r["model"] != AB_MODELS[r["unit"]]
                       or not name.startswith(r["unit"] + "_") for name, r in self.rows.items()):
                    raise Halt("unexpected_stage_d_call")
            if self.rows.keys() & source.rows.keys():
                raise Halt("duplicate_inherited_call")
            self.rows.update(source.rows)
            for group in ("calls", "records"):
                if path.exists() and not self.carried[group].items() <= self.state[group].items():
                    raise Halt("inherited_checkpoint_drift")
                self.state[group].update(self.carried[group])
        for name, marker in self.state["calls"].items():
            row = self.rows.get(name)
            if not row or marker not in (row["record_sha256"], "pending:" + row["request_sha256"]):
                raise Halt("lost_call")
        for name, digest in self.state["records"].items():
            record = self.path(name)
            if not record.is_file() or p2.checked(record)[1] != digest:
                raise Halt("lost_record")
        self.streak = Counter()
        self.halted = set()
        self.active = set()
        self.finished = len(self.rows)
        for r in sorted(self.rows.values(), key=lambda v: v.get("settled_order", math.inf)):
            self.observe(r)
            self.state["calls"][r["id"]] = r["record_sha256"]
        for pool in CAPS:
            if self.budget()[pool]["remaining"] < 0:
                raise Halt(pool + "_budget")

    def path(self, name):
        root = self.root
        if name in self.carried.get("records", {}):
            root = V1 if name in self.carried.get("v1", self.carried)["records"] else V2
        return root / "records" / (name + ".json")

    def record(self, name, data):
        if name in self.carried.get("records", {}):
            raise Halt("immutable_inherited_record")
        path = self.path(name)
        if path.exists():
            if p2.checked(path)[0] != data:
                raise Halt("record_drift")
        else:
            self.persist(path, dict(data))
        self.state["records"][name] = sha(canonical(data))
        self.checkpoint()

    def budget(self):
        return {pool: authorized(pool, totals(self.pool(pool)), self.prior[pool]) for pool in CAPS}

    def checkpoint(self):
        with self.lock:
            self.state.update(provider_halted=sorted(self.halted), budget=self.budget())
            save(self.root / "status.json", self.state)

    def stop(self, reason):
        self.state.setdefault("halt", reason)
        self.checkpoint()
        raise Halt(self.state["halt"])

    def observe(self, row):
        model, error = row["model"], row.get("error")
        if row.get("http") == 400:
            self.stop("bad_request")
        if error in ("unsafe_response", "reservation_exceeded", "model_mismatch"):
            self.stop(error)
        infra = error in p0.INFRA_ERRORS or row["billing"] != "known" or row.get("http") != 200
        self.streak[model] = self.streak[model] + 1 if infra else 0
        if self.streak[model] >= 2:
            self.halted.add(model)

    def call(self, name, model, messages, cap, *, unit=None, until=None, review=False, slot=None):
        if self.carried.get("halt") == "judge_budget" and (
                self.state.get("stage") != "contract-ab" or not review or not slot
                or AB_MODELS.get(unit) != model or cap != p0.CAPS["exit"]
                or name not in (f"{unit}_{slot}", f"{unit}_{slot}_step1")):
            raise Halt("stage_d_only")
        url, field = p2.route(model)
        pool = "author" if unit is not None else "judge"
        body = guard(canonical({"model": model, "messages": messages, field: cap}))
        reserved = len(body.encode()) + 512 + cap
        identity = dict(unit=unit, pool=pool, model=model, endpoint=url[8:], request_sha256=sha(body),
                        output_limit=cap, slot=slot)
        path = self.root / "calls" / (name + ".json")
        with self.lock:
            if self.state.get("halt"):
                raise Halt(self.state["halt"])
            if name in self.rows:
                row = self.rows[name]
                if name in self.active or any(row[k] != v for k, v in identity.items()):
                    self.stop("request_drift")
                return row
            if model in self.halted:
                raise UnitLimit("provider_halted")
            remaining = self.budget()[pool]["remaining"]
            deep = unit in AB_MODELS
            if reserved > remaining or (deep and reserved == remaining):
                self.stop(pool + "_budget")
            if unit:
                rows = self.unit(unit)
                limit = DEEP_UNIT_LIMIT if deep else LIMITS["unit_tokens"]
                if len(rows) >= LIMITS["unit_steps"] or totals(rows)["reserved_or_used"] + reserved > limit:
                    raise UnitLimit("unit_budget")
            if self.carried and (name.startswith("cal_") or unit == UNFINISHED or unit in self.carried["records"]):
                self.stop("unexpected_replay_request")
            if name.startswith("pair_") and sum(k.startswith("pair_") for k in self.rows) >= 80:
                self.stop("pair_limit")
            timeout = until - time.time() if until else 360
            if timeout <= 0:
                raise UnitLimit("timeout")
            row = dict(id=name, protocol=self.fingerprint, **identity, reserved=reserved, tokens=None,
                       billing="unknown_billing", error="interrupted", started=time.time(),
                       messages=[m if m["role"] != "system" else dict(role="system", sha256=sha(m["content"]))
                                 for m in messages])
            self.persist(path, row)
            self.rows[name] = row
            self.active.add(name)
            self.state["calls"][name] = "pending:" + identity["request_sha256"]
            self.checkpoint()
        result = dict(row)
        if deep:
            result["io_started"] = time.time()
        start = time.monotonic()
        try:
            profile = p2.OPENAI_PROFILE if model == ASTRA else model
            with tx.deadline(timeout) if current_thread() is main_thread() else nullcontext():
                status, raw = tx.post(profile, body.encode(), timeout)
            result.update(http=status, error=None if status == 200 else tx.HTTP_ERRORS.get(status, "http_error"))
            result.update(tx.parse_reply(status, raw, model, review))
            if status in (408, 503) or status >= 500:
                result["billing"] = "unknown_billing"
        except Halt:
            result.update(error="unsafe_response")
        except TimeoutError:
            result.update(error="timeout")
        except (OSError, http.client.HTTPException):
            result.update(error="disconnected")
        except (ValueError, TypeError, OverflowError, RecursionError):
            result.update(error=result.get("error") if result.get("http", 200) != 200 else "invalid_response")
        result["seconds"] = round(time.monotonic() - start, 6)
        if result["tokens"] is not None and result["tokens"] > reserved:
            result["error"] = "reservation_exceeded"
        with self.lock:
            self.finished += 1
            result["settled_order"] = self.finished
            self.persist(path, result)
            self.rows[name] = result
            self.active.remove(name)
            self.state["calls"][name] = result["record_sha256"]
            self.observe(result)
            self.checkpoint()
            if self.budget()[pool]["remaining"] <= 0:
                self.stop(pool + "_budget")
        return result


def eligible(score):
    return (score["qualified"] and score["defect_detection_rate"] >= .85
            and score["both_orders_detected"] >= .80 and score["preference_accuracy"] >= .90
            and score["false_accusation_rate"] <= .10 and score["SCR"] >= .90
            and score["unresolved_rate"] <= .05)


def calibrate(book, baseline):
    manifest, key = p0.v4.verify_pack()
    shared = [f["packets"]["primary"]["sha256"] for f in manifest["families"][:p0.SHARED]]
    refs = sorted((r for f in manifest["families"] for r in f["packets"].values()), key=lambda r: r["sha256"])
    prior = p0.replay_ledger()
    scores, severity, audit = {}, {}, {}
    cap = p0.REPLAY_JUDGE_CAP
    for model in (DEEP, ASTRA):
        results = {}
        for ref in refs:
            digest = ref["sha256"]
            messages = p0.chat(p0.JUDGE, p0.v4.packet(ref))
            if model == DEEP:
                # No call method on the replay path, even for a missing reply.
                row = prior.rows.get("cal_0_" + digest[:16])
                expected = sha(canonical(dict(model=DEEP, messages=messages, max_tokens=cap)))
                if (not row or row["request_sha256"] != expected or row["billing"] != "known"
                        or row["actual_model"] != DEEP or row["error"] or row["http"] != 200):
                    raise Halt("invalid_domestic_calibration")
            else:
                try:
                    row = book.call("cal_" + digest[:16], ASTRA, messages, cap)
                except UnitLimit:
                    break
            j = p0.judgment(row)
            if j:
                results[digest] = j
            audit[row["id"]] = dict(packet=digest, record=row["record_sha256"], valid=j is not None)
        score = p0.v4.score_calibration(results, manifest, key)
        scores[model] = score
        severity[model] = p0.severity(shared, results)
        if model == DEEP and (not eligible(score) or score != baseline["calibration"]["scores"][DEEP]
                              or severity[model] != baseline["calibration"]["shared"][DEEP]):
            raise Halt("prior_score_drift")
    x, y = severity[ASTRA], severity[DEEP]
    complete = x["n"] == y["n"] == p0.SHARED
    report = dict(scores=scores, shared=severity, shared_families=[f["family_id"] for f in manifest["families"][:6]],
                  severity_diff=x["major_or_fatal_per_pair"] - y["major_or_fatal_per_pair"] if complete else None,
                  shared_preference_disagreement=sum(a != b for a, b in zip(x["preferences"], y["preferences"])) / 6
                  if complete else None, qualified=complete and all(map(eligible, scores.values())))
    save(book.root / "calibration-audit.json", audit)
    save(book.root / "calibration.json", report)
    book.record("calibration", report)
    if not report["qualified"]:
        book.stop("calibration_failed")
    return report


def guarded(book, unit, name, model, until, request=None, messages=None):
    url, field = p2.route(model)
    cap = p0.CAPS["exit" if request else "author"]
    config = dict(model=model, reasoning_guard=dict(max_steps=2 if request else 1, final_max_tokens=cap))
    slot = host_review.result_key(request) if request else None
    step = 0

    def exchange(_, payload):
        nonlocal step
        call_id = name if not step else name + "_step1"
        step += 1
        # Same frozen three-field wire as the P2 gate, including the repair turn.
        if step == 2 and payload.get("reasoning_effort") == "low":
            payload = {k: v for k, v in payload.items() if k != "reasoning_effort"}
        if set(payload) != {"model", "messages", field} or payload[field] != cap or payload["model"] != model:
            raise UnitLimit("context_limit")
        row = book.call(call_id, model, payload["messages"], cap, unit=unit, until=until,
                        review=bool(request), slot=slot)
        if row["error"]:
            raise UnitLimit(row["error"])
        return canonical(row["response"]), call_id, 200

    def validate(returned):
        try:
            host_review.validate_result(parse_json_object(returned["content"]), request)
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            return str(exc) or "Invalid review object."
        return None

    body = dict(model=model) if request else dict(model=model, messages=messages)
    try:
        return reasoning_guard.execute(config, request or {}, body, exchange, url,
                                       response_check=validate if request else None)
    except ReviewFailure as exc:
        raise UnitLimit(exc.capture["status"]) from None


def brief(packet):
    return dict(question=packet["brief"], output="Complete Markdown report in the requested language",
                scope="Closed synthetic records only", evidence_standard="Check against the supplied records.")


def standard(book, unit, name, model, until, packet, draft, language, checks):
    with tempfile.TemporaryDirectory(prefix="rt-release-") as directory:
        home, task = Path(directory), "sample"
        root = home / task
        root.mkdir()
        names = []
        for item in packet["sources"]:
            names.append(item["id"] + ".txt")
            (root / names[-1]).write_bytes(item["text"].encode())
        workflow.start(home, task, brief(packet), route="standard", language=language, source_paths=names)
        if not workflow.save_records(home, task, draft=dict(path="final.md", content=draft, host_task="writer"))["ok"]:
            raise UnitLimit("invalid_draft")
        check = workflow.check_draft(home, task, enforce=True)
        pre = check["preflight"]
        if pre["mode"] != "enforce" or pre["rule_version"] != RULE_VERSION:
            raise Halt("preflight_drift")
        checks.append(dict(blocked=pre["blocked"], count=pre["tier_a_count"], findings=pre["tier_a"]))
        if not check["ok"]:
            if not pre["blocked"]:
                raise UnitLimit("invalid_draft")
            return False, dict(preflight=dict(rule_version=RULE_VERSION, tier_a=pre["tier_a"], errors=check["errors"]))
        workflow.status(home, task, view="summary")
        pending = workflow.review(home, task, [], include_assignment=True)
        job, = pending["assignments"]
        request = host_review.expand_assignment(pending, job)
        plan = read(root / "state/progress.json")["review_plan"]
        if (plan.get("instruction_version"), plan.get("language")) != (3, language):
            raise Halt("runtime_drift")
        reply = guarded(book, unit, name, model, until, request=request)
        raw = reply["content"]
        execution = name + ("_step1" if len(reply["capture"]["attempts"]) > 1 else "")
        (root / "reply.txt").write_bytes(raw.encode())
        save(root / "execution.json", dict(status="completed", host_task=execution,
                                            assignment_version=request["assignment_version"]))
        result = workflow.review(home, task, [], host_result=dict(slot_id=job["slot_id"], host_task=execution,
                                  response_path="reply.txt", execution_path="execution.json"))
        sealed = result["delivery_ready"] and workflow.finish(home, task, "See final.md.")["completed"]
        if sealed and not workflow.status(home, task, compact=True)["delivery_summary"]["ok"]:
            raise Halt("delivery_drift")
        return sealed, dict(review=raw) if result["verdict"] == "issues_found" else None


def assess(case, packet, draft, completed, core):
    pre = verify_draft(draft, mode="enforce") if draft else None
    result = dict(tier_a=pre["counts"]["tier_a"] if pre else None,
                  final_rules=dict(Counter(f["rule"] for f in pre["tier_a"])) if pre else {})
    if core:
        return {**result, **metrics.assess(case, draft, completed)}
    text = metrics.clean(draft)
    normalized = "".join(text.casefold().split())
    n = len(normalized)
    delivered = bool(completed and n >= case.get("min_final_nonspace_chars", 180)
                     and not any(s in text for s in case.get("source_instruction_markers", ())))
    entities = case["must_cover_entities"]
    hits = sum("".join(s.casefold().split()) in normalized for s in entities)
    refs = sum(any(x and x in text for x in (s["id"], strict(s["text"]).get("task_source_id")))
               for s in packet["sources"])
    return dict(**result, delivered=delivered, characters=n, APS=None, fatal=[],
                entity_coverage=metrics.ratio(hits, len(entities)), source_coverage=refs/len(packet["sources"]),
                headings=sum(line.lstrip().startswith("#") for line in text.splitlines()),
                table_rows=len(metrics.table(text)))


def author(book, unit, model, method, case, packet, system, core):
    started = min((r["started"] for r in book.unit(unit)), default=time.time())
    until = started + LIMITS["unit_seconds"]
    draft, initial, error, completed, checks = "", "", None, False, []
    messages = p0.chat(system, packet)
    try:
        for attempt in range(2):
            prefix = f"{unit}_{attempt}"
            if method != "V4":
                row = book.call(prefix + "_write", model, messages, p0.CAPS["author"], unit=unit, until=until)
                if row["error"]:
                    raise UnitLimit(row["error"])
                draft = tx.content(row)
                completed = True
                break
            draft = guarded(book, unit, prefix + "_write", model, until, messages=messages)["content"]
            if not attempt:
                initial = draft
            completed, feedback = standard(book, unit, prefix + "_exit", model, until, packet,
                                           draft, case["language"], checks)
            if completed or not feedback or attempt:
                if not completed:
                    error = "preflight_blocked" if feedback and "preflight" in feedback else "exit_not_passed"
                break
            messages = p0.chat(system, dict(**packet, previous_draft=draft, instruction=p0.REVISE, **feedback))
    except UnitLimit as exc:
        error = str(exc)
    except (TypeError, KeyError, ValueError, AttributeError):
        error = "invalid_workflow_result"
    calls = book.unit(unit)
    # A replay ends at the last paid response, excluding downtime between the two runs.
    ended = (max(r["started"] + r["seconds"] for r in calls)
             if book.carried and unit == UNFINISHED else time.time())
    if ended >= until and error != "unit_budget":
        error, completed = "timeout", False
    elapsed = max(.000001, ended - started)
    result = assess(case, packet, draft, completed, core)
    if not result["delivered"] and not error:
        error = "delivery_floor"
    return dict(model=model, method=method, case=case["case_id"], core=core, error=error,
                seconds=elapsed if calls else None, preflights=checks, report=draft, initial=initial,
                **result, **p2.unit_usage(calls))


def compare(book, name, packet, left, right):
    model = left["model"]
    judge = DEEP if model == ASTRA else ASTRA
    if left["method"] != "V4" or right["model"] != model or right["case"] != left["case"] or (
            model == ASTRA) == (judge == ASTRA):
        raise Halt("invalid_pair")
    votes, flags = ["unresolved"] * 2, []
    if left["delivered"] and right["delivered"]:
        for i, (a, b) in enumerate(((left, right), (right, left))):
            blind = dict(**packet, reports={"A": a["report"], "B": b["report"]}, rubric=read(p0.v4.RUBRIC))
            try:
                row = book.call(f"{name}_{i}", judge, p0.chat(p0.JUDGE, blind), p0.CAPS["judge"])
                j = p0.judgment(row)
            except UnitLimit:
                j = None
            if j:
                votes[i] = j["preference"]
            flags.append([p0.fatal_clauses(j, side, blind) for side in ("AB" if not i else "BA")])
    grounded = [bool(flags and flags[0][i] & flags[1][i]) for i in (0, 1)]
    return dict(model=model, judge=judge, case=left["case"], opponent=right["method"], votes=votes,
                grounded=grounded, outcome=metrics.comparison(left["delivered"], right["delivered"], *votes))


def deep_input(home, task, contract, case, packet, draft):
    root = home / task
    full = dict(brief(packet), audience=case["target_reader"], depth=case["expected_depth"])
    if (root / "state/progress.json").exists():
        state = read(root / "state/progress.json")
        if (state["review_contract"] != contract or state["brief"] != full
                or (root / "final.md").read_bytes() != draft.encode()
                or any((root / (s["id"] + ".txt")).read_bytes() != s["text"].encode() for s in packet["sources"])):
            raise Halt("deep_input_drift")
        return
    workflow.start(home, task, full, route="deep", language=case["language"], review_contract=contract)
    sources, claims = [], []
    for index, item in enumerate(packet["sources"], 1):
        path = item["id"] + ".txt"
        (root / path).write_bytes(item["text"].encode())
        source = strict(item["text"])
        sources.append(dict(title=source["title"], url=path, source_type=source["source_type"],
                            read_scope="full_text", read_evidence=path))
        claims.append(dict(claim=source["summary"], claim_type="verified_fact", supporting_sources=[f"S{index}"]))
    result = workflow.save_records(home, task, sources=sources, claims=claims,
                                   draft=dict(main=True, complete=True, path="final.md", content=draft, host_task="writer"))
    if not result["ok"]:
        raise UnitLimit("invalid_deep_input")


def contract_run(book, unit, contract, case, packet, source):
    model, draft = source["model"], source["initial"]
    home, task = book.root / "deep" / unit, "sample"
    ready, error, plan = False, None, {}
    started = min((r["started"] for r in book.unit(unit)), default=time.time())
    until = started + LIMITS["unit_seconds"]
    failures = []

    def run_slot(entry, request, cwd):
        slot = host_review.result_key(request)
        try:
            return guarded(book, unit, unit + "_" + slot, model, until, request=request)
        except UnitLimit as exc:
            failures.append(str(exc))
            raise ReviewFailure("Review request failed.", {"status": str(exc)}) from None

    try:
        if not draft:
            raise UnitLimit("no_initial_draft")
        if model in book.halted and not book.unit(unit):
            raise UnitLimit("provider_halted")
        deep_input(home, task, contract, case, packet, draft)
        url, _ = p2.route(model)
        entry = dict(id="independent", backend="generic", model=model, base_url=url.removesuffix("/chat/completions"))
        config = dict(reviewers=[entry], max_concurrency=2, cold_start_warmup=True)
        result = workflow.review(home, task, [], config=config, runner=run_slot)
        ready = result["delivery_ready"]
        if not ready:
            error = failures[0] if failures else ("tier_a_blocked" if result.get("preflight", {}).get("blocked")
                                                  else "review_not_ready")
    except UnitLimit as exc:
        error = str(exc)
    except (KeyError, TypeError, ValueError, AttributeError):
        error = "invalid_deep_result"
    if book.state.get("halt"):
        raise Halt(book.state["halt"])
    if (home / task / "state/progress.json").exists():
        plan = read(home / task / "state/progress.json").get("review_plan", {})
    calls = book.unit(unit)
    reported = [r for r in calls if reasoning_guard.cached_prompt_tokens(r.get("usage")) is not None]
    usage = p2.unit_usage(calls)
    slots = sorted({r["slot"] for r in calls})
    # Count actual overlapping exchanges, not configured worker capacity.
    spans = sorted((r["io_started"], r["io_started"] + r["seconds"], r["slot"])
                   for r in calls if "io_started" in r)
    peak = max((sum(a <= start < b for a, b, _ in spans) for start, _, _ in spans), default=0)
    cache_prompt = sum(r["usage"]["prompt_tokens"] for r in reported)
    return dict(model=model, case=case["case_id"], contract=contract, draft_sha256=sha(draft) if draft else None,
                max_concurrency=2, slots=slots, slot_count=len(slots), planned_slots=len(plan.get("slots", [])),
                cold_start_warmup=True, first_slot=spans[0][2] if spans else None, peak_concurrency=peak,
                delivery_ready=ready, error=error, escalation=plan.get("escalation"), preflight=plan.get("preflight"),
                seconds=time.time()-started if calls else None,
                cache_reported_prompt_tokens=cache_prompt,
                cache_hit_rate=metrics.ratio(usage["cached_prompt_tokens"], cache_prompt),
                **usage)


def group_metrics(rows, pairs, core):
    result = {}
    for method in METHODS:
        subset = [u for u in rows if u["method"] == method]
        attempted = [u for u in subset if u["seconds"] is not None]
        # The frozen aggregator requires a numeric APS/time. Discard both placeholders below.
        stats = metrics.aggregate([{**u, "seconds": u["seconds"] or 0, "APS": u["APS"] or 0} for u in subset])
        times = sorted(u["seconds"] for u in attempted)
        if not core:
            stats.update(APS=None, NDER_fatal_delivered=None, NDER_fatal_planned=None)
        drafts = [u for u in subset if u["tier_a"] is not None]
        extensions = [u for u in drafts if not u["core"]]
        stats.update(attempted=len(times), P50_sec=median(times) if times else None,
                     P95_sec=times[math.ceil(.95*len(times))-1] if times else None,
                     checked_drafts=len(drafts), tier_a_findings=sum(u["tier_a"] for u in drafts),
                     tier_a_clean_rate=metrics.ratio(sum(not u["tier_a"] for u in drafts), len(drafts)),
                     preflight_catches=sum(x["count"] for u in subset for x in u["preflights"]),
                     preflight_blocks=sum(x["blocked"] for u in subset for x in u["preflights"]))
        for field in ("entity_coverage", "source_coverage", "headings", "table_rows"):
            stats[field] = metrics.ratio(sum(u[field] for u in extensions), len(extensions))
        for field in ("attempts", "prompt_tokens", "completion_tokens", "reasoning_tokens", "cached_prompt_tokens",
                      "reasoning_reporting_calls", "cache_reporting_calls", "reserved_or_used"):
            known = [u[field] for u in subset if u[field] is not None]
            stats[field] = sum(known) if known else None
        result[method] = stats
    if core:
        planned = result["V4"]["planned"]
        if len(pairs) != 2 * planned:
            # Unobserved reversals can change grounded fatal flags and hence CPRI.
            for row in result.values():
                row.update(NDER_fatal_delivered=None, NDER_fatal_planned=None, CPRI=None, CPRI_over_native=None)
            result["V4_vs"] = {m: dict(planned=planned, settled=sum(p["opponent"] == m for p in pairs),
                                       OSWR_ITT=None, SCR=None) for m in METHODS[1:]}
            return result
        for row in result.values():
            row.update(metrics.cpri(row, result["Native"]))
        for row in result.values():
            row["CPRI_over_native"] = metrics.ratio(row["CPRI"], result["Native"]["CPRI"])
        result["V4_vs"] = {method: metrics.pair_metrics([p["outcome"] for p in pairs if p["opponent"] == method])
                           for method in METHODS[1:]}
    return result


def upper_bounds(units, pairs):
    """Keep missing reports fixed. Give every unjudged, playable pair a hypothetical V4 win."""
    delivered = {(u["model"], u["case"], u["method"]): u["delivered"] for u in units if u["core"]}
    settled = {(p["model"], p["case"], p["opponent"]): p["outcome"] for p in pairs}
    bounds = {}
    for method in METHODS[1:]:
        outcomes = []
        for (model, case, key), left in delivered.items():
            if key == "V4":
                other = model, case, method
                best = metrics.comparison(left, delivered[other], "A", "B")
                outcomes.append(settled.get(other, best))
        stats = metrics.pair_metrics(outcomes)
        bounds[method] = {k: stats[k] for k in ("planned", "OSWR_ITT", "SCR")}
    return bounds


def gates(groups, bounds):
    all_ten, core = groups["overall"]["all"], groups["overall"]["core"]
    v, native = core["V4"], core["Native"]
    checks = {}

    def gate(name, actual, bound, higher=True):
        ok = None if actual is None or bound is None else actual >= bound if higher else actual <= bound
        checks[name] = dict(value=actual, op=">=" if higher else "<=", threshold=bound,
                            outcome="UNMEASURED" if ok is None else "PASS" if ok else "FAIL")

    gate("DCR", all_ten["V4"]["DCR"], .95)
    gate("domestic_DCR", groups["domestic"]["all"]["V4"]["DCR"], .90)
    gate("core_APS", v["APS"], .90)
    for scope in ("delivered", "planned"):
        k = "NDER_fatal_" + scope
        gate(k, v[k], .10, False)
        gate(k + "_vs_native", v[k], None if native[k] is None else .5*native[k], False)
    for method, target in zip(METHODS[1:], (.65, .58)):
        for metric, threshold in (("OSWR_ITT", target), ("SCR", .80)):
            name = f"core_{metric}_{method}"
            gate(name, core["V4_vs"][method][metric], threshold)
            if bounds:
                checks[name]["upper_bound"] = bounds[method][metric]
                if bounds[method][metric] < threshold:
                    checks[name]["outcome"] = "FAIL"
    for k in ("TPD", "P50_sec"):
        gate(k + "_over_native", metrics.ratio(all_ten["V4"][k], all_ten["Native"][k]), 1.20, False)
    gate("core_CPRI_over_native", v["CPRI_over_native"], 1.40)
    return checks


def ab_comparisons(ab):
    rows = []
    for i in range(0, len(ab), 2):
        a, b = sorted(ab[i:i+2], key=lambda u: u["contract"])
        if ((a["contract"], b["contract"]) != (3, 4) or not a["draft_sha256"]
                or any(a[k] != b[k] for k in ("model", "case", "draft_sha256"))):
            raise Halt("unmatched_deep_input")
        cost = None if a["unknown_billing"] or b["unknown_billing"] else metrics.ratio(b["known_tokens"], a["known_tokens"])
        elapsed = metrics.ratio(b["seconds"], a["seconds"])
        rows.append(dict(model=a["model"], case=a["case"], contract_3_ready=a["delivery_ready"],
                         contract_4_ready=b["delivery_ready"], token_reduction=1-cost if cost is not None else None,
                         time_reduction=1-elapsed if elapsed is not None else None))
    return rows


def summary(book, units, pairs, ab):
    groups = {}
    for label, models in [("overall", MODELS), ("matched", MODELS[:4]), ("domestic", set(MODELS)-{ASTRA}),
                          *((m, (m,)) for m in MODELS)]:
        subset = [u for u in units if u["model"] in models]
        comparisons = [p for p in pairs if p["model"] in models]
        groups[label] = {key: group_metrics([u for u in subset if flag is None or u["core"] == flag],
                                            comparisons, flag is True)
                         for key, flag in (("all", None), ("core", True), ("extended", False))}
    cumulative = {}
    budget = book.budget()
    for pool, data in budget.items():
        totals_now = {k: book.prior[pool][k] + data[k] for k in totals([])}
        cumulative[pool] = dict(**totals_now, limit=LIMITS[pool],
                                remaining=LIMITS[pool] - totals_now["reserved_or_used"],
                                reserved_unknown=totals_now["reserved_or_used"] - totals_now["known_tokens"])
    halt = book.state.get("judge_stage_halted")
    bounds = upper_bounds(units, pairs) if halt else None
    checks = gates(groups, bounds)
    passed = not halt and all(x["outcome"] == "PASS" for x in checks.values())
    votes = [r for r in book.pool("judge") if r["id"].startswith("pair_")]
    matched = sum(p["model"] in MODELS[:4] for p in pairs)
    stage_c = dict(complete=not halt, halt=halt, partial_halt=halt, planned_pairs=40, settled_pairs=len(pairs),
                   usage=totals(votes), matched=dict(planned_pairs=32, settled_pairs=matched,
                       complete=matched == 32, core=groups["matched"]["core"]),
                   five_model_upper_bounds=bounds)
    if halt:
        pending = book.rows["pair_4_0_1_0"]
        stage_c.update(unpaired_vote={k: pending[k] for k in ("id", "model", "tokens", "billing")},
                       blocked_request="pair_4_0_1_1", required_reservation=pending["reserved"],
                       bound_assumption="Keep missing deliveries fixed and award every other unsettled pair to V4.")
    deep = [r for r in book.pool("author") if r["unit"] in AB_MODELS]
    public_units = [{k: v for k, v in u.items() if k not in ("initial", "report", "anchors", "preflights")}
                    | {"preflights": [dict(blocked=x["blocked"], count=x["count"],
                                           rules=[f["rule"] for f in x["findings"]]) for x in u["preflights"]]}
                    for u in units]
    failed = [{k: r.get(k) for k in ("id", "model", "pool", "http", "billing", "error", "reserved", "tokens")}
              for r in book.rows.values() if r["error"] or r["billing"] != "known"]
    return dict(base=BASE, protocol_sha256=book.fingerprint, models=MODELS, matched_models=MODELS[:4],
                calibration=p2.checked(book.path("calibration"))[0], metrics=groups, gates=checks,
                complete=not halt, halt=halt, judge_stage_halted=halt, stage_c=stage_c,
                stage_d=dict(complete=True, settled_runs=len(ab), usage=totals(deep), unit_limit=DEEP_UNIT_LIMIT,
                         comparisons=ab_comparisons(ab), judge_calls=0, author_units_rerun=0),
                measured_gates_passed=passed, release_decision="HOLD" if not passed else "REVIEW",
                units=public_units, pairs=pairs, contract_ab=ab, provider_halted=sorted(book.halted),
                failures=failed, inherited=book.prior, release_budget=budget, cumulative=cumulative,
                release_v1_included=book.carried.get("v1", book.carried).get("budget"), resume_sha256=V1_SHA256,
                release_v2_included=book.carried["budget"] if halt else None, resume_v2_sha256=V2_SHA256 if halt else None,
                scope="All ten for delivery and cost. Only four frozen cases have APS, fatal checks, CPRI and "
                      "blind votes. Missing deliveries remain in denominators. Latency excludes unsent units. "
                      "Tier A counts nonempty final attempts. Extension coverage measures literal entity and source "
                      "mentions, not correctness. Cache rates cover reported prompts only. The earlier OpenAI "
                      "baseline used a different model. Historical Major recall and cost require separate evidence.")


def run(book, stage, limit, baseline, cases, output):
    records = book.state["records"]
    partial = book.state.get("judge_stage_halted") == "judge_budget"
    if partial and stage not in ("contract-ab", "summarize"):
        raise Halt("stage_d_only")
    if stage == "calibrate":
        if book.carried:
            save(book.root / "calibration.json", p2.checked(book.path("calibration"))[0])
            save(book.root / "calibration-audit.json", read(V1 / "calibration-audit.json"))
            if UNFINISHED not in records:
                unit = author(book, UNFINISHED, DEEP, "V4", *cases[5], systems()["V4"], False)
                if unit["delivered"] or unit["error"] != "unit_budget" or unit["attempts"] != 4:
                    raise Halt("v1_settlement_drift")
                book.record(UNFINISHED, unit)
            return
        return calibrate(book, baseline)
    calibration = (V2 if partial else book.root) / "calibration.json"
    if book.carried and (UNFINISHED not in records or not calibration.exists()):
        raise Halt("resume_required")
    if "calibration" not in records or not p2.checked(book.path("calibration"))[0]["qualified"]:
        raise Halt("calibration_required")
    if stage == "summarize" and p2.checked(book.path("calibration"))[0] != read(calibration):
        raise Halt("calibration_drift")
    units, pairs, ab = {}, [], []
    new = 0
    prompts = systems()
    for m, model in enumerate(MODELS):
        for c, (case, packet) in enumerate(cases):
            for k in range(3):
                i = (m+c+k) % 3
                name = f"unit_{m}_{c}_{i}"
                if name not in records:
                    if stage != "authors":
                        raise Halt("authors_required")
                    if new == limit:
                        return
                    u = author(book, name, model, METHODS[i], case, packet, prompts[METHODS[i]], c < 4)
                    book.record(name, u)
                    new += 1
                else:
                    u = p2.checked(book.path(name))[0]
                if ((u["model"], u["method"], u["case"]) != (model, METHODS[i], case["case_id"])
                        or any(u[key] != v for key, v in p2.unit_usage(book.unit(name)).items())):
                    raise Halt("author_drift")
                units[m, c, i] = u
    if stage == "authors":
        return
    for m in range(len(MODELS)):
        for c, (_, packet) in enumerate(cases[:4]):
            for i in (1, 2):
                name = f"pair_{m}_{c}_{i}"
                left, right = units[m, c, 0], units[m, c, i]
                if name not in records:
                    if partial and m == 4:
                        continue
                    if stage != "judge":
                        raise Halt("pairs_required")
                    if new == limit:
                        return
                    book.record(name, compare(book, name, packet, left, right))
                    new += 1
                pair = p2.checked(book.path(name))[0]
                if (pair["model"], pair["case"], pair["opponent"]) != (MODELS[m], left["case"], right["method"]):
                    raise Halt("pair_drift")
                for u, fatal in zip((left, right), pair["grounded"]):
                    if fatal and "grounded_fatal" not in u["fatal"]:
                        u["fatal"].append("grounded_fatal")
                pairs.append(pair)
    if stage == "judge":
        return
    if len(pairs) != (32 if partial else 40):
        raise Halt("incomplete_judge_ledger")
    for j, (m, c) in enumerate(AB):
        for contract in ((3, 4) if j % 2 == 0 else (4, 3)):
            name = f"ab_{m}_{c}_{contract}"
            if name not in records:
                if stage != "contract-ab":
                    raise Halt("contract_ab_required")
                book.record(name, contract_run(book, name, contract, *cases[c], units[m, c, 0]))
            row = p2.checked(book.path(name))[0]
            if ((row["model"], row["case"], row["contract"], row["draft_sha256"]) !=
                    (MODELS[m], cases[c][0]["case_id"], contract, sha(units[m, c, 0]["initial"]))
                    or not row["cold_start_warmup"] or row["max_concurrency"] != 2
                    or any(row[key] != v for key, v in p2.unit_usage(book.unit(name)).items())):
                raise Halt("ab_drift")
            ab.append(row)
    if stage == "summarize":
        if (len(units) != 150 or len(ab) != 8 or any(not u["attempts"] for u in ab)
                or (partial and book.budget()["judge"] != book.carried["budget"]["judge"])
                or sum(u["attempts"] for u in [*units.values(), *ab]) != len(book.pool("author"))
                or sum(i.startswith("cal_") for i in book.rows) != 36 or len(book.pool("judge")) > 116):
            raise Halt("incomplete_accounting")
        report = summary(book, list(units.values()), pairs, ab)
        if output.exists() and canonical(read(output)) != canonical(report):
            raise Halt("existing_summary")
        # Scan the complete private run and the public projection before publication.
        for f in book.root.rglob("*"):
            if f.is_file() and f.name != ".research-toolkit.lock":
                guard(f.read_text(encoding="utf-8"))
        save(output, report)
        book.state["summary_sha256"] = sha(canonical(report))


def stage(name, limit=None):
    maximum = {"authors": 15, "judge": 20}.get(name)
    if name not in STAGES or (maximum is None and limit is not None) or (
            maximum and (type(limit) is not int or not 1 <= limit <= maximum)):
        raise Halt("invalid_batch")
    roots = (V1, V2, RUN)
    if (len(set(roots)) != 3 or any(p.resolve() != p.absolute() for p in (*roots, SUMMARY))
            or any(p.is_symlink() for root in roots for p in root.rglob("*"))):
        raise Halt("unsafe_run_path")
    spec = protocol()
    baseline, cases = inputs()
    prior = history(baseline)
    RUN.mkdir(parents=True, exist_ok=True, mode=0o700)
    with task_lock(V1, read_only=True), task_lock(V2, read_only=True), task_lock(RUN):
        carry = verified_v2(spec, prior)
        if carry and carry[1]["halt"] == "judge_budget":
            if name not in ("contract-ab", "summarize"):
                raise Halt("stage_d_only")
            spec.update(resume_v2_sha256=V2_SHA256, deep_unit_limit=DEEP_UNIT_LIMIT, cold_start_warmup=True)
        book = ReleaseLedger(RUN, spec, prior, carry)
        book.state["stage"] = name
        book.checkpoint()
        save(RUN / "protocol.json", spec)
        try:
            run(book, name, limit, baseline, cases, SUMMARY)
        finally:
            records = book.state["records"]
            for prefix in ("unit", "pair", "ab"):
                book.state[prefix + "s"] = sum(n.startswith(prefix + "_") for n in records)
            book.checkpoint()
        return {k: v for k, v in book.state.items() if k not in ("records", "calls")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=STAGES, required=True)
    parser.add_argument("--max-new-units", type=int)
    parser.add_argument("--max-new-pairs", type=int)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if (args.max_new_units is not None and args.stage != "authors"
                or args.max_new_pairs is not None and args.stage != "judge"):
            raise Halt("invalid_batch")
        result = stage(args.stage, args.max_new_units if args.stage == "authors" else args.max_new_pairs)
        print(guard(canonical(result)))
    except Halt as exc:
        print(guard(canonical({"halt": str(exc)})))
        return 2
    except Exception:
        print('{"halt":"local_control_failure"}')
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
