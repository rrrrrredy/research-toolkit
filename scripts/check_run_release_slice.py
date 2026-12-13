"""Offline release controls. The mock ends at the HTTPS boundary."""
from contextlib import ExitStack
import os
from pathlib import Path
import tempfile
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
import unittest
from unittest.mock import patch

import benchmark_transport as tx
from check_reasoning_guard import decode_review
from check_research_workflow import SyntheticRunner
from check_run_benchmark import clean_tie, exit_response, response
import run_release_slice as r


def envelope(model, text):
    result = response(model, text)
    result["usage"]["completion_tokens_details"] = {"reasoning_tokens": 2}
    return 200, tx.canonical(result).encode()


def domestic(replies):
    rows = {}
    for digest, (messages, answer) in replies.items():
        name = "cal_0_" + digest[:16]
        rows[name] = dict(id=name, model=r.DEEP, actual_model=r.DEEP, billing="known", error=None,
            request_sha256=r.sha(r.canonical(dict(model=r.DEEP, messages=messages, max_tokens=8192))),
            http=200, record_sha256=digest, response=response(r.DEEP, r.canonical(answer)))
    return type("Replay", (), {"rows": rows})()


class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.baseline, cls.cases = r.inputs()
        manifest, key = r.p0.v4.verify_pack()
        answers = r.p0.v4.controls(manifest, key)
        cls.replies = {ref["sha256"]: (r.p0.chat(r.p0.JUDGE, r.p0.v4.packet(ref)), answers[ref["sha256"]])
                       for family in manifest["families"] for ref in family["packets"].values()}
        cls.prior = r.read(r.p2.P2_SUMMARY)["budget"]

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.folder = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.root = self.folder / "run"
        self.output = self.folder / "summary.json"
        self.secret = "synthetic-private-release-428127"
        env = {}
        for model, (prefix, _, _) in tx.PROVIDERS.items():
            env[prefix + "_API_KEY"] = self.secret
            env[prefix + "_BASE_URL"] = r.reasoning_guard.PROVIDERS[model].endpoints[-1]
        stack.enter_context(patch.dict(os.environ, env))
        stack.enter_context(patch.object(r, "RUN", self.root))
        stack.enter_context(patch.object(r, "V1", self.folder / "empty"))
        stack.enter_context(patch.object(r, "V2", self.folder / "no-v2"))
        self.carry = stack.enter_context(patch.object(r, "verified_v2", return_value=None))
        stack.enter_context(patch.object(r, "SUMMARY", self.output))
        stack.enter_context(patch.object(r.p2, "source_commit", return_value=r.BASE))
        self.mock_history = stack.enter_context(patch.object(r, "history", return_value=self.prior))
        self.replay = domestic(self.replies)
        stack.enter_context(patch.object(r.p0, "replay_ledger", return_value=self.replay))
        self.answers = {r.canonical(messages): value for messages, value in self.replies.values()}
        self.send = stack.enter_context(patch.object(tx, "post", side_effect=self.respond))
        self.barrier = None

    def respond(self, profile, body, timeout):
        payload = r.strict(body.decode())
        model, messages = payload["model"], payload["messages"]
        self.assertEqual(profile, r.p2.OPENAI_PROFILE if model == r.ASTRA else model)
        field = tx.PROVIDERS[profile][2]
        self.assertEqual(set(payload), {"messages", "model", field})
        self.assertNotIn(self.secret, str(body))
        if messages[0]["content"] == r.p0.JUDGE:
            if payload[field] == 8192:
                self.assertEqual(model, r.ASTRA)
                value = self.answers[r.canonical(messages)]
            else:
                data = r.strict(messages[1]["content"])
                self.assertEqual(set(data), {"reports", "rubric", "brief", "sources"})
                self.assertEqual(payload[field], r.p0.CAPS["judge"])
                value = clean_tie()
        elif len(messages) == 2:
            self.assertEqual(payload[field], r.p0.CAPS["author"])
            self.assertIn(messages[0]["content"], r.systems().values())
            return envelope(model, "# Decision\n\n" + "Evidence for the recommendation and limitations. " * 75)
        else:
            job = decode_review(payload)
            if job.get("route") == "standard":
                value = exit_response(job)
            else:
                # Contract 3 has two siblings after the first warm-up slot. Contract 4 has just one.
                if (self.barrier is not None and job["contract_version"] == 3
                        and job["slot_id"] in list(r.host_review.REVIEW_GROUPS)[1:]):
                    self.barrier.wait(10)
                value = SyntheticRunner().current_contract(job)
                if job.get("phase") == "direct":
                    value["prior_findings"] = {}
        return envelope(model, r.canonical(value))

    def book(self):
        self.root.mkdir(exist_ok=True)
        return r.ReleaseLedger(self.root, r.protocol(), self.prior)

    def test_inputs_and_prior_balances(self):
        self.assertEqual(self.cases[:4], r.p0.inputs())
        for case, packet in self.cases:
            self.assertEqual(case["source_ids"], [s["id"] for s in packet["sources"]])
        self.assertEqual(self.prior["author"]["remaining"], 5099448)
        self.assertEqual(self.prior["judge"]["remaining"], 624273)
        self.assertEqual(self.book().budget()["author"]["remaining"], 3500000)
        with self.assertRaisesRegex(r.Halt, "release_input_drift"), patch.object(r, "PACKETS", "bad"):
            r.inputs()
        for name, n in (("authors", 16), ("judge", 21), ("judge", 0)):
            with self.assertRaisesRegex(r.Halt, "invalid_batch"):
                r.stage(name, n)
        with self.assertRaisesRegex(r.Halt, "calibration_required"):
            r.stage("authors", 1)
        self.send.assert_not_called()

    def test_full_pipeline_restarts_and_real_concurrent_slots(self):
        r.stage("calibrate")
        status = r.stage("calibrate")
        self.assertEqual(self.send.call_count, 36)
        self.assertEqual(status["budget"]["judge"]["known_tokens"], 720)
        self.assertEqual(r.read(self.root / "calibration.json")["severity_diff"], 0)
        for n in range(15, 151, 15):
            self.assertEqual(r.stage("authors", 15)["units"], n)
        self.assertEqual(self.send.call_count, 236)
        self.assertEqual(r.stage("judge", 20)["pairs"], 20)
        self.assertEqual(r.stage("judge", 20)["pairs"], 40)
        self.assertEqual(self.send.call_count, 316)
        self.barrier = Barrier(2)
        self.assertEqual(r.stage("contract-ab")["abs"], 8)
        before = self.send.call_count
        r.stage("authors", 15)
        r.stage("judge", 20)
        r.stage("contract-ab")
        r.stage("summarize")
        r.stage("summarize")
        self.assertEqual(before, self.send.call_count)
        report = r.read(self.output)
        self.assertEqual(len(report["units"]), 150)
        self.assertTrue(all(u["delivered"] for u in report["units"]))
        for row in report["contract_ab"]:
            self.assertTrue(row["delivery_ready"], row)
            self.assertTrue(row["cold_start_warmup"])
            self.assertEqual(row["peak_concurrency"], 2 if row["contract"] == 3 else 1)
            self.assertEqual(row["attempts"], 6 if row["contract"] == 3 else 3)
            self.assertEqual(row["attempts"], row["slot_count"])
            self.assertAlmostEqual(row["cache_hit_rate"], 3/13)
        self.assertEqual(before, 352)
        self.assertEqual(report["cumulative"]["author"]["known_tokens"], 1928069 + 236*20)
        self.assertEqual(report["cumulative"]["judge"]["remaining"], 624273 - 116*20)
        self.assertEqual(report["metrics"]["matched"]["all"]["V4"]["planned"], 40)
        self.assertEqual(report["metrics"]["domestic"]["extended"]["Native"]["planned"], 24)
        self.assertIsNone(report["metrics"]["overall"]["extended"]["V4"]["APS"])
        self.assertEqual(report["metrics"]["overall"]["core"]["V4_vs"]["Native"]["OSWR_ITT"], .5)
        self.assertEqual(report["metrics"]["overall"]["core"]["V4_vs"]["Native"]["SCR"], 1)
        self.assertEqual(sum(p["judge"] == r.DEEP for p in report["pairs"]), 8)
        self.assertNotIn("Evidence for the recommendation", r.canonical(report))
        for path in self.folder.rglob("*.json"):
            self.assertNotIn(self.secret, path.read_text())
        print("PASS 36 new + 36 replay, 150 author units, 40 swapped pairs, 4 concurrent deep A/Bs, zero resends")

    def test_calibration_no_replacement_and_strict_caps(self):
        self.replay.rows.pop(next(iter(self.replay.rows)))
        with self.assertRaisesRegex(r.Halt, "invalid_domestic_calibration"):
            r.stage("calibrate")
        self.send.assert_not_called()
        score = self.baseline["calibration"]["scores"][r.DEEP]
        self.assertFalse(r.eligible(dict(score, defect_detection_rate=20/24)))
        self.assertFalse(r.eligible(dict(score, unresolved_rate=2/36)))
        self.replay = domestic(self.replies)
        self.send.side_effect = lambda *_: envelope(r.ASTRA, r.canonical(clean_tie()))
        with patch.object(r.p0, "replay_ledger", return_value=self.replay):
            with self.assertRaisesRegex(r.Halt, "calibration_failed"):
                r.stage("calibrate")
        self.assertFalse(r.read(self.root / "calibration.json")["qualified"])
        with self.assertRaisesRegex(r.Halt, "calibration_failed"):
            r.stage("authors", 15)
        self.assertEqual(self.send.call_count, 36)

    def test_provider_halt_persists_but_healthy_provider_can_finish(self):
        self.send.side_effect = OSError
        book = self.book()
        for n in range(2):
            book.call("fail"+str(n), r.MODELS[-1], [], 100, unit="x")
            book = self.book()
        with self.assertRaisesRegex(r.UnitLimit, "provider_halted"):
            book.call("blocked", r.MODELS[-1], [], 100, unit="y")
        self.send.side_effect = lambda *_: envelope(r.DEEP, "ok")
        self.assertEqual(tx.content(book.call("fresh", r.DEEP, [], 100, unit="z")), "ok")
        self.assertEqual(book.budget()["author"]["unknown_billing"], 2)
        self.assertEqual(book.budget()["author"]["reserved_unknown"], sum(x["reserved"] for x in book.unit("x")))
        self.assertEqual(self.send.call_count, 3)

    def test_400_on_calibration_is_global_and_redacted(self):
        self.send.side_effect = lambda *_: (400, r.canonical({"error": {"message": self.secret}}).encode())
        for _ in range(2):
            with self.assertRaisesRegex(r.Halt, "bad_request"):
                r.stage("calibrate")
        self.assertEqual(self.send.call_count, 1)
        self.assertNotIn(self.secret, next((self.root/"calls").glob("*.json")).read_text())

    def test_unit_budget_blocks_send_but_next_unit_runs(self):
        book = self.book()
        book.record("calibration", {"qualified": True})

        def oversized_review(book, unit, name, model, until, *_):
            # The next reservation alone would fit. Its sum with the paid write cannot.
            body = r.canonical(dict(model=model, messages=[], max_tokens=0))
            cap = r.LIMITS["unit_tokens"] - 512 - len(body.encode()) - 5
            book.call(name, model, [], cap, unit=unit, until=until)
            self.fail("Over-budget request escaped")

        with patch.object(r, "standard", side_effect=oversized_review):
            r.run(book, "authors", 2, self.baseline, self.cases, self.output)
        restart = self.book()
        failed = r.read(restart.path("unit_0_0_0"))
        self.assertEqual((failed["error"], failed["delivered"]), ("unit_budget", False))
        self.assertEqual((failed["attempts"], failed["known_tokens"]), (1, 20))
        self.assertTrue(r.read(restart.path("unit_0_0_1"))["delivered"])
        self.assertEqual(set(restart.rows), {"unit_0_0_0_0_write", "unit_0_0_1_0_write"})
        self.assertNotIn("halt", restart.state)
        self.assertEqual(restart.budget()["author"]["known_tokens"], 40)
        self.assertEqual(self.send.call_count, 2)

    def test_model_mismatch_is_global(self):
        self.send.side_effect = lambda *_: envelope(r.DEEP, "wrong model")
        for _ in range(2):
            with self.assertRaisesRegex(r.Halt, "model_mismatch"):
                self.book().call("wrong", r.ASTRA, [], 100)
        self.assertEqual(self.send.call_count, 1)

    def test_deep_limits_and_author_pool_boundary(self):
        book = self.book()
        self.send.side_effect = lambda *_: envelope(r.DEEP, "ok")
        unit = "ab_0_0_3"
        self.assertEqual(r.LIMITS["unit_tokens"], 120000)
        self.assertEqual(r.DEEP_UNIT_LIMIT, 200000)
        with self.assertRaisesRegex(r.UnitLimit, "unit_budget"):
            book.call("too_big", r.DEEP, [], 200000, unit=unit)
        with self.assertRaisesRegex(r.UnitLimit, "unit_budget"):
            book.call("regular", r.DEEP, [], 120000, unit="unit_0_0_0")
        book.call("deep", r.DEEP, [], 120000, unit=unit)
        # At equality the next reservation would consume every remaining author token.
        reserved = len(r.canonical(dict(model=r.DEEP, messages=[], max_tokens=100)).encode()) + 512 + 100
        book.rows["prior"] = dict(pool="author", unit="previous", billing="known",
                                  tokens=3500000 - reserved - 20)
        self.assertEqual(book.budget()["author"]["remaining"], reserved)
        with self.assertRaisesRegex(r.Halt, "author_budget"):
            book.call("boundary", r.DEEP, [], 100, unit=unit)
        self.assertEqual(r.read(self.root / "status.json")["halt"], "author_budget")
        self.assertEqual(self.send.call_count, 1)

    def test_limits_and_simultaneous_reservation(self):
        for pool, cap in (("judge", 624273), ("author", 3500000)):
            with self.subTest(pool=pool):
                book = r.ReleaseLedger(self.folder / pool, {}, self.prior)
                self.assertEqual(book.budget()[pool]["remaining"], cap)
                with self.assertRaisesRegex(r.Halt, pool+"_budget"):
                    book.call("over", r.DEEP, [], cap, unit="ab_0" if pool == "author" else None)
                with self.assertRaisesRegex(r.Halt, pool+"_budget"):
                    r.ReleaseLedger(self.folder / pool, {}, self.prior)
                prior = {**self.prior, pool: dict(reserved_or_used=r.LIMITS[pool] - 100)}
                cumulative = r.ReleaseLedger(self.folder / (pool + "_total"), {}, prior)
                with self.assertRaisesRegex(r.Halt, pool+"_budget"):
                    cumulative.call("over", r.DEEP, [], 1, unit="u" if pool == "author" else None)
        self.send.assert_not_called()
        entered, finish = Event(), Event()

        def wait(*_):
            entered.set()
            self.assertTrue(finish.wait(10))
            return envelope(r.DEEP, "ok")

        self.send.side_effect = wait
        book = self.book()
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(book.call, "a", r.DEEP, [], 400000)
            try:
                self.assertTrue(entered.wait(10))
                with self.assertRaisesRegex(r.Halt, "judge_budget"):
                    book.call("b", r.DEEP, [], 300000)
            finally:
                finish.set()
            future.result(10)
        self.assertEqual(self.send.call_count, 1)

    def test_interrupted_and_lost_calls_never_retransmit(self):
        self.send.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.book().call("once", r.ASTRA, [], 8192)
        again = self.book()
        self.assertEqual(again.call("once", r.ASTRA, [], 8192)["billing"], "unknown_billing")
        (self.root / "calls/once.json").unlink()
        with self.assertRaisesRegex(r.Halt, "lost_call"):
            self.book()
        self.assertEqual(self.send.call_count, 1)


