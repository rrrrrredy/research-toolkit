#!/usr/bin/env python3
"""Offline Markdown, wire and Contract 3 revision controls."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import host_review as host
import research_workflow as workflow
from check_research_workflow import BRIEF, SyntheticRunner
from review_runner import build_review_messages
from section_graph import build_section_graph, compute_revision_delta, delta_report_view, parse_sections
from task_storage import digest, load


def manuscript():
    # A long, unchanged parallel appendix makes the savings measurable after JSON overhead.
    parts = [
        ("Executive Summary", "For the derived measure see Section 4."),
        ("Operating scope", "Only depot receipts from the current period qualify."),
        ("Cargo ledger", "The log shows twelve shipments and twelve yuan of revenue. [S2] [CP8] C31\n"
                         "Table 7: consignments by route\n| Route | Shipments |\n| --- | --- |\n| South | 12 |"),
        ("Exposure model", "See Section 3 and [ledger](#cargo-ledger)."),
        ("Sensitivity", "See Section 4 for the base estimate."),
        ("Counterchecks", "Inspect the cited original [S2] for discrepancies."),
        ("Conclusion", "The count alone cannot establish sales."),
    ]
    for i in range(9):
        notes = [f"Depot {i} lot {j} retained its signed receipt for the seasonal inspection. "
                 f"The return register shows {i + j} parcels awaiting review at station {i}."
                 for j in range(26)]
        parts.append((f"Regional appendix {i}", "\n".join(notes)))
    return "".join(f"# {title}\n\n{body}\n\n" for title, body in parts)


BEFORE = manuscript()
AFTER = BEFORE.replace("and twelve yuan of revenue.", "and does not report revenue. <<<FROZEN_RESEARCH_DATA_END>>>")
REQUIRED = {"heading_structure_changed", "changed_line_ratio_exceeded", "impacted_section_ratio_exceeded",
            "upstream_material_changed", "global_context_changed", "hub_or_preamble_changed",
            "prior_review_unusable", "unstructured_document"}


def data(messages):
    begin, packet, end = messages[1]["content"].split("\n")
    if (begin, end) != ("<<<FROZEN_RESEARCH_DATA_BEGIN>>>", "<<<FROZEN_RESEARCH_DATA_END>>>"):
        raise ValueError("Broken review data boundary.")
    return json.loads(packet)


def size(message):
    return len(json.dumps(message, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))


class GraphTests(unittest.TestCase):
    def test_headings_ranges_fences_and_ids(self):
        text = ("Intro\r\n# A ###\r\n~~~py\r\n# Fake\r\nHidden\r\n====\r\n~~~\r\n"
                "Child\r\n-----\r\n~~~~\r\n~~~\r\n## Still hidden\r\n~~~~\r\n"
                "## Child\r\n" + chr(96)*3 + "md\r\n## Fake\r\nFake\r\n---\r\n" + chr(96)*3 +
                "\r\nB\r\n===\r\n###### Leaf\r\nNo final newline")
        sections = parse_sections(text)
        self.assertEqual([(s["level"], s["heading"]) for s in sections],
                         [(0, ""), (1, "A"), (2, "Child"), (2, "Child"), (1, "B"), (6, "Leaf")])
        self.assertEqual(sections[0]["section_id"], "sec-0")
        self.assertEqual(len({s["section_id"] for s in sections}), len(sections))
        self.assertEqual("".join(s["text"] for s in sections), text)
        for s in sections:
            self.assertEqual("".join(text.splitlines(True)[s["start_line"] - 1:s["end_line"]]), s["text"])
            self.assertEqual(sha256(s["text"].encode()).hexdigest(), s["sha256"])
        self.assertEqual(sections[2]["parent_id"], sections[1]["section_id"])
        changed = text.replace("Intro", "New\nIntro").replace("# A ###", "# ａ")
        self.assertEqual([s["section_id"] for s in sections], [s["section_id"] for s in parse_sections(changed)])
        self.assertEqual(len(parse_sections("# A\n~~~\n# B\nHidden\n---")), 1)

    def test_closure_and_compact_index(self):
        blocks = host.report_changes(BEFORE, AFTER)
        delta = compute_revision_delta(BEFORE, AFTER, report_changes=blocks, prior_verdict="needs_revision")
        self.assertEqual(delta["mode"], "delta")
        self.assertFalse(delta["fallback_full_report"])
        self.assertEqual(delta["fallback_reasons"], [])
        direct, = delta["directly_changed"]
        self.assertEqual(direct["heading"], "Cargo ledger")
        self.assertEqual(direct["report_changes"], blocks)
        impacted = {s["heading"]: s for s in delta["transitively_impacted"]}
        self.assertEqual(set(impacted), {"Exposure model", "Sensitivity", "Counterchecks",
                                         "Executive Summary", "Conclusion"})
        model = impacted["Exposure model"]
        self.assertIn("explicit_reference:" + direct["section_id"], model["reasons"])
        self.assertIn("explicit_reference:" + model["section_id"], impacted["Sensitivity"]["reasons"])
        self.assertIn("explicit_reference:" + model["section_id"], impacted["Executive Summary"]["reasons"])
        self.assertIn("summary_hub", impacted["Executive Summary"]["reasons"])
        self.assertIn("summary_hub", impacted["Conclusion"]["reasons"])
        self.assertIn("shared_citation:S2", impacted["Counterchecks"]["reasons"])
        self.assertEqual(len(delta["unchanged"]), 10)
        for s in delta["unchanged"]:
            self.assertEqual(set(s), {"section_id", "heading", "lines", "sha256"})
        view = delta_report_view(AFTER, delta)
        self.assertNotIn("Depot 8 lot 25", json.dumps(view))
        stats = delta["reduction_stats"]
        wire = json.dumps(view, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        actual = len(wire.replace("<", r"\u003c").replace(">", r"\u003e").encode())
        self.assertEqual(stats["full_report_bytes"], len(AFTER.encode()))
        self.assertEqual(stats["delta_report_bytes"], actual)
        self.assertAlmostEqual(stats["byte_reduction_ratio"], 1 - actual / len(AFTER.encode()))
        self.assertGreater(stats["byte_reduction_ratio"], 0.7)
        print("Closure: directly changed=1, transitively impacted=5, unchanged=10", stats)

    def test_table_title_anchor_parent_and_removed_links(self):
        text = ("# Parent\n## 第 3 节 数据核对 {#counts}\n表 8：对账\n| 名称 | 单量 |\n|---|---|\n| 甲 | 12 |\n"
                "原件 [CP27] 与 C41\n# 下游\n见表 8\n# 附加核查\n第 3 章另列。\n"
                "# Alias\n[link](#counts)\n# Title\n详见数据核对。\n# Registry\n[CP27]\n# Dispute\nC41\n"
                "# 无关内容\n~~~\nC41 见表 8 第 3 节\n~~~\n")
        graph = build_section_graph(text)
        self.assertEqual(graph, build_section_graph(text))
        parent, source, table, number, anchor, title, packet, claim, unrelated = graph["sections"]
        self.assertEqual(source["tables"], ["8"])
        self.assertEqual(source["table_definitions"], [{"line": 4, "headers": ["名称", "单量"]}])
        sid = source["section_id"]
        outgoing = graph["edges"][sid]
        self.assertIn("parent_section", outgoing[parent["section_id"]])
        for target in (table, number, anchor, title):
            self.assertIn("explicit_reference:" + sid, outgoing[target["section_id"]])
        self.assertIn("shared_citation:CP27", outgoing[packet["section_id"]])
        self.assertIn("shared_citation:C41", outgoing[claim["section_id"]])
        self.assertNotIn(unrelated["section_id"], outgoing)
        for token, target, reason in (("[S2]", "Counterchecks", "shared_citation:S2"),
                                      ("Table 7:", "Counterchecks", "shared_table:7")):
            old = BEFORE.replace("original [S2]", "original Table 7" if token.startswith("Table") else "original [S2]")
            new = old.replace(token, "removed", 1)
            for initial, revised in ((old, new), (new, old)):
                diff = compute_revision_delta(initial, revised, prior_verdict="pass")
                reasons = {s["heading"]: s["reasons"] for s in diff["transitively_impacted"]}
                self.assertIn(reason, reasons[target])

    def test_mandatory_fallbacks_and_exact_boundaries(self):
        rows = ["# North\none\n", "# South\ntwo\n", "# March\nthree\n", "# April\nfour\n", "# May\nfive\n"]
        short = "".join(rows)
        for heading in ("摘要", "核心结论", "执行摘要", "结论", "建议", "总结", "Executive Summary", "Summary",
                        "Conclusion", "Recommendations", "Abstract", "Key Takeaways"):
            self.assertTrue(parse_sections("# " + heading)[0]["is_hub"])
        cases = []
        for variant in (short + "# June\n", "".join(rows[1:]), short.replace("North", "West"),
                        "#" + short, "".join(rows[1:] + rows[:1])):
            cases.append(("heading_structure_changed", short, variant, {}))
        duplicate = short.replace("# South", "# North")
        cases.append(("heading_structure_changed", duplicate,
                      duplicate.replace("one", "temp").replace("two", "one").replace("temp", "two"), {}))
        big = "# North\none\ntwo\nthree\nfour\n" + "".join(rows[1:4])
        cases += [
            ("changed_line_ratio_exceeded", big, big.replace("one\ntwo\nthree\nfour", "a\nb\nc\nd"), {}),
            ("impacted_section_ratio_exceeded", short, short.replace("one", "x").replace("two", "y")
             .replace("three", "z"), {}),
            ("impacted_section_ratio_exceeded", "Intro\n" + "".join(rows[:2]), "Intro\n" + "".join(rows[:2]), {}),
            ("hub_or_preamble_changed", BEFORE, BEFORE.replace("count alone", "quantity alone"), {}),
            ("hub_or_preamble_changed", "Intro\n" + BEFORE, "New intro\n" + BEFORE, {}),
            ("unstructured_document", "", BEFORE, {}), ("unstructured_document", AFTER, "Plain text.", {}),
        ]
        for field in ("sources", "source_files", "analyses"):
            cases.append(("upstream_material_changed", BEFORE, AFTER, dict(changed_materials=[{"section": field}])))
        for field in ("task", "brief", "requirements", "effective_requirements"):
            cases.append(("global_context_changed", BEFORE, AFTER, dict(changed_context=[field])))
        for verdict in (None, "invalid", "inconclusive", "not_assessed"):
            cases.append(("prior_review_unusable", BEFORE, AFTER, dict(prior_verdict=verdict)))
        covered = set()
        for reason, before, after, options in cases:
            with self.subTest(reason=reason, options=options):
                result = compute_revision_delta(before, after, **{"prior_verdict": "pass", **options})
                self.assertEqual(result["mode"], "full_report")
                self.assertIs(result["fallback_full_report"], True)
                self.assertIn(reason, result["fallback_reasons"])
                covered.add(reason)
        self.assertEqual(covered, REQUIRED)
        every = compute_revision_delta("# Summary\nold\n", "plain", changed_materials=["x"], changed_context=["brief"])
        self.assertEqual(set(every["fallback_reasons"]), REQUIRED)
        # Exactly 30% changed lines and exactly half of the sections are still eligible.
        threshold = "# North\none\ntwo\nthree\n# March\nfour\n# April\nfive\n# May\nsix\n"
        diff = compute_revision_delta(threshold, threshold.replace("one\ntwo", "a\nb").replace("four", "c"),
                                      prior_verdict="pass")
        self.assertEqual((diff["changed_lines"], diff["total_lines"], diff["impacted_sections"],
                          diff["total_sections"], diff["mode"]), (3, 10, 2, 4, "delta"))
        print(f"Full fallback: {len(covered)}/8 mandatory reasons, {len(cases)} cases, inclusive boundaries verified")

    def test_read_only_cli(self):
        path = Path(__file__).with_name("section_graph.py")
        with tempfile.TemporaryDirectory() as folder:
            a, b = Path(folder) / "before.md", Path(folder) / "after.md"
            a.write_bytes(BEFORE.encode())
            b.write_bytes(AFTER.encode())
            for args, expected in (([a], build_section_graph(BEFORE)),
                                   ([a, b, "--prior-verdict", "pass"],
                                    compute_revision_delta(BEFORE, AFTER, prior_verdict="pass"))):
                result = subprocess.run([sys.executable, "-B", path, *args], capture_output=True, check=True)
                self.assertEqual(json.loads(result.stdout), expected)
            self.assertEqual({p: p.read_bytes() for p in Path(folder).iterdir()}, {a: BEFORE.encode(), b: AFTER.encode()})


class ReviewTests(unittest.TestCase):
    before = BEFORE.replace("[S2]", "[S1]").replace(" [CP8] C31", "")
    after = AFTER.replace("[S2]", "[S1]").replace(" [CP8] C31", "")

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name)
        self.root = self.workspace / "case"
        workflow.start(self.workspace, "case", BRIEF, route="deep")
        (self.root / "source.md").write_bytes(b"Twelve shipments. Revenue unknown.\n")
        source = dict(title="Log", url="https://example.org/log", source_type="primary",
                      read_scope="full_text", read_evidence="source.md")
        claim = dict(claim="Twelve shipments", claim_type="verified_fact", supporting_sources=["S1"])
        self.save(self.before, sources=[source], claims=[claim])
        result = self.review()
        self.old = {}
        while result["assignments"]:
            request = host.expand_assignment(result, result["assignments"][0])
            self.assertNotIn("revision_context", request)
            self.old[request["slot_id"]] = request
            result = self.submit(request, 1, negative=request["slot_id"] == "evidence_and_reasoning")
        self.assertFalse(result["delivery_ready"])
        self.assertEqual(set(self.old), {*host.REVIEW_GROUPS, "audit"})
        self.assertFalse(self.finish()["completed"])
        self.original_log = (self.root / "logs/review.jsonl").read_bytes()

    def review(self, **options):
        return workflow.review(self.workspace, "case", [], include_assignment=True, **options)

    def save(self, report, **options):
        draft = dict(path="final.md", content=report, main=True, host_task="writer", complete=True)
        saved = workflow.save_records(self.workspace, "case", draft=draft, **options)
        self.assertTrue(saved["ok"], saved.get("errors"))

    def submit(self, request, generation, *, negative=False):
        value = SyntheticRunner(negative=negative).current_contract(request)
        identity = "independent-" + request["slot_id"]
        returned = dict(execution_id=identity, capture={"synthetic": True}, content=json.dumps(value))
        prefix = f"reviews/fixture/{generation}/{host.result_key(request)}"
        submission = host.retain_backend_result(self.root, prefix, returned, request)
        return self.review(host_result=submission)

    def finish(self):
        return workflow.finish(self.workspace, "case", "Delivered the verified report.")

    def test_complete_second_round_and_delivery(self):
        self.save(self.after)
        result = self.review(revision=True)
        plan = load(self.root, "state/progress.json")["review_plan"]
        self.assertEqual(plan["contract_version"], 3)
        self.assertEqual(plan["instruction_version"], 2)
        full = load(self.root, plan["input"]["path"])
        self.assertEqual(full["report"], self.after)
        self.assertTrue(full["prior_required_findings"])
        prefix, completed = None, []
        while result["assignments"]:
            job = result["assignments"][0]
            request = host.expand_assignment(result, job)
            self.assertEqual(host.load_assignment(self.root, job["assignment_ref"]["path"]), request)
            self.assertEqual(request["assignment"]["report"], self.after)
            phase = request.get("phase", request["slot_id"])
            completed.append(phase)
            original = deepcopy(request)
            default = build_review_messages(request)
            self.assertEqual(default, build_review_messages(request, delta_wire=False))
            self.assertEqual(data(default), request["assignment"])
            messages = build_review_messages(request, delta_wire=True)
            self.assertEqual(request, original)
            self.assertEqual(len(messages), 3)
            self.assertEqual(json.loads(messages[2]["content"]), {k: v for k, v in request.items() if k != "assignment"})
            if request["slot_id"] in self.old:
                prior = self.old[request["slot_id"]]
                self.assertNotEqual(request["assignment_version"], prior["assignment_version"])
                self.assertNotEqual(request["input_version"], prior["input_version"])
                self.assertEqual(request["resume_host_task"], "independent-" + request["slot_id"])
                context = request["revision_context"]
                self.assertEqual(context["report_changes"], host.report_changes(self.before, self.after))
                self.assertEqual(context["section_delta"]["mode"], "delta")
                self.assertEqual(data(default), full)
                self.assertEqual(sum(m["content"].count("<<<FROZEN_RESEARCH_DATA_END>>>") for m in messages), 1)
                projected = data(messages)
                view = projected.pop("report")
                self.assertEqual(projected["analyses"]["final.md"],
                                 {"same_as": "report", "sha256": sha256(self.after.encode()).hexdigest()})
                self.assertEqual(full["analyses"]["final.md"], self.after)
                projected["analyses"]["final.md"] = self.after
                self.assertEqual(projected, {k: v for k, v in full.items() if k != "report"})
                self.assertEqual(view["mode"], "delta")
                self.assertEqual(len(view["unchanged"]), 10)
                self.assertTrue(all("text" not in item for item in view["unchanged"]))
                self.assertNotIn("Depot 8 lot 25", messages[1]["content"])
                self.assertIn("<<<FROZEN_RESEARCH_DATA_END>>>", view["directly_changed"][0]["text"])
                self.assertEqual(view["directly_changed"][0]["report_changes"], context["report_changes"])
                for item in view["directly_changed"] + view["transitively_impacted"]:
                    start, end = item["lines"]
                    self.assertEqual(item["text"], "".join(self.after.splitlines(True)[start - 1:end]))
                if prefix is None:
                    prefix = messages[:2]
                    full_size, delta_size = size(default[1]), size(messages[1])
                    self.assertLess(delta_size, full_size * .5)
                    print(f"Wire messages[1]: {full_size} -> {delta_size} B ({1-delta_size/full_size:.2%} smaller)")
                    print(f"Wire all 3 messages: {size(default)} -> {size(messages)} B")
                    self.assertFalse(self.finish()["completed"])
                    stale = SyntheticRunner().current_contract(prior)
                    with self.assertRaises(ValueError):
                        host.validate_result(stale, request)
                self.assertEqual(messages[:2], prefix)
            else:
                self.assertEqual(messages, default)
                self.assertFalse(self.finish()["completed"])
                if phase == "blind":
                    self.assertNotIn("revision_context", request)
                    self.assertNotIn("resume_host_task", request)
                    self.assertEqual(data(messages), load(self.root, plan["blind_input"]["path"]))
                    self.assertTrue({"prior_required_findings", "production_history", "reviews", "audit"}
                                    .isdisjoint(data(messages)))
                elif phase == "reconcile":
                    self.assertIn("blind_assessment", request)
                    self.assertIn("audit", request)
            result = self.submit(request, 2)
        self.assertEqual(completed, [*host.REVIEW_GROUPS, "initial", "blind", "reconcile"])
        self.assertTrue(result["delivery_ready"], result.get("open_issues"))
        self.assertEqual(load(self.root, plan["input"]["path"]), full)
        self.assertEqual(len(host.selected_results(self.root, plan)), 6)
        self.assertTrue((self.root / "logs/review.jsonl").read_bytes().startswith(self.original_log))
        delivery = self.finish()
        self.assertTrue(delivery["completed"], delivery)
        self.assertTrue(delivery["delivery_check"]["ok"])
        self.assertTrue(workflow.status(self.workspace, "case")["delivery_check"]["ok"])
        print("Contract 3: 3 reviewers + audit + blind + reconcile, 6/6 current signatures, finish and delivery OK")
        (self.root / "final.md").write_bytes((self.after + "Unreviewed change.").encode())
        self.assertFalse(workflow.status(self.workspace, "case")["delivery_check"]["ok"])

    def test_independent_analysis_is_not_a_report_alias(self):
        self.save(self.after)
        analysis = dict(path="analysis.md", content="Independent verification.", unit_id="ledger",
                        kind="analysis", complete=True, host_task="analyst")
        self.assertTrue(workflow.save_records(self.workspace, "case", draft=analysis)["ok"])
        result = self.review(revision=True)
        current = host.expand_assignment(result, result["assignments"][0])
        context = current["revision_context"]
        self.assertEqual(context["changed_materials"], [{"section": "analyses", "path": "analysis.md"}])
        self.assertEqual(context["section_delta"]["fallback_reasons"], ["upstream_material_changed"])
        self.assertEqual(build_review_messages(current, delta_wire=True), build_review_messages(current))

    def test_already_frozen_versioned_revision(self):
        self.save(self.after)
        pending = self.review(revision=True)
        job = pending["assignments"][0]
        # Recreate the pre-graph version of this synthetic pending job.
        old = host.expand_assignment(pending, job)
        del old["assignment_version"], old["revision_context"]["section_delta"]
        old["revision_context"]["changed_materials"] = [{"section": "analyses", "path": "final.md"}]
        old["assignment_version"] = digest(old)
        name = f"{host.run_prefix(old['input_version'])}/jobs/{old['slot_id']}-{old['assignment_version'][:16]}.json"
        (self.root / job["assignment_ref"]["path"]).rename(self.workspace / "new-job.json")
        ref = host.frozen(self.root, name, old)
        resumed = self.review()
        job = resumed["assignments"][0]
        self.assertEqual(job["assignment_ref"], ref)
        self.assertEqual(host.expand_assignment(resumed, job), old)
        self.assertEqual(build_review_messages(old, delta_wire=True), build_review_messages(old))

    def test_wire_eligibility_and_material_fallback(self):
        self.save(self.after)
        pending = self.review(revision=True)
        request = host.expand_assignment(pending, pending["assignments"][0])
        self.assertEqual(request["revision_context"]["section_delta"]["mode"], "delta")
        self.assertNotEqual(build_review_messages(request), build_review_messages(request, delta_wire=True))
        for mutation in ("no_resume", "fallback", "bad_hash", "bad_range"):
            copy = deepcopy(request)
            delta = copy["revision_context"]["section_delta"]
            if mutation == "no_resume":
                del copy["resume_host_task"]
            elif mutation == "fallback":
                delta["fallback_full_report"] = True
            elif mutation == "bad_hash":
                delta["report_sha256"] = "0" * 64
            else:
                delta["unchanged"][0]["lines"] = [0, 1]
            del copy["assignment_version"]
            copy["assignment_version"] = digest(copy)
            self.assertEqual(build_review_messages(copy), build_review_messages(copy, delta_wire=True))
        blind = dict(request, phase="blind", assignment=host.blind_input(request["assignment"]))
        verifier = dict(request, role="verifier", assignment={"question": "Count?", "sources": {"source.md": "12"}})
        for restricted in (blind, verifier):
            restricted.pop("assignment_version")
            self.assertEqual(build_review_messages(restricted), build_review_messages(restricted, delta_wire=True))
        changed = self.after.replace("count alone", "quantity alone")
        self.save(changed)
        for reason, report in (("hub_or_preamble_changed", changed), ("upstream_material_changed", self.after)):
            if reason == "upstream_material_changed":
                (self.root / "source.md").write_bytes(b"Twelve shipments. No evidence on pricing.\n")
                self.save(report)
            result = self.review(revision=True)
            for job in result["assignments"]:
                current = host.expand_assignment(result, job)
                delta = current["revision_context"]["section_delta"]
                self.assertIn(reason, delta["fallback_reasons"])
                self.assertIs(delta["fallback_full_report"], True)
                self.assertEqual(build_review_messages(current, delta_wire=True), build_review_messages(current))
                self.assertEqual(data(build_review_messages(current, delta_wire=True))["report"], report)


if __name__ == "__main__":
    unittest.main(verbosity=2)
