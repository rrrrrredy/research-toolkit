"""Synthetic offline audit controls. Use --pinned for the v4.0.0 Git differential."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import benchmark_metrics
from benchmark_shadow import assess_shadow, SHADOW_SCORER_VERSION
from benchmark_transport import canonical
from check_research_workflow import BRIEF
from eval_controls import offline
import record_changes
import research_host
import research_workflow as workflow
from review_runner import build_review_messages
from section_graph import checksum, expand_report_alias
import task_context
from task_lock import task_lock
from task_storage import digest

ROOT = Path(__file__).resolve().parents[1]
BASE = "91a617eb14a34e9d838753f30cdcf7e4c3e7e205"
CASE = json.loads((ROOT / "evals/cases/metric_polarity_audit_zh.json").read_bytes())
PINNED = {}


def export_baseline(folder):
    for name in ("record_changes", "research_records", "task_context"):
        path = folder / (name + ".py")
        path.write_bytes(subprocess.check_output(["git", "show", f"{BASE}:scripts/{path.name}"], cwd=ROOT))


def hashes(root):
    return {p.relative_to(root): hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob("*") if p.is_file()}


def counted(name, call):
    count = 0

    def observer(frame, event, arg):
        nonlocal count
        if event == "call" and frame.f_code.co_name == name:
            count += 1

    previous = sys.getprofile()
    sys.setprofile(observer)
    try:
        return call(), count
    finally:
        sys.setprofile(previous)


def packet(messages):
    return json.loads(messages[1]["content"].split("\n")[1])


class AuditTests(unittest.TestCase):
    def setUp(self):
        offline()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home / "case"
        workflow.start(self.home, "case", BRIEF, route="deep")

    def test_impact(self):
        root = self.root
        url = "https://example.org/a?b=1"
        (root / "data/source_registry.csv").write_text(
            f"source_id,url\nS1,{url}\nS10,{url}0\nS2,\nS3,broken.+(\n", encoding="utf-8")
        (root / "data/claims_registry.csv").write_text(
            "claim_id,claim,supporting_sources,counter_evidence\n"
            "C2,同一主张,S1;S2,S10|unknown\nC1,同一主张,S1,S3\nC3,,S10,\nC4,untouched,S9,\n",
            encoding="utf-8")
        summary = {"records": {"claims": {"added": ["C2", "C1"]},
                               "sources": {"modified": ["S10", "S3", "S99"]}}}
        first = "同一主张 [S2] [S1] [S1] [S10] [unknown]"
        boundary = [url + c for c in ("", " ", ")", "<", ">", "]", '"', "'", "\t", "0", "z", "/", ",", ".")]
        for newline in ("\n", "\r\n"):
            for lines in (["# 标题", first, "", *boundary, "broken.+(", "## B", url + "z " + url,
                           "同一\u2028主张\u2028# 尾声\u2028[S1]"], [first] * 25, ["no hit [S100] " + url + "suffix"], []):
                (root / "final.md").write_bytes(newline.join(lines).encode())
                before = hashes(root)
                args = root, summary, "final.md"
                with task_lock(root, read_only=True):
                    result = record_changes.impact_view(*args)
                if PINNED:
                    with task_lock(root, read_only=True):
                        old = PINNED["record_changes"]["impact_view"](*args)
                    self.assertEqual(canonical(result), canonical(old))
                self.assertEqual(before, hashes(root))
                a, b, c = result["affected_claims"]
                self.assertEqual([x["claim_id"] for x in (a, b, c)], ["C2", "C1", "C3"])
                if len(lines) <= 1:
                    self.assertFalse(any(x["locations"] for x in (a, b, c)))
                else:
                    self.assertEqual(a["locations"][0]["matched_by"],
                                     ["claim_text", "source_link:S1", "source_link:S10", "source_link:S2"])
                    self.assertEqual(b["locations"][0]["context_ref"]["claim_id"], "C2")
                    if lines[0] == first:
                        self.assertEqual([len(x["locations"]) for x in (a, b, c)], [25] * 3)
                    else:
                        self.assertEqual([x["line"] for x in b["locations"]],
                                         [2, *range(4, 13), 18, 20, 24])
                        self.assertEqual(b["locations"][-1]["heading"], "尾声")
                        self.assertEqual([x["line"] for x in c["locations"]], [2, 13])

    def test_host_preparation(self):
        root = self.root
        workflow.save_text(root, "depot.md", "The depot shipped twelve units.")
        source = dict(source_id="S1", title="Depot", url="https://example.org/depot", source_type="primary",
                      read_scope="full_text", read_evidence="depot.md")
        self.assertTrue(workflow.save_records(self.home, "case", sources=[source])["ok"])
        work = dict(unit_id="branch", question="How many shipments?", source_ids=["S1"])
        job = dict(work=work, identity="branch", draft={"path": "analysis/branch.md", "kind": "analysis"})
        with patch.object(research_host, "open_session"):
            host = research_host.ResearchHost(self.home, "case", host="codex")
        with patch("record_changes.latest_changes", side_effect=AssertionError("redundant scan")), \
                patch("task_reading.reading_view", side_effect=AssertionError("unguided write")), \
                patch.object(research_host, "reading_view", wraps=research_host.reading_view) as write:
            host._work_prompt(job)
        write.assert_called_once()
        event = task_context.prepared_work(root, "branch")
        self.assertEqual(event["based_on"], job["context"]["inputs"])
        self.assertEqual(event["input_version"], job["context"]["input_version"])
        self.assertTrue((root / job["reading_ref"]["path"]).is_file())
        full = workflow.status(self.home, "case", stage="analyze", work=work)
        self.assertTrue({"changes", "reading_ref", "progress", "work_context", "routing"} <= full.keys())
        self.assertEqual(write.call_args.args[1], {**full["work_context"], "guidance": full["guidance"]})
        self.assertEqual(len([e for e in record_changes.history(root, outcome="prepared")
                              if e["operation"] == "prepare_work"]), 1)
        with self.assertRaises(ValueError):
            workflow._prepare_host_work(self.home, "case", "en", stage="final", work=work)
        print("Host preparation: 0 change scans, 1 guided reading, 1 retained preparation")

    def test_save_dag(self):
        def draft(i, parents):
            return dict(path=f"analysis/n{i}.md", content=f"Research note {i}: dependencies under review.\n",
                        kind="analysis", complete=False, unit_id=f"n{i}", host_task=f"writer-{i}",
                        depends_on=[f"n{j}" for j in parents])

        def save(i, parents):
            return workflow.save_records(self.home, "case", draft=draft(i, parents))

        for i in range(1, 17):
            self.assertTrue(save(i, range(1, i))["ok"])
        if PINNED:
            with task_lock(self.root):
                old, count = counted("cyclic", lambda: PINNED["research_records"]["save_records"](
                    self.root, draft=draft(17, range(1, 17))))
            self.assertTrue(old["ok"])
            self.assertEqual(count, 65536)
            print("v4.0.0 cyclic calls:", count)
        result, count = counted("cyclic", lambda: save(17, range(1, 17)))
        self.assertTrue(result["ok"])
        self.assertEqual(count, 137)
        print("DAG: 17 nodes, 136 edges, cyclic calls:", count)
        cycle = save(1, [17])
        self.assertFalse(cycle["ok"])
        self.assertIn("cyclic dependency", str(cycle["errors"]))
        if PINNED:
            with task_lock(self.root):
                old = PINNED["research_records"]["save_records"](self.root, draft=draft(1, [17]))
            self.assertEqual(old["errors"], cycle["errors"])

    def test_dependency_verdicts(self):
        root = self.root
        nodes = [dict(outcome="saved", artifact=f"{i}.md", artifact_kind="analysis", artifact_sha256="current",
                      unit_id=str(i), unit_complete=True, depends_on=[str(j) for j in range(i)])
                 for i in range(17)]
        reviews = {str(i): dict(ok=True, artifact_sha256="current", input_version="v") for i in range(17)}
        plans = {k: dict(artifact=f"{k}.md", **review) for k, review in reviews.items()}
        state = dict(unit_reviews=reviews, unit_review_plans=plans)

        def inspect(rows):
            (root / "logs/activity.jsonl").write_text("".join(canonical(r) + "\n" for r in rows), encoding="utf-8")
            with patch("host_review.checked_files"), patch("record_changes.input_digest", return_value="current"):
                with task_lock(root, read_only=True):
                    result, calls = counted("inspect_unit", lambda: task_context.research_outputs(root, [], state))
                if PINNED:
                    with task_lock(root, read_only=True):
                        old = PINNED["task_context"]["research_outputs"](root, [], state)
                    self.assertEqual(canonical(result), canonical(old))
            self.assertLessEqual(calls, len(rows) + 2 * sum(len(r["depends_on"]) for r in rows))
            return result

        self.assertFalse(any(r["readiness_issues"] for r in inspect(nodes)))
        for change, issue in ((dict(unit_complete=False), "not_complete"),
                              (dict(based_on={"source.md": "stale"}), "inputs_changed"),
                              (dict(artifact_sha256="stale"), "artifact_changed"),
                              (dict(dependency_versions={"missing": "old"}), "dependency_version_changed"),
                              (dict(depends_on=["missing"]), "dependency_pending"),
                              (dict(depends_on=["3"]), "dependency_pending")):
            rows = inspect([{**nodes[0], **change}, *nodes[1:4]])
            self.assertIn(issue, rows[0]["readiness_issues"])
            self.assertIn("dependency_pending", rows[-1]["readiness_issues"])
            if change.get("depends_on") == ["missing"]:
                self.assertEqual(rows[0]["dependencies"][0]["issues"], ["not_registered"])
        reviews["0"]["ok"] = False
        rows = inspect(nodes[:4])
        self.assertEqual(rows[0]["readiness_issues"], ["independent_review_pending"])
        self.assertEqual(rows[3]["readiness_issues"], ["dependency_pending"])
        reviews["0"]["ok"] = True
        self.assertFalse(inspect(nodes[:4])[3]["readiness_issues"])

    def test_wire(self):
        report = "# 中文 <report>\nFull manuscript.\n"
        full = dict(scope="full_report", report=report, report_path="final.md",
                    research_outputs=[dict(path="final.md", kind="report")],
                    analyses={"final.md": report, "other.md": report})
        request = dict(assignment=full, role="reviewer", instruction_version=2)
        request["assignment_version"] = digest(request)
        before = deepcopy(request)
        wire = build_review_messages(request)
        copy = packet(wire)
        self.assertEqual(copy["analyses"]["final.md"], dict(same_as="report", sha256=checksum(report)))
        self.assertEqual(copy["analyses"]["other.md"], report)
        self.assertEqual(expand_report_alias(copy), full)
        self.assertEqual(request, before)
        self.assertEqual(json.loads(wire[2]["content"])["assignment_version"], request["assignment_version"])
        for change in (dict(report="changed"), dict(research_outputs=[]), dict(scope="other")):
            with self.assertRaises(ValueError):
                expand_report_alias({**copy, **change})
            altered = {**full, **change}
            self.assertEqual(packet(build_review_messages(dict(assignment=altered, instruction_version=2))), altered)
        legacy = dict(role="reviewer", assignment=full)
        self.assertEqual(packet(build_review_messages(legacy)), full)
        self.assertEqual(packet(build_review_messages(legacy, instruction_version=2)), copy)
        blind = dict(phase="blind", assignment=dict(report=report, report_path="final.md"))
        self.assertEqual(build_review_messages(blind), build_review_messages(blind, instruction_version=2))
        with self.assertRaises(ValueError):
            build_review_messages({**request, "phase": "blind"})
        with self.assertRaises(ValueError):
            build_review_messages({**request, "role": "verifier"})

    def test_shadow(self):
        header = "| 站点 | 缺失率变化（百分点） | 完整率变化(pp) | 缺失率相对变化(%) |"
        row = "| 东站 | +2.00 | −2.00 | +20.00 |"
        text = "本期减上期\n" + header + "\n|---|---|---|---|\n" + row + "\n" + "复核。" * 70
        original = benchmark_metrics.assess(CASE, text, True)
        self.assertFalse(original["anchors"]["东站"])
        shadow = assess_shadow(CASE, text, True)
        self.assertEqual(shadow["scorer_version"], SHADOW_SCORER_VERSION)
        self.assertTrue(shadow["anchors"]["东站"])
        self.assertEqual(shadow["APS"], original["APS"] + 1 / 16)
        self.assertEqual(benchmark_metrics.assess(CASE, text, True), original)
        self.assertEqual(assess_shadow(CASE, text, False)["APS"], 0)
        for wrong in (text.replace("+2.00", "-2.00"), text.replace("百分点", "%"),
                      text.replace("+2.00", "+2.00%"), text.replace("相对变化(%)", "相对变化"),
                      text.replace("本期减上期", "上期减本期"), text.replace("本期减上期", "以本期为基期"),
                      text.replace("+20.00", "+16.67"), text.replace(row, row + "\n" + row.replace("+2", "-2")),
                      text.replace("完整率变化", "缺失率变化"), text.replace("+2.00", "2.00")):
            self.assertFalse(assess_shadow(CASE, wrong, True)["anchors"]["东站"])
        mixed = text.replace("+2.00", "+2.00pp").replace("−2.00", "−2.00个百分点").replace("+20.00", "+20.00%")
        self.assertTrue(assess_shadow(CASE, mixed, True)["anchors"]["东站"])
        self.assertFalse(assess_shadow(CASE, mixed.replace("百分点）", "%）"), True)["anchors"]["东站"])


if __name__ == "__main__":
    if "--pinned" in sys.argv:
        sys.argv.remove("--pinned")
        with tempfile.TemporaryDirectory() as tmp:
            export_baseline(Path(tmp))
            PINNED.update({p.stem: runpy.run_path(str(p)) for p in Path(tmp).glob("*.py")})
    unittest.main(failfast=True, verbosity=2)