class LedgerHistory(unittest.TestCase):
    def test_stage_d_only_from_judge_halt_if_present(self):
        if not (r.V2 / "status.json").is_file():
            self.skipTest("Private release receipts are not distributed")
        old = r.read(r.V2 / "status.json")
        before = [r.snapshot_digest(root) for root in (r.V1, r.V2)]
        barrier = Barrier(2)

        def route(model):
            if model == r.DEEP:
                return "https://api.deepseek.com/v1/chat/completions", "max_tokens"
            self.assertEqual(model, r.ASTRA)
            return "https://api.openai.com/v1/chat/completions", "max_completion_tokens"

        def only_deep(profile, body, timeout):
            payload = r.strict(body.decode())
            job = decode_review(payload)
            self.assertIn(job["contract_version"], (3, 4))
            self.assertNotEqual(job.get("route"), "standard")
            if job["slot_id"] in list(r.host_review.REVIEW_GROUPS)[1:]:
                barrier.wait(10)
            answer = SyntheticRunner().current_contract(job)
            if job.get("phase") == "direct":
                answer["prior_findings"] = {}
            return envelope(payload["model"], r.canonical(answer))

        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            base = Path(tmp).resolve()
            stack.enter_context(patch.object(r, "RUN", base / "v3"))
            stack.enter_context(patch.object(r, "SUMMARY", base / "summary.json"))
            stack.enter_context(patch.object(r.p2, "source_commit", return_value=r.BASE))
            stack.enter_context(patch.object(r, "history", return_value=r.read(r.p2.P2_SUMMARY)["budget"]))
            stack.enter_context(patch.object(r.p2, "route", side_effect=route))
            send = stack.enter_context(patch.object(tx, "post", side_effect=only_deep))
            for fn in ("calibrate", "author", "compare"):
                stack.enter_context(patch.object(r, fn, side_effect=AssertionError("Unexpected replay")))
            with patch.object(r, "V2_SHA256", "bad"), self.assertRaisesRegex(r.Halt, "v2_snapshot_drift"):
                r.stage("contract-ab")
            for name, count in (("calibrate", None), ("authors", 1), ("judge", 1)):
                with self.assertRaisesRegex(r.Halt, "stage_d_only"):
                    r.stage(name, count)
            with self.assertRaisesRegex(r.Halt, "contract_ab_required"):
                r.stage("summarize")
            send.assert_not_called()
            status = r.stage("contract-ab")
            self.assertEqual((status["units"], status["pairs"], status["abs"]), (150, 32, 8))
            self.assertEqual(status["judge_stage_halted"], "judge_budget")
            self.assertEqual(status["budget"]["judge"], old["budget"]["judge"])
            self.assertEqual(status["budget"]["author"]["remaining"], 450337 - send.call_count * 20)
            paid = send.call_count
            r.stage("contract-ab")
            r.stage("summarize")
            self.assertEqual(send.call_count, paid)
            self.assertTrue(old["calls"].items() <= r.read(r.RUN / "status.json")["calls"].items())
            report = r.read(r.SUMMARY)
            self.assertFalse(report["complete"])
            self.assertEqual(report["halt"], "judge_budget")
            self.assertEqual(report["release_decision"], "HOLD")
            c = report["stage_c"]
            self.assertEqual((c["halt"], c["complete"], c["settled_pairs"]), ("judge_budget", False, 32))
            self.assertEqual(c["unpaired_vote"]["tokens"], 3943)
            self.assertEqual(c["usage"]["attempts"], 63)
            self.assertEqual(c["matched"]["core"]["V4_vs"]["Native"]["OSWR_ITT"], .46875)
            self.assertEqual(c["five_model_upper_bounds"]["Google Method"]["OSWR_ITT"], .475)
            self.assertIsNone(report["metrics"]["overall"]["core"]["V4_vs"]["Native"]["SCR"])
            self.assertIsNone(report["metrics"]["overall"]["core"]["V4"]["NDER_fatal_planned"])
            self.assertEqual(report["gates"]["core_OSWR_ITT_Native"]["outcome"], "FAIL")
            self.assertEqual(report["stage_d"]["usage"]["attempts"], paid)
            self.assertEqual(len(report["stage_d"]["comparisons"]), 4)
            for row in report["contract_ab"]:
                self.assertTrue(row["cold_start_warmup"])
                self.assertEqual(row["peak_concurrency"], 2 if row["contract"] == 3 else 1)
                self.assertAlmostEqual(row["cache_hit_rate"], 3/13)
            self.assertTrue(all(p.name.startswith("ab_") for p in (r.RUN / "calls").glob("*.json")))
            self.assertEqual(before, [r.snapshot_digest(root) for root in (r.V1, r.V2)])
            print("PASS sealed 150 units + 32/40 pairs, 8 prewarmed deep runs, zero new A/B/C calls")

    def test_readonly_halted_release_resume_if_present(self):
        if not (r.V1 / "status.json").is_file():
            self.skipTest("Private release receipts are not distributed")
        before = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in r.V1.rglob("*") if p.is_file()}
        old = r.read(r.V1 / "status.json")
        with tempfile.TemporaryDirectory() as tmp, patch.object(r, "RUN", Path(tmp).resolve() / "v2"), \
                patch.object(r, "verified_v2", r.verified_v1), \
                patch.object(r.p2, "source_commit", return_value=r.BASE), \
                patch.object(r.p2, "route", return_value=("https://api.deepseek.com/v1/chat/completions", "max_tokens")), \
                patch.object(tx, "post", side_effect=AssertionError("Paid replay")) as send:
            with patch.object(r, "V1_SHA256", "tampered"), self.assertRaisesRegex(r.Halt, "v1_snapshot_drift"):
                r.stage("calibrate")
            for _ in range(2):
                status = r.stage("calibrate")
                self.assertEqual(status["budget"], old["budget"])
                self.assertEqual(status["units"], 17)
                self.assertEqual(r.read(r.RUN / "status.json")["calls"], old["calls"])
                self.assertEqual(r.read(r.RUN / "calibration.json"), r.read(r.V1 / "calibration.json"))
            unit = r.read(r.RUN / "records" / (r.UNFINISHED + ".json"))
            self.assertEqual((unit["delivered"], unit["error"]), (False, "unit_budget"))
            self.assertEqual((unit["attempts"], unit["known_tokens"]), (4, 68260))
            self.assertAlmostEqual(unit["seconds"], 506.041, places=3)
            send.assert_not_called()
            send.side_effect = lambda *_: envelope(r.DEEP, "A complete mock delivery. " * 80)
            resumed = r.stage("authors", 1)
            self.assertEqual(resumed["units"], 18)
            self.assertEqual(resumed["budget"]["author"]["reserved_or_used"], 312503 + 20)
            self.assertEqual(resumed["budget"]["judge"], old["budget"]["judge"])
            self.assertEqual([p.stem for p in (r.RUN / "calls").glob("*.json")], ["unit_0_5_1_0_write"])
            self.assertEqual(send.call_count, 1)
        self.assertEqual(before, {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in r.V1.rglob("*") if p.is_file()})

    def test_readonly_private_replay_if_present(self):
        if not (r.p2.P2_RUN / "status.json").is_file():
            self.skipTest("Private paid ledgers are not distributed")
        with patch.object(tx, "post", side_effect=AssertionError("No replay network")):
            prior = r.history(r.inputs()[0])
        self.assertEqual(len(prior["p0_generations"]), 6)
        self.assertEqual(prior["author"]["reserved_unknown"], 472483)
        self.assertEqual(prior["judge"]["reserved_unknown"], 17661)
        self.assertEqual(sum(p["judge"]["reserved_or_used"] for p in prior["p0_generations"].values()), 875727)
        with patch.object(r, "P2_STATUS", "tampered"), self.assertRaisesRegex(r.Halt, "p2_status_drift"):
            r.history(r.inputs()[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
