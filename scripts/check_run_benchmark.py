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
from unittest.mock import patch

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
                            lambda host, timeout: http.client.HTTPConnection(*self.api.server_address, timeout=timeout)))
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
            self.assertEqual(data[tx.PROVIDERS[tx.MODELS[i]][2]], 1)
            self.assertEqual(self.book.rows[f"probe_{i}"]["cached_tokens"], 3)
        run.probes(tx.Ledger(self.root, "fixed"), True)
        self.assertEqual(len(self.api.requests), 5)
        with self.assertRaises(tx.Halt):
            tx.Ledger(self.root, "changed")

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

    def test_secret_tripwire(self):
        for s in (*tx.MARKERS, self.api.fake, "OPENAI" + "_API_KEY"):
            with self.assertRaises(tx.Halt):
                tx.save(self.root / "bad.json", {"nested": [s]})
        self.api.handler = lambda d: (200, response(d["model"], self.api.fake))
        with self.assertRaisesRegex(tx.Halt, "unsafe_response"):
            self.call()
        self.assertNotIn("response", self.book.rows["sample"])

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

