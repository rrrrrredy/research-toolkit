#!/usr/bin/env python3
"""Exercise the draft length gate with preserved reports and editorial controls."""
import csv
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

FIXTURES = json.loads((Path(__file__).resolve().parents[1] / "evals/contract_fixtures/length.json").read_bytes())


class DeliveryControls(unittest.TestCase):
    """Check archived reports against the current draft length gate."""
    def gate(self, task, report):
        import research_workflow as w
        with tempfile.TemporaryDirectory() as temporary, patch.dict("os.environ", {"RESEARCH_TOOLKIT_REVIEW_CONFIG": "", "RESEARCH_TOOLKIT_REVIEW_BACKEND": ""}):
            workspace = Path(temporary)
            w.start(workspace, "probe", {"question": task["brief"], "audience": "Reader of the supplied scenario",
                    "scope": "Only supplied S1 and S2", "output": "final.md", "depth": "Short decision note",
                    "evidence_standard": "The supplied fictional source text"})
            root = workspace / "probe"
            w.save_text(root, "final.md", report)
            registry = io.StringIO(newline="")
            writer = csv.writer(registry)
            writer.writerow(["source_id", "title", "url", "source_type", "read_scope", "read_evidence"])
            for source in task["sources"]:
                name = source["id"] + ".md"
                w.save_text(root, name, source["text"])
                writer.writerow([source["id"], "Fictional " + source["id"], name, "primary", "full_text", name])
            w.save_text(root, "data/source_registry.csv", registry.getvalue())
            claim = "First-year budget is at most 10 units" if task["language"] == "en" else "June total water is 180 cubic metres"
            w.save_text(root, "data/claims_registry.csv", "claim_id,claim,claim_type,supporting_sources\nC1," + claim + ",verified_fact,S1\n")
            w.status(workspace, "probe", stage="draft")
            unit = "whitespace_words" if task["language"] == "en" else "nonwhitespace_characters"
            w.save_text(root, "state/requirements.jsonl", json.dumps({"requirement_id": "brief-length", "summary": task["brief"],
                        "status": "satisfied", "evidence": "final.md", "length_constraint": {"unit": unit,
                        "scope": "whole_artifact", "min": task["minimum"], "max": task["maximum"]}}) + "\n")
            checks, errors = w.inspect_length_constraints(root, "final.md")
            before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            preflight = w.check_draft(workspace, "probe")
            self.assertEqual(preflight["length_checks"], checks)
            self.assertEqual(preflight["ok"], not errors)
            self.assertEqual(preflight["semantic_quality"], "not_assessed")
            self.assertEqual(before, {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()})
            return preflight, checks, errors, (root / "state/final_delivery.json").exists()

    def test_all_five_real_length_failures_reject_draft_passes(self):
        tasks = {t["task_id"]: t for t in FIXTURES["tasks"]}
        failed = FIXTURES["failures"]
        self.assertEqual(len(failed), 5)
        for row in failed:
            with self.subTest(id=row["id"]):
                report = row["report"]
                result, checks, errors, receipt = self.gate(tasks[row["task_id"]], report)
                self.assertEqual(checks[0]["actual"], row["actual"])
                self.assertTrue(errors)
                self.assertFalse(result["ok"])
                self.assertEqual(result["errors"], errors)
                self.assertFalse(receipt)

    def test_two_editorial_controls_pass_the_existing_length_gate(self):
        tasks = {t["task_id"]: t for t in FIXTURES["tasks"]}
        controls = FIXTURES["controls"]
        self.assertEqual(len(controls), 2)
        for control in controls:
            with self.subTest(id=control["task_id"]):
                result, checks, errors, receipt = self.gate(tasks[control["task_id"]], control["report"])
                self.assertFalse(errors)
                self.assertTrue(result["ok"], result)
                self.assertFalse(receipt)


if __name__ == "__main__":
    os.environ["RESEARCH_TOOLKIT_TELEMETRY"] = "off"
    unittest.main()
