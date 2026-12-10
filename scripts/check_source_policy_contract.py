#!/usr/bin/env python3
"""Offline controls for source purpose, exact curation, and regeneration; not semantic fact scoring."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import build_sanitized_eval_set as builder
import check_eval_source_integrity as checker

REPO = Path(__file__).resolve().parents[1]


class SourcePolicyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="irf-source-policy-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.policies = checker.read_source_policy(REPO / "evals/source_policy.json")
        self.policy = self.policies["ai_knowledge_sanitized"]
        self.sources = checker.read_jsonl(REPO / "evals/source_packs/ai_knowledge_sanitized/sources.jsonl")

    def run_checker(self, *args):
        return subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(REPO / "scripts/check_eval_source_integrity.py"), *args],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )

    def copy_suite(self, name="evals", *, packs=True, cases=True):
        target = self.root / name
        target.mkdir()
        shutil.copyfile(REPO / "evals/source_policy.json", target / "source_policy.json")
        if packs:
            shutil.copytree(REPO / "evals/source_packs", target / "source_packs")
        if cases:
            shutil.copytree(REPO / "evals/cases", target / "cases")
        return target

    def assert_integrity_failure(self, target, message):
        result = self.run_checker("--evals-dir", str(target))
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(message, result.stdout)
        self.assertNotIn("PASS:", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_copied_complete_suite_is_valid_control(self):
        result = self.run_checker("--evals-dir", str(self.copy_suite()))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_missing_or_empty_case_directory_cannot_pass(self):
        for empty in (False, True):
            with self.subTest(empty=empty):
                target = self.copy_suite(str(empty), cases=False)
                if empty:
                    (target / "cases").mkdir()
                self.assert_integrity_failure(target, "no case files")

    def test_missing_or_empty_pack_directory_fails_without_traceback(self):
        for empty in (False, True):
            with self.subTest(empty=empty):
                target = self.copy_suite(str(empty), packs=False)
                if empty:
                    (target / "source_packs").mkdir()
                self.assert_integrity_failure(target, "no source pack directories")

    def test_case_source_ids_require_nonempty_distinct_strings(self):
        mutations = [None, [], "S001", [""], [None], ["S001", "S001"]]
        for index, value in enumerate(mutations):
            with self.subTest(value=value):
                target = self.copy_suite(str(index))
                path = next((target / "cases").glob("*.json"))
                case = checker.read_json(path)
                case["source_ids"] = value
                path.write_text(json.dumps(case), encoding="utf-8")
                self.assert_integrity_failure(target, "source_ids must be a non-empty list of distinct non-empty strings")

    def test_missing_case_source_ids_cannot_silently_check_nothing(self):
        target = self.copy_suite()
        path = next((target / "cases").glob("*.json"))
        case = checker.read_json(path)
        del case["source_ids"]
        path.write_text(json.dumps(case), encoding="utf-8")
        self.assert_integrity_failure(target, "source_ids must be a non-empty list of distinct non-empty strings")

    def test_duplicate_quarantine_ids_fail_even_with_matching_manifest(self):
        target = self.copy_suite()
        pack = target / "source_packs/ai_knowledge_sanitized"
        rows = checker.read_jsonl(pack / "quarantined_sources.jsonl")
        rows.append(copy.deepcopy(rows[0]))
        (pack / "quarantined_sources.jsonl").write_text(
            "\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8"
        )
        manifest = checker.read_json(pack / "manifest.json")
        manifest["quarantined_source_count"] = len(rows)
        manifest["quarantined_source_ids"] = [row["source_id"] for row in rows]
        (pack / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        self.assert_integrity_failure(target, "duplicate quarantined source_id")

    def test_policy_entry_cannot_hide_a_missing_pack(self):
        target = self.copy_suite()
        policy = checker.read_json(target / "source_policy.json")
        policy["packs"]["missing_pack"] = copy.deepcopy(next(iter(policy["packs"].values())))
        (target / "source_policy.json").write_text(json.dumps(policy), encoding="utf-8")
        self.assert_integrity_failure(target, "policy references missing source pack")

    def uncurated_sources(self):
        rows = copy.deepcopy(self.sources)
        for item in self.policy["excluded_claims"]:
            row = next(value for value in rows if value["source_id"] == item["source_id"])
            if item["field"] == "key_points":
                row["key_points"].append(item["text"])
            else:
                row["summary"] += item["text"]
        return rows

    def test_current_workflow_inputs_pass(self):
        result = self.run_checker()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("purpose=workflow", result.stdout)

    def test_synthetic_decision_tables(self):
        def inputs(name):
            case = checker.read_json(REPO / "evals/cases" / (name + ".json"))
            pack = case["source_pack"]
            self.assertEqual(case["material_mode"], "frozen")
            self.assertEqual(self.policies[pack]["kind"], "synthetic")
            self.assertEqual(self.policies[pack]["allowed_purposes"], ["workflow"])
            self.assertFalse(self.policies[pack]["factual_authority"])
            self.assertIn(" | ".join(case["required_table_headers"]), case["prompt"])
            records = checker.read_jsonl(REPO / "evals/source_packs" / pack / "sources.jsonl")
            self.assertEqual(case["source_ids"], [r["source_id"] for r in records])
            return case["anchor_truth"], [line.split(" | ") for line in records[1]["summary"].splitlines()[1:]
                                           if " | " in line]

        truth, quotes = inputs("quant_headroom_decision_en")
        self.assertEqual(len(quotes), 3)
        expected = []
        for scenario in ("Today", "Signed"):
            eligible = []
            for offer, capacity, *costs in quotes:
                total = sum(map(int, costs)) - (4000 if scenario == "Signed" and offer == "Shoal" else 0)
                budget, space = 186000 - total, int(capacity) - 4800
                ok = min(budget, space) >= 0
                expected.append([offer, scenario, int(capacity), total, budget, space, ok])
                if ok:
                    eligible.append((total, offer))
            self.assertEqual(min(eligible)[1], truth["recommendation"][scenario])
        self.assertEqual(expected, truth["rows"])

        truth, ledger = inputs("metric_polarity_audit_zh")
        self.assertEqual(len(ledger), 4)
        counts = {(station, period): (int(n), int(m)) for station, period, n, m in ledger}
        rows = []
        for station in ("东站", "西站", "合并"):
            rates = []
            for period in ("上期", "本期"):
                if station == "合并":
                    n, m = map(sum, zip(counts["东站", period], counts["西站", period]))
                else:
                    n, m = counts[station, period]
                rates.append(100 * m / n)
                rows.append([station, period, n, m, rates[-1], 100 - rates[-1]])
            delta = rates[1] - rates[0]
            self.assertEqual(truth["missing_pp"][station], round(delta, 2))
            self.assertEqual(truth["complete_pp"][station], round(-delta, 2))
            self.assertEqual(truth["relative_missing_pct"][station], round(100 * delta / rates[0], 2))
        self.assertEqual(rows, truth["rows"])
        self.assertEqual(truth["prior_weight_missing_pct"], (rows[0][2]*rows[1][4]+rows[2][2]*rows[3][4])/rows[4][2])
        self.assertEqual(truth["cancel_reinspection"], rates[1] <= 5 and max(truth["missing_pp"].values()) <= 0)
        self.assertFalse(truth["causal_effect_identified"])

    def test_current_inputs_cannot_be_called_factual_benchmark(self):
        result = self.run_checker("--purpose", "factual")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertEqual(
            result.stdout.count("not eligible for factual"),
            sum("factual" not in policy["allowed_purposes"] for policy in self.policies.values()),
        )
        self.assertNotIn("PASS:", result.stdout)

    def test_curation_is_exact_nonmutating_and_idempotent(self):
        rows = self.uncurated_sources()
        original = copy.deepcopy(rows)
        self.assertEqual(len(checker.excluded_claim_findings(rows, self.policy)), 3)
        curated = checker.apply_source_exclusions(rows, self.policy)
        self.assertEqual(rows, original)
        self.assertEqual(curated, self.sources)
        self.assertEqual(checker.apply_source_exclusions(curated, self.policy), curated)
        self.assertEqual(checker.excluded_claim_findings(curated, self.policy), [])

    def test_generator_cannot_resurrect_reviewed_claims(self):
        rows = self.uncurated_sources() + checker.read_jsonl(
            REPO / "evals/source_packs/ai_knowledge_sanitized/quarantined_sources.jsonl"
        )
        docs = [dict(row, id=row["source_id"]) for row in rows]
        data_dir = self.root / "data"
        data_dir.mkdir()
        (data_dir / "knowledge_base_public.json").write_text(json.dumps(docs, ensure_ascii=False), encoding="utf-8")
        active, quarantined, mapping = builder.build_sources(self.root, None)
        self.assertEqual(len(active), 9)
        self.assertEqual({row["source_id"] for row in quarantined}, {"S006", "S010", "S012"})
        self.assertEqual(checker.excluded_claim_findings(active, self.policy), [])
        for case in builder.build_cases(mapping):
            self.assertFalse(set(case["source_ids"]) & {"S006", "S010", "S012"})

    def test_reintroduced_claim_is_rejected_in_cli(self):
        target = self.root / "evals"
        shutil.copytree(REPO / "evals/source_packs", target / "source_packs")
        shutil.copyfile(REPO / "evals/source_policy.json", target / "source_policy.json")
        path = target / "source_packs/ai_knowledge_sanitized/sources.jsonl"
        path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in self.uncurated_sources()) + "\n", encoding="utf-8")
        result = self.run_checker("--evals-dir", str(target))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("excluded claim was reintroduced", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_missing_policy_is_not_assumed_safe(self):
        result = self.run_checker("--evals-dir", str(self.root))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("source policy failure", result.stdout)

    def test_policy_cannot_self_certify_factual_quality(self):
        policy = checker.read_json(REPO / "evals/source_policy.json")
        policy["packs"]["ai_knowledge_sanitized"]["factual_authority"] = True
        path = self.root / "source_policy.json"
        path.write_text(json.dumps(policy), encoding="utf-8")
        with self.assertRaises(ValueError):
            checker.read_source_policy(path)

    def test_invalid_manifest_shape_is_reported_without_traceback(self):
        target = self.root / "evals"
        shutil.copytree(REPO / "evals/source_packs", target / "source_packs")
        shutil.copyfile(REPO / "evals/source_policy.json", target / "source_policy.json")
        (target / "source_packs/ai_knowledge_sanitized/manifest.json").write_text("[]\n", encoding="utf-8")
        result = self.run_checker("--evals-dir", str(target))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("manifest must be an object", result.stdout)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    if os.environ.get("IRF_TEST_TMPDIR"):
        tempfile.tempdir = os.environ["IRF_TEST_TMPDIR"]
    unittest.main(verbosity=2)
