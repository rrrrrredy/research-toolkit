#!/usr/bin/env python3
"""Offline observations with known answers. Never run a reviewer or change a saved task."""
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unittest

from anchor_diagnostics import anchor_checks, check_fragment
from calc_ledger import LEDGER
from check_research_workflow import BRIEF
from material_calculation import calculate_in_context, draft_structure
import research_workflow as workflow
from unittest.mock import patch
from verify_draft import DocumentIR, RULE_CAPABILITIES, SUPPORTED_RULE_VERSIONS, compact_preflight, verify_draft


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
                                           "tier_b", "unsupported", "tier_a_count", "tier_b_count", "unsupported_count",
                                           "checked_inline_equations", "checked_cells", "numeric_tables",
                                           "unresolved_equations"})
            self.assertEqual((report["rule_version"], report["mode"]), ("p2-v6", "observe"))
            self.assertTrue(report["would_block"])
            self.assertEqual(report["tier_a_count"], 3)
            self.assertEqual([x["rule"] for x in report["tier_a"]], ["private_citation", "repeated_paragraph", "total"])
            self.assertEqual(report["tier_a"][1]["lines"], [[3, 3], [5, 5]])
            with self.assertRaises(ValueError):
                verify_draft(text, mode="block")

    def test_spans_are_local_to_paragraphs(self):
        for boundary in ("\n", "## Section\n", "   ### Heading\n"):
            text = "``first''\n" + boundary + "14 + 28 = 999\nTODO \ue200cite\ue202x\ue201\n``last''"
            report = verify_draft(text, mode="enforce")
            self.assertEqual({item["rule"] for item in report["tier_a"]},
                             {"inline_arithmetic", "private_citation", "placeholder"})
            self.assertEqual(report["tier_a"][0]["line"], 3)
        clean = "Paragraph `code\r\n14 + 28 = 999`\r\ntext"
        self.assertFalse(verify_draft(clean, mode="enforce")["blocked"])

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

    def test_enforce_and_cli_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            workflow.start(home, "case", BRIEF, route="standard")
            root = home / "case"
            (root / "final.md").write_text(TOTAL, encoding="utf-8")
            (root / ".research-toolkit.lock").unlink()
            before = snapshot(root)
            self.assertTrue(workflow.check_draft(home, "case")["ok"])
            with self.assertRaises(ValueError):
                workflow.check_draft(home, "case", enforce="false")
            result = workflow.check_draft(home, "case", enforce=True)
            command = [sys.executable, "-B", workflow.__file__, "check-draft", "--workspace", tmp]
            for flags, request in ((["--task", "case", "--enforce"], ""), ([], '{"task":"case","enforce":true}')):
                cli = subprocess.run(command + flags, input=request, text=True, capture_output=True)
                self.assertEqual(cli.returncode, 1, cli.stderr)
                returned = json.loads(cli.stdout)
                for data in (result, returned):
                    self.assertFalse(data["ok"])
                    self.assertIn("Tier A total", data["errors"][0])
                    self.assertEqual(data["preflight"]["mode"], "enforce")
                    self.assertTrue(data["preflight"]["blocked"])
                    self.assertEqual((data["semantic_quality"], data["delivery_status"]), ("not_assessed",)*2)
            direct = subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("verify_draft.py")),
                                     "--root", tmp + "/case", "--mode", "enforce"], capture_output=True)
            self.assertEqual(direct.returncode, 1, direct.stderr)
            self.assertTrue(json.loads(direct.stdout)["blocked"])
            self.assertEqual(before, snapshot(root))
            for bad in ("TODO", table("X|Y", "1|3")):
                report = verify_draft(bad, mode="enforce", anchor_keys=KEYS)
                self.assertTrue(report["tier_b"])
                self.assertEqual(report["blocked"], bad == "TODO")
                self.assertEqual(report["ok"], not report["blocked"])

    def test_regular_report_under_50_ms(self):
        text = "\n\n".join(f"## Region {i}\n\nObserved shipments for district {i} reflect signed orders."
                            for i in range(120)) + "\n\n" + CAPS + "\n" + RATES
        self.assertGreaterEqual(len(text), 8000)
        samples = []
        for _ in range(30):
            started = time.perf_counter()
            report = verify_draft(text, mode="enforce")
            samples.append((time.perf_counter() - started) * 1000)
            self.assertEqual(report["counts"]["checked_cells"], 5)
            self.assertFalse(report["blocked"])
            self.assertEqual(report["tier_a"], [])
            self.assertGreater(report["elapsed_ms"], 0)
        p95 = sorted(samples)[math.ceil(len(samples)*.95)-1]
        print(f"Enforce: {len(text)} characters, 2 tables, n={len(samples)}, p95={p95:.3f} ms")
        self.assertLess(p95, 50)


ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = "b88f513860b339c596ca1dafa0b3fe3917a6aa3e"
STATIONS = table("站点|缺失率变化（百分点）|完整率变化（百分点）|缺失率相对变化",
                 "东站|+2.00|-2.00|+20.00%", "西站|+1.00|-1.00|+50.00%", "合并|-3.60|+3.60|-42.86%")
SITES = table("Site|Missing rate change|Completeness change",
              "East|+2.00pp|-2.00pp", "West|+1.00pp|-1.00pp", "Combined|-3.60pp|+3.60pp")
DIRECTION_CONTROLS = (
    (False, "- 在上期权重下，分站缺失率恶化对应合并率由8.40%升至10.20%，即 **+1.80个百分点**；"),
    (False, "- **东站：**缺失数由80单减少至24单，但应交数同时由800单缩减至200单，分母收缩得更快，因此缺失率反而由10.00%升至12.00%。"),
    (True, "东站缺失数从 80 单降至 24 单，但应交数从 800 单降至 200 单，分母下降得更快，因此缺失率反而从 10.00% 升至 12.00%。"),
)


