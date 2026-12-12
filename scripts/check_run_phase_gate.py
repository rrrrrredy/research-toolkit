"""Offline P1 gate controls. Only the outgoing transport and private history are simulated."""
from contextlib import ExitStack
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import benchmark_transport as tx
from check_reasoning_guard import decode_review
from check_run_benchmark import exit_response, response
import run_phase_gate as gate


def sample_history(baseline):
    # A clean checkout has the public B0 summary but no paid private ledgers.
    rows = []
    cases = gate.p0.inputs()
    for model in gate.MODELS:
        metrics = baseline["metrics"][model]["B0"]
        for idx, (case, _) in enumerate(cases):
            error = next((u["error"] for u in baseline["failed_units"] if u["model"] == model
                          and u["method"] == "B0" and u["case"] == case["case_id"]), None)
            rows.append(dict(model=model, case=case["case_id"], error=error, delivered=not error, fatal=[],
                             APS=metrics["APS"], seconds=idx + 1, missing_usage=int(error == "disconnected"),
                             known_tokens=metrics["known_tokens"] if idx == 0 else 0,
                             unknown_billing=int(error == "disconnected")))
    return rows


class GateChecks(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.root, self.output = folder / "calls-root", folder / "summary.json"
        self.mock_value = "synthetic-control-43798101"
        env = {}
        for model, (prefix, _, _) in tx.PROVIDERS.items():
            env[prefix + "_API_KEY"] = self.mock_value
            env[prefix + "_BASE_URL"] = gate.reasoning_guard.PROVIDERS[model].endpoints[-1]
        stack.enter_context(patch.dict(os.environ, env))
        stack.enter_context(patch.object(gate, "source_commit", return_value="a"*40))
        stack.enter_context(patch.object(gate, "history", sample_history))
        self.send = stack.enter_context(patch.object(tx, "post", side_effect=self.reply))
        self.requests = []

    def run_batch(self, count=10):
        return gate.stage(count, self.root, self.output)

    def reply(self, model, body, timeout):
        payload = tx.strict(body.decode())
        messages = payload["messages"]
        self.requests.append(payload)
        self.assertEqual(payload["model"], model)
        field = tx.PROVIDERS[model][2]
        if len(messages) == 2:
            self.assertEqual(payload[field], 32768)
            self.assertEqual(messages[0]["content"], gate.p0.methods(gate.p0.ROOT)["B0"])
            text = "Report with enough detail to exercise delivery. " * 95
        else:
            self.assertEqual(payload[field], 24576)
            self.assertEqual(len(messages), 3)
            job = decode_review(payload)
            language = "zh" if '"language":"zh"' in job["assignment"]["task"] else "en"
            self.assertEqual(job["route"], "standard")
            self.assertEqual("不等式" in job["instructions"], language == "zh")
            self.assertEqual("inequality" in job["instructions"], language == "en")
            text = "\ufeff```JSON\r\n" + tx.canonical(exit_response(job)) + "\r\n```"
        result = response(model, text)
        result["usage"]["completion_tokens_details"] = {"reasoning_tokens": 2}
        return 200, tx.canonical(result).encode()

    def test_twenty_units_real_workflow_resume_and_locked_b0(self):
        first = self.run_batch()
        self.assertEqual((first["completed_units"], self.send.call_count), (10, 20))
        self.assertFalse(self.output.exists())
        self.assertTrue(self.run_batch()["complete"])
        self.assertEqual(self.run_batch()["new_units"], 0)
        self.assertEqual(self.send.call_count, 40)
        result = tx.read(self.output)
        self.assertEqual(len(result["units"]), 20)
        self.assertTrue(all(u["fenced_json_recovered"] and u["exit_rounds"] == 1 for u in result["units"]))
        self.assertTrue(all(u["reasoning_tokens"] == 4 and u["total_tokens"] == 40 for u in result["units"]))
        self.assertEqual(result["metrics"]["overall"]["P1"]["cached_prompt_tokens"], 120)
        self.assertEqual(result["metrics"]["overall"]["P1"]["delivered"], 20)
        self.assertIsNone(result["metrics"]["overall"]["TPD_change"])
        self.assertEqual(result["metrics"]["overall"]["B0"]["known_tokens"], 390663)
        self.assertEqual(result["metrics"]["matched"]["B0"]["TPD"], 296740 / 14)
        self.assertAlmostEqual(result["metrics"]["matched"]["TPD_change"], 40 / (296740 / 14) - 1)
        self.assertEqual(result["budget"]["author"]["remaining"], 6_481_820 - 800)
        self.assertEqual(result["budget"]["judge"]["remaining"], 624273)
        self.assertTrue(result["passed"])
        self.assertEqual(len(result["long_horizon_rechecks"]), 3)
        for path in self.root.parent.rglob("*.json"):
            self.assertNotIn(self.mock_value, path.read_text())
        self.assertNotIn("Report with enough detail", self.output.read_text())
        self.assertNotIn(str(self.root), self.output.read_text())

    def test_hard_limit_before_dispatch_and_no_reset(self):
        self.assertEqual(gate.PHASE_LIMIT, 1_000_000)
        book = tx.Ledger(self.root, "fixed")
        book.rows["earlier"] = dict(tokens=940000, reserved=940000, billing="known", usage={"total_tokens": 940000})
        book.rows["unknown"] = dict(tokens=None, reserved=30000, billing="unknown_billing")
        with self.assertRaisesRegex(tx.Halt, "author_budget"):
            gate.guarded_call(book, tx.read(gate.p0.SUMMARY)["budget"], "sample", "next", tx.MODELS[0],
                              None, messages=gate.p0.chat("author", {}))
        self.send.assert_not_called()
        with patch.object(gate, "PHASE_LIMIT", 50000):
            def expensive(*args):
                code, raw = self.reply(*args)
                obj = tx.strict(raw.decode())
                obj["usage"].update(completion_tokens=29000, total_tokens=29013)
                return code, tx.canonical(obj).encode()
            self.send.side_effect = expensive
            with self.assertRaisesRegex(tx.Halt, "author_budget"):
                self.run_batch(1)
            self.assertEqual(self.send.call_count, 1)
            self.assertEqual(tx.read(self.root / "status.json")["budget"]["p1"]["remaining"], 20987)
            with self.assertRaisesRegex(tx.Halt, "previous_halt"):
                self.run_batch(1)
            self.assertEqual(self.send.call_count, 1)

    def test_one_revision_is_billed_and_rechecked(self):
        def issue_once(*args):
            status, raw = self.reply(*args)
            if len(self.requests) == 2:
                result = tx.strict(raw.decode())
                job = decode_review(self.requests[-1])
                value = exit_response(job)
                value.update(verdict="issues_found", findings=[dict(location="line 1", basis="quantity",
                             evidence_path=value["checks"][0]["path"], impact="changes the total")])
                result["choices"][0]["message"]["content"] = tx.canonical(value)
                raw = tx.canonical(result).encode()
            return status, raw
        self.send.side_effect = issue_once
        result = self.run_batch(1)
        self.assertEqual(result["budget"]["p1"]["known_tokens"], 80)
        self.assertEqual(tx.strict(self.requests[2]["messages"][1]["content"])["instruction"], gate.p0.REVISE)
        self.assertEqual(tx.read(self.root / "units/unit_0_0.json")["verdicts"], ["issues_found", "pass"])

    def test_http_400_immediate_stop(self):
        self.send.return_value = (400, b"{}")
        self.send.side_effect = None
        with self.assertRaisesRegex(tx.Halt, "bad_request"):
            self.run_batch()
        self.assertEqual(self.send.call_count, 1)
        status = tx.read(self.root / "status.json")
        self.assertEqual(status["budget"]["p1"]["unknown_billing"], 1)
        self.assertFalse(self.output.exists())

    def test_two_infra_failures_across_batches(self):
        self.send.side_effect = TimeoutError
        self.run_batch(1)
        with self.assertRaisesRegex(tx.Halt, "consecutive_infra_failures"):
            self.run_batch(2)
        self.assertEqual(self.send.call_count, 2)
        status = tx.read(self.root / "status.json")
        self.assertEqual(status["budget"]["p1"]["unknown_billing"], 2)
        self.assertGreater(status["budget"]["p1"]["reserved_or_used"], 65536)

    def test_model_failures_do_not_trip_infra_breaker(self):
        def truncated(model, body, timeout):
            result = response(model, "Partial response.")
            result["choices"][0]["finish_reason"] = "length"
            return 200, tx.canonical(result).encode()
        self.send.side_effect = truncated
        self.assertTrue(self.run_batch(20)["complete"])
        result = tx.read(self.output)
        self.assertFalse(any(result["gates"].values()))
        self.assertTrue(all(u["failure_reason"] == "truncated" for u in result["units"]))

    def test_interrupted_request_cannot_be_resent(self):
        self.send.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.run_batch()
        with self.assertRaisesRegex(tx.Halt, "interrupted"):
            self.run_batch()
        self.assertEqual(self.send.call_count, 1)

    def test_durable_receipt_recovery_and_tamper_block(self):
        with patch.object(gate, "review", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_batch(1)
        self.assertEqual(self.run_batch(1)["completed_units"], 1)
        self.assertEqual(self.send.call_count, 2)
        next((self.root / "calls").glob("*.json")).unlink()
        with self.assertRaisesRegex(tx.Halt, "lost_call"):
            self.run_batch(1)
        self.assertEqual(self.send.call_count, 2)

    def test_credential_tripwire_before_disk(self):
        self.send.side_effect = lambda m, *args: (200, tx.canonical(response(m, self.mock_value)).encode())
        with self.assertRaisesRegex(tx.Halt, "unsafe_response"):
            self.run_batch()
        for path in self.root.rglob("*.json"):
            self.assertNotIn(self.mock_value, path.read_text())


if __name__ == "__main__":
    unittest.main(verbosity=2)
