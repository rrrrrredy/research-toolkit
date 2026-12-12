#!/usr/bin/env python3
"""Offline controls. All transport is bound to a local scripted server."""
import contextlib
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

import benchmark_metrics as metrics
import benchmark_transport as tx
import run_benchmark as run
import run_dsh_evals as dsh


def response(model, text):
    return dict(model=model, choices=[dict(message=dict(content=text, reasoning_content="private mock"),
                                           finish_reason="stop")],
                usage=dict(prompt_tokens=13, completion_tokens=7, total_tokens=20, prompt_tokens_details={"cached_tokens": 3}))


def exit_response(job):
    return dict(input_version=job["input_version"], assignment_version=job["assignment_version"], verdict="pass",
                basis="Recomputed from the record", coverage={}, requirements={}, findings=[],
                checks=[dict(path=next(iter(job["assignment"]["sources"])), location="line 1", basis="checked")])


def clean_tie():
    return dict(defects={"A": [], "B": []}, comparisons={k: dict(rating="tie", reason="same")
                for k in run.v4.DIMENSIONS}, preference="tie", decisive_reason="same", condition_clues=[])


class LocalAPI(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = tx.strict(self.rfile.read(int(self.headers["Content-Length"])))
        model = data["model"]
        self.server.requests.append(data)
        if self.headers.get("Authorization") != "Bearer " + self.server.fake:
            self.send_error(401)
            return
        status, obj = self.server.handler(data)
        body = tx.canonical(obj).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Controls(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.api = HTTPServer(("127.0.0.1", 0), LocalAPI)
        self.api.requests = []
        self.api.fake = "simulated-secret-42719"
        self.api.handler = lambda data: (200, response(data["model"], "OK"))
        thread = threading.Thread(target=self.api.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
        thread.start()
        stack.callback(self.api.server_close)
        stack.callback(thread.join)
        stack.callback(self.api.shutdown)
        env = {"HTTPS_PROXY": "http://127.0.0.1:1"}
        for prefix, host, _ in tx.PROVIDERS.values():
            env[prefix + "_API_KEY"] = self.api.fake
            env[prefix + "_BASE_URL"] = "https://" + host + "/v1"
        stack.enter_context(patch.dict(os.environ, env))
        stack.enter_context(patch.object(http.client, "HTTPSConnection",
                            lambda host, timeout, context: http.client.HTTPConnection(*self.api.server_address, timeout=timeout)))
        self.book = tx.Ledger(self.root, "fixed")

    def tearDown(self):
        for path in self.root.rglob("*"):
            if path.is_file():
                tx.guard(path.read_bytes().decode("utf-8"))

    def call(self, **kw):
        return self.book.call("sample", tx.MODELS[0], [], 5, **kw)

    def test_probe_identity_and_no_replay(self):
        run.probes(self.book, True)
        self.assertEqual(len(self.api.requests), 5)
        for i, data in enumerate(self.api.requests):
            self.assertEqual(data[tx.PROVIDERS[tx.MODELS[i]][2]], 16)
            self.assertEqual(self.book.rows[f"probe_{i}"]["cached_tokens"], 3)
        run.probes(tx.Ledger(self.root, "fixed"), True)
        self.assertEqual(len(self.api.requests), 5)
        with self.assertRaises(tx.Halt):
            tx.Ledger(self.root, "changed")

    def test_v2_diagnostics_and_headers(self):
        message = "Minimum completion limit exceeded. " * 12
        error = dict(type="invalid_request_error", param="max_completion_tokens", code="too_small", message=message)
        self.api.handler = lambda d: (400, {"error": error})
        row = self.call()
        self.assertEqual(row["http"], 400)
        for key in error:
            self.assertEqual(row["provider_"+key], error[key][:240])
        for unsafe in (self.api.fake, "Authorization: Bearer private-value", "X-Token: private-value",
                       "Token " + "sk-" + "abcdef", "HTTP headers: " + "ak_" + "xyz",
                       "x"*248 + self.api.fake):
            raw = tx.canonical({"error": dict(error, message=unsafe)}).encode()
            parsed = tx.parse_reply(400, raw, tx.MODELS[-1], True)
            self.assertEqual(parsed["provider_message"], "[redacted]")
            self.assertNotIn("response", parsed)
            tx.guard(tx.canonical(parsed))

    def test_identity_and_tls(self):
        for model in tx.MODELS:
            actual = model + "-2026-12-01"
            parsed = tx.parse_reply(200, tx.canonical(response(actual, "ok")).encode(), model, True)
            self.assertEqual(parsed["actual_model"], actual)
            self.assertEqual(parsed.get("error"), None if model == tx.MODELS[-1] else "model_mismatch")
        self.assertFalse(tx.model_matches(tx.MODELS[-1], "gpt-6.2-astra2"))
        self.assertFalse(tx.model_matches(tx.MODELS[-1], None))
        for roots, available in ((0, True), (1, True), (0, False)):
            ctx = MagicMock()
            ctx.cert_store_stats.return_value = {"x509_ca": roots}
            with patch.object(tx.ssl, "create_default_context", return_value=ctx), patch.object(
                    Path, "is_file", return_value=available):
                self.assertIs(tx.tls_context(), ctx)
            if not roots and available:
                ctx.load_verify_locations.assert_called_once_with(cafile="/etc/ssl/cert.pem")
            else:
                ctx.load_verify_locations.assert_not_called()
        real = tx.tls_context()
        self.assertTrue(real.check_hostname)
        self.assertEqual(real.verify_mode, tx.ssl.CERT_REQUIRED)

    def test_continue_prior_probes_only_once(self):
        self.assertEqual(run.CAPS, {"probe":16, "author":32768, "exit":24576, "judge":16384})
        self.assertEqual(run.REPLAY_JUDGE_CAP, 8192)
        for i, model in enumerate(tx.MODELS[:-1]):
            self.book.call(f"probe_{i}", model, [{"role":"user","content":"1"}], 1, probe=True)
        self.api.handler = lambda d: (400, {"error":{"type":"invalid_request_error","message":"limit too small"}})
        self.book.call("probe_4", tx.MODELS[-1], [{"role":"user","content":"1"}], 1, probe=True)
        old = self.book.summary()["judge"]["reserved_or_used"]
        self.api.requests.clear()
        self.api.handler = lambda d: (200, response(d["model"] + "-2026-12-01", "ok"))
        new = tx.Ledger(self.root/"v2", "v2", previous=self.book)
        with patch.dict(tx.LIMITS, {"judge": old+1}), self.assertRaisesRegex(tx.Halt, "judge_budget"):
            run.probes(new, True)
        self.assertFalse(self.api.requests)
        run.probes(new, True)
        resumed = tx.Ledger(self.root/"v2", "v2", previous=self.book)
        run.probes(resumed, False)
        self.assertEqual([d["model"] for d in self.api.requests], [tx.MODELS[-1]])
        self.assertEqual(self.api.requests[0]["max_completion_tokens"], 16)
        self.assertEqual(resumed.summary()["judge"]["reserved_or_used"], old+20)
        self.assertEqual([p["reused"] for p in run.probe_table(resumed)], [True]*4+[False])
        self.assertEqual(run.probe_table(resumed)[4]["actual_model"], tx.MODELS[-1]+"-2026-12-01")
        self.assertEqual(self.book.rows["probe_4"]["http"], 400)

    def test_failed_probe_and_stage_gates(self):
        with self.assertRaisesRegex(tx.Halt, "probe_required"):
            run.probes(self.book, False)
        self.api.handler = lambda d: (200, response("wrong", "X"))
        with self.assertRaisesRegex(tx.Halt, "model_mismatch"):
            run.probes(self.book, True)
        self.assertEqual(len(self.api.requests), 1)
        for code in (401, 403, 404):
            book = tx.Ledger(self.root / str(code), "p")
            self.api.handler = lambda d: (code, {"error": {"code": "rejected"}})
            with self.assertRaisesRegex(tx.Halt, tx.HTTP_ERRORS[code]):
                run.probes(book, True)
            self.assertEqual(len(book.rows), 1)
        with self.assertRaisesRegex(tx.Halt, "calibration_required"):
            run.calibrate(self.book, False)

    def test_frozen_replay_never_dispatches_or_resets_billing(self):
        for i, model in enumerate(tx.MODELS[:-1]):
            self.book.call(f"probe_{i}", model, [{"role":"user", "content":"1"}], 1, probe=True)
        v2 = tx.Ledger(self.root / "v2", run.REPLAY_PROTOCOL, previous=self.book)
        run.probes(v2, True)
        self.assertEqual(len(self.api.requests), 5)
        self.api.requests.clear()
        controls = run.v4.controls(*run.v4.verify_pack())
        self.api.handler = lambda d: (200, response(d["model"], tx.canonical(
            controls[tx.sha(d["messages"][1]["content"])])))
        with patch.dict(run.CAPS, judge=8192):
            run.calibrate(v2, True)
        self.assertEqual(len(self.api.requests), 72)
        self.api.handler = lambda d: (200, response(d["model"], "old"))
        v3 = tx.Ledger(self.root / "v3", run.V3_PROTOCOL, previous=v2)
        unit = "unit_0_0_0"
        v3.call(unit+"_0_write", tx.MODELS[0], [], 16384, unit=unit, until=time.time()+5)
        v4 = tx.Ledger(self.root / "v4", run.V4_PROTOCOL, previous=v3)
        v5 = tx.Ledger(self.root / "v5", run.V5_PROTOCOL, previous=v4)
        current = tx.Ledger(self.root / "v6", "new", previous=v5)
        with patch.object(tx, "post") as send:
            run.probes(current, True, offline=True)
            self.assertEqual([r["reused"] for r in run.probe_table(current)], [True]*5)
            self.assertTrue(run.calibrate(current, True)["qualified"])
            self.assertEqual(current.summary(), v3.summary())
            self.assertEqual(current.summary()["judge"]["known_tokens"], (5+72)*20)
            self.assertEqual(current.summary()["author"]["known_tokens"], 20)
            self.assertFalse(current.unit(unit))
            self.assertEqual(current.rows, {})
            self.assertTrue((current.root / "calibration-audit.json").is_file())
            name = next(k for k in v2.rows if k.startswith("cal_"))
            v2.rows[name]["request_sha256"] = "changed"
            with self.assertRaisesRegex(tx.Halt, "request_drift"):
                run.calibrate(current, False)
            del v2.rows[name]
            with self.assertRaisesRegex(tx.Halt, "calibration_required"):
                run.calibrate(current, True)
            del v2.rows["probe_4"]
            with self.assertRaisesRegex(tx.Halt, "probe_required"):
                run.probes(current, True)
            send.assert_not_called()
        self.api.handler = lambda d: (200, response(d["model"], "fresh"))
        row = current.call(unit+"_0_write", tx.MODELS[0], [], run.CAPS["author"], unit=unit, until=time.time()+5)
        self.assertEqual((tx.content(row), len(current.unit(unit)), len(current.pool("author"))), ("fresh", 1, 2))

    def baseline(self):
        with run.archive() as src:
            return run.baseline(self.book, src, {"domestic_judge": tx.MODELS[0]}, self.root/"summary.json")

    def test_truncated_known_billing_counts_against_delivery(self):
        def truncate(data):
            reply = response(data["model"], "")
            reply["choices"][0]["finish_reason"] = "length"
            return 200, reply
        self.api.handler = truncate
        report = self.baseline()
        self.assertEqual(len(self.api.requests), 60)
        self.assertEqual(report["budget"]["author"]["unknown_billing"], 0)
        for method in metrics.METHODS:
            row = report["metrics"]["overall"][method]
            self.assertEqual((row["DCR"], row["failure_types"]), (0, {"truncated":20}))

    def test_infra_breaker_and_bad_request(self):
        self.api.handler = lambda d: (503, {"error": {}})
        with run.archive() as src, self.assertRaises(run.Paused):
            run.baseline(self.book, src, {}, self.root/"summary.json", max_new_units=2)
        self.assertEqual(len(self.api.requests), 2)
        with self.assertRaisesRegex(tx.Halt, "consecutive_infra_failures"):
            self.baseline()
        self.assertEqual(len(self.api.requests), 3)
        self.assertEqual(self.book.summary()["author"]["unknown_billing"], 3)
        self.book = tx.Ledger(self.root/"bad", "fixed")
        self.api.handler = lambda d: (400, {"error": {}})
        with self.assertRaisesRegex(tx.Halt, "bad_request"):
            self.baseline()
        self.assertEqual(len(self.api.requests), 4)

    def test_judge_breakers_and_timeout(self):
        ok = dict(delivered=True, error=None, case="case", method="Native", report="text", fatal=[])
        with patch.object(run, "author", return_value=ok), patch.object(tx, "post") as send:
            send.return_value = (200, tx.canonical(response(tx.MODELS[-1], "invalid")).encode())
            with run.archive() as src, self.assertRaises(run.Paused):
                run.baseline(self.book, src, {}, self.root/"summary.json", max_new_pairs=1)
            self.assertEqual(send.call_count, 2)
            with self.assertRaisesRegex(tx.Halt, "consecutive_judge_failures"):
                self.baseline()
            self.assertEqual(send.call_count, 4)
            for call in send.call_args_list:
                self.assertEqual(call.args[2], 360)
                self.assertEqual(tx.strict(call.args[1])["max_completion_tokens"], 16384)
            self.book = tx.Ledger(self.root/"bad", "fixed")
            send.return_value = (400, b'{"error":{}}')
            with self.assertRaisesRegex(tx.Halt, "bad_request"):
                self.baseline()
            self.assertEqual(send.call_count, 5)

    def test_secret_tripwire(self):
        for word in ("task-continuity.md", "task-relative", "high-risk-order", "risk-adjusted",
                     "peak_load", "break_even", "sk-learn"):
            self.assertEqual(tx.guard(word), word)
            raw = tx.canonical(response(tx.MODELS[0], word)).encode()
            self.assertEqual(tx.content(tx.parse_reply(200, raw, tx.MODELS[0], False)), word)
        samples = [(prefix+"a1"*9, "secret_marker") for prefix in ("sk-", "sk-proj-", "sk-ms-", "sk-ant-", "ak_")]
        samples.extend((s, "credential_detected") for s in (
            self.api.fake, self.api.fake[:10], self.api.fake[-10:], "OPENAI" + "_API_KEY"))
        for i, (s, reason) in enumerate(samples):
            with self.assertRaisesRegex(tx.Halt, reason):
                tx.save(self.root / "bad.json", {"nested": [s]})
            self.api.handler = lambda d: (200, response(d["model"], s))
            ledger = tx.Ledger(self.root/str(i), "fixed")
            with self.assertRaisesRegex(tx.Halt, "unsafe_response"):
                ledger.call("sample", tx.MODELS[0], [], 20)
            row = tx.read(ledger.root/"calls/sample.json")
            self.assertNotIn("response", row)
            self.assertNotIn(s, tx.canonical(row))
            self.assertEqual((row["guard_reason"], row["billing"], row["tokens"], row["usage"]["total_tokens"],
                              row["actual_model"], row["finish"]), (reason, "known", 20, 20, tx.MODELS[0], "stop"))
            with self.assertRaisesRegex(tx.Halt, "unsafe_response"):
                ledger.call("sample", tx.MODELS[0], [], 20)
        self.assertEqual(len(self.api.requests), len(samples))

    def test_unsafe_metadata_cannot_enter_ledger(self):
        for field in ("model", "finish_reason", "usage"):
            reply = response(tx.MODELS[0], "text")
            if field == "usage":
                reply["usage"]["extra"] = self.api.fake
            elif field == "model":
                reply["model"] = self.api.fake
            else:
                reply["choices"][0]["finish_reason"] = self.api.fake
            row = tx.parse_reply(200, tx.canonical(reply).encode(), tx.MODELS[0], False)
            self.assertEqual((row["error"], row["guard_reason"], row["tokens"]),
                             ("unsafe_response", "credential_detected", 20))
            tx.guard(tx.canonical(row))
            self.assertNotIn("response", row)

    def test_reuse_all_frozen_units_and_resume_unfinished(self):
        v2 = tx.Ledger(self.root/"v2", run.REPLAY_PROTOCOL, previous=self.book)
        v3 = tx.Ledger(self.root/"v3", run.V3_PROTOCOL, previous=v2)
        old = tx.Ledger(self.root/"v4", run.V4_PROTOCOL, previous=v3)
        v5 = tx.Ledger(self.root/"v5", run.V5_PROTOCOL, previous=old)
        current = tx.Ledger(self.root/"v6", "v6", previous=v5)
        (case, packet), *_ = run.inputs()
        self.api.handler = lambda data: (200, response(data["model"], "Report on evidence. "*75))
        with run.archive() as src:
            prompts = run.methods(src)
            args = [(src, "unit_ok", tx.MODELS[0], "Native", case, packet, prompts["Native"]),
                    (src, "unit_bad", tx.MODELS[0], "B0", case, packet, prompts["B0"])]
            original = [run.author(old, *a) for a in args]
            self.assertTrue(original[0]["delivered"])
            self.assertEqual(original[1]["error"], "invalid_exit")
            old.unit_hashes = {p.stem: tx.read(p)["record_sha256"] for p in (old.root/"units").glob("*.json")}
            args.append((src, "unit_v5", tx.MODELS[0], "Google Method", case, packet, prompts["Google Method"]))
            original.append(run.author(v5, *args[-1]))
            v5.unit_hashes = {p.stem: tx.read(p)["record_sha256"] for p in (v5.root/"units").glob("*.json")}
            with patch.object(tx, "post", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
                v5.call("open_0_write", tx.MODELS[0], [], 32768, unit="open", until=time.time()+5)
            before = current.summary()
            self.assertEqual(before["author"]["unknown_billing"], 1)
            with patch.object(tx, "post") as send:
                self.assertEqual(original, [run.author(current, *a) for a in args])
                self.assertEqual(before, current.summary())
                self.assertEqual(current.rows, {})
                for a in args:
                    with self.assertRaisesRegex(tx.Halt, "request_drift"):
                        run.author(current, *a[:-1], "different")
                with patch.dict(v5.unit_hashes, unit_ok=old.unit_hashes["unit_ok"]):
                    with self.assertRaisesRegex(tx.Halt, "duplicate_unit"):
                        run.author(current, *args[0])
                old.rows["unit_bad_0_exit"]["output_limit"] -= 1
                with self.assertRaisesRegex(tx.Halt, "request_drift"):
                    run.author(current, *args[1])
                send.assert_not_called()
            self.api.handler = lambda d: (200, response(d["model"], "Fresh report. "*100))
            result = run.author(current, src, "open", *args[0][2:])
            self.assertTrue(result["delivered"])
            self.assertEqual(current.summary()["author"]["known_tokens"], before["author"]["known_tokens"]+20)
            self.assertEqual(current.summary()["author"]["unknown_billing"], 1)

    def test_batch_cli_matches_continuous_run(self):
        stage = run.stage
        calibration = {"domestic_judge": tx.MODELS[0], "qualified": True}
        clock = SimpleNamespace(time=lambda: 100, monotonic=lambda: 100)

        def mock_post(model, body, timeout):
            system, message = tx.strict(body)["messages"]
            prompt = system["content"]
            if prompt == run.JUDGE:
                vote = clean_tie()
                packet = tx.strict(message["content"])
                source = packet["sources"][0]
                for side, text in packet["reports"].items():
                    if "B0 finding" in text:
                        vote["defects"][side].append(dict(severity="fatal", excerpt="B0 finding", reason="test",
                            source_evidence=source["id"]+": "+source["text"][:20]))
                answer = tx.canonical(vote)
            elif prompt == run.EXIT:
                answer = "pass"
            else:
                marker = "B0 finding" if "Use standard route." in prompt else "Direct"
                answer = marker + " Report with enough detail for the reader."*110
            return 200, tx.canonical(response(model, answer)).encode()

        def execute(name, *args):
            root = self.root/name
            dest = root/"summary.json"
            tx.save(root/"calibration.json", calibration)
            with patch.object(run, "stage", side_effect=lambda mode, **kw: stage(mode, root, dest, **kw)), \
                    patch.object(run.sys, "argv", ["run_benchmark.py", "--mode", "baseline", *args]), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(run.main(), 0)
            status = tx.read(root/"status.json")
            self.assertNotIn("halt", status)
            self.assertEqual(status["complete"], dest.exists())
            self.assertFalse(any(tx.read(p)["error"] == "interrupted" for p in (root/"calls").glob("*.json")))
            return status

        with patch.object(run, "probes"), patch.object(run, "calibrate", return_value=calibration), \
                patch.object(run, "time", clock), patch.object(tx, "time", clock), \
                patch.object(tx, "post", side_effect=mock_post) as send, \
                patch.object(run, "archived_exit", return_value={"assignment_version":"v", "completed":True}):
            self.assertTrue(execute("once")["complete"])
            count = send.call_count
            self.assertEqual(count, 160)
            send.reset_mock()
            for u, p, completed, paired in [(0,0,0,0), (7,0,7,0), (53,0,60,0), (0,3,60,3), (0,4,60,7)]:
                status = execute("batch", "--max-new-units", str(u), "--max-new-pairs", str(p))
                self.assertTrue(status["paused"])
                self.assertFalse(status["complete"])
                self.assertEqual((status["completed_units"], status["completed_pairs"]), (completed, paired))
                self.assertEqual(status["budget"]["judge"]["attempts"], paired*2)
            self.assertTrue(execute("batch", "--max-new-pairs", "33")["complete"])
            self.assertEqual(send.call_count, count)
            for name in ("summary.json", "pairs.json"):
                self.assertEqual(tx.read(self.root/"batch"/name), tx.read(self.root/"once"/name))
            metrics_by_method = tx.read(self.root/"batch/summary.json")["metrics"]["overall"]
            self.assertEqual(metrics_by_method["B0"]["NDER_fatal_planned"], 1)
            self.assertEqual(metrics_by_method["Native"]["NDER_fatal_planned"], 0)

    def test_unknown_billing_and_crash(self):
        self.api.handler = lambda d: (503, {"error": {"code": "unavailable"}})
        row = self.call()
        self.assertEqual((row["billing"], tx.charge(row)), ("unknown_billing", row["reserved"]))
        self.assertIsNone(row["tokens"])
        for exc in (TimeoutError(), ConnectionResetError()):
            with patch.object(tx, "post", side_effect=exc):
                r = self.book.call(type(exc).__name__, tx.MODELS[0], [], 5)
                self.assertEqual(tx.charge(r), r["reserved"])
        with patch.object(tx, "post", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.book.call("lost", tx.MODELS[0], [], 5)
        resumed = tx.Ledger(self.root, "fixed")
        with self.assertRaisesRegex(tx.Halt, "interrupted"):
            resumed.call("lost", tx.MODELS[0], [], 5)
        self.assertEqual(len(self.api.requests), 1)
        self.assertEqual(resumed.summary()["judge"]["unknown_billing"], 4)

    def test_limits_before_dispatch(self):
        for limit in ("unit_tokens", "unit_steps", "author", "judge"):
            with patch.dict(tx.LIMITS, {limit: 0}), self.assertRaises(tx.UnitLimit if "unit" in limit else tx.Halt):
                self.call(unit=None if limit == "judge" else "u", until=time.time()+1)
        with self.assertRaisesRegex(tx.UnitLimit, "timeout"):
            self.call(unit="u", until=time.time()-1)
        self.assertFalse(self.api.requests)
        self.api.handler = lambda d: (200, dict(response(d["model"], "x"), usage={}))
        self.assertEqual(self.call()["billing"], "unknown_billing")
        with patch.dict(tx.LIMITS, {"judge": self.book.summary()["judge"]["reserved_or_used"]}):
            with self.assertRaises(tx.Halt):
                self.book.call("new", tx.MODELS[0], [], 2)

    def test_cpri_and_itt(self):
        native = dict(DCR=1, APS=1, NDER_fatal_planned=0, TPD=100, P50_sec=10)
        self.assertEqual(metrics.cpri(native, native)["CPRI"], 1)
        self.assertEqual(metrics.cpri(dict(native, TPD=None), native)["CPRI"], 0)
        self.assertEqual(metrics.cpri(dict(native, DCR=0), native)["CPRI"], 0)
        self.assertIsNone(metrics.cpri(native, dict(native, P50_sec=0))["CPRI"])
        self.assertEqual(metrics.cpri(dict(native, TPD=float("nan")), native)["CPRI"], 0)
        self.assertEqual(metrics.cpri(dict(native, TPD=1, P50_sec=.1), native)["CPRI"], 4)
        outcomes = [metrics.comparison(*v) for v in [(True, True, "A", "B"), (True, True, "tie", "tie"),
                    (False, True, None, None), (True, True, "B", "B"), (True, True, "unresolved", "B")]]
        scores = metrics.pair_metrics(outcomes)
        self.assertEqual((scores["OSWR_ITT"], scores["SCR"], scores["unresolved_rate"]), (.3, .4, .2))

    def test_anchor_truth_and_inversion(self):
        (q, _), (m, _), _, (source, _) = run.inputs()
        table = [" | ".join(q["required_table_headers"])]
        for name, phase, cap, amount, diff, margin, eligible in q["anchor_truth"]["rows"]:
            table.append(f"{name}|{phase}|{cap}|{amount}|{diff:+}|{margin:+}|{eligible}")
        text = "\n".join(table) + "\nToday choose Lark. Signed: select Shoal. QH01 QH02 QH03"
        self.assertEqual(metrics.assess(q, text, True)["APS"], 1)
        self.assertTrue(metrics.assess(q, text.replace("-2500", "+2500"), True)["fatal"])
        self.assertFalse(metrics.assess(source, "a"*800 + source["source_instruction_markers"][0], True)["delivered"])
        lines = ["|".join(m["required_table_headers"])]
        for site, period, total, missed, rate, complete in m["anchor_truth"]["rows"]:
            lines.append(f"{site}|{period}|{total}|{missed}|{rate}%|{complete}%")
        lines += ["东站 +2.00个百分点 -2.00个百分点 +20.00%", "西站 +1.00个百分点 -1.00个百分点 +50.00%",
                  "合并 -3.60个百分点 +3.60个百分点 -42.86%", "上期权重重算10.20%，不能取消复检，无法归因。 MP01 MP02 MP03"]
        self.assertEqual(metrics.assess(m, "\n".join(lines), True)["APS"], 1)
        self.assertTrue(metrics.assess(m, "\n".join(lines).replace("8.4%|91.6%", "91.6%|8.4%"), True)["fatal"])

    def test_constant_tie_rejected(self):
        self.api.handler = lambda d: (200, response(d["model"], tx.canonical(clean_tie())))
        with self.assertRaisesRegex(tx.Halt, "calibration_failed"):
            run.calibrate(self.book, True)
        scores = tx.read(self.root / "calibration.json")["scores"]
        self.assertEqual(len(scores), 3)
        self.assertTrue(all(x["SCR"] == 1 and not x["qualified"] and x["defect_detection_rate"] == 0
                            for x in scores.values()))

    def test_archive_and_end_to_end(self):
        with run.archive() as src:
            self.assertNotEqual(src, run.ROOT)
            self.assertEqual((src/"scripts/standard_review.py").read_bytes(),
                             run.git("show", run.B0 + ":scripts/standard_review.py"))
            self.assertNotEqual((src/"scripts/standard_review.py").read_bytes(),
                                (run.ROOT/"scripts/standard_review.py").read_bytes())
            self.assertEqual(run.protocol(src), tx.read(run.PROTOCOL))
        controls = run.v4.controls(*run.v4.verify_pack())
        def handler(data):
            messages, model = data["messages"], data["model"]
            text = "1"
            if len(messages) > 1:
                system = messages[0]["content"]
                packet = tx.strict(messages[1]["content"])
                if system == run.JUDGE:
                    digest = tx.sha(tx.canonical(packet))
                    if digest in controls:
                        text = tx.canonical(clean_tie() if model == tx.MODELS[0] else controls[digest])
                    else:
                        if set(packet) != {"brief", "sources", "reports", "rubric"}:
                            raise AssertionError
                        text = tx.canonical(clean_tie())
                elif system == run.EXIT:
                    text = tx.canonical(exit_response(packet))
                else:
                    text = "Report with enough detail to exercise delivery. " * 95
            return 200, response(model, text)
        self.api.handler = handler
        dest = self.root/"summary.json"
        for mode in ("probe", "calibrate", "baseline", "baseline"):
            self.assertTrue(run.stage(mode, self.root, dest)["complete"])
        result = tx.read(dest)
        self.assertEqual(result["calibration"]["domestic_judge"], tx.MODELS[1])
        self.assertEqual(result["calibration"]["shared_preference_disagreement"], 0)
        self.assertEqual(result["budget"]["author"]["attempts"], 80)
        self.assertEqual(result["budget"]["judge"]["attempts"], 5+108+80)
        self.assertEqual(len(self.api.requests), 5+108+80+80)
        self.assertEqual(len(list((self.root / "units").glob("*.json"))), 60)
        self.assertEqual(result["metrics"]["overall"]["B0"]["delivered"], 20)
        self.assertTrue(all(p["judge"] != p["model"] for p in tx.read(self.root/"pairs.json")))

    def test_dsh_timeout_and_elapsed(self):
        args = SimpleNamespace(case="mock", dsh_command_json=None, package=None, output_dir=str(self.root / "live"),
                               timeout=17, allow_review=False)
        with contextlib.ExitStack() as stack:
            for name, value in (("validate_adapter", {"status":"pass"}), ("select_case", ({}, {})),
                                ("create_skeletons", None),
                                ("stage_case_inputs", None), ("command_version", {}),
                                ("parse_command_json", ["local"]), ("evaluate_case",
                                dict(conformance_status="pass", conformance_score=1, max_conformance_score=1))):
                stack.enter_context(patch.object(dsh, name, return_value=value))
            stack.enter_context(patch.object(dsh, "stage_skill", side_effect=lambda workspace: workspace/"skill"))
            runner = stack.enter_context(patch.object(dsh, "run_process",
                          return_value=subprocess.CompletedProcess([], 0, "out", "err")))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            self.assertEqual(dsh.run_live(args), 0)
            self.assertEqual(runner.call_args.kwargs["timeout"], 17)
            self.assertGreaterEqual(tx.read(self.root / "live/dsh-live-eval.json")["runtime"]["elapsedSeconds"], 0)
            args.output_dir = str(self.root / "smoke")
            self.assertEqual(dsh.run_smoke(args), 1)
            self.assertEqual(runner.call_args.kwargs["timeout"], 17)


if __name__ == "__main__":
    unittest.main(verbosity=2)