def prose_pairs():
    """Only the final column of each bad arithmetic row changes. Include touching intervals."""
    for headers, details, row, good, bad, rule in (
        ("Item|Amount", ("A|100", "B|200"), "Total", "300", "350", "total"),
        ("材料|金额", ("甲|1.04", "乙|1.04"), "合计", "2.09", "2.10", "total"),
        ("项目|金额（元）", ("收入|20.00", "退款|-22.00"), "总计", "-2.00", "2.00", "total"),
        ("Label|Value", ("A|1.04", "B|1.04", "C|0.00"), "Sum", "2.10", "2.11", "total"),
        ("Cap|Current|Headroom", (), "200000|198000", "2000", "1500", "headroom"),
        ("当前|上限|余量", (), "51.01|51.00", "-0.01", "0.01", "headroom"),
        ("Revenue|Cost|Net", (), "15|22", "-7", "7", "net"),
        ("成本|收入|净额", (), "40万元|71万元", "31万元", "71万元", "net"),
        ("上期|本期|变化", (), "125|113", "-12", "12", "change"),
        ("本期|基期|变化(pp)", (), "59.00%|59.70%", "-0.70", "0.70", "percentage_points"),
        ("Previous|Current|Change", (), "4.00%|5.00%", "+1.00pp", "+25.00pp", "percentage_points"),
        ("Prior|Current|Relative change", (), "33.00|31.00", "-6.06%", "-2.00%", "relative_change"),
    ):
        yield "M1", rule, *(table(headers, *details, row + "|" + value) for value in (good, bad))

    english = table("Site|Cap|Current|Headroom", "Oak|100|90|10", "Elm|100|101|-1", "Fir|100|100|0")
    for i, (good, bad) in enumerate((
        ("甲站未超限", "甲站超限"), ("甲站合规", "甲站超出上限"), ("甲站通过", "甲站余量不足"),
        ("丙站超限", "丙站合规"), ("丙站不通过", "丙站通过"), ("乙站符合上限", "乙站超限"),
        ("Oak passes", "Oak exceeds the cap"), ("Oak is compliant", "Oak is over budget"),
        ("Elm fails", "Elm is within budget"), ("Elm exceeds the limit", "Elm passes"),
        ("Fir passes", "Fir exceeds the cap"), ("Fir is compliant", "Fir is over the cap"),
    )):
        prefix = ("规定当前不超过上限。\n" + CAPS if i < 6 else "Rule: current <= cap.\n" + english) + "\n"
        rule = "equality_boundary" if i in (5, 10, 11) else "direction_conflict"
        yield "M2", rule, prefix + good, prefix + bad

    changes = table("Site|Metric|Prior|Current|Change", "Oak|Missing rate|3.00%|1.00%|-2.00pp",
                    "Elm|Completeness|96.00%|97.00%|+1.00pp")
    for i, (subject, good, bad) in enumerate((
        ("甲站缺失率", "上升", "下降"), ("甲站缺失率", "恶化", "改善"), ("甲站缺失率", "增加", "降低"),
        ("乙站完整率", "下降", "提高"), ("乙站完整率", "恶化", "改善"), ("乙站完整率", "降低", "上升"),
        ("Oak missing rate ", "decreased", "increased"), ("Oak missing rate ", "improved", "worsened"),
        ("Oak missing rate ", "fell", "rose"), ("Elm completeness ", "rose", "fell"),
        ("Elm completeness ", "improved", "worsened"), ("Elm completeness ", "increased", "decreased"),
    )):
        prefix = (RATES if i < 6 else changes) + "\n" + subject
        yield "M3", "direction_conflict", prefix + good, prefix + bad

    for kind in ("cite", "filecite", "filenavlist"):
        token = TOKEN.replace("cite", kind)
        for lead, code in (("Source ", f"`{token}`"), ("- 依据 ", f"~~~\n{token}\n~~~"),
                           ("## Evidence ", f"    {token}"), ("金额 €12，原文 📊 ", f"``{token}``")):
            yield "M4", "private_citation", code, lead + token

    for paragraph in ("The evidence covers orders.\nReturns require a separate estimate.",
                      "两家商户提供了发货清单。\n退款记录仍需逐笔与付款记录核对。",
                      "Revenue excludes cancelled orders for the full reporting period.",
                      "本期全部订单均以仓库验收日期为准，并已逐笔剔除取消记录。"):
        good = f"# Findings\n\n{paragraph}\n\n## Limits\n\n"
        yield "M5", "repeated_paragraph", good + "Additional evidence.", good + paragraph
    for marker in ("TODO", "TBD", "[待补充]", "{{amount}}"):
        yield "M5", "placeholder", f"`{marker}`", "结论 " + marker
        yield "M5", "placeholder", f"```text\n{marker}\n```", "- Next step: " + marker


def ledger_pairs(root):
    original = root / "ledger-source.txt"
    original.write_bytes(b"198000")
    context = {"files": {original.name: "198000"}}
    result = calculate_in_context(context, "200000-198000", original.name, root=root, mode="expr")
    if not result["ok"]:
        raise ValueError("Invalid control receipt")
    path = root / LEDGER
    clean = path.read_bytes()
    row = json.loads(clean)
    for changed in (b"198001", None):
        if changed is None:
            original.unlink()
        else:
            original.write_bytes(changed)
        yield "ledger_stale", 1
        original.write_bytes(b"198000")
    for broken, line in ((clean[:-1], 1), (clean[:50], 1), (b"{bad json}\n", 1), (clean + clean, 2),
                         (clean + b"\xff\n", 2), (b"[]\n", 1), (b"\n", 1)):
        path.write_bytes(broken)
        yield "ledger_corrupt", line
    for changed in (dict(row, record_sha256="0"*64), dict(row, calc_id="1"*64),
                    {k: v for k, v in row.items() if k != "query"}):
        path.write_text(json.dumps(changed) + "\n", encoding="utf-8")
        yield "ledger_corrupt", 1
    path.write_bytes(clean)


