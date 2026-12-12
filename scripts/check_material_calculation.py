"""Offline decimal, authorization, ledger and source-linked calculation controls."""
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from calc_ledger import LEDGER, record_calculation, verify_calc_ledger
from material_calculation import calculate_expression, calculate_in_context
import reasoning_guard

ROOT = Path(__file__).resolve().parents[1]
TRUTH = ROOT / "evals/contract_fixtures/calc_truth/microdrama_calc_truth.json"


class Calculations(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.path = self.root / LEDGER

    def test_decimal_functions_and_operators(self):
        for expr, value in {
            "0.1 + 0.2": "0.3", "1.0000000000000000001 - 1": "0.0000000000000000001",
            "-0.0": "0", "+10 * 2 / 4": "5", "7//2": "3", "-7//2": "-4", "-7%2": "1",
            "abs(-2)": "2", "min([3,2,1])": "1", "max((2,4))": "4", "min(2,3)": "2",
            "sum([1,2,3])": "6", "sum(())": "0", "round(2.5)": "3", "round(-1.005,2)": "-1.01",
            "round(125,-1)": "130", "sqrt(2.25)": "1.5", "pow(2,-3)": "0.125", "2**3": "8",
            "ln(1)": "0", "round(exp(1), 12)": "2.718281828459", "10**100": "1" + "0"*100,
        }.items():
            with self.subTest(expr=expr):
                result = calculate_expression(expr)
                self.assertEqual(result, dict(ok=True, mode="expr", expression=expr, value=value,
                                              numeric=float(value), variables={}, ref=None))
                self.assertTrue(math.isfinite(result["numeric"]))
        self.assertEqual(calculate_expression("1/3", precision=6)["value"], "0.333333")
        self.assertEqual(calculate_expression("余额 + 0.2", {"余额": 0.1})["value"], "0.3")

    def test_rejected_trees_and_bounds(self):
        bad = [
            "__import__('os')", "(1).__class__.__mro__", "open('no-file')", "(lambda: 1)()",
            "[i for i in (1,2)]", "sum(i for i in [1])", "(x := 1)", "f'{1}'", "1<2", "[1][0]",
            "x.real", "True + 1", "'1'", "b'1'", "None", "1j", "[1]", "(1,2)", "abs([1])",
            "min(*[1,2])", "sum([[1]])", "pow(1,2,3)", "round(1,ndigits=1)", "round(1,1.5)",
            "round(1,13)", "round(1,-13)", "9**9**9", "10**1000", "pow(10,10000)", "2**-101",
            "(10**100)**100", "0**-1", "1/0", "1%0", "1//0", "sqrt(-1)", "ln(0)", "exp(10000)",
            "1e309", "1e-99999", "1e300*1e300", "NaN", "Infinity", "missing",
            "("*17 + "1" + ")"*17, "-"*18 + "1", "sum([" + "1,"*124 + "])", "1"*2049,
        ]
        for expr in bad:
            with self.subTest(expr=expr):
                result = calculate_expression(expr)
                self.assertEqual(set(result), {"ok", "error"})
                self.assertFalse(result["ok"])
        for variables in ({"open": 1}, {"__x": 1}, {"a__b": 1}, {"x": True}, {"x": "1"},
                          {"x": math.nan}, {"x": math.inf}, {"x": -math.inf}, {f"x{i}": i for i in range(65)}):
            self.assertFalse(calculate_expression("1", variables)["ok"])
            self.assertFalse(calculate_in_context({}, "1", mode="expr", variables=variables, root=self.root)["ok"])
        self.assertFalse(self.path.exists())
        for expr in ("1**101", "pow(1,-101)", "1**abs(-101)", "round(1,-12.1)", "1**100.0000000000000000000000000001"):
            self.assertFalse(calculate_expression(expr, precision=1)["ok"])
        self.assertFalse(calculate_expression("1", precision=10**9)["ok"])
        self.assertTrue(calculate_expression("1" + " "*2047, {f"x{i}": i for i in range(64)})["ok"])
        print(f"PASS: {len(bad)} invalid expressions and 9 invalid variable maps rejected.")

    def cli(self, request, *, file=False, expected=0, record=False):
        cmd = [sys.executable, "-B", "-S", str(ROOT / "scripts/material_calculation.py")]
        data = json.dumps(request).encode("utf-8-sig")
        if file:
            path = self.root / "request.json"
            path.write_bytes(data)
            cmd.extend(["--request", str(path)])
            data = b""
        if record:
            cmd.extend(["--task-root", str(self.root)])
        p = subprocess.run(cmd, input=data, capture_output=True, timeout=15, cwd=self.root)
        self.assertEqual((p.returncode, p.stderr), (expected, b""), p.stdout)
        return json.loads(p.stdout)

    def test_cli_sql_and_expr(self):
        ctx = {"assignment": {"sources": {"a.csv": "cost\n2\n3\n"}, "source_files": {"x": "binary"}}}
        req = dict(context=ctx, query="SELECT SUM(cost) AS cost FROM data", ref="a.csv")
        original = {"ok": True, "columns": ["cost"], "rows": [[5]]}
        self.assertEqual(self.cli(req), original)
        self.assertEqual(self.cli(dict(req, mode="sql"), file=True), original)
        failed = self.cli(dict(req, query="DELETE FROM data"), expected=1)
        self.assertEqual(failed["tables"], {"document": ["text"], "data": ["cost"]})
        self.assertEqual(failed["allowed_refs"], ["a.csv"])
        self.assertFalse(self.cli(dict(req, ref="x"), expected=1)["ok"])
        self.assertFalse(self.path.exists())
        self.assertEqual(self.cli(dict(mode="expr", query="1+2"))["value"], "3")
        expr = dict(req, mode="expr", query="limit_cost - cost", variables={"limit_cost": 6, "cost": 5})
        (self.root / "a.csv").write_bytes(b"cost\n2\n3\n")
        result = self.cli(expr, file=True, record=True)
        self.assertEqual((result["value"], result["ref"]), ("1", "a.csv"))
        self.assertEqual(verify_calc_ledger(self.root)["fresh"], 1)
        for change in (dict(ref="x"), dict(ref="../a.csv"), dict(root=str(self.root)), dict(query="1/0")):
            self.assertEqual(set(self.cli({**expr, **change}, expected=1)), {"ok", "error"})

    def test_ledger_identity_conflict_and_staleness(self):
        self.assertEqual(verify_calc_ledger(self.root), dict(ok=True, total=0, fresh=0, stale=0, errors=[]))
        self.assertEqual(list(self.root.iterdir()), [])
        content = '{"a":[{"x":1}],"b":[{"x":2}]}\r\n'
        source = self.root / "data.json"
        source.write_bytes(content.encode())
        ctx = {"work_context": {"files": {source.name: content}}}
        query = "SELECT SUM(x) FROM data"
        for key in ("a", "b"):
            result = calculate_in_context(ctx, query, source.name, row_path=key, root=self.root)
            self.assertEqual(result["rows"], [[1 if key == "a" else 2]])
        self.assertFalse(calculate_in_context({}, "ln(0)", mode="expr", root=self.root)["ok"])
        saved = self.path.read_bytes()
        before = self.path.stat()
        a, b, error = map(json.loads, saved.splitlines())
        self.assertEqual(error["status"], "error")
        self.assertIsNone(error["material"])
        self.assertNotEqual(a["calc_id"], b["calc_id"])
        data = dict(mode="sql", query=query, variables={}, ref=source.name, row_path="a", table_index=0,
                    ref_sha256=hashlib.sha256(content.encode()).hexdigest())
        canonical = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(a["calc_id"], hashlib.sha256(canonical).hexdigest())
        self.assertEqual(record_calculation(self.root, a), a["calc_id"])
        calculate_in_context(ctx, query, source.name, row_path="a", root=self.root)
        for changed in (dict(result=dict(a["result"], rows=[[99]])), dict(material=dict(a["material"], sha256="0"*64))):
            altered = {**a, **changed}
            del altered["record_sha256"]
            with self.assertRaises(ValueError):
                record_calculation(self.root, altered)
        self.assertEqual(verify_calc_ledger(self.root)["fresh"], 3)
        source.write_bytes(content.replace("\r\n", "\n").encode())
        self.assertEqual(verify_calc_ledger(self.root), dict(ok=False, total=3, fresh=1, stale=2, errors=[]))
        self.assertEqual(self.path.read_bytes(), saved)
        self.assertEqual((self.path.stat().st_ino, self.path.stat().st_mtime_ns), (before.st_ino, before.st_mtime_ns))

    def test_ledger_corruption_and_failed_atomic_replace(self):
        calculate_in_context({}, "1+1", mode="expr", root=self.root)
        data = self.path.read_bytes()
        with patch("task_storage.os.replace", side_effect=OSError("failed write")), self.assertRaises(OSError):
            calculate_in_context({}, "1+2", mode="expr", root=self.root)
        self.assertEqual(self.path.read_bytes(), data)
        for damaged in (data + data, data[:-1], data + b"{\n", data.replace(b'"value":"2"', b'"value":"3"'),
                        data.replace(b'"query":"1+1"', b'"query":"1+2"'), data.replace(b'"ok":true', b'"ok":true,"ok":true')):
            self.path.write_bytes(damaged)
            self.assertTrue(verify_calc_ledger(self.root)["errors"])
            with self.assertRaises(ValueError):
                calculate_in_context({}, "1+2", mode="expr", root=self.root)
            self.assertEqual(self.path.read_bytes(), damaged)

    def test_guard_authorization_and_real_review_ledger(self):
        from check_reasoning_guard import REQUEST, Replay, answer, decode_review
        from check_research_workflow import standard_response
        from smoke_standard_review import run

        def tool(**args):
            return dict(id="calc", type="function", function=dict(name="calculate", arguments=json.dumps(args)))

        args = dict(mode="expr", ref="terms.csv", variables={"cap": 200000, "cost": 198000}, query="cap-cost")
        packet = REQUEST["assignment"]
        for change in ({}, {"ref": "../terms.csv"}, {"task_root": "elsewhere"}, {"root": "elsewhere"}):
            result = reasoning_guard.call_tool(tool(**{**args, **change}), packet, {"terms.csv": []}, task_root=self.root)
            self.assertFalse(result["ok"])
        self.assertFalse(self.path.exists())
        result = reasoning_guard.call_tool(tool(**args), packet, {"terms.csv": [[1, 2]]})
        self.assertEqual(result["value"], "2000")
        self.assertFalse(calculate_in_context({"files": {"../x": "1"}}, "1", "../x", mode="expr")["ok"])

        def opinion(body):
            self.assertEqual(json.loads(body["messages"][-1]["content"])["value"], "2000")
            return answer("review", content=json.dumps(standard_response(decode_review(body))))

        call = tool(**dict(args, ref="inputs/terms.md"))
        replay = Replay(answer("writer", content="The margin is 2,000 if the quote covers 76 boxes."),
                        answer("recompute", "tool_calls", None, calls=[call]), opinion)
        with patch("review_runner.exchange_chat", replay):
            delivered = run(self.root, 60000)
        self.assertTrue(delivered["completed"])
        task = Path(delivered["task_directory"])
        self.assertEqual(verify_calc_ledger(task), dict(ok=True, total=1, fresh=1, stale=0, errors=[]))
        self.assertNotIn(str(task), json.dumps(replay.bodies))

    def test_microdrama_truth(self):
        text = TRUTH.read_text(encoding="utf-8")
        self.assertLess(TRUTH.stat().st_size, 15000)
        self.assertEqual(hashlib.sha256(text.encode()).hexdigest(),
                         "266b7ef6a125496ce66e52915c026f6d8d3ba717f5398b43d3203160d5a4cb01")
        fixture = json.loads(text)
        pack = ROOT / "evals/source_packs" / fixture["source_pack"]
        sources = {s["source_id"]: s for s in map(json.loads, (pack / "sources.jsonl").read_bytes().splitlines())}
        for key, excerpt in fixture["sources"].items():
            self.assertIn(excerpt, sources[key]["summary"])
            reading = json.loads((ROOT / sources[key]["read_evidence"]).read_bytes())
            self.assertIn(excerpt, reading["reading_location"])
        results = {}
        for row in fixture["cases"]:
            with self.subTest(case=row["id"]):
                self.assertNotIn(row["id"], results)
                self.assertIn(row["source_id"], fixture["sources"])
                if "prior_source_id" in row:
                    self.assertIn(row["prior_source_id"], fixture["sources"])
                outcome = calculate_in_context({"files": fixture["materials"]}, row["query"], row["ref"],
                                               mode=row["mode"], variables=row.get("variables"))
                self.assertTrue(outcome["ok"], outcome)
                value = outcome["rows"] if row["mode"] == "sql" else outcome["value"]
                self.assertEqual(value, row["expected"])
                results[row["id"]] = value
                if "rule" in row:
                    self.assertEqual(row["rule"], "headroom >= 0")
                    self.assertEqual(Decimal(value) >= 0, row["break_even_or_better"])
        self.assertEqual(results["sql_net"], [[int(results["net"])]])
        self.assertEqual(len(results), 13)
        self.assertEqual(len(fixture["counterexamples"]), 2)
        for bad in fixture["counterexamples"]:
            self.assertIn(bad["source_id"], fixture["sources"])
            wrong = calculate_expression(bad["query"], bad["variables"])["value"]
            self.assertEqual(wrong, bad["incorrect"])
            self.assertNotEqual(wrong, results[bad["correct_case"]])
        print("PASS: 13 microdrama truths (11 decimal, 2 SQL), 2 wrong accounting controls, 3 source IDs.")


if __name__ == "__main__":
    unittest.main(verbosity=2)
