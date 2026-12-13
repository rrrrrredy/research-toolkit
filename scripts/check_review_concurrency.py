#!/usr/bin/env python3
"""Offline configured-review controls. No credentials, models or wall-clock backoff."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Barrier, Event, Lock, get_ident
import unittest
from unittest.mock import patch

import host_review as host
import research_workflow as workflow
import review_runner as runner
from check_reasoning_guard import REQUEST, answer, config, decode_review
from check_research_workflow import BRIEF, SyntheticRunner
from reasoning_guard import BudgetError, TokenBudget, reserve_prompt_tokens
from review_concurrency import ReviewConcurrency, provider_key
from task_storage import digest, load, parse_json_object


ENTRY = config("deepseek-v4-pro", final_max_tokens=2048)
TIMEOUT = 10  # Deadlock guard only. Rendezvous, never elapsed time, establishes ordering.


def reply(request):
    identity = request["slot_id"] + "-" + request.get("phase", "review")
    content = SyntheticRunner().current_contract(request)
    return {"execution_id": identity, "content": json.dumps(content), "capture": {"synthetic": True}}


def response(body):
    value = reply(decode_review(body))
    return json.dumps(answer(value["execution_id"], content=value["content"])), None


class BudgetTests(unittest.TestCase):
    def check_balance(self, budget):
        data = budget.report()
        spent = data["total_tokens"] + data["reserved_in_flight"] + data["unknown_reserved_tokens"]
        self.assertLessEqual(spent, data["limit"])
        self.assertEqual(data["remaining_tokens"], data["limit"] - spent)

    def test_tight_contention(self):
        for width in (1, 2, 3, 4):
            budget = TokenBudget(200)
            start = Barrier(width)

            def contend():
                start.wait(TIMEOUT)
                for _ in range(32):
                    ticket = budget.reserve(100, 64, timeout=TIMEOUT)
                    self.check_balance(budget)
                    budget.in_flight(ticket)
                    self.check_balance(budget)
                    budget.release(ticket, http_status=429)
                    self.check_balance(budget)

            with ThreadPoolExecutor(max_workers=width) as pool:
                for future in [pool.submit(contend) for _ in range(width)]:
                    future.result(timeout=TIMEOUT)
            self.assertEqual(budget.report()["state_counts"]["RELEASED"], width * 32)
            self.assertEqual(budget.remaining, 200)

    def test_states_wait_timeout_and_cancel(self):
        budget = TokenBudget(100)
        pending = budget.reserve(20, 60)
        self.assertEqual(pending.state, "RESERVED")
        self.assertEqual(budget.remaining, 20)
        with self.assertRaises(BudgetError):
            budget.reserve(21, timeout=0.001)
        budget.in_flight(pending)
        self.assertEqual(pending.state, "IN_FLIGHT")
        for status in (None, 503, 408):
            with self.assertRaises(ValueError):
                budget.release(pending, http_status=status)
        waiting = Event()
        original = budget._condition.wait_for

        def signal(*args, **kwargs):
            waiting.set()
            return original(*args, **kwargs)

        with patch.object(budget._condition, "wait_for", signal), ThreadPoolExecutor(1) as pool:
            future = pool.submit(budget.reserve, 50, timeout=TIMEOUT)
            self.assertTrue(waiting.wait(TIMEOUT))
            budget.settle(pending, answer("known", prompt=10, completion=10, thinking=6)["usage"])
            ticket = future.result(timeout=TIMEOUT)
            self.assertEqual((pending.state, ticket.state), ("SETTLED", "RESERVED"))
            self.assertEqual(budget.report()["known_reasoning_tokens"], 6)
            with self.assertRaises(ValueError):
                budget.settle(pending, None)
            with self.assertRaises(ValueError):
                TokenBudget().release(ticket)
            waiting.clear()
            cancel = budget.cancellation()
            future = pool.submit(budget.reserve, 40, timeout=TIMEOUT, cancel=cancel)
            self.assertTrue(waiting.wait(TIMEOUT))
            cancel.set()
            with self.assertRaises(BudgetError):
                future.result(timeout=TIMEOUT)
            with self.assertRaises(BudgetError):
                budget.in_flight(ticket, cancel=cancel)
            self.assertEqual(ticket.state, "RELEASED")
            pending = budget.reserve(50)
            budget.in_flight(pending)
            waiting.clear()
            future = pool.submit(budget.reserve, 60, timeout=TIMEOUT)
            self.assertTrue(waiting.wait(TIMEOUT))
            budget.settle(pending, None)
            with self.assertRaises(BudgetError):
                future.result(timeout=TIMEOUT)
        self.assertEqual(pending.state, "UNKNOWN")
        with self.assertRaises(BudgetError):
            budget.reserve(1)
        with self.assertRaises(ValueError):
            budget.release(pending, http_status=429)
        self.assertEqual(budget.report()["unknown_reserved_tokens"], 50)
        self.assertEqual(budget.report()["state_counts"],
                         dict(RESERVED=0, IN_FLIGHT=0, SETTLED=1, RELEASED=1, UNKNOWN=1))
        self.check_balance(budget)
        free = TokenBudget()
        free.charge(None)
        self.assertIsNone(free.remaining)
        free.release(free.reserve(10))

    def test_unknown_attempts_never_retry(self):
        faults = [runner.ReviewFailure("down", {"status": "http_error", "http_status": code})
                  for code in (503, 500, 408)]
        faults += [TimeoutError(), ConnectionResetError(), KeyboardInterrupt(),
                   runner.ReviewFailure("ambiguous", {"status": "http_error", "http_status": 429,
                                                       "unknown_billing": True})]
        for fault in faults:
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as tmp:
                budget = TokenBudget(50000)
                journal = Path(tmp)

                def fail(entry, body):
                    receipt = load(journal, "0001.json")
                    self.assertEqual(receipt["state"], "in_flight")
                    self.assertEqual(budget.report()["state_counts"]["IN_FLIGHT"], 1)
                    self.assertEqual(receipt["reserved_tokens"], reserve_prompt_tokens(body) + body["max_tokens"])
                    raise fault

                with patch.object(runner, "exchange_chat", side_effect=fail) as exchange:
                    with self.assertRaises(KeyboardInterrupt if isinstance(fault, KeyboardInterrupt)
                                           else runner.ReviewFailure):
                        runner.run_generic(ENTRY, REQUEST, budget=budget, journal=journal)
                    self.assertEqual(exchange.call_count, 1)
                receipt = load(journal, "0001.json")
                self.assertTrue(receipt["unknown_billing"])
                self.assertEqual(budget.report()["unknown_reserved_tokens"], receipt["reserved_tokens"])
                self.assertEqual(budget.unknown, 1)
                self.check_balance(budget)

    def test_http_header_and_retry_bounds(self):
        entry = dict(ENTRY, api_key_env="RT_SYNTHETIC_UNUSED")
        for header, expected in (("7", 7), ("1.25", 1.25), ("-1", None), ("NaN", None), ("secret", None)):
            with patch.object(runner.http, "build_opener") as opener:
                opener.return_value.open.side_effect = runner.error.HTTPError(
                    "https://example.invalid", 429, "secret", {"Retry-After": header}, None)
                with self.assertRaises(runner.ReviewFailure) as exc:
                    runner.exchange_chat(entry, {})
                self.assertEqual(exc.exception.capture.get("retry_after"), expected)
                self.assertNotIn("secret", json.dumps(exc.exception.capture))
        for status in (400, 401, 403, 429):
            delays = []
            budget = TokenBudget(50000)
            control = ReviewConcurrency({}, budget, clock=lambda: sum(delays), sleep=delays.append)
            fault = runner.ReviewFailure("reject", {"status": "http_error", "http_status": status})
            with patch.object(runner, "exchange_chat", side_effect=fault) as exchange, \
                    patch("review_concurrency.uniform", return_value=0.75):
                with self.assertRaises(runner.ReviewFailure):
                    runner.run_generic(ENTRY, REQUEST, budget=budget, concurrency=control)
            calls = 3 if status == 429 else 1
            self.assertEqual(exchange.call_count, calls)
            self.assertEqual(budget.report()["state_counts"]["RELEASED"], calls)
            self.assertEqual(budget.remaining, 50000)
            if status == 429:
                self.assertEqual(delays, [0.75, 1.5])
        control = ReviewConcurrency({}, budget, clock=lambda: 0, sleep=lambda delay: control.stop())
        with patch.object(runner, "exchange_chat", side_effect=fault) as exchange:
            with self.assertRaises(runner.ReviewFailure):
                runner.run_generic(ENTRY, REQUEST, budget=budget, concurrency=control)
            self.assertEqual(exchange.call_count, 1)

    def test_provider_cooldown_isolated_and_re_reserved(self):
        budget, clock = TokenBudget(100000), [0]
        cooling, other_done = Event(), Event()
        attempts = []

        def sleep(delay):
            self.assertEqual(delay, 7)
            self.assertEqual(budget.remaining, 100000)
            self.assertEqual(budget.report()["state_counts"]["RELEASED"], 1)
            cooling.set()
            self.assertTrue(other_done.wait(TIMEOUT))
            clock[0] += delay

        control = ReviewConcurrency({"max_concurrency": 2, "provider_concurrency": {"api.deepseek.com": 1}},
                                    budget, clock=lambda: clock[0], sleep=sleep)
        other = config("glm-5.4")
        self.assertIsNot(control.gate(provider_key(ENTRY)), control.gate(provider_key(config("deepseek-flash"))))

        def exchange(entry, body):
            attempts.append((entry["model"], clock[0]))
            self.assertEqual(budget.report()["state_counts"]["IN_FLIGHT"], 1)
            if len(attempts) == 1:
                raise runner.ReviewFailure("rate", dict(status="http_error", http_status=429, retry_after=7))
            return json.dumps(answer("ok")), None

        with tempfile.TemporaryDirectory() as tmp, patch.object(runner, "exchange_chat", exchange):
            with ThreadPoolExecutor(2) as pool:
                future = pool.submit(runner.run_generic, ENTRY, REQUEST, budget=budget,
                                     concurrency=control, journal=Path(tmp))
                self.assertTrue(cooling.wait(TIMEOUT))
                second = pool.submit(runner.run_generic, other, REQUEST, budget=budget, concurrency=control)
                self.assertEqual(second.result(TIMEOUT)["execution_id"], "ok")
                other_done.set()
                self.assertEqual(future.result(TIMEOUT)["execution_id"], "ok")
            self.assertEqual([load(Path(tmp), f"{i:04d}.json")["state"] for i in (1, 2)], ["failed", "received"])
        self.assertEqual(attempts, [(ENTRY["model"], 0), (other["model"], 0), (ENTRY["model"], 7)])
        self.assertEqual(budget.report()["state_counts"]["SETTLED"], 2)
        self.assertEqual(budget.remaining, 99900)


class ConfiguredTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.workspace = Path(tmp.name)
        offline = patch.object(runner, "exchange_chat", side_effect=AssertionError("Unexpected transport"))
        offline.start()
        self.addCleanup(offline.stop)

    def seed(self, name="task", domains=None):
        root = self.workspace / name
        workflow.start(self.workspace, name, BRIEF, route="deep")
        (root / "source.md").write_bytes(b"Twelve shipments. Revenue unknown.\n")
        saved = workflow.save_records(self.workspace, name,
            sources=[dict(title="Log", url="https://example.org/log", source_type="primary",
                          read_scope="full_text", read_evidence="source.md")],
            claims=[dict(claim="Twelve shipments", claim_type="verified_fact", supporting_sources=["S1"])],
            draft=dict(path="final.md", content="Twelve shipments.\n", host_task="writer", main=True, complete=True))
        self.assertTrue(saved["ok"])
        jobs = workflow.review(self.workspace, name, [], domains=domains)["assignments"]
        return root, jobs

    def run_review(self, root, width, *, warm=True, budget=None, limits=None, **kwargs):
        settings = dict(reviewers=[ENTRY], max_concurrency=width, cold_start_warmup=warm,
                        provider_concurrency=limits or {})
        return workflow.review(self.workspace, root.name, [], config=settings, budget=budget, **kwargs)

    def test_config(self):
        runner.validate_review_config(dict(reviewers=[ENTRY]))
        for field, values in (("max_concurrency", (False, True, 0, 5, 2.0, "2")),
                              ("cold_start_warmup", (1, "true", None)),
                              ("provider_concurrency", ([], {"": 1}, {"a": True}, {"a": 5}, {"a": 0}))):
            for value in values:
                with self.assertRaises(ValueError):
                    runner.validate_review_config({"reviewers": [ENTRY], field: value})

    def check_rows(self, root):
        plan = load(root, "state/progress.json")["review_plan"]
        host.checked_files(root, plan)
        selected = {}
        for row in host.history(root):
            if "execution_id" not in row:
                continue
            self.assertEqual(row["status"], "completed")
            key = host.result_key(row)
            self.assertNotIn(key, selected)
            slot = next(s for s in host.next_slots(plan, selected) if host.result_key(s) == key)
            request, ref = host.assignment(root, plan, slot, selected, persist=False)
            self.assertEqual(row["input"], ref)
            for field in ("contract_version", "scope", "artifact_sha256", "input_version", "slot_id", "role", "phase"):
                self.assertEqual(row.get(field), request.get(field))
            capture = load(root, row["execution"]["path"])
            self.assertEqual(capture["assignment_version"], request["assignment_version"])
            self.assertEqual(capture["host_task"], row["execution_id"])
            self.assertNotIn(row["execution_id"], plan["producer_contexts"])
            host.validate_result(parse_json_object(host.response_text(root, row)), request)
            selected[key] = row
        return set(selected)

    def test_equivalent_waves_and_main_thread_commits(self):
        main = get_ident()
        lock = workflow.task_lock
        append = workflow.append_row
        accept = host.accept_result
        held = Event()

        @contextmanager
        def access(*args, **kwargs):
            self.assertEqual(get_ident(), main)
            with lock(*args, **kwargs):
                held.set()
                try:
                    yield
                finally:
                    held.clear()

        def write(function):
            def checked(*args, **kwargs):
                self.assertEqual(get_ident(), main)
                self.assertTrue(held.is_set())
                return function(*args, **kwargs)
            return checked

        expected = {*host.REVIEW_GROUPS, "domain-1", "audit", "acceptance_blind", "acceptance"}
        for width in (1, 2, 3, 4):
            with self.subTest(width=width):
                root, _ = self.seed("width" + str(width), ["Logistics"])
                active = peak = 0
                calls, mutex, barrier = [], Lock(), Barrier(width)

                def perform(entry, request, cwd):
                    nonlocal active, peak
                    with mutex:
                        calls.append(request.get("phase", request["role"]))
                        active += 1
                        peak = max(peak, active)
                        first = len(calls) <= width
                    if first:
                        self.assertFalse(held.is_set())
                        barrier.wait(TIMEOUT)
                    returned = reply(request)
                    with mutex:
                        active -= 1
                    return returned

                with patch.object(workflow, "task_lock", access), patch.object(workflow, "append_row", write(append)), \
                        patch.object(host, "accept_result", wraps=write(accept)) as submit:
                    result = self.run_review(root, width, warm=False, runner=perform)
                self.assertEqual(submit.call_count, len(expected))
                self.assertTrue(result["delivery_ready"], result)
                self.assertEqual(self.check_rows(root), expected)
                self.assertEqual(peak, width)
                self.assertEqual(calls, ["reviewer"] * 4 + ["initial", "blind", "reconcile"])
                print(f"deep width={width}, peak={peak}, completed=7/7, bindings=8/8, delivery_ready=True")

    def test_warmup_and_local_format_capture(self):
        root, jobs = self.seed()
        first, second, third = [j["slot_id"] for j in jobs]
        warm, barrier, seen = Event(), Barrier(2), []
        budget = TokenBudget(500000)

        def exchange(entry, body):
            request = decode_review(body)
            slot = request["slot_id"]
            if slot == first:
                self.assertEqual(seen, [])
                seen.append(slot)
                result = response(body)
                warm.set()
                return result
            if slot in (second, third) and len(body["messages"]) == 3:
                self.assertTrue(warm.is_set())
                seen.append(slot)
                barrier.wait(TIMEOUT)
                if slot == second:
                    invalid = SyntheticRunner().current_contract(request)
                    invalid["assignment_version"] += "x"
                    return json.dumps(answer("bad-format", content=json.dumps(invalid))), None
            return response(body)

        with patch.object(runner, "exchange_chat", exchange):
            result = self.run_review(root, 3, budget=budget)
        self.assertTrue(result["delivery_ready"], result)
        self.assertEqual(set(seen), {first, second, third})
        self.assertEqual(len(self.check_rows(root)), 6)
        self.assertEqual(budget.report()["state_counts"]["SETTLED"], 7)
        self.assertEqual(len(list(root.glob("reviews/host/*/backend/*/format-0001/response.txt"))), 1)
        self.assertEqual(len(list(root.glob("reviews/host/*/backend/*/requests/0002.json"))), 1)
        print("Warmup: real reviewer 1, then overlapping 2/3, 1 isolated format correction, 0 dummy calls")

    def test_blind_verification_has_its_own_wave(self):
        root, _ = self.seed()
        barrier = Barrier(2)
        calls = []

        def verify(entry, request, cwd):
            phase = request.get("phase")
            calls.append(phase or request["role"])
            if request["role"] == "verifier":
                self.assertEqual(set(request["assignment"]), {"question", "location", "sources", "source_files"})
                self.assertNotIn("reviews", request)
                barrier.wait(TIMEOUT)
                value = dict(input_version=request["input_version"], assignment_version=request["assignment_version"],
                             result="supported", basis="The log records twelve shipments.",
                             evidence=[dict(path="source.md", locator="line 1", observation="Twelve shipments.")])
                return dict(execution_id=request["slot_id"], content=json.dumps(value), capture={})
            result = reply(request)
            value = json.loads(result["content"])
            if phase == "initial":
                value.update(report_verdict="needs_revision", verification_requests=[
                    dict(request_id=key, question=question, location="source.md line 1",
                         decision_impact="Confirm the shipment count.", evidence_paths=["source.md"])
                    for key, question in (("count", "What is the volume?"), ("unit", "What unit is recorded?"))])
            elif phase == "adjudicate":
                value.update(verification_decisions={key: dict(decision="resolved", reason="Volume confirmed.",
                             evidence="source.md line 1") for key in ("count", "unit")})
            result["content"] = json.dumps(value)
            return result

        result = self.run_review(root, 3, runner=verify)
        self.assertTrue(result["delivery_ready"], result)
        self.assertEqual(calls, ["reviewer"] * 3 + ["initial", "verifier", "verifier", "adjudicate",
                                                  "blind", "reconcile"])
        self.assertEqual(len(self.check_rows(root)), 9)

    def test_unknown_usage_cancels_queued_slots(self):
        for index, usage in enumerate((None, {"prompt_tokens": True, "completion_tokens": 1},
                                       {"prompt_tokens": 10, "completion_tokens": 8, "total_tokens": 4})):
            root, _ = self.seed("usage" + str(index))
            budget = TokenBudget(400000)
            invalid = answer("bad")
            if usage is None:
                del invalid["usage"]
            else:
                invalid["usage"] = usage
            with patch.object(runner, "exchange_chat", return_value=(json.dumps(invalid), None)) as exchange:
                result = self.run_review(root, 3, warm=False, budget=budget, limits={"api.deepseek.com": 1})
                self.assertEqual(exchange.call_count, 1)
            self.assertFalse(result["delivery_ready"])
            self.assertIn("failure", result)
            self.assertEqual(host.history(root), [])
            receipt, = root.glob("reviews/host/*/backend/*/requests/*.json")
            self.assertEqual(budget.report()["unknown_reserved_tokens"], json.loads(receipt.read_bytes())["reserved_tokens"])
            self.assertEqual(budget.unknown, 1)

    def test_tight_shared_allowance_stops_before_io(self):
        root, _ = self.seed()
        result = self.run_review(root, 4, warm=False, budget=TokenBudget(511))
        self.assertIn("failure", result)
        self.assertFalse(list(root.glob("reviews/host/*/backend/*/requests/*.json")))
        self.assertFalse(host.history(root))

    def test_drift_keeps_prior_commit_then_resumes(self):
        root, jobs = self.seed()
        original = (root / "source.md").read_bytes()
        first = jobs[0]["slot_id"]
        barrier = Barrier(2)

        def tamper(entry, request, cwd):
            if request["slot_id"] != first:
                if request["slot_id"] == jobs[1]["slot_id"]:
                    (root / "source.md").write_bytes(b"changed while in flight")
                barrier.wait(TIMEOUT)
            return reply(request)

        with self.assertRaisesRegex(ValueError, "changed"):
            self.run_review(root, 3, runner=tamper)
        self.assertEqual([r["slot_id"] for r in host.history(root)], [first])
        previous = (root / "logs/review.jsonl").read_bytes()
        (root / "source.md").write_bytes(original)
        resumed = SyntheticRunner()
        result = self.run_review(root, 3, runner=resumed)
        self.assertTrue(result["delivery_ready"], result)
        self.assertNotIn(first, {r["slot_id"] for r in resumed.requests})
        self.assertTrue((root / "logs/review.jsonl").read_bytes().startswith(previous))
        self.assertEqual(len(self.check_rows(root)), 6)

    def test_interrupt_preserves_receipt_and_previous_slot(self):
        root, jobs = self.seed()
        budget, calls = TokenBudget(500000), []

        def interrupt(entry, body):
            calls.append(decode_review(body)["slot_id"])
            if len(calls) == 2:
                raise KeyboardInterrupt
            return response(body)

        with patch.object(runner, "exchange_chat", interrupt), self.assertRaises(KeyboardInterrupt):
            self.run_review(root, 3, warm=False, budget=budget, limits={"api.deepseek.com": 1})
        self.assertEqual(calls, [j["slot_id"] for j in jobs[:2]])
        self.assertEqual(self.check_rows(root), {calls[0]})
        receipts = [json.loads(p.read_bytes()) for p in root.glob("reviews/host/*/backend/*/requests/*.json")]
        pending, = [r for r in receipts if r["state"] == "in_flight"]
        self.assertTrue(pending["unknown_billing"])
        self.assertEqual(budget.report()["unknown_reserved_tokens"], pending["reserved_tokens"])
        self.assertIn("failure", self.run_review(root, 2, budget=budget))
        resumed = SyntheticRunner()
        self.assertTrue(self.run_review(root, 2, runner=resumed)["delivery_ready"])
        self.assertEqual(len(resumed.calls), 5)
        self.assertEqual(len(self.check_rows(root)), 6)
        for path in root.rglob("*.json"):
            json.loads(path.read_bytes())
        for path in root.rglob("*.jsonl"):
            for line in path.read_bytes().splitlines():
                json.loads(line)

    def test_wrong_job_or_execution_cannot_commit(self):
        root, jobs = self.seed()
        job = jobs[0]
        request = host.load_assignment(root, job["assignment_ref"]["path"])
        plan = load(root, "state/progress.json")["review_plan"]
        task = host.ConfiguredJob(job, request, digest(plan), ENTRY, (), (), "unused")
        valid = reply(request)
        host.check_configured_binding(root, "full_report", task, valid)
        for field in ("contract_version", "scope", "artifact_sha256", "input_version",
                      "slot_id", "role", "phase", "assignment_version"):
            with self.subTest(field=field), patch.dict(request, {field: "stale"}), self.assertRaises(ValueError):
                host.check_configured_binding(root, "full_report", task, valid)
        for identity in ("", "writer"):
            with self.assertRaises(ValueError):
                host.check_configured_binding(root, "full_report", task, dict(valid, execution_id=identity))
        with patch.dict(job["assignment_ref"], sha256="changed"), self.assertRaises(ValueError):
            host.check_configured_binding(root, "full_report", task, valid)
        self.assertFalse(host.history(root))

    def test_process_exit_rehydrates_uncertain_allowance(self):
        root, _ = self.seed()
        # Bypass all Python cleanup while dispatching against the local fixture.
        code = """
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from check_review_concurrency import ENTRY, workflow, runner, TokenBudget
runner.exchange_chat = lambda *args: os._exit(73)
workflow.review(Path(sys.argv[2]), "task", [], config=dict(reviewers=[ENTRY], max_concurrency=3),
                budget=TokenBudget(500000))
"""
        child = subprocess.run([sys.executable, "-I", "-B", "-S", "-c", code,
                                str(Path(__file__).resolve().parent), str(self.workspace)],
                               capture_output=True, timeout=30)
        self.assertEqual(child.returncode, 73, child.stderr)
        receipt, = root.glob("reviews/host/*/backend/*/requests/*.json")
        before = receipt.read_bytes()
        pending = json.loads(before)
        self.assertEqual(pending["state"], "in_flight")
        restored = TokenBudget(500000)
        blocked = self.run_review(root, 3, budget=restored)
        self.assertIn("failure", blocked)
        self.assertEqual(restored.report()["unknown_reserved_tokens"], pending["reserved_tokens"])
        self.assertEqual(restored.unknown, 1)
        self.assertFalse(host.history(root))
        self.assertTrue(self.run_review(root, 3, runner=SyntheticRunner())["delivery_ready"])
        self.assertEqual(receipt.read_bytes(), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
