#!/usr/bin/env python3
"""Offline observations with known answers. Never run a reviewer or change a saved task."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from anchor_diagnostics import anchor_checks
from calc_ledger import LEDGER
from check_research_workflow import BRIEF
from material_calculation import calculate_in_context, draft_structure
import research_workflow as workflow
from verify_draft import verify_draft


def table(headers, *rows):
    return "\n".join([headers, "|".join(["---"] * len(headers.split("|"))), *rows]) + "\n"


def snapshot(root):
    return {p.relative_to(root): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
            for p in root.rglob("*")}


TOKEN = "\ue200cite\ue202turn7file3\ue201"
TOTAL = table("Item|Amount", "A|100", "B|200", "Total|350")
CAPS = table("站点|上限|当前|余量", "甲站|200000|198000|2000", "乙站|200000|200000|0",
             "丙站|200000|200000.01|-0.01")
RATES = table("站点|指标|上期|本期|变化", "甲站|缺失率|1.00%|3.00%|+2.00pp", "乙站|完整率|99.00%|97.00%|-2.00pp")
KEYS = [dict(key="decision", section="^Budget$", label="Headroom", accept="2000",
             basis=["signed offer"], group="quantitative")]


class ObserverTests(unittest.TestCase):
    def test_observe_only_legacy_warnings_and_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            workflow.start(home, "case", BRIEF, route="standard")
            root = home / "case"
            paragraph = "This exact paragraph appears in the same report twice."
            text = f"{TOKEN}\n\n{paragraph}\n\n{paragraph}\n\n{TOTAL}"
            (root / "final.md").write_text(text, encoding="utf-8")
            (root / ".research-toolkit.lock").unlink()  # archived task without a persistent lock
            before = snapshot(root)
            result = workflow.check_draft(home, "case")
            self.assertEqual(before, snapshot(root))
            self.assertTrue(result["ok"])
            self.assertEqual(result["errors"], [])
            self.assertEqual(len(result["warnings"]), 3)
            self.assertEqual(result["semantic_quality"], "not_assessed")
            self.assertEqual(result["delivery_status"], "not_assessed")
            report = result["preflight"]
            self.assertEqual(set(report), {"rule_version", "mode", "would_block", "elapsed_ms", "tier_a",
                                           "tier_b", "unsupported", "tier_a_count", "tier_b_count", "unsupported_count"})
            self.assertEqual((report["rule_version"], report["mode"]), ("p2-v1", "observe"))
            self.assertTrue(report["would_block"])
            self.assertEqual(report["tier_a_count"], 3)
            self.assertEqual([x["rule"] for x in report["tier_a"]], ["private_citation", "repeated_paragraph", "total"])
            self.assertEqual(report["tier_a"][1]["lines"], [[3, 3], [5, 5]])
            with self.assertRaises(ValueError):
                verify_draft(text, mode="block")

    def test_prose_and_code(self):
        demo = TOKEN + " TODO [待补充] {{name}} [S99]"
        text = (f"`{demo}` and ``example\n{demo}``\n\n~~~md\n{demo}\n{TOTAL}~~~\n\n"
                f"    {demo}\n\n" + "\n".join("    " + line for line in TOTAL.splitlines()) +
                "\n\nTODOS NOTBD TBD_1\n\nTODO / TBD [待补充] {{amount}}\n")
        result = verify_draft(text)
        self.assertEqual(result["structure"]["tables"], [])
        self.assertEqual([x["rule"] for x in result["tier_a"]], ["placeholder"] * 4)
        self.assertEqual({x["line"] for x in result["tier_a"]}, {len(text.splitlines())})

    def test_intervals_and_positions(self):
        valid = table("项目|金额|份额|均值|率", "甲|1.04|33.3%|19|0.1", "乙|1.04|33.3%|11|0.2",
                      "丙|0.00|33.3%|12|0.3", "总计|2.09|100.0%|14|0.2")
        for text in (valid, table("项目|金额", "甲|1.04", "乙|1.04", "合计|2.09"),
                     table("Item|Value", "A|1.04", "B|1.04", "C|0.00", "Sum|2.10")):
            report = verify_draft(text)
            self.assertEqual(report["tier_a"], [])
            self.assertEqual(report["counts"]["checked_cells"], 1)
        bad = TOTAL + "\n" + table("Cap|Current|Headroom", "200,000|198,000|1500")
        report = verify_draft(bad)
        self.assertEqual(report["structure"], draft_structure(bad))
        self.assertEqual([(x["rule"], x["table_index"], x["line"], x["column"], x["expected_interval"],
                           x["observed_interval"]) for x in report["tier_a"]],
                         [("total", 0, 5, "Amount", ["299", "301"], ["349.5", "350.5"]),
                          ("headroom", 1, 9, "Headroom", ["1999", "2001"], ["1499.5", "1500.5"])])

    def test_order_units_points_and_relative_rates(self):
        cases = [
            ("成本（万元）|净额（万元）|收入（万元）", "20|80|100", "20|95|100", "net"),
            ("上期|本期|变化", "120|100|-20", "120|100|20", "change"),
            ("本期|上期|差额", "120|100|20", "120|100|-20", "change"),
            ("Cap|Current|Difference", "200|198|2", "200|198|6", "headroom"),
            ("本期|基期|变化（个百分点）", "23.00%|20.00%|3.00", "23.00%|20.00%|15.00", "percentage_points"),
            ("Prior|Current|Change", "20.00%|23.00%|+15.00%", "20.00%|23.00%|+3.00%", "relative_change"),
            ("上期|本期|变化率（%）", "30.00|28.00|-6.67", "30.00|28.00|6.67", "relative_change"),
        ]
        for header, good, bad, rule in cases:
            with self.subTest(header=header):
                report = verify_draft(table(header, good))
                self.assertEqual(report["tier_a"], [])
                self.assertEqual(report["counts"]["checked_cells"], 1)
                self.assertEqual([x["rule"] for x in verify_draft(table(header, bad))["tier_a"]], [rule])

    def test_unsupported(self):
        for text, reason in [
            (table("站点|金额", "甲|10|20", "总计|999"), "column_mismatch"),
            ("A|B\n---|---|---\n1|2|3", "column_mismatch"),
            (table("站点|金额", "甲|10–20", "总计|999"), "range"),
            (table("站点|占比", "甲|约 50%", "总计|999%"), "approximation"),
            (table("上限|当前|余量", "100万元|1亿元|5万元"), "mixed_units"),
            (table("项目|数额|单位", "甲|100|万元", "乙|1|亿元", "合计|10100|万元"), "mixed_units"),
            (table("Cap|Current|Headroom", "~200|100|10"), "approximation"),
            (table("上期|本期|变化率", "0|3|50%"), "nonpositive_or_uncertain_base"),
            (table("Cap|Current|Current|Headroom", "200|50|100|6"), "ambiguous_operands"),
            (table("A|B|C", "10|20|999"), "unknown_relation"),
            (table("Name|Amount", "A|20", "Subtotal|20", "Total|20"), "ambiguous_total_scope"),
        ]:
            with self.subTest(text=text):
                report = verify_draft(text)
                self.assertFalse(report["would_block"])
                self.assertEqual(report["tier_a"], [])
                self.assertEqual(report["unsupported"][0]["table_index"], 0)
                self.assertEqual(report["unsupported"][0]["reason"], reason)
                self.assertEqual(report["tier_b"][-1]["reasons"], {reason: 1})

    def test_direction_boundary_and_scope(self):
        body = "规则为当前不超过上限（<=）。\n\n" + CAPS + "\n" + RATES + "\n"
        bad = "甲站超限。乙站超出上限。丙站合规。甲站缺失率下降。乙站完整率改善。"
        good = "甲站余量为 2000，未超限。乙站余量为 0，合规。丙站余量 -0.01，超限。甲站缺失率上升。乙站完整率下降。"
        report = verify_draft(body + bad)
        self.assertEqual([x["rule"] for x in report["tier_a"]],
                         ["direction_conflict", "equality_boundary"] + ["direction_conflict"] * 3)
        self.assertEqual([x["observed"] for x in report["tier_a"]], ["2000", "0", "-0.01", "2.00", "-2.00"])
        self.assertEqual(verify_draft(body + good)["tier_a"], [])
        self.assertEqual(verify_draft(body + "甲站可能超限。甲站与丙站都通过。丁站超限。")["tier_a"], [])
        self.assertEqual(verify_draft(CAPS + "\n乙站超限。")["unsupported"][-1]["reason"], "unclear_boundary")
        signed = table("Site|Missing rate change|Completeness change", "Oak|+2.00pp|+3.00pp")
        self.assertEqual(len(verify_draft(signed + "\nOak missing rate improved. Oak completeness fell.")["tier_a"]), 2)
        self.assertEqual(verify_draft(signed + "\nOak missing rate rose. Oak completeness improved.")["tier_a"], [])

    def test_negations_scope_and_absolute_levels(self):
        for claim in ("甲站的样本不足。", "甲站没有超出上限。", "丙站不通过。", "丙站未通过。",
                      "丙站通过调整降低成本。", "丙站通过率较低。", "丙站不合规。",
                      "乙站超限。其他指标不超过 80%。", "甲站预算不超过上限。乙站超限。"):
            with self.subTest(claim=claim):
                self.assertEqual(verify_draft(CAPS + "\n" + claim)["tier_a"], [])
        level = table("站点|缺失率(%)", "甲站|2.00")
        self.assertEqual(verify_draft(level + "\n甲站缺失率下降。")["tier_a"], [])
        change = table("站点|上期缺失率|本期缺失率|变化", "甲站|1.00%|3.00%|+2.00pp")
        self.assertEqual(verify_draft(change + "\n甲站缺失率改善。")["tier_a"][0]["metric"], "missing")
        self.assertEqual(verify_draft(CAPS + "\n甲站余量不足。")["tier_a"][0]["metric"], "headroom")

    def test_receipts_and_line_numbers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertIsNone(verify_draft("", root=root)["calc_ledger"])
            self.assertEqual(snapshot(root), {})
            source = root / "cost.txt"
            source.write_bytes(b"198000")
            result = calculate_in_context({"files": {source.name: "198000"}}, "200000-198000", source.name,
                                          root=root, mode="expr")
            self.assertTrue(result["ok"])
            self.assertEqual(verify_draft("", root=root)["calc_ledger"]["fresh"], 1)
            source.write_bytes(b"199000")
            path = root / LEDGER
            line = path.read_bytes()
            path.write_bytes(b"{\n" + line + b"{}\n\xff\n")
            before = snapshot(root)
            report = verify_draft("Recheck.", root=root)
            self.assertEqual(before, snapshot(root))
            self.assertEqual(report["calc_ledger"]["stale"], 1)
            self.assertEqual([(x["rule"], x["line"]) for x in report["tier_a"]],
                             [("ledger_stale", 2), ("ledger_corrupt", 1), ("ledger_corrupt", 3),
                              ("ledger_corrupt", 4)])
            self.assertEqual(report["tier_a"][0]["calc_id"], json.loads(line)["calc_id"])

    def test_anchor_fields_registry_and_cli(self):
        text = ("## Budget\n| Headroom | 2,000 | signed offer |\n\n[S1] [CP02] [S99] [CP8]\n"
                "`[S96]`\n\n```md\n[S97]\n```\n\n    [S98]\n")
        keys = KEYS + [dict(KEYS[0], key="other", label="Missing")]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            registry = root / "data/source_registry.csv"
            registry.parent.mkdir()
            for content in (None, "", "source_id,title\n", "source_id,title\nA,X\nA,Y\n"):
                if content is not None:
                    registry.write_text(content, encoding="utf-8")
                self.assertEqual(verify_draft(text, root=root)["tier_b"], [])
            registry.write_text("source_id,title\nS1,Income\nCP02,Cost\n", encoding="utf-8")
            (root / "final.md").write_text(text, encoding="utf-8")
            anchors = root / "keys.json"
            anchors.write_text(json.dumps(keys), encoding="utf-8")
            before = snapshot(root)
            cli = [sys.executable, "-B", str(Path(__file__).with_name("verify_draft.py"))]
            result = json.loads(subprocess.check_output([*cli, "--root", tmp, "--anchor-keys", str(anchors)]))
            self.assertEqual(snapshot(root), before)
            self.assertFalse(result["would_block"])
            self.assertEqual([row["source_id"] for row in result["tier_b"] if row["rule"] == "undefined_source"],
                             ["CP8", "S99"])
            self.assertEqual([row for row in result["tier_b"] if row["rule"] == "anchor"],
                             [dict(rule="anchor", **row) for row in anchor_checks(text, keys)])
            self.assertTrue(json.loads(subprocess.check_output(cli, input=TOTAL.encode()))["would_block"])

    def test_regular_report_under_50_ms(self):
        text = "\n\n".join(f"## Region {i}\n\nObserved shipments for district {i} reflect signed orders."
                            for i in range(120)) + "\n\n" + CAPS + "\n" + RATES
        report = verify_draft(text)
        self.assertEqual(report["counts"]["checked_cells"], 5)
        self.assertEqual(report["tier_a"], [])
        self.assertGreater(report["elapsed_ms"], 0)
        self.assertLess(report["elapsed_ms"], 50)
        print(f"Observer: {len(text)} characters, 5 calculated cells, {report['elapsed_ms']} ms")


if __name__ == "__main__":
    unittest.main()