class PreflightGate(unittest.TestCase):
    def check_clean(self, text, root=None):
        report = verify_draft(text, mode="enforce", root=root)
        self.assertTrue(report["ok"], report["tier_a"])
        self.assertIs(report["blocked"], False)
        self.assertEqual(report["tier_a"], [])
        return report

    def test_direction_regressions(self):
        for unicode_minus, sentence in DIRECTION_CONTROLS:
            with self.subTest(sentence=sentence):
                data = re.sub(r"-(?=\d)", "−", STATIONS) if unicode_minus else STATIONS.replace("站点", "组别")
                report = self.check_clean(data + "\n" + sentence)
                self.assertEqual(len(report["structure"]["tables"]), 1)
                if "权重" in sentence:
                    self.assertIn("scenario_or_counterfactual", report["counts"]["unsupported_reasons"])

    def test_local_rate_binding(self):
        clean = (
            (STATIONS, "东站缺失率上升，西站缺失率也上升，然而合并缺失率下降。"),
            (STATIONS, "东站分子减少而分母收缩更快，所以缺失率反而升至12.00%。"),
            (STATIONS, "合并样本量增加，但缺失率由8.40%降至4.80%，完整率由91.60%升至95.20%。"),
            (STATIONS, "西站数量增加，完整率从98%降至97%，因此缺失率升至3%。"),
            (SITES, "East missing rate rose, West missing rate rose, but Combined missing rate fell."),
            (SITES, "East count fell while the missing rate rose from 10.00% to 12.00%."),
            (SITES, "West volume increased, however its completeness fell from 98% to 97%."),
            (SITES, "Combined numerator increased whereas the missing rate fell from 8.4% to 4.8%."),
        )
        for data, sentence in clean:
            with self.subTest(sentence=sentence):
                report = self.check_clean(data + "\n" + sentence)
                self.assertNotIn("ambiguous_claim", report["counts"]["unsupported_reasons"])
        for noun in ("缺失数", "应交数", "样本", "单量", "数量", "分子", "分母"):
            report = self.check_clean(STATIONS + f"\n东站缺失率与{noun}下降。")
            self.assertIn("ambiguous_claim", report["counts"]["unsupported_reasons"])
        for noun in ("count", "volume", "denominator", "numerator"):
            report = self.check_clean(SITES + f"\nEast missing rate and {noun} fell.")
            self.assertIn("ambiguous_claim", report["counts"]["unsupported_reasons"])
        for data, sentence in ((STATIONS.replace("+20.00%", "-20.00%"), "东站缺失率下降。"),
                               (SITES, "East missing rate rose from 12% to 10%."),
                               (SITES, "East missing rate did not fall."),
                               (STATIONS, "东站缺失率没有降至9%。")):
            self.check_clean(data + "\n" + sentence)
        print(f"Rate binding: {len(clean)} clean compound claims, 11 ambiguous claims, 0 false blocks")

    def test_scenario_scope(self):
        markers = ("上期权重", "固定权重", "同权重", "按历史样本权重", "反事实", "模拟", "情景", "假定")
        sentences = [(STATIONS, f"在{m}下，合并缺失率升至10.20%。") for m in markers]
        sentences.extend([(STATIONS, "因此，在保持上期站点构成不变时，本期合并缺失率实际上升 1.80 个百分点。"),
                          (STATIONS, "构成不变时，合并缺失率升至10.20%。"),
                          (STATIONS, "结构不变时，合并缺失率升至10.20%。")])
        for marker in ("counterfactual", "fixed-weight", "prior weights", "constant-weight",
                       "weighted scenario", "holding the mix constant", "holding the prior site mix constant"):
            sentences.append((SITES, f"{marker}, Combined missing rate rose from 8.40% to 10.20%."))
        for data, sentence in sentences:
            with self.subTest(sentence=sentence):
                report = self.check_clean(data + "\n" + sentence)
                self.assertEqual(report["counts"]["unsupported_reasons"]["scenario_or_counterfactual"], 1)
        # Scenario-specific thresholds must not establish the actual equality rule.
        report = self.check_clean(CAPS + "\n假定预算规则为当前不超过上限。乙站超限。")
        self.assertIn("unclear_boundary", report["counts"]["unsupported_reasons"])
        print(f"Scenario isolation: {len(sentences)} clean counterfactuals, 0 false blocks")

    def test_list_introductions(self):
        label = "The decisive materials would be:"

        def pair(intro=label, gap="\n\n", first="- A", second="- B", heading="## Second"):
            return f"## First\n\n{intro}{gap}{first}\n\n{heading}\n\n{intro}{gap}{second}\n"

        for gap in ("\n", "\n\n"):
            for bullet in ("- ", "* ", "+ ", "1. ", "1) "):
                self.check_clean(pair(label[:-1] + "：", gap, bullet + "A", bullet + "B"))
            self.check_clean(pair("x"*79 + ":", gap, "- Shared\n- One", "- Shared\n- Two"))
        invalid = {
            "same list": [pair(second="- A"), pair(second="1. A", gap="\n")],
            "same section": [pair(heading=""), pair(heading="#not-a-heading")],
            "prose": [pair(first="A"), pair(gap="\n\n\n"), pair("x"*80 + ":")],
            "multi-line": [pair("An additional statement\n" + label)],
            "substantive text": [pair(label[:-1] + suffix) for suffix in (" 12:", ".:", "。:", "%:", "￥:")],
            "bold prose": [pair("**" + label + "** followed by a sentence.")],
        }
        for group, samples in invalid.items():
            for text in samples:
                with self.subTest(group=group, text=text):
                    result = verify_draft(text, mode="enforce")
                    self.assertTrue(result["blocked"])
                    self.assertIn("repeated_paragraph", [f["rule"] for f in result["tier_a"]])
        self.check_clean(pair("**" + label + "**", first="Context A", second="Context B"))
        print("List introductions: 6/6 negative families, distinct lists and standalone bold labels clean")

    def test_repeated_bold_labels_only(self):
        sections = "## Acquisition\n\n{0}\n\nFirst record.\n\n## Retention\n\n{0}\n\nSecond record."
        for marker in ("**", "__"):
            label = marker + "Supported at the level of the available record:" + marker
            self.check_clean(sections.format(label))
            for body in (marker + "The same evidence supports both claims." + marker,
                         label + "\nThis entire paragraph has been repeated.",
                         label + " Some repeated prose follows"):
                report = verify_draft(sections.format(body), mode="enforce")
                self.assertTrue(report["blocked"])
                self.assertIn("repeated_paragraph", [item["rule"] for item in report["tier_a"]])

    def test_direct_reversals_after_splitting(self):
        cases = (
            (STATIONS, "东站分母减少，因此缺失率由12.00%降至10.00%。"),
            (STATIONS, "东站缺失数下降，然而完整率反而由88%升至90%。"),
            (STATIONS, "东站缺失率上升，而西站缺失率降至1%。"),
            (STATIONS, "固定权重下合并缺失率升至10.20%。合并缺失率从4.80%升至8.40%。"),
            (STATIONS, "西站缺失率从3%到2%。"),
            (SITES, "East volume fell, but its missing rate fell from 12% to 10%."),
            (SITES, "West completeness rose from 97.00% to 98.00%."),
            (SITES, "East missing rate rose, whereas Combined missing rate rose."),
            (SITES, "Combined missing rate went from 4.80% to 8.40%."),
            (CAPS, "甲站余量为2,000，但超限。"),
        )
        for data, sentence in cases:
            with self.subTest(sentence=sentence):
                result = verify_draft(data + "\n" + sentence, mode="enforce")
                self.assertTrue(result["blocked"])
                self.assertEqual([x["rule"] for x in result["tier_a"]], ["direction_conflict"])
        print(f"Direct reversals: {len(cases)}/{len(cases)} caught")

    def test_inline_arithmetic(self):
        bad = ("14 + 28 = 72", "100 - 40 = 10", "70 * 40 = 280", "840 / 4 = 88",
               "10 + 20 × 5 = 150", "(10 + 20) × 5 = 110", "−80 + 30 = +50",
               "1,200 + 4,500 = 57,000", "45 − 5.4 − 1.35 − 3.0 − 3.5 − 0.8 − 0.4 = 40.55",
               "500×7.64×30 − 187,000 = −28,300", "| Net | 63.00 – 21.00 = 24 |",
               "706.00 × 1.00 ≈ 612.54", "20 × (5.00 + 4.00) ~ 90", "12 × 32 约为 1,000",
               "(-80.0 - 4.0) ÷ 2.0 约 42", "20.00 × 30.00 − 200.00 = −400.00")
        for example in bad:
            with self.subTest(example=example):
                report = verify_draft("Heading\n" + example, mode="enforce")
                self.assertTrue(report["blocked"])
                item, = report["tier_a"]
                self.assertEqual((item["rule"], item["line"]), ("inline_arithmetic", 2))
                self.assertEqual(len(item["expected_interval"]), 2)
                self.assertEqual(len(item["observed_interval"]), 2)
        controls = ("187,000 ÷ 10.58 = 17,675 单/月 ≈ 589 单/日", "215,000 ÷ 9.3 ≈ 23,100",
                    "23,100 ÷ 30 ≈ 770", "500×7.64×30 − 187,000 = −72,400", "80万 ÷ 7万 = 11.4",
                    "10 × 20 = 2万", "1 + 2 = 3 + 4", "1.00 + 2.00 = 300%", "10/2 = 1亿",
                    r"12\times12/60=2.4\text{小时}", r"c_{\text{unit}}=2 + 8 = 100",
                    "日期 2026-12-16 = 0", "2026/12/16 = 0", "v4.1.1 = 0", "16:9 = 2",
                    "10–20 = 0", "`80 - 50 = 100`", "~~~\n1 + 2 = 49\n~~~", "x2 + 1 = 99",
                    "https://example.org/1+2=99", "2 ^ 3 + 1 = 50", "12,34 + 50 = 9999",
                    "40.00 / 3.00 = 13.33", "1 + 2 = 4", "1 / (8 - 8) = 42", "12 ÷ 0 = 100")
        for text in controls:
            with self.subTest(text=text):
                self.assertTrue(verify_draft(text, mode="enforce", rule_version="p2-v2")["ok"])
                # This one v2 rounding control is now an exact error. Exercise
                # its approximate counterpart in the current 26 clean controls.
                self.check_clean("1 + 2 ≈ 4" if text == "1 + 2 = 4" else text)
        for text in controls[-2:]:
            self.assertEqual(self.check_clean(text)["counts"]["unsupported_reasons"],
                             {"division_by_zero_or_uncertain": 1})
        report = verify_draft(bad[9])
        self.assertTrue(report["would_block"])
        self.assertNotIn("blocked", report)
        print(f"M8: {len(bad)}/{len(bad)} inline mutations, 0/{len(controls)} false blocks")

    def test_stray_ticks_cannot_hide_another_block(self):
        from draft_prose import prose_lines, without_inline_code
        for mark in ("|", "- ", "1. ", "> ", "* ", "---\n", "===\n"):
            text = f"{mark}first `open\n{mark}TODO 1 + 2 = 99\n{mark}close`\n"
            self.assertIn("TODO 1 + 2 = 99", without_inline_code(prose_lines(text)))
        self.assertNotIn("TODO", without_inline_code(prose_lines("soft `one\nTODO` end")))

    def test_versioned_inline_boundaries(self):
        self.assertEqual(SUPPORTED_RULE_VERSIONS, ("p2-v1", "p2-v2", "p2-v3", "p2-v4", "p2-v5", "p2-v6"))
        for text, expected in (
                ("20×5 = $300", (0, 0, 0, 1)), ("14 + 28 = 72", (0, 1, 1, 1)), ("**14 + 28 = 72**", (0, 0, 1, 1)),
                ("1 + 2 = 4", (0, 0, 1, 1)), ("合计（元）：20×5 = 0.1千元", (0, 1, 0, 0)),
                (r"\text{A}；14+28=72", (0, 0, 1, 1)), ("14+28=72, 7+8=40", (0, 1, 2, 2))):
            for version, count in zip(SUPPORTED_RULE_VERSIONS, (*expected, expected[-1], expected[-1]), strict=True):
                with self.subTest(text=text, version=version):
                    result = verify_draft(text, mode="enforce", rule_version=version)
                    self.assertEqual((result["rule_version"], len(result["tier_a"]), result["blocked"]),
                                     (version, count, bool(count)))
        for value in ("", "p2-v0", "p2-v99", True, [], {}):
            with self.assertRaises(ValueError):
                verify_draft("", rule_version=value)

    def test_emphasis_scales_and_separators(self):
        for text in ("14 + 28 = 72", "**14 + 28 = 72**", "*14 + 28 = 72*", "__14 + 28 = 72__",
                     "14 + 28 = **72**", "***14+28=72***", "**_14+28=72_**", "__14*3=72__",
                     "*14*3=72*", "1+2=4", "1,200+2,000=4,200"):
            with self.subTest(text=text):
                item, = verify_draft("heading\n" + text)["tier_a"]
                self.assertEqual((item["line"], item["expression"]), (2, text))
                self.assertEqual(item["expected_interval"][0], item["expected_interval"][1])
        for sep in (", ", ",", "，"):
            for first, n in (("2+3=5", 1), ("14+28=72", 2), ("**14+28=72**", 2)):
                items = verify_draft(first + sep + "7+8=40")["tier_a"]
                self.assertEqual(len(items), n)
                self.assertEqual(items[-1]["expression"], "7+8=40")
        for prefix in (r"\text{A}；", r"\cmd{14+28=72}；", r"$14+28=72$；", r"\(1+2=4\)；",
                       r"\cmd{a{1+2=4}}；", chr(96) + "1+2=4" + chr(96) + "；", "a" * 50000 + "；"):
            item, = verify_draft(prefix + "14+28=72")["tier_a"]
            self.assertEqual(item["expression"], "14+28=72")
        for unit in ("十", "百", "千", "万", "亿", "k", "K", "M", "B", "%", "％", "‰"):
            prior = verify_draft("20×5 = 0.1" + unit, rule_version="p2-v5")
            self.assertFalse(prior["would_block"])
            self.assertEqual(prior["unsupported"], [])
            if unit in ("%", "％", "‰"):
                self.assertEqual(self.check_clean("20×5 = 0.1" + unit)["unsupported"], [])
        for text in ("合计（元）：20×5 = 0.1千元", "数量（件）：1,200 ÷ 2 = 0.6千件", "合计（元）：20×5=0.01万元",
                     "14*3=42", "10 * 2 = 20", "1+2=" + "9"*300, "1+"*300 + "1=2"):
            self.assertEqual(self.check_clean(text)["unsupported"], [])
        for text in ("合计（元）：20×5=0.3千元", "数量（件）：1,200 ÷ 2 = 0.9千件"):
            item, = verify_draft(text)["tier_a"]
            self.assertEqual(item["expression"], text.split("：")[1])

    def test_bidirectional_magnitudes(self):
        good = ("2,000 × 86,400 = 172.8 million", "1000 × 1500 = 1.5 million rows",
                "500 × 2,000 = 1 million", "2,000 × 86,400 = **172.8 million** rows",
                "2 × 1.5 million = 3 million", "1,500 K × 2 = 3 million", "1 M + 2 M = 3,000,000",
                "2 million × 5 million = 10 trillion", "2 × 1.5 million = 3,000,000",
                "3,000,000 ÷ 1.5 million = 2", "2 × 1,500 = 3 THOUSAND", "5 B × 2 = 10 bn")
        bad = ("3 × 5 = 15 million rows", "2,000 × 86,400 = 173.8 million", "2 × 1.5 million = 3",
               "1 million + 3 × 5 = 15", "3 × 5 = **15 MILLION** rows", "3 × 5 = 15 million美元")
        for text in good + bad:
            with self.subTest(text=text):
                result = verify_draft(text, mode="enforce")
                self.assertEqual(result["blocked"], text in bad)
                self.assertEqual(result["counts"]["checked_inline_equations"], 1)
                self.assertEqual(result["counts"]["unresolved_equations"], 0)
        for word, factor in (("hundred", 100), ("thousand", 1000), ("million", 10**6),
                             ("billion", 10**9), ("trillion", 10**12), ("mn", 10**6),
                             ("bn", 10**9), ("tn", 10**12), ("k", 1000), ("K", 1000),
                             ("M", 10**6), ("B", 10**9), ("T", 10**12)):
            with self.subTest(word=word):
                hit, = verify_draft("3 × 5 = 15 " + word)["tier_a"]
                self.assertEqual(hit["observed"], str(15 * factor))
                hit, = verify_draft("3" + word + " × 5 = 15")["tier_a"]
                self.assertEqual(hit["expected_interval"], [str(15 * factor)] * 2)
        for unit in ("ms", "min", "MB", "MiB", "GB", "TB", "MHz", "Mbps", "millionth"):
            self.check_clean("3 × 5 = 15 " + unit)
            self.check_clean("3" + unit + " × 5 = 15" + unit)
        for text in ("3 × 5 = 15 hundred thousand", "3 × 5 = 15万亿", "3 × 5 = 15百万",
                     "3 × 5 = 15 million MB", "3万 + 5 = 8", "3 × 5 = 15亿",
                     "3 million USD × 2 = 6 million USD", "3 million rows + 2 × 3 = 6"):
            with self.subTest(text=text):
                counts = self.check_clean(text)["counts"]
                self.assertEqual(counts["checked_inline_equations"], 0)
                self.assertEqual(counts["unsupported_reasons"], {"ambiguous_scale": 1})
        adjacent = verify_draft("3 × 5 = 15 million, 7 + 8 = 40")
        self.assertEqual(len(adjacent["tier_a"]), 2)
        print("Scales: 13 bidirectional multipliers, storage boundaries and ambiguous forms verified")

    def test_open_arithmetic(self):
        equations = (
            ("4,990 × 0.015 + 3 × 4.50 + 35 × 0.36", "=", "100.95", "101.95"),
            ("4,990 GB × $0.015/GB + 3 × $4.50 + 35 GB × $0.36/GB", "=", "$100.95", "$100.96"),
            ("3 GB × 1.50 美元/GB", "=", "4.50 美元", "5.00 美元"),
            ("€20.30 − €11.20", "=", "€9.10", "€9.09"),
            ("10 欧元 + 35 欧元", "=", "45 欧元", "40 欧元"),
            ("6 × 900 ÷ 2,400", "=", "2.25 秒", "3.25 秒"),
            ("750/504", "≈", "1.49 秒", "2.49 秒"),
            ("1,024 GB - 20 GB", "=", "1,004 GB", "1,002 GB"),
        )
        for expr, op, good, bad in equations:
            for value in (good, bad):
                text = f"{expr} {op} {value}"
                with self.subTest(text=text):
                    report = verify_draft(text, mode="enforce")
                    self.assertEqual(report["blocked"], value == bad)
                    self.assertEqual(report["counts"]["checked_inline_equations"], 1)
                    self.assertEqual(report["counts"]["unresolved_equations"], 0)
        examples = (
            ("项目|存储费（美元）|请求费（美元）|小计（美元）|流量费（美元）|合计（美元）",
             "A|74.85|13.50|88.35|12.60|100.95", 2),
            ("Item|Storage|Requests|Total", "A|€12.50|€0.10|€12.60", 1),
            ("项目|容量上限 (GB)|实际用量 (GB)|差额 (GB)", "甲|2,400|1,800|600", 1),
            ("Item|Cap|Actual|Headroom", "A|$140|$100|$40", 1),
        )
        for header, row, count in examples:
            for value in (row, row.rsplit("|", 1)[0] + "|" + re.sub(r"\d.*", "999", row.split("|")[-1])):
                with self.subTest(row=value):
                    report = verify_draft(table(header, value), mode="enforce")
                    self.assertEqual(report["blocked"], row != value)
                    self.assertEqual(report["counts"]["checked_cells"], count)
                    self.assertEqual(report["counts"]["numeric_tables"], 1)
        print(f"Open arithmetic: {len(equations)} equations, {len(examples)} tables, clean and mutated pairs")

    def test_billing_rows(self):
        variants = ("Total to cents", "Monthly total", "Total cost", "Subtotal", "总计（美元）", "月度合计", "小计")
        for label in variants:
            bill = table("Item|Plan A|Plan B",
                         "Storage|(5,000 − 10) × $0.015 = $74.85|(5,000 − 10) ÷ 1,000 × $6.95 = $34.6805",
                         "Writes|(4 − 1 free) × $4.50 = $13.50|All free, $0",
                         "Reads|(45 − 10 free) × $0.36 = $12.60|All free, $0",
                         "Outbound|$0|(23,000 − 3 × 5,000) × $0.01 = $80",
                         f"**{label}**|**$100.95**|**$114.68**")
            self.assertEqual(verify_draft(bill, rule_version="p2-v4")["counts"]["checked_cells"], 0)
            clean = self.check_clean(bill)["counts"]
            self.assertEqual((clean["checked_cells"], clean["checked_inline_equations"]), (2, 5))
            for old, new in (("100.95", "100.96"), ("114.68", "114.67")):
                result = verify_draft(bill.replace(old, new), mode="enforce")
                self.assertTrue(result["blocked"], label)
                self.assertEqual(len(result["tier_a"]), 1)
                self.assertEqual(result["tier_a"][0]["rule"], "subtotal" if label in ("Subtotal", "小计") else "total")
        for header in ("Item|Rate|Unit price|Mean|Multiple|Year|Threshold",
                       "项目|占比|单价|均值|倍数|年份|门槛", "Scenario|Cost", "假设|月支出"):
            n = header.count("|")
            case = table(header, "A" + "|2" * n, "B" + "|3" * n, "Total cost" + "|99" * n)
            self.assertEqual(self.check_clean(case)["counts"]["checked_cells"], 0)
        print("Billing: 7 total labels, 2 checked cells, 5 equations, 14/14 cent mutations")

    def test_billing_inline(self):
        pairs = (("$74.85 + $26.10 = **$100.95**", "100.95", "100.96"),
                 ("6 × 900 ÷ 2,400 = **2.25 秒**", "2.25", "3.25"),
                 ("$34.6805 + $80 = __$114.6805__", "114.6805", "114.6905"),
                 ("(4 − 1 free) × $4.50 = $13.50", "13.50", "13.51"),
                 ("74.85 + 26.10 = $100.95 (before tax)", "100.95", "100.96"),
                 ("780 ÷ 504 ≈ *1.548 秒*（含开销）", "1.548", "1.748"),
                 ("4,990 × $0.0185 + $26.10 = $118.415 (about $118.42)", "118.415", "118.515"))
        for text, value, wrong in pairs:
            with self.subTest(text=text):
                old = verify_draft(text, rule_version="p2-v4")
                self.assertEqual(old["counts"]["checked_inline_equations"], 0)
                for expr in (text, text.replace(value, wrong)):
                    report = verify_draft(expr, mode="enforce")
                    self.assertEqual(report["counts"]["checked_inline_equations"], 1)
                    self.assertEqual(report["counts"]["unresolved_equations"], 0)
                    self.assertEqual(report["blocked"], expr != text)
        for text in ("1 + 2 = 4(x + 1)", "1 + 2 = 5 (before tax) × 2", "$14+28=72$",
                     "€10 + $10 = **$40**", "20 GB + 10 GB = **40 秒**", "2 × free = $14"):
            self.assertEqual(self.check_clean(text)["counts"]["checked_inline_equations"], 0)
        print(f"Billing: {len(pairs)} equations from 0 to 1 checked, all mutations blocked")

    def test_coverage_disclosure(self):
        for text in ("2 GB + 4 秒 = 1 GB", "€10 + $10 = $40", "2 GB × 1024 = 2048 MB",
                     "3 × rate = $99", "2/0 = 1", table("Item|Cost", "A|14"),
                     table("项目|单价|数量|合计", "甲|10|10|100"), table("Item|Budget|Actual|Total", "A|$30|$8|$8")):
            with self.subTest(text=text):
                report = self.check_clean(text)
                brief = compact_preflight(report)
                self.assertEqual((brief["checked_cells"], brief["checked_inline_equations"]), (0, 0))
                self.assertGreater(brief["numeric_tables"] + brief["unresolved_equations"], 0)
                self.assertIn("arithmetic_coverage_zero", [note["rule"] for note in brief["tier_b"]])
        for text in ("5 × 5 = 25", "Only text.", "https://example.org/1+2=3"):
            self.assertNotIn("arithmetic_coverage_zero", [note["rule"] for note in self.check_clean(text)["tier_b"]])
        for version in SUPPORTED_RULE_VERSIONS[:3]:
            old = verify_draft("20 × 5 = $300", rule_version=version)
            self.assertNotIn("numeric_tables", old["counts"])
            self.assertNotIn("checked_inline_equations", compact_preflight(old))

    def test_static_fragments(self):
        html = ('<h2 id="Details">A</h2><a name="16-6-0"></a><p id="cypress-run-spec-lt-spec-gt">B</p>'
                '<h3 id="中文">C</h3>')
        self.assertEqual(check_fragment("#16-6-0", html), {"status": "matched"})
        self.assertEqual(check_fragment("#%E4%B8%AD%E6%96%87", html)["status"], "matched")
        for old, target in (("details", "Details"), ("1660", "16-6-0"),
                            ("cypress-run---spec-spec", "cypress-run-spec-lt-spec-gt")):
            self.assertEqual(check_fragment("https://example.org/#" + old, html),
                             {"status": "fragment_mismatch", "suggested_fragment": target})
        for text in (html, html + '<p id="DETAILS">D</p>'):
            self.assertEqual(check_fragment("#unrelated", text), {"status": "fragment_mismatch"})
        self.assertEqual(check_fragment("#details", html + '<p id="DETAILS">D</p>'), {"status": "fragment_mismatch"})
        self.assertEqual(check_fragment("#x", '<div id="app"></div><script>run()</script>')["status"],
                         "script_rendered_or_unverified")
        self.assertEqual(check_fragment("#x", None)["status"], "unreachable_or_missing")
        md = "# How to run\n\n~~~\n# Ignored\n~~~\nHow to run\n---\n"
        self.assertEqual(check_fragment("#how-to-run-1", md, kind="markdown")["status"], "matched")
        self.assertEqual(check_fragment("#ignored", md, kind="markdown")["status"], "fragment_mismatch")
        for text in ('<a id="section"></a>', '## Topic {#section}'):
            self.assertEqual(check_fragment("#section", text, kind="markdown")["status"], "matched")
        alias = '<a name="recovery"></a><h1 id="recovery">WAL</h1>'
        self.assertEqual(check_fragment("#recovery", alias), {"status": "matched"})
        self.assertEqual(check_fragment("#recovery", alias * 2)["status"], "script_rendered_or_unverified")
        self.assertEqual(check_fragment("#1660", html + '<p id="16-60">Alt</p>'), {"status": "fragment_mismatch"})
        github = "https://github.com/org/repo/blob/main/source.ts"
        for url, kind in ((github + "#L138", "github_lines"), (github + "#L138-L178", "github_lines"),
                          ("https://example.org/a.pdf#page=14", "pdf_page"),
                          ("https://example.org/TXT/PDF/?uri=test#page=14", "pdf_page")):
            self.assertEqual(check_fragment(url, html), {"status": "script_rendered_or_unverified", "locator": kind})
            self.assertEqual(check_fragment(url, None), {"status": "unreachable_or_missing"})
        self.assertEqual(check_fragment("a.PDF#page=14", b"%PDF-\xff")["locator"], "pdf_page")
        for url in (github.replace("github.com", "github.com.example.org") + "#L138", github + "#L0",
                    "https://example.org/a.pdf#page=0", "https://example.org/index.html#page=14"):
            self.assertEqual(check_fragment(url, html), {"status": "fragment_mismatch"})
        print("Static fragments: 4 states, 3 unique fixes, id/name alias, GitHub lines and PDF pages distinguished")

    def test_preview_inherits_mutations(self):
        self.assertLess(RULE_CAPABILITIES["p2-v6"], RULE_CAPABILITIES["p2-v7"])
        with patch("verify_draft.RULE_VERSION", "p2-v7"):
            self.test_mutations()
            self.test_open_arithmetic()
            self.test_billing_inline()
            self.test_billing_rows()

    def test_preview_units(self):
        def check(text, blocked):
            result = verify_draft(text, rule_version="p2-v7", mode="enforce")
            self.assertEqual(result["blocked"], blocked, (text, result))
            self.assertEqual(result["counts"]["checked_inline_equations"], 1, (text, result))
        check("3 × 5 = 15 million rows", True)
        check("2,000 × 86,400 = 172.8 million", False)
        for prefix in ("¥", "￥", "人民币", "CNY ", "RMB ", "£", "GBP ", "HK$"):
            for result in ("30", "31"):
                check(f"{prefix}10 + {prefix}20 = {prefix}{result}", result != "30")
                report = verify_draft(table("Item|Amount", f"A|{prefix}10", f"B|{prefix}20",
                                            f"Total|{prefix}{result}"), rule_version="p2-v7")
                self.assertEqual(report["counts"]["checked_cells"], 1, report)
                self.assertEqual(report["would_block"], result != "30")
        for word, value in zip("百千万亿", (100, 1000, 10000, 10**8)):
            check(f"2{word}元 + 1元 = {value*2+1}元", False)
            check(f"3 × 5 = 15{word}元", True)
        check("10.2元 + 10.2元 = 20.5元", False)
        check("10元 + 10元 = 21元", True)
        check("£10.00 + £20.00 = £30.01", True)
        squared = verify_draft("¥10 × ¥20 = ¥200", rule_version="p2-v7")
        self.assertEqual(squared["counts"]["unsupported_reasons"], {"compound_currency": 1})
        mixed = verify_draft("HK$5 + £2 = £7", rule_version="p2-v7")
        self.assertEqual(mixed["counts"]["checked_inline_equations"], 0)
        self.assertTrue(mixed["unsupported"])

    def test_summary_period_direction_and_markdown(self):
        cn = table("公司|指标|上期|本期", "甲|营收（元）|100|80")
        en = table("Company|Metric|Prior|Current", "Alpha|Revenue ($)|60|80")

        def rules(claim, data=cn, title="# 摘要", section="# Results"):
            text = f"{title}\n{claim}\n\n{section}\n{data}"
            return [f["rule"] for f in verify_draft(text, rule_version="p2-v7", mode="enforce")["tier_a"]]

        value, direction = "table_prose_value", "table_prose_direction"
        self.assertEqual(rules("甲营收增长20元。", cn.replace("100|80", "100|120")), [])
        self.assertEqual(rules("甲营收减少了20元。"), [])
        self.assertEqual(rules("甲营收增长20元。"), [direction])
        self.assertEqual(rules("甲营收上升至无法确定的数值 [S1]。"), [direction])
        self.assertEqual(rules("Alpha's revenue was $60.", en), [])
        self.assertEqual(rules("Alpha's revenue increased by $20.", en), [])
        self.assertEqual(rules("Alpha's revenue fell to $60.", en), [value, direction])
        for heading in ("# Downside Stress Scenario", "# 2022年结果", "# 历史数据\n## 收入"):
            self.assertEqual(rules("Alpha's revenue is $99.", en, section=heading), [])
        for title in ("## 1. 摘要", "## 五、结论", "摘要\n===", "## 1. Executive Summary\n### Key Findings"):
            self.assertEqual(rules("甲营收上升至99元 [S1]。", title=title), [value, direction])
        for claim in ("- Alpha's revenue is $99.", "**Alpha**'s revenue is **$99**."):
            self.assertEqual(rules(claim, en, "# Executive Summary", "Detailed Results\n---"), [value])
        single = table("公司|营收（元）", "甲|80", "乙|60")
        self.assertEqual(rules("综上所述，甲营收为99元，乙营收为77元。", single), [value, value])
        self.assertEqual(rules("甲营收为0.99亿美元。", table("公司|营收（万美元）", "甲|8000")), [value])

    def test_preview_scaled_amounts_and_table_references(self):
        for sentence in ("Combined budget is $1.04 million + $1.04 million = $2.09 million.",
                         "合计为 1.04万元 + 1.04万元 = 2.09万元。"):
            result = verify_draft(sentence, rule_version="p2-v7")
            self.assertFalse(result["tier_a"], result)
            self.assertEqual(result["counts"]["checked_inline_equations"], 1)
            self.assertTrue(verify_draft(sentence.replace("2.09", "2.19"), rule_version="p2-v7")["tier_a"])
        self.assertTrue(verify_draft(table("项目|金额（万元）", "收入|20", "调整|(5)", "合计|99"),
                                     rule_version="p2-v7")["tier_a"])
        self.assertFalse(verify_draft("Comparing Table 2 – 1 = 0 baseline delta.", rule_version="p2-v7")["tier_a"])
        result = verify_draft(table("Model|License", "A|MIT", "B|Apache"), rule_version="p2-v7")
        self.assertEqual(compact_preflight(result)["checked_non_additive"], result["counts"]["checked_non_additive"])

    def test_preview_escalation(self):
        import review_layers
        cases = ROOT / "tests/fixtures/contract_fixtures/contract4_heldout/cases.json"
        sample = next(x for x in json.loads(cases.read_bytes()) if x["case"] == "tables")
        receipt, _ = review_layers.preflight(sample["report"], None, "final.md", rule_version="p2-v7")
        self.assertEqual(receipt["unsupported_count"], 3)
        self.assertEqual(review_layers.static_decision(receipt, [], False, [])["layer"], 2)

    def test_preview_context_and_remapping(self):
        money = table("公司|指标|上期|本期", "甲|营收|100元|80元")
        base = "## 数据\n" + money + "\n## 结论\n甲营收上升至99元。\n\n14+28=0\n"
        def scan(text, previous=None):
            with patch("verify_draft.perf_counter", return_value=0):
                return verify_draft(text, rule_version="p2-v7", previous_ir=previous, mode="enforce")
        self.assertEqual({f["rule"] for f in scan(base)["tier_a"]},
                         {"table_prose_value", "table_prose_direction", "inline_arithmetic"})
        prior = DocumentIR(base)
        for text in ("## Intro\n" + table("Item|Amount", "A|1", "Total|5") + "\n" + base,
                     base.replace("结论", "讨论"), base.replace("14+28=0", "").replace("## 数据", "14+28=0\n## 数据")):
            self.assertEqual(scan(text, prior), scan(text))
        for claim in ("乙营收上升至99元", "甲营收下降至80元", "甲预计营收上升至99元", "甲上期营收为100元"):
            self.assertFalse(scan("## 数据\n" + money + "\n## 摘要\n" + claim)["tier_a"])
        attrs = table("产品|颜色|地区", "A|蓝|北京", "B|绿|上海")
        note = "数据来源：" + "统计局公开发布的按地区分类抽样调查原始资料" * 3
        def repeated(block):
            return scan("## A\n" + block + "\n\n## B\n" + block)
        clean = repeated(attrs + "\n" + note)
        self.assertFalse(clean["tier_a"])
        self.assertEqual(clean["counts"]["checked_non_additive"], 2)
        self.assertTrue(repeated(note)["tier_a"])
        self.assertTrue(repeated(attrs + "\n" + note * 4)["tier_a"])
        self.assertEqual(scan((table("项目|本期", "A|5") + "\n") * 3)["counts"]["unsupported"], 3)

    def test_mutations(self):
        scores = {f"M{i}": [] for i in range(1, 8)}

        def score(group, matched, label):
            scores[group].append(bool(matched))
            if not matched:
                print(f"MISS {group}.{len(scores[group])} {label}")

        seen = set()
        for group, rule, good, bad in prose_pairs():
            self.assertNotEqual(good, bad)
            self.assertNotIn(bad, seen)
            seen.add(bad)
            control = self.check_clean(good)
            if group == "M1":
                self.assertEqual(control["counts"]["checked_cells"], 1)
            result = verify_draft(bad, mode="enforce")
            score(group, result["blocked"] and not result["ok"] and
                  any(f["rule"] == rule for f in result["tier_a"]), rule)
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            root = home / "receipts"
            root.mkdir()
            for rule, line in ledger_pairs(root):
                before = snapshot(root)
                result = verify_draft("Receipt", root=root, mode="enforce")
                self.assertEqual(before, snapshot(root))
                score("M6", result["blocked"] and not result["ok"] and
                      any((f["rule"], f["line"]) == (rule, line) for f in result["tier_a"]), rule)
            self.assertEqual(self.check_clean("Receipt", root)["calc_ledger"]["fresh"], 1)

            # Pending requirements on this route must be resolved even when the text is in range.
            workflow.start(home, "case", BRIEF, route="review_only")
            root = home / "case"
            (root / "final.md").write_text("one two 三", encoding="utf-8")
            requirements = root / "state/requirements.jsonl"
            for unit, count in (("whitespace_words", 3), ("nonwhitespace_characters", 7)):
                def check(status, **bounds):
                    row = dict(requirement_id="L", summary="Agreed range", status=status,
                               evidence="final.md" if status == "satisfied" else "",
                               length_constraint=dict(unit=unit, scope="whole_artifact", **bounds))
                    requirements.write_text(json.dumps(row) + "\n", encoding="utf-8")
                    return workflow.check_draft(home, "case", enforce=True)
                self.assertTrue(check("satisfied", min=count, max=count)["ok"])
                for status, bounds in (("satisfied", dict(min=count + 1)), ("satisfied", dict(max=count - 1)),
                                       ("pending", dict(min=count, max=count))):
                    result = check(status, **bounds)
                    expected = "status: pending" if status == "pending" else "outside declared bounds"
                    score("M7", not result["ok"] and not result["preflight"]["blocked"] and
                          result["length_checks"][0]["actual"] == count and
                          any(expected in msg for msg in result["errors"]), expected)
            requirements.write_text("", encoding="utf-8")
            (root / "data/source_registry.csv").write_text("source_id,title\nS1,A\nCP02,B\n", encoding="utf-8")
            for label, lead in (("S99", "Source "), ("CP03", "依据 "), ("S02", "- "), ("CP8", "Note "),
                                ("S3", "## Evidence "), ("CP100", "Exhibit ")):
                self.assertEqual(self.check_clean(lead + "[S1] [CP02]", root)["tier_b"], [])
                result = self.check_clean(lead + "[" + label + "]", root)
                score("M7", any(r["rule"] == "undefined_source" and r["source_id"] == label
                                for r in result["tier_b"]), label)

        all_cases = [hit for rows in scores.values() for hit in rows]
        for group, rows in [*scores.items(), ("Total", all_cases)]:
            print(f"{group}: {sum(rows)}/{len(rows)} ({sum(rows)/len(rows):.1%})")
        self.assertGreaterEqual(len(all_cases), 84)
        self.assertGreaterEqual(100 * sum(all_cases), 95 * len(all_cases))
        for group, hits in scores.items():
            self.assertGreaterEqual(len(hits), 12)
            threshold = 100 if group in {"M1", "M2", "M3", "M4", "M5", "M6"} else 90
            self.assertGreaterEqual(100 * sum(hits), threshold * len(hits), group)

    def test_archive(self):
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=ROOT,
                                           env=dict(os.environ, GIT_NO_LAZY_FETCH="1")).decode("utf-8")
        prefix = "evals/studies/2026-11-09-long-research/reports/"
        paths = [p for p in git("ls-tree", "-r", "--name-only", ARCHIVE, prefix).splitlines()
                 if re.fullmatch(re.escape(prefix) + r"[^/]+/final\.md", p)]
        self.assertEqual(len(paths), 15)
        for path in paths:
            text = git("show", ARCHIVE + ":" + path)
            self.assertTrue(text.strip())
            live = self.check_clean(text)
            self.assertFalse(verify_draft(text, rule_version="p2-v7")["tier_a"], path)
            prior = verify_draft(text, rule_version="p2-v2")
            self.assertEqual(live["counts"]["unsupported_reasons"], prior["counts"]["unsupported_reasons"])
        print("Archive b88f513: 15/15 clean, false blocks 0/15 (Git objects only)")

    def test_historical_pairs(self):
        fixtures = ROOT / "tests/fixtures/contract_fixtures"
        originals = sorted((fixtures / "repetition/originals").glob("*.md"))
        repairs = sorted((fixtures / "repetition/repairs").glob("*.md"))
        self.assertEqual(len(originals), 4)
        self.assertEqual([p.name for p in originals], [p.name for p in repairs])
        for original, repair in zip(originals, repairs):
            report = verify_draft(original.read_text(encoding="utf-8"), mode="enforce")
            self.assertTrue(report["blocked"])
            self.assertIn("repeated_paragraph", [f["rule"] for f in report["tier_a"]])
            self.check_clean(repair.read_text(encoding="utf-8"))
        print("Repetition: originals 4/4, repairs blocked 0/4")
        truth = json.loads((fixtures / "calc_truth/microdrama_calc_truth.json").read_text(encoding="utf-8"))
        cases = {c["id"]: c for c in truth["cases"]}
        self.assertEqual(len(truth["counterexamples"]), 2)
        for error in truth["counterexamples"]:
            case = cases[error["correct_case"]]
            v = case["variables"]
            if case["id"] == "single_charge":
                def draft(amount):
                    return table("项目|金额(元)", f"分佣|{v['commission']}", f"分账|{v['share']}", f"合计|{amount}")
                expected = "total"
            else:
                self.assertEqual(case["id"], "net")
                def draft(amount):
                    return table("收入|成本|净额", f"{v['share']}|{v['promotion']+v['production']}|{amount}")
                expected = "net"
            self.assertEqual(self.check_clean(draft(case["expected"]))["counts"]["checked_cells"], 1)
            report = verify_draft(draft(error["incorrect"]), mode="enforce")
            self.assertTrue(report["blocked"])
            self.assertEqual([x["rule"] for x in report["tier_a"]], [expected])
        print("Microdrama: wrong accounting 2/2, correct controls blocked 0/2")


if __name__ == "__main__":
    unittest.main()
