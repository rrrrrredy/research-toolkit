#!/usr/bin/env python3
"""Synthetic workflow controls; no model calls or report-quality evidence."""
from __future__ import annotations

import copy
import base64
import csv
import json
import os
from pathlib import Path
import sys
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import uuid

import check_historical_review as history
from host_review import expand_assignment, load_assignment
import research_guidance as guide
import research_workflow as workflow
from review_runner import ReviewFailure, review_readiness, run_reviewer
from task_storage import digest

BRIEF = {"question": "How many shipments are evidenced?", "audience": "Operations manager",
         "scope": "Company A, 2026", "output": "English report", "depth": "Three analytical paragraphs",
         "evidence_standard": "Read the complete supplied source; distinguish shipments from revenue."}
CONFIG = {"reviewers": [{"id": "primary", "model": "synthetic", "format": "json"}],
          "auditor": {"id": "audit", "model": "synthetic", "format": "json"}}


def historical_contract(workspace, task):
    """Restore an explicitly historical fixture, never a current user workflow."""
    root = Path(workspace)/task
    progress = workflow.load(root, 'state/progress.json')
    progress['review_contract'] = 1
    workflow.save(root, 'state/progress.json', progress)


def legacy_review(workspace, task, *args, **kwargs):
    historical_contract(workspace, task)
    return history.legacy_review(workspace, task, *args, **kwargs)


def legacy_finish(workspace, task, *args, **kwargs):
    historical_contract(workspace, task)
    return history.legacy_finish(workspace, task, *args, **kwargs)


class SyntheticRunner:
    def __init__(self, *, negative=False, bad_review=0, bad_audit=0, reuse=False, inject=False):
        self.negative, self.bad_review, self.bad_audit = negative, bad_review, bad_audit
        self.calls = []
        self.requests = []
        self.reuse, self.inject = reuse, inject

    def __call__(self, config, request, cwd):
        role = request["role"]
        self.calls.append(role)
        self.requests.append(request)
        if request.get('contract_version') in {2, 3}:
            value = self.current_contract(request)
            return {"execution_id": "synthetic-reused" if self.reuse else "synthetic-"+uuid.uuid4().hex,
                    "content": json.dumps(value), "capture": {"synthetic": True, "role": role}}
        if role == "reviewer":
            if self.bad_review:
                self.bad_review -= 1
                value = {"report_verdict": "pass", "coverage": {}, "findings": []}
            else:
                findings = ([{"finding_id": "F1", "severity": "major", "location": "paragraph 2",
                              "basis": "The source counts shipments, not revenue."}] if self.negative else [])
                value = {"report_verdict": "needs_revision" if findings else "pass", "findings": findings,
                         "coverage": {d: {"location": "paragraph 1", "basis": "Synthetic located comparison with source A."}
                                      for d in workflow.DIMENSIONS}}
                if self.inject:
                    value.update(status="failed", model="injected", input={"path": "../escape"},
                                 execution_id="injected", record_type="injected")
        else:
            if self.bad_audit:
                self.bad_audit -= 1
                raise ReviewFailure("Synthetic interrupted audit", {"synthetic": True, "status": "timeout"})
            value = {"result": "valid", "basis": "Synthetic independent coverage check.",
                     "dispositions": {f["finding_id"]: {"decision": "confirmed_defect",
                        "reason": "The quoted source supports shipments only.", "evidence": "source.md, paragraph 1"}
                        for f in request["finding_records"]},
                     "sample_checks": {s: {"result": "clear", "evidence": "Synthetic passage comparison."}
                                       for s in request["samples"]},
                     "global_review": {"result": "fail" if self.negative else "pass",
                                       "basis": "Synthetic whole-report examination.",
                                       "open_issues": ["Unsupported revenue statement."] if self.negative else []}}
        return {"execution_id": "synthetic-reused" if self.reuse else "synthetic-"+uuid.uuid4().hex,
                "content": json.dumps(value), "capture": {"synthetic": True, "role": role}}

    def current_contract(self, request):
        """Deterministic transport fixture, not an independent research judgment."""
        role = request['role']
        basis = 'Synthetic control: source.md counts shipments; final.md paragraph 2 must not relabel them revenue.'
        coverage = {d: {'location': 'final.md paragraphs 1–3; source.md paragraph 1', 'basis': basis}
                    for d in request.get('dimensions', workflow.DIMENSIONS)}
        defect = {'finding_id': 'F1', 'severity': 'major', 'location': 'final.md paragraph 2', 'basis': basis}
        sample = {'location': 'final.md paragraph 2', 'selection_reason': 'This passage transforms the source metric into a report conclusion.',
                  'evidence': basis, 'result': 'defect' if self.negative else 'clear'}
        if self.negative:
            sample['expansion'] = {'locations': ['source.md paragraph 1', 'data/claims_registry.csv C1', 'final.md paragraphs 1–3'],
                                   'outcome': 'The same unsupported revenue inference appears only in paragraph 2.'}
        if role == 'reviewer':
            value = {'report_verdict': 'needs_revision' if self.negative else 'pass',
                     'findings': [defect] if self.negative else [], 'coverage': coverage}
            if self.bad_review:
                self.bad_review -= 1
                value['coverage'] = {}
        elif role == 'auditor':
            if self.bad_audit:
                self.bad_audit -= 1
                raise ReviewFailure('Synthetic interrupted audit', {'synthetic': True, 'status': 'failed'})
            reviews = request['reviews']
            current_findings = {sid+'/'+f['finding_id']: f for sid, row in reviews.items() for f in row['record'].get('findings', [])}
            critical = [{'location': 'final.md paragraphs 1–3', 'evidence': basis, 'result': 'clear',
                         'requirement_id': row.get('requirement_id', row.get('id'))}
                        for row in request['assignment']['effective_requirements']]
            critical.append({'location': 'final.md paragraph 2; source.md paragraph 1', 'evidence': basis,
                             'result': 'defect' if self.negative else 'clear'})
            value = {'result': 'valid', 'basis': basis,
                     'review_checks': {sid: {'result': 'valid', 'basis': basis} for sid in reviews},
                     'dispositions': {key: {'decision': 'confirmed_defect', 'reason': basis, 'evidence': basis} for key in current_findings},
                     'critical_checks': critical, 'sample_checks': [sample],
                     'prior_findings': {row['attempt_id']+'/'+row['finding']['finding_id']: {
                         'decision': 'unresolved' if self.negative else 'resolved', 'reason': basis,
                         'evidence': 'The current paragraph states that revenue is not reported.' if not self.negative else basis}
                         for row in request['assignment']['prior_required_findings']},
                     'report_verdict': 'needs_revision' if self.negative or current_findings else 'pass',
                     'open_issues': [basis] if self.negative or current_findings else []}
        else:
            value = {'result': 'fail' if self.negative else 'pass', 'basis': basis,
                     'coverage': {d: {'location': 'final.md paragraphs 1–3; source.md paragraph 1', 'basis': basis} for d in workflow.DIMENSIONS},
                     'sample_checks': [sample], 'open_issues': [basis] if self.negative else []}
            if request.get('phase') == 'reconcile':
                value['blind_reconciliation'] = {key: {
                    'decision': 'confirmed_defect' if self.negative else 'no_change',
                    'reason': basis, 'evidence': 'source.md paragraph 1'}
                    for key in request['blind_issue_ids']}
        value.update(input_version=request['input_version'], assignment_version=request['assignment_version'])
        return value


class WorkflowTests(unittest.TestCase):
    """Retained version-1 execution and protection controls. The CLI contract covers current delivery."""
    def setUp(self):
        readiness = patch.object(workflow, "review_readiness", return_value={"status": "local_checks_passed", "model_access_verified": False})
        readiness.start()
        self.addCleanup(readiness.stop)
        self.temp = tempfile.TemporaryDirectory(prefix="research-workflow-test-")
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name)
        workflow.start(self.workspace, "case", BRIEF)
        historical_contract(self.workspace, 'case')
        self.root = self.workspace/"case"
        (self.root/"final.md").write_text("The source reports twelve shipments.\n\nRevenue is not reported.\n\nFurther evidence is needed for a revenue estimate.\n", encoding="utf-8")
        (self.root/"source.md").write_text("Company A reports twelve shipments in 2026. No revenue figure is supplied.\n", encoding="utf-8")
        (self.root/"data/source_registry.csv").write_text("source_id,title,url,source_type,read_scope,read_evidence\nS1,Shipment statement,https://example.org/source,primary,full_text,source.md\n", encoding="utf-8")
        (self.root/"data/claims_registry.csv").write_text("claim_id,claim,claim_type,supporting_sources\nC1,Twelve shipments,verified_fact,S1\n", encoding="utf-8")

    def review(self, runner, purpose="report_delivery", **kwargs):
        return legacy_review(self.workspace, "case", ["source.md"], purpose=purpose,
                               config=kwargs.pop("config", CONFIG), runner=runner, **kwargs)

    def test_self_review_file_reference_preserves_full_input_and_rejects_stale_response(self):
        full = legacy_review(self.workspace, "case", ["source.md"], reviewer="self")
        compact = legacy_review(self.workspace, "case", ["source.md"], reviewer="self", include_assignment=False)
        self.assertIn("assignment", full)
        self.assertNotIn("assignment", compact)
        self.assertEqual(full["input_version"], compact["input_version"])
        self.assertEqual(full["assignment_ref"], compact["assignment_ref"])
        ref = compact["assignment_ref"]
        frozen = self.root/ref["path"]
        self.assertEqual(workflow.sha256_file(frozen), ref["sha256"])
        self.assertEqual(json.loads(frozen.read_text(encoding="utf-8")), full["assignment"])
        self.assertEqual(full["assignment"]["sources"]["source.md"], (self.root/"source.md").read_text(encoding="utf-8"))
        response = json.loads(SyntheticRunner()({}, {"role": "reviewer"}, self.root)["content"])
        response["input_version"] = compact["input_version"]
        (self.root/"source.md").write_text("Changed source content.\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "current frozen input_version"):
            legacy_review(self.workspace, "case", ["source.md"], reviewer="self",
                            self_review=response, include_assignment=False)
        self.assertEqual(workflow.sha256_file(frozen), ref["sha256"])

    def test_cli_native_assignments_and_invalid_switch(self):
        workflow.save_records(self.workspace, "case", draft={"path": "final.md", "main": True,
                              "host_task": "synthetic-cli-author", "complete": True})
        request = {"task": "case", "evidence_paths": ["source.md"], "include_assignment": False}
        command = [sys.executable, "-X", "utf8", str(workflow.TOOLKIT/"scripts/research_workflow.py"),
                   "review", "--workspace", str(self.workspace)]
        result = subprocess.run(command, input=json.dumps(request), encoding="utf-8", capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        value = json.loads(result.stdout)
        self.assertEqual(value["action_required"], "host_agents")
        self.assertEqual(len(value['assignments']), 8)
        for item in value['assignments']:
            self.assertNotIn('assignment', item)
            self.assertTrue((self.root/item['assignment_ref']['path']).is_file())
        rejected = subprocess.run(command, input=json.dumps({**request, 'reviewer': 'self'}), encoding='utf-8', capture_output=True)
        self.assertEqual(rejected.returncode, 1)
        self.assertIn('self-review', json.loads(rejected.stdout)['error'])
        request["include_assignment"] = "false"
        result = subprocess.run(command, input=json.dumps(request), encoding="utf-8", capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("include_assignment", json.loads(result.stdout)["error"])

    def test_clarification_precedes_collection_and_merges_answers(self):
        first = workflow.start(self.workspace, "brief-only", {"question": "What changed?"})
        self.assertFalse(first["ready_for_collection"])
        with self.assertRaises(ValueError):
            workflow.status(self.workspace, "brief-only", stage="collect")
        ready = workflow.start(self.workspace, "brief-only", BRIEF, language="zh")
        self.assertTrue(ready["ready_for_collection"])
        self.assertIn("研究工作流", ready["guidance"][0]["content"])

    def test_start_surfaces_blocked_review_access_without_blocking_collection(self):
        with patch.object(workflow, "review_readiness", return_value={"status": "blocked", "model_access_verified": False}):
            result = workflow.start(self.workspace, "no-access", BRIEF)
        self.assertTrue(result["ready_for_collection"])
        self.assertEqual(result["missing_fields"], [])
        self.assertEqual(result["review_readiness"]["status"], "blocked")

    def test_writer_guidance(self):
        from research_guidance import writer_guidance

        for lang, cap, mix, evidence in (("en", 3600, "composition/mix effects", "self-selected"),
                                         ("zh", 3200, "组内变化与结构权重效应", "自招样本")):
            original = workflow.guidance("draft", lang)
            self.assertEqual(original, workflow.guidance("draft", lang, ["write"], role=None))
            writer = writer_guidance(lang)
            self.assertEqual(writer["bytes"], len(writer["prompt"].encode()))
            self.assertLessEqual(writer["bytes"], cap)
            self.assertIn(mix, writer["boundary"])
            self.assertIn(evidence, writer["boundary"])
            self.assertNotIn("role", original)
            for token in ("research-workflow", "check-draft", "Before Independent Review", "独立审阅前核对"):
                self.assertNotIn(token, writer["prompt"])
            for stage in ("draft", "revise"):
                role = workflow.guidance(stage, lang, role="writer")
                self.assertEqual((role["stage"], role["prompt"]), (stage, writer["prompt"]))
        for stage, role, methods in (("review", "writer", None), ("draft", "reviewer", None),
                                     ("revise", "writer", [])):
            with self.assertRaises(ValueError):
                workflow.guidance(stage, methods=methods, role=role)

    def test_language_alias_replays_saved_request_and_preserves_en_zh(self):
        request_path = workflow.TOOLKIT / "tests/fixtures/contract_fixtures/start-zh-CN.json"
        request = json.loads(request_path.read_text(encoding="utf-8"))
        self.assertEqual(request["language"], "zh-CN")
        # Reuse the saved brief/language without resubmitting its removed mode field.
        request.pop("profile", None)
        for language, suffix in (("zh-CN", ".zh-CN.md"), ("zh", ".zh-CN.md"), ("en", ".md")):
            with self.subTest(language=language):
                args = {**request, "language": language}
                if language != "zh-CN":
                    args["task"] = "language-" + language
                started = workflow.dispatch("start", args, self.workspace)
                self.assertTrue(started["ready_for_collection"])
                current = workflow.dispatch("status", {"task": args["task"], "stage": "collect",
                                                       "language": language}, self.workspace)
                guide = workflow.dispatch("guide", {"stage": "collect",
                                                     "language": language}, self.workspace)
                self.assertEqual(started["guidance"], current["guidance"])
                self.assertEqual(current["guidance"], guide["guidance"])
                self.assertEqual(guide["guidance"][0]["path"], "references/research-workflow" + suffix)
        incomplete = workflow.start(self.workspace, "language-brief", {}, language="zh-CN")
        self.assertEqual(incomplete["clarification_questions"], list(workflow.BRIEF_FIELDS_ZH.values()))

    def test_invalid_language_does_not_write_task_records_or_advance_stage(self):
        error = r'language.*"en".*"zh".*"zh-CN"'
        with self.assertRaisesRegex(ValueError, error):
            workflow.start(self.workspace, "invalid-language", BRIEF, language="de")
        root = self.workspace / "invalid-language"
        for directory in ("state", "data", "logs"):
            self.assertFalse((root / directory).exists())
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        with self.assertRaisesRegex(ValueError, error):
            workflow.status(self.workspace, "case", language="de", stage="revise")
        self.assertEqual(before, {p.relative_to(self.root): p.read_bytes()
                                  for p in self.root.rglob("*") if p.is_file()})
        with self.assertRaisesRegex(ValueError, error):
            workflow.guidance("collect", language="de")

    def test_path_escape_is_rejected(self):
        for task in ("../outside", "/absolute", "x/y"):
            with self.assertRaises(ValueError):
                workflow.start(self.workspace, task, BRIEF)
        with self.assertRaises(ValueError):
            legacy_review(self.workspace, "case", ["../secret.txt"], config=CONFIG)

    def test_dispatch_missing_and_unknown_arguments_are_actionable_without_mutation(self):
        before = (self.root/"state/progress.json").read_bytes()
        for action, request, expected in (("start", {"task": "never-created"}, "missing brief"),
                                          ("finish", {"task": "case"}, "missing message"),
                                          ("guide", {"stage": "final", "typo": True}, "unknown fields typo")):
            with self.subTest(action=action), self.assertRaisesRegex(ValueError, expected) as failure:
                workflow.dispatch(action, request, self.workspace)
            self.assertIn("--request <file.json>", str(failure.exception))
            self.assertIn("Allowed fields:", str(failure.exception))
        self.assertFalse((self.workspace/"never-created").exists())
        self.assertEqual((self.root/"state/progress.json").read_bytes(), before)

    def test_registry_errors_locate_the_record_and_missing_fields(self):
        source = self.root/"data/source_registry.csv"
        old_source = source.read_text(encoding="utf-8")
        source.write_text("source_id,title,url,source_type,read_scope,read_evidence\nS1,,https://example.org,,full_text,source.md\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, r"source_registry.csv row S1: fill title, source_type"):
            workflow.status(self.workspace, "case", stage="analyze")
        source.write_text(old_source, encoding="utf-8")
        claims = self.root/"data/claims_registry.csv"
        claims.write_text("claim_id,claim,claim_type,supporting_sources\nC1,,,S1\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, r"claims_registry.csv row C1: fill claim, claim_type"):
            workflow.status(self.workspace, "case", stage="draft")

    def test_cli_missing_argument_returns_json_and_nonzero_exit(self):
        import subprocess
        result = subprocess.run([sys.executable, str(workflow.TOOLKIT/"scripts/research_workflow.py"),
                                 "start", "--workspace", str(self.workspace)],
                                input='{"task":"never-created"}', capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 1)
        error = json.loads(result.stdout)
        self.assertIs(error["ok"], False)
        self.assertIn("missing brief", error["error"])
        self.assertIn("--request <file.json>", error["error"])
        self.assertFalse((self.workspace/"never-created").exists())

    def test_draft_requires_source_and_claim_records(self):
        (self.root/"data/claims_registry.csv").write_text("claim_id,claim\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            workflow.status(self.workspace, "case", stage="draft")

    def test_id_only_sources_cannot_advance_or_change_progress(self):
        before = workflow.load(self.root, "state/progress.json")
        (self.root/"data/source_registry.csv").write_text("source_id,title,url,source_type,read_scope,read_evidence\nS1,,,,,\n", encoding="utf-8")
        for stage in ("analyze", "draft"):
            with self.assertRaises(ValueError):
                workflow.status(self.workspace, "case", stage=stage)
        self.assertEqual(workflow.load(self.root, "state/progress.json"), before)

    def test_claim_content_reading_and_source_links_are_required(self):
        source = self.root/"data/source_registry.csv"
        source_text = source.read_text(encoding="utf-8")
        source.write_text(source_text.replace("full_text,source.md", "full_text,"), encoding="utf-8")
        with self.assertRaises(ValueError):
            workflow.status(self.workspace, "case", stage="analyze")
        source.write_text(source_text, encoding="utf-8")
        claims = self.root/"data/claims_registry.csv"
        for row in ("C1,,,", "C1,,verified_fact,S1", "C1,Twelve shipments,verified_fact,S99", "C1,Twelve shipments,verified_fact,"):
            claims.write_text("claim_id,claim,claim_type,supporting_sources\n"+row+"\n", encoding="utf-8")
            with self.subTest(row=row), self.assertRaises(ValueError):
                workflow.status(self.workspace, "case", stage="draft")

    def test_substantive_records_and_explicit_hypothesis_can_advance(self):
        claims = self.root/"data/claims_registry.csv"
        claims.write_text("claim_id,claim,claim_type,supporting_sources,uncertainty\nC1,Twelve shipments,verified_fact,S1,\nC2,Revenue might grow,hypothesis,,No revenue data supplied\n", encoding="utf-8")
        result = workflow.status(self.workspace, "case", stage="draft")
        self.assertEqual(result["progress"]["stage"], "draft")

    def test_model_change_uses_new_assignment_and_preserves_original(self):
        runner = SyntheticRunner(negative=True)
        self.review(runner)
        originals = [r for r in workflow.rows_for(self.root) if r.get("record_type") == "model_review"]
        original_bytes = (self.root/originals[0]["response"]["path"]).read_bytes()
        changed = copy.deepcopy(CONFIG)
        changed["reviewers"][0]["model"] = "synthetic-B"
        with self.assertRaises(ValueError):
            self.review(runner, config=changed)
        runner.negative = False
        result = self.review(runner, config=changed, revision=True)
        self.assertTrue(result["reviews_complete"], result)
        attempts = [r for r in workflow.rows_for(self.root) if r.get("record_type") == "model_review"]
        self.assertEqual([r["model"] for r in attempts], ["synthetic", "synthetic-B"])
        self.assertEqual(result["completion_check"]["selected_attempts"]["primary"], attempts[1]["attempt_id"])
        self.assertEqual((self.root/originals[0]["response"]["path"]).read_bytes(), original_bytes)
        self.assertTrue(self.review(runner, config=changed)["reviews_complete"])
        self.assertEqual(runner.calls, ["reviewer", "auditor", "reviewer", "auditor"])

    def test_timeout_recovery_retains_review_and_frozen_evaluation(self):
        runner = SyntheticRunner(negative=True, bad_audit=1)
        self.assertFalse(self.review(runner, purpose="evaluation")["reviews_complete"])
        changed = copy.deepcopy(CONFIG)
        for entry in [*changed["reviewers"], changed["auditor"]]:
            entry["timeout_seconds"] = 900
        result = self.review(runner, purpose="evaluation", config=changed)
        self.assertTrue(result["evaluation_complete"], result)
        self.assertEqual(runner.calls, ["reviewer", "auditor", "auditor"])
        self.assertTrue(self.review(runner, purpose="evaluation", config=changed)["evaluation_complete"])
        self.assertEqual(len(runner.calls), 3)
        changed["reviewers"][0]["model"] = "different-model"
        with self.assertRaises(ValueError):
            self.review(runner, purpose="evaluation", config=changed, revision=True)
        self.assertEqual(len(runner.calls), 3)

    def test_pending_evaluation_pins_review_and_audit_methods_across_upgrade(self):
        runner = SyntheticRunner(negative=True, bad_audit=1)
        self.assertFalse(self.review(runner, purpose="evaluation")["reviews_complete"])
        plan = workflow.load(self.root, "state/progress.json")["review_plan"]
        original_review = runner.requests[0]["instructions"]
        original_audit = runner.requests[1]["instructions"]
        self.assertEqual(plan["instruction_snapshot"], {"reviewer": original_review, "auditor": original_audit})
        with patch.object(history, "content_review_instructions", side_effect=ValueError("Methods moved in upgrade")), \
                patch.object(history, "AUDIT_INSTRUCTIONS", "Changed audit methods after upgrade"):
            result = self.review(runner, purpose="evaluation")
        self.assertTrue(result["evaluation_complete"], result)
        self.assertEqual(runner.calls, ["reviewer", "auditor", "auditor"])
        self.assertEqual(runner.requests[-1]["instructions"], original_audit)
        self.assertEqual(workflow.load(self.root, "state/progress.json")["review_plan"], plan)

    def test_changed_instruction_snapshot_does_not_silently_change_assignment(self):
        runner = SyntheticRunner()
        self.review(runner)
        progress = workflow.load(self.root, "state/progress.json")
        progress["review_plan"]["instruction_snapshot"]["reviewer"] += "\nChanged without revision."
        workflow.save(self.root, "state/progress.json", progress)
        with self.assertRaisesRegex(ValueError, "revision=true"):
            self.review(runner)
        self.assertEqual(runner.calls, ["reviewer", "auditor"])

    def test_changed_auditor_resumes_audit_without_repeating_reviewer(self):
        runner = SyntheticRunner()
        self.review(runner)
        changed = copy.deepcopy(CONFIG)
        changed["auditor"]["model"] = "different-auditor"
        result = self.review(runner, config=changed, revision=True)
        self.assertTrue(result["reviews_complete"], result)
        self.assertEqual(runner.calls, ["reviewer", "auditor", "auditor"])
        self.assertTrue(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])

    def test_changed_command_does_not_reuse_same_model_label(self):
        runner = SyntheticRunner()
        self.review(runner)
        changed = copy.deepcopy(CONFIG)
        changed["reviewers"][0]["command"] = ["different-configured-executable"]
        self.assertTrue(self.review(runner, config=changed, revision=True)["reviews_complete"])
        self.assertEqual(runner.calls, ["reviewer", "auditor", "reviewer", "auditor"])

    def test_added_reviewer_keeps_completed_slots(self):
        runner = SyntheticRunner()
        self.review(runner)
        changed = copy.deepcopy(CONFIG)
        changed["reviewers"].append({"id": "second", "model": "synthetic-B", "format": "json"})
        result = self.review(runner, config=changed, revision=True)
        self.assertTrue(result["reviews_complete"], result)
        self.assertEqual(runner.calls, ["reviewer", "auditor", "reviewer", "auditor"])

    def test_retired_slot_keeps_history_without_repeating_completed_reviews(self):
        runner = SyntheticRunner()
        two = copy.deepcopy(CONFIG)
        two["reviewers"].append({"id": "second", "model": "synthetic-B", "format": "json"})
        self.assertTrue(self.review(runner, config=two)["reviews_complete"])
        original = workflow.rows_for(self.root)
        with self.assertRaises(ValueError):
            self.review(runner)
        self.assertEqual(workflow.rows_for(self.root), original)
        result = self.review(runner, revision=True)
        self.assertTrue(result["reviews_complete"], result)
        self.assertEqual(result["completion_check"]["completed_slots"], 1)
        self.assertEqual(runner.calls, ["reviewer", "auditor", "reviewer", "auditor"])
        retained = workflow.rows_for(self.root)
        self.assertEqual(retained[:len(original)], original)
        self.assertEqual(len([r for r in retained if r.get("record_type") == "review_plan_change"]), 1)
        self.assertTrue(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])

    def test_rename_and_return_preserve_first_valid_results_and_plan_chain(self):
        runner = SyntheticRunner()
        first = self.review(runner)
        renamed = copy.deepcopy(CONFIG)
        renamed["reviewers"][0]["id"] = "renamed"
        self.assertTrue(self.review(runner, config=renamed, revision=True)["reviews_complete"])
        returned = self.review(runner, revision=True)
        self.assertTrue(returned["reviews_complete"], returned)
        self.assertEqual(first["completion_check"]["selected_attempts"], returned["completion_check"]["selected_attempts"])
        self.assertEqual(len(runner.calls), 4)
        self.assertTrue(self.review(runner)["reviews_complete"])
        self.assertEqual(len(runner.calls), 4)
        self.assertEqual(len([r for r in workflow.rows_for(self.root) if r.get("record_type") == "review_plan_change"]), 2)

    def test_unknown_history_is_not_silently_ignored(self):
        self.review(SyntheticRunner())
        row = copy.deepcopy(next(r for r in workflow.rows_for(self.root) if r.get("record_type") == "model_review"))
        row.update(attempt_id="unplanned-attempt", slot_id="unknown-slot")
        workflow.append_row(self.root, row)
        outcome = workflow.completion(self.root, workflow.load(self.root, "state/progress.json"), "final.md")
        self.assertIn("invalid_review_record", outcome["flags"])

    def test_plan_change_needs_authorization_bound_snapshots_and_continuity(self):
        runner = SyntheticRunner()
        self.review(runner)
        renamed = copy.deepcopy(CONFIG)
        renamed["reviewers"][0]["id"] = "renamed"
        self.review(runner, config=renamed, revision=True)
        self.review(runner, revision=True)
        rows = workflow.rows_for(self.root)
        changes = [i for i, r in enumerate(rows) if r.get("record_type") == "review_plan_change"]
        variants = []
        unauthorized = copy.deepcopy(rows)
        unauthorized[changes[0]]["revision_authorized"] = False
        variants.append(unauthorized)
        unbound = copy.deepcopy(rows)
        unbound[changes[0]]["previous_plan"]["sha256"] = "0" * 64
        variants.append(unbound)
        broken_chain = copy.deepcopy(rows)
        broken_chain[changes[1]]["previous_plan"] = broken_chain[changes[0]]["previous_plan"]
        variants.append(broken_chain)
        for records in variants:
            workflow.save_text(self.root, "logs/review.jsonl", "".join(json.dumps(r)+"\n" for r in records))
            outcome = workflow.completion(self.root, workflow.load(self.root, "state/progress.json"), "final.md")
            self.assertFalse(outcome["ok"], outcome)
        workflow.save_text(self.root, "logs/review.jsonl", "".join(json.dumps(r)+"\n" for r in rows))
        self.assertTrue(workflow.completion(self.root, workflow.load(self.root, "state/progress.json"), "final.md")["ok"])

    def test_frozen_evaluation_cannot_retire_or_rename_a_negative_reviewer(self):
        runner = SyntheticRunner(negative=True)
        two = copy.deepcopy(CONFIG)
        two["reviewers"].append({"id": "second", "model": "synthetic-B", "format": "json"})
        self.assertTrue(self.review(runner, config=two, purpose="evaluation")["evaluation_complete"])
        original = workflow.rows_for(self.root)
        renamed = copy.deepcopy(two)
        renamed["reviewers"][0]["id"] = "renamed"
        for changed in (CONFIG, renamed):
            with self.assertRaises(ValueError):
                self.review(runner, config=changed, purpose="evaluation", revision=True)
        self.assertEqual(workflow.rows_for(self.root), original)
        self.assertEqual(len(runner.calls), 4)

    def test_local_reading_evidence_must_exist_be_nonempty_and_stay_inside_task(self):
        (self.root/"empty.md").write_text(" \n\t", encoding="utf-8")
        (self.root/"directory.md").mkdir()
        (self.workspace/"outside.md").write_text("Outside the task.", encoding="utf-8")
        path = self.root/"data/source_registry.csv"
        source_rows = list(csv.DictReader(path.read_text(encoding="utf-8").splitlines()))
        for value in ("missing.md", "sources/does-not-exist.md", "empty.md", "directory.md", "../outside.md", str(self.workspace/"outside.md")):
            source_rows[0]["read_evidence"] = value
            with path.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=source_rows[0].keys())
                writer.writeheader(); writer.writerows(source_rows)
            for stage in ("analyze", "draft"):
                with self.subTest(evidence=value, stage=stage), self.assertRaises(ValueError):
                    workflow.status(self.workspace, "case", stage=stage)

    def test_local_notes_and_other_locator_forms_keep_positive_controls(self):
        (self.root/"reading notes.md").write_text("Read the complete shipment statement.", encoding="utf-8")
        path = self.root/"data/source_registry.csv"
        source_rows = list(csv.DictReader(path.read_text(encoding="utf-8").splitlines()))
        for value in ("source.md", "source.md#paragraph-1", "source.md: paragraph 1", "reading notes.md", "[Reading](source.md#paragraph-1)", "https://example.org/notes#S1", "S1: pp. 2-3"):
            source_rows[0]["read_evidence"] = value
            with path.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=source_rows[0].keys())
                writer.writeheader(); writer.writerows(source_rows)
            with self.subTest(evidence=value):
                self.assertEqual(workflow.status(self.workspace, "case", stage="draft")["progress"]["stage"], "draft")

    def test_unchanged_legacy_reviews_are_not_repeated(self):
        runner = SyntheticRunner(negative=True)
        self.review(runner, purpose="evaluation")
        rows = workflow.rows_for(self.root)
        for row in rows:
            row.pop("reviewer_signature", None)
            row.pop("auditor_signature", None)
        workflow.save_text(self.root, "logs/review.jsonl", "".join(json.dumps(row)+"\n" for row in rows))
        progress = workflow.load(self.root, "state/progress.json")
        progress["review_plan"]["runner_signature"] = digest(CONFIG)
        progress["review_plan"].pop("instruction_snapshot")
        progress["review_plan"].pop("auditor_signature")
        for slot in progress["review_plan"]["slots"]:
            slot.pop("reviewer_signature")
        workflow.save(self.root, "state/progress.json", progress)
        for _ in range(2):
            self.assertTrue(self.review(runner, purpose="evaluation")["evaluation_complete"])
        self.assertEqual(runner.calls, ["reviewer", "auditor"])

    def test_stage_entry_returns_saved_requirements_without_changing_them(self):
        self.assertNotIn("requirements", workflow.status(self.workspace, "case", stage="analyze"))
        ledger = self.root/"state/requirements.jsonl"
        rows = [
            {"requirement_id": "R1", "summary": "Compare shipments and revenue.", "status": "pending"},
            {"requirement_id": "R2", "summary": "Keep the revenue evidence limit.", "status": "satisfied",
             "evidence": ["final.md, paragraph 2"]},
        ]
        content = "".join(json.dumps(row)+"\n" for row in rows)
        ledger.write_text(content, encoding="utf-8")
        original = ledger.read_bytes()
        for stage in ("analyze", "draft"):
            result = workflow.status(self.workspace, "case", stage=stage)
            self.assertEqual(result["requirements"], content)
            self.assertEqual(ledger.read_bytes(), original)
        self.assertNotIn("requirements", workflow.status(self.workspace, "case"))
        self.assertNotIn("requirements", workflow.status(self.workspace, "case", stage="collect"))
        before = (self.root/"state/progress.json").read_bytes()
        ledger.write_text("{broken json}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Requirement"):
            workflow.status(self.workspace, "case", stage="draft")
        self.assertEqual((self.root/"state/progress.json").read_bytes(), before)

    def test_requirements_are_supplied_to_both_contexts_and_bound_at_delivery(self):
        requirement = {"requirement_id": "R1", "source_turn": "2", "summary": "Distinguish shipments from revenue.",
                       "status": "satisfied", "evidence": ["final.md, paragraph 2"]}
        content = json.dumps(requirement)+"\n"
        ledger = self.root/"state/requirements.jsonl"
        ledger.write_text(content, encoding="utf-8")
        runner = SyntheticRunner()
        self.assertTrue(self.review(runner)["reviews_complete"])
        self.assertEqual([r["assignment"]["requirements"] for r in runner.requests], [content, content])
        requirement["summary"] = "Include a comparison table."
        ledger.write_text(json.dumps(requirement)+"\n", encoding="utf-8")
        self.assertFalse(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])
        ledger.unlink()
        self.assertFalse(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])
        ledger.write_text(content, encoding="utf-8")
        self.assertTrue(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])

    def test_malformed_requirements_never_reach_a_reviewer(self):
        (self.root/"state/requirements.jsonl").write_text("{broken json}", encoding="utf-8")
        runner = SyntheticRunner()
        with self.assertRaises(ValueError):
            self.review(runner)
        self.assertEqual(runner.calls, [])

    def test_complete_review_and_delivery(self):
        runner = SyntheticRunner()
        result = self.review(runner)
        self.assertEqual(runner.calls, ["reviewer", "auditor"])
        self.assertTrue(result["completion_check"]["ok"], result)
        delivered = legacy_finish(self.workspace, "case", "The final report is complete.")
        self.assertTrue(delivered["completed"], delivered)
        self.assertEqual(workflow.load(self.root, "state/progress.json")["status"], "complete")
        self.assertTrue(workflow.evaluate_delivery(self.root)["ok"])

    def test_default_report_uses_one_review_without_process_history(self):
        runner = SyntheticRunner()
        with patch.dict(os.environ, {"RESEARCH_TOOLKIT_REVIEW_CONFIG": "", "RESEARCH_TOOLKIT_REVIEW_BACKEND": "codex"}):
            result = self.review(runner, config=None)
            self.assertTrue(result["completion_check"]["ok"], result)
            self.assertEqual(runner.calls, ["reviewer"])
            self.assertFalse(workflow.load(self.root, "state/progress.json")["review_plan"]["audit_required"])
            for name in ("state/findings.jsonl", "state/directions_tried.json", "state/iteration_log.jsonl", "logs/work.jsonl"):
                self.assertFalse((self.root/name).exists())
            self.assertTrue(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])
            before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
            self.assertTrue(self.review(runner, config=None)["reused"])
            self.assertEqual(runner.calls, ["reviewer"])
            self.assertEqual(before, {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        (self.root/"source.md").write_text("Changed after review.", encoding="utf-8")
        self.assertFalse(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])

    def test_review_receives_shared_content_methods_in_existing_call(self):
        runner = SyntheticRunner(negative=True)
        requests = []
        def capture(config, request, cwd):
            requests.append(copy.deepcopy(request))
            return runner(config, request, cwd)
        result = self.review(capture, config={"reviewers": CONFIG["reviewers"]})
        self.assertTrue(result["reviews_complete"], result)
        self.assertFalse(result["completion_check"]["ok"])
        self.assertEqual(runner.calls, ["reviewer"])
        reference = (workflow.TOOLKIT/"references/subagents-and-review-loop.md").read_text(encoding="utf-8")
        methods = reference.split("## Assign Work by Perspective\n", 1)[1].split("\n## ", 1)[0].strip()
        self.assertIn(methods, requests[0]["instructions"])
        self.assertNotIn("## Complete Every Required Review", requests[0]["instructions"])
        self.assertTrue(self.review(capture, config={"reviewers": CONFIG["reviewers"]})["reused"])
        self.assertEqual(runner.calls, ["reviewer"])

    def test_method_change_preserves_completed_review_until_explicit_revision(self):
        runner = SyntheticRunner()
        config = {"reviewers": CONFIG["reviewers"]}
        self.assertTrue(self.review(runner, config=config)["reviews_complete"])
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        toolkit = self.workspace/"changed-toolkit"
        methods = toolkit/"references/subagents-and-review-loop.md"
        methods.parent.mkdir(parents=True)
        original = (workflow.TOOLKIT/"references/subagents-and-review-loop.md").read_text(encoding="utf-8")
        methods.write_text(original.replace("units, denominators and calculations",
                                           "units, denominators, time windows and calculations"), encoding="utf-8")
        with patch.object(workflow, "TOOLKIT", toolkit):
            self.assertTrue(self.review(runner, config=config)["reused"])
            self.assertEqual(runner.calls, ["reviewer"])
            self.assertEqual(before, {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
            self.assertTrue(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])
            self.assertTrue(self.review(runner, config=config, revision=True)["reviews_complete"])
        self.assertEqual(runner.calls, ["reviewer", "reviewer"])
        self.assertIn("units, denominators, time windows and calculations", runner.requests[-1]["instructions"])
        self.assertNotIn("units, denominators, time windows and calculations", runner.requests[0]["instructions"])

    def test_default_negative_review_stays_complete_and_blocks_delivery(self):
        runner = SyntheticRunner(negative=True)
        with patch.dict(os.environ, {"RESEARCH_TOOLKIT_REVIEW_CONFIG": "", "RESEARCH_TOOLKIT_REVIEW_BACKEND": "codex"}):
            result = self.review(runner, config=None)
            self.assertTrue(result["reviews_complete"], result)
            self.assertFalse(result["completion_check"]["ok"])
            self.assertTrue(self.review(runner, config=None)["reused"])
        self.assertEqual(runner.calls, ["reviewer"])
        self.assertFalse(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])
        self.assertFalse((self.root/"state/final_delivery.json").exists())

    def no_change_record(self):
        review = next(r for r in workflow.rows_for(self.root) if r.get("record_type") == "model_review")
        return {"record_type": "finding_disposition", "attempt_id": review["attempt_id"],
                "schema_version": 2,
                "decision_actor": {"id": "author:case", "role": "author"},
                "artifact_sha256": review["artifact_sha256"], "response_sha256": review["response"]["sha256"],
                "finding_id": review["findings"][0]["finding_id"], "decision": "no_change",
                "reason": "The report explicitly says revenue is not reported; the criticism misreads it.",
                "evidence": "final.md paragraph 2 and source.md paragraph 1: no revenue figure is supplied."}

    def test_new_disposition_cannot_omit_decision_actor(self):
        self.review(SyntheticRunner(negative=True), config={"reviewers": CONFIG["reviewers"]})
        decision = self.no_change_record()
        decision.pop("decision_actor", None)
        workflow.append_row(self.root, decision)
        result = legacy_finish(self.workspace, "case", "The final report is complete.")
        self.assertFalse(result["completed"], result)
        self.assertFalse((self.root/"state/final_delivery.json").exists())

    def test_disposition_actor_and_original_hashes_are_required(self):
        self.review(SyntheticRunner(negative=True), config={"reviewers": CONFIG["reviewers"]})
        log = self.root/"logs/review.jsonl"
        history = log.read_bytes()
        for changed in ({"schema_version": 1}, {"schema_version": True},
                        {"decision_actor": {"id": "other-author", "role": "author"}},
                        {"decision_actor": {"id": "author:case", "role": "unknown"}},
                        {"artifact_sha256": "0"*64}, {"response_sha256": "0"*64}):
            with self.subTest(changed=changed):
                log.write_bytes(history)
                workflow.append_row(self.root, {**self.no_change_record(), **changed})
                before = log.read_bytes()
                self.assertFalse(legacy_finish(self.workspace, "case", "The report is complete.")["completed"])
                self.assertEqual(log.read_bytes(), before)

    def test_legacy_dispositions_resume_without_inventing_an_actor(self):
        runner = SyntheticRunner(negative=True)
        config = {"reviewers": CONFIG["reviewers"]}
        self.review(runner, config=config)
        progress = workflow.load(self.root, "state/progress.json")
        progress["review_plan"].pop("disposition_schema_version")
        workflow.save(self.root, "state/progress.json", progress)
        rows = workflow.rows_for(self.root)
        for row in rows:
            row.pop("disposition_schema_version", None)
        workflow.save_text(self.root, "logs/review.jsonl", "".join(json.dumps(row)+"\n" for row in rows))
        decision = self.no_change_record()
        for key in ("schema_version", "decision_actor", "artifact_sha256", "response_sha256"):
            decision.pop(key)
        workflow.append_row(self.root, decision)
        self.assertTrue(self.review(runner, config=config)["reused"])
        self.assertTrue(self.review(runner, config=config, revision=True)["reused"])
        self.assertEqual(runner.calls, ["reviewer"])
        result = legacy_finish(self.workspace, "case", "The final report is complete.")
        self.assertTrue(result["completed"], result)
        self.assertIn(decision, workflow.rows_for(self.root))

    def test_length_requirement_change_needs_current_review(self):
        def set_limit(maximum):
            workflow.save_text(self.root, "state/requirements.jsonl", json.dumps({
                "requirement_id": "R-length", "summary": "Count words across the whole report.",
                "status": "satisfied", "evidence": "final.md",
                "length_constraint": {"unit": "whitespace_words", "scope": "whole_artifact", "max": maximum}})+"\n")
        set_limit(100)
        runner = SyntheticRunner()
        self.review(runner)
        set_limit(90)
        self.assertFalse(legacy_finish(self.workspace, "case", "The report is complete.")["completed"])
        self.review(runner, revision=True)
        self.assertTrue(legacy_finish(self.workspace, "case", "The report is complete.")["completed"])

    def test_evidenced_no_change_delivers_without_rewriting_or_reviewing_again(self):
        runner = SyntheticRunner(negative=True)
        config = {"reviewers": CONFIG["reviewers"]}
        self.review(runner, config=config)
        original = next(r for r in workflow.rows_for(self.root) if r.get("record_type") == "model_review")
        preserved = {p: (self.root/p).read_bytes() for p in
                     ("final.md", "source.md", original["response"]["path"], original["execution"]["path"])}
        workflow.append_row(self.root, self.no_change_record())
        delivered = legacy_finish(self.workspace, "case", "The final report is complete.")
        self.assertTrue(delivered["completed"], delivered)
        self.assertTrue(workflow.evaluate_delivery(self.root)["ok"])
        self.assertTrue(self.review(runner, config=config)["reused"])
        self.assertEqual(runner.calls, ["reviewer"])
        self.assertEqual(preserved, {p: (self.root/p).read_bytes() for p in preserved})
        self.assertIn(original, workflow.rows_for(self.root))
        (self.root/"source.md").write_text("Changed after the no-change decision.", encoding="utf-8")
        self.assertFalse(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])

    def test_no_change_cannot_hide_missing_basis_unresolved_or_unknown_findings(self):
        self.review(SyntheticRunner(negative=True), config={"reviewers": CONFIG["reviewers"]})
        log = self.root/"logs/review.jsonl"
        history = log.read_bytes()
        for changed in ({"evidence": ""}, {"reason": ""}, {"finding_id": "unknown"},
                        {"attempt_id": "unknown"}, {"decision": "unresolved"}, {"decision": "resolved"}):
            with self.subTest(changed=changed):
                log.write_bytes(history)
                workflow.append_row(self.root, {**self.no_change_record(), **changed})
                before = log.read_bytes()
                self.assertFalse(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])
                self.assertEqual(log.read_bytes(), before)
                self.assertFalse((self.root/"state/final_delivery.json").exists())

    def test_partial_no_change_and_not_assessed_verdict_still_block_delivery(self):
        runner = SyntheticRunner(negative=True)
        def additional_issue(config, request, cwd):
            response = runner(config, request, cwd)
            value = json.loads(response["content"])
            value["findings"].append({**value["findings"][0], "finding_id": "second"})
            response["content"] = json.dumps(value)
            return response
        self.review(additional_issue, config={"reviewers": CONFIG["reviewers"]})
        workflow.append_row(self.root, self.no_change_record())
        self.assertFalse(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])
        decision = self.no_change_record()
        workflow.append_row(self.root, {**decision, "finding_id": "second"})
        rows = workflow.rows_for(self.root)
        review = next(r for r in rows if r.get("record_type") == "model_review")
        review["report_verdict"] = "not_assessed"
        result = workflow.inspect_review_completion(self.root, workflow.load(self.root, "state/progress.json"),
            "final.md", rows, hash_file=workflow.sha256_file, resolve_path=workflow.resolve_inside)
        self.assertIn("report_not_ready", result["flags"])

    def test_no_change_does_not_erase_later_global_failure_or_declared_audit(self):
        self.review(SyntheticRunner(negative=True), config={"reviewers": CONFIG["reviewers"]})
        workflow.append_row(self.root, self.no_change_record())
        workflow.append_row(self.root, {"scope": "global_final_delivery", "result": "fail",
            "artifact_sha256": workflow.sha256_file(self.root/"final.md"), "open_issues": ["Missing required comparison."]})
        before = (self.root/"logs/review.jsonl").read_bytes()
        self.assertFalse(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])
        self.assertEqual((self.root/"logs/review.jsonl").read_bytes(), before)
        # A later explicitly audited assignment continues to use its independent decisions.
        self.review(SyntheticRunner(negative=True), revision=True)
        self.assertFalse(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])

    def test_default_report_recovers_only_incomplete_review(self):
        runner = SyntheticRunner(bad_review=1)
        self.assertTrue(self.review(runner, config={"reviewers": CONFIG["reviewers"]})["reviews_complete"])
        self.assertEqual(runner.calls, ["reviewer", "reviewer"])
        attempts = [r for r in workflow.rows_for(self.root) if r.get("record_type") == "model_review"]
        self.assertEqual([r["status"] for r in attempts], ["incomplete", "completed"])

    def test_default_pass_cannot_hide_required_findings(self):
        runner = SyntheticRunner(negative=True)
        def inconsistent(config, request, cwd):
            response = runner(config, request, cwd)
            value = json.loads(response["content"])
            value["report_verdict"] = "pass"
            response["content"] = json.dumps(value)
            return response
        result = self.review(inconsistent, config={"reviewers": CONFIG["reviewers"]})
        self.assertTrue(result["reviews_complete"])
        self.assertFalse(result["completion_check"]["ok"])
        self.assertFalse(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])

    def test_existing_default_audited_plan_resumes_its_original_contract(self):
        runner = SyntheticRunner(bad_audit=1)
        with patch.dict(os.environ, {"RESEARCH_TOOLKIT_REVIEW_CONFIG": "", "RESEARCH_TOOLKIT_REVIEW_BACKEND": "codex"}):
            old_config = workflow.load_review_config(require_audit=True)
            self.assertFalse(self.review(runner, config=old_config)["reviews_complete"])
            self.assertTrue(self.review(runner, config=None)["reviews_complete"])
        self.assertEqual(runner.calls, ["reviewer", "auditor", "auditor"])

    def test_new_evaluation_uses_one_configured_reviewer_without_implicit_audit(self):
        runner = SyntheticRunner()
        result = self.review(runner, purpose="evaluation", config={"reviewers": CONFIG["reviewers"]})
        self.assertTrue(result["evaluation_complete"], result)
        self.assertEqual(runner.calls, ["reviewer"])
        progress = workflow.load(self.root, "state/progress.json")
        self.assertFalse(progress["review_plan"]["audit_required"])

    def test_new_evaluation_environment_backend_does_not_add_auditor(self):
        runner = SyntheticRunner(negative=True)
        with patch.dict(os.environ, {"RESEARCH_TOOLKIT_REVIEW_CONFIG": "", "RESEARCH_TOOLKIT_REVIEW_BACKEND": "codex"}):
            self.assertTrue(self.review(runner, purpose="evaluation", config=None)["evaluation_complete"])
            self.assertTrue(self.review(runner, purpose="evaluation", config=None)["evaluation_complete"])
        self.assertEqual(runner.calls, ["reviewer"])
        rows = [r for r in workflow.rows_for(self.root) if r.get("record_type") == "model_review"]
        self.assertEqual(rows[0]["report_verdict"], "needs_revision")

    def test_evaluation_cannot_drop_its_declared_audit_requirement(self):
        runner = SyntheticRunner()
        self.assertTrue(self.review(runner, purpose="evaluation")["evaluation_complete"])
        with self.assertRaisesRegex(ValueError, "declared auditor"):
            self.review(runner, purpose="evaluation", config={"reviewers": CONFIG["reviewers"]})
        self.assertEqual(runner.calls, ["reviewer", "auditor"])
        progress = workflow.load(self.root, "state/progress.json")
        self.assertTrue(progress["review_plan"].get("audit_required", True))

    def test_valid_negative_evaluation_is_retained_without_rerunning(self):
        runner = SyntheticRunner(negative=True)
        original = (self.root/"final.md").read_bytes()
        result = self.review(runner, purpose="evaluation")
        self.assertTrue(result["evaluation_complete"], result)
        again = self.review(runner, purpose="evaluation")
        self.assertTrue(again["evaluation_complete"], again)
        self.assertEqual(runner.calls, ["reviewer", "auditor"])
        self.assertEqual((self.root/"final.md").read_bytes(), original)

    def test_report_defect_prevents_final_delivery(self):
        result = self.review(SyntheticRunner(negative=True))
        self.assertTrue(result["reviews_complete"])
        self.assertFalse(result["completion_check"]["ok"])
        delivered = legacy_finish(self.workspace, "case", "The final report is complete.")
        self.assertFalse(delivered["completed"])
        self.assertFalse((self.root/"state/final_delivery.json").exists())

    def test_incomplete_response_recovers_and_preserves_failure(self):
        runner = SyntheticRunner(bad_review=1)
        result = self.review(runner)
        self.assertTrue(result["completion_check"]["ok"], result)
        attempts = [r for r in workflow.rows_for(self.root) if r.get("record_type") == "model_review"]
        self.assertEqual([r["status"] for r in attempts], ["incomplete", "completed"])
        self.assertEqual(runner.calls, ["reviewer", "reviewer", "auditor"])

    def test_interrupted_audit_does_not_repeat_completed_reviewer(self):
        runner = SyntheticRunner(bad_audit=1)
        self.assertFalse(self.review(runner)["reviews_complete"])
        result = self.review(runner)
        self.assertTrue(result["completion_check"]["ok"], result)
        self.assertEqual(runner.calls, ["reviewer", "auditor", "auditor"])

    def test_model_cannot_override_execution_bindings(self):
        result = self.review(SyntheticRunner(inject=True))
        self.assertTrue(result["completion_check"]["ok"], result)
        row = next(r for r in workflow.rows_for(self.root) if r.get("record_type") == "model_review")
        self.assertEqual(row["model"], "synthetic")
        self.assertNotEqual(row["execution_id"], "injected")

    def test_frozen_evaluation_cannot_be_replaced_by_changed_evidence(self):
        self.review(SyntheticRunner(), purpose="evaluation")
        (self.root/"source.md").write_text("Different source.", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.review(SyntheticRunner(), purpose="evaluation", revision=True)

    def test_frozen_input_tampering_is_rejected(self):
        self.review(SyntheticRunner())
        progress = workflow.load(self.root, "state/progress.json")
        path = self.root/progress["review_plan"]["slots"][0]["input"]["path"]
        path.write_text('{"tampered":true}', encoding="utf-8")
        with self.assertRaises(ValueError):
            self.review(SyntheticRunner())

    def test_changed_evidence_blocks_delivery(self):
        self.review(SyntheticRunner())
        (self.root/"source.md").write_text("Changed after review.", encoding="utf-8")
        self.assertFalse(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])

    def test_reused_execution_cannot_validate_its_own_review(self):
        result = self.review(SyntheticRunner(reuse=True))
        self.assertFalse(result["reviews_complete"])

    def test_open_requirement_keeps_persistent_state_nonterminal(self):
        self.review(SyntheticRunner())
        (self.root/"state/requirements.jsonl").write_text(json.dumps({
            "requirement_id": "R1", "source_turn": "1", "summary": "Provide calculations.",
            "status": "open", "evidence": []})+"\n", encoding="utf-8")
        result = legacy_finish(self.workspace, "case", "The final report is complete.")
        self.assertFalse(result["completed"], result)
        self.assertEqual(workflow.load(self.root, "state/progress.json")["status"], "in_progress")

    def test_dependency_failure_stays_open(self):
        def missing(*args):
            raise ReviewFailure("Synthetic missing dependency", {"synthetic": True, "status": "dependency_missing"})
        result = self.review(missing)
        self.assertFalse(result["reviews_complete"])
        self.assertIn("missing_valid_review", result["completion_check"]["flags"])

    def test_direct_review_validates_inputs_before_model_calls_or_state_changes(self):
        runner = SyntheticRunner()
        progress = workflow.load(self.root, "state/progress.json")
        for filename in ("data/source_registry.csv", "data/claims_registry.csv"):
            path = self.root/filename
            original = path.read_text(encoding="utf-8")
            path.write_text(original.splitlines()[0]+"\n", encoding="utf-8")
            with self.subTest(filename=filename), self.assertRaises(ValueError):
                self.review(runner)
            self.assertEqual(workflow.load(self.root, "state/progress.json"), progress)
            path.write_text(original, encoding="utf-8")
        self.assertEqual(runner.calls, [])
        # Importing an existing report does not require a prior stage transition.
        self.assertTrue(self.review(runner)["reviews_complete"])
        self.assertTrue(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])

    def add_required_source(self):
        with (self.root/"data/source_registry.csv").open("a", encoding="utf-8") as stream:
            stream.write("S2,Required source,https://example.org/required,primary,full_text,required.md\n")
        (self.root/"required.md").write_text("The mandatory source reports twelve shipments.\n", encoding="utf-8")
        (self.root/"state/requirements.jsonl").write_text(json.dumps({
            "requirement_id": "R2", "status": "satisfied", "reading_requirement": "full_text",
            "required_source_ids": ["S2"], "evidence": "required.md, paragraph 1"})+"\n", encoding="utf-8")

    def test_required_original_is_sent_to_both_contexts_without_sending_unrelated_files(self):
        self.add_required_source()
        (self.root/"unrelated-private.md").write_text("Not research input.\n", encoding="utf-8")
        runner = SyntheticRunner()
        self.assertTrue(self.review(runner)["reviews_complete"])
        for request in runner.requests:
            self.assertEqual(request["assignment"]["sources"]["required.md"], (self.root/"required.md").read_text(encoding="utf-8"))
            self.assertNotIn("unrelated-private.md", request["assignment"]["sources"])
        self.assertTrue(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])
        (self.root/"required.md").write_text("Twenty-four shipments instead.\n", encoding="utf-8")
        self.assertFalse(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])

    def test_counter_source_reaches_review_and_binds_revisions(self):
        # End-to-end record save -> review packet -> changed-source revision.
        # These synthetic sources test transport, not the reviewer's judgment.
        counter = self.root / "counter.md"
        counter.write_text("Only eight of the twelve shipments were delivered.\n", encoding="utf-8")
        (self.root / "unrelated.md").write_text("Unrelated source.\n", encoding="utf-8")
        workflow.save_records(self.workspace, "case", sources=[
            {"source_id": "S2", "title": "Delivery record", "url": "counter.md",
             "source_type": "primary", "read_scope": "full_text", "read_evidence": "counter.md"},
            {"source_id": "S20", "title": "Unrelated", "url": "unrelated.md",
             "source_type": "primary", "read_scope": "not_read"}], claims=[
            {"claim_id": "C1", "counter_evidence": "S2; S1"},
            {"claim_id": "C2", "claim": "Revenue is unknown", "claim_type": "interpretation",
             "supporting_sources": ["S1"], "counter_evidence": "No revenue figure; S20x is not a registered source."}])
        result = legacy_review(self.workspace, "case", ["source.md"], reviewer="self")
        packet = result["assignment"]
        self.assertEqual(packet["sources"]["counter.md"], counter.read_text(encoding="utf-8"))
        self.assertEqual(set(packet["sources"]), {
            "source.md", "counter.md", "data/source_registry.csv", "data/claims_registry.csv"})
        frozen = self.root / result["assignment_ref"]["path"]
        original = frozen.read_bytes()
        counter.write_text("Only six of the twelve shipments were delivered.\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            legacy_review(self.workspace, "case", ["source.md"], reviewer="self")
        revised = legacy_review(self.workspace, "case", ["source.md"], reviewer="self", revision=True)
        self.assertNotEqual(result["input_version"], revised["input_version"])
        self.assertEqual(revised["assignment"]["sources"]["counter.md"], counter.read_text(encoding="utf-8"))
        self.assertEqual(frozen.read_bytes(), original)

    def test_delivery_rejects_legacy_packets_that_omitted_required_material(self):
        self.add_required_source()
        # Construct the packet generated by the earlier caller-only evidence selection.
        with patch.object(workflow, "required_source_inputs", return_value=({}, {})):
            self.assertTrue(self.review(SyntheticRunner())["reviews_complete"])
        result = legacy_finish(self.workspace, "case", "The final report is complete.")
        self.assertFalse(result["completed"], result)
        self.assertFalse((self.root/"state/final_delivery.json").exists())

    def test_missing_source_mapping_cannot_be_silently_replaced_by_an_unrelated_file(self):
        registry = self.root/"data/source_registry.csv"
        registry.write_text(registry.read_text(encoding="utf-8").replace("full_text,source.md", "full_text,S1: pages 1-2"), encoding="utf-8")
        runner = SyntheticRunner()
        with self.assertRaisesRegex(ValueError, "evidence_path"):
            self.review(runner)
        self.assertEqual(runner.calls, [])
        with registry.open("w", encoding="utf-8") as stream:
            stream.write("source_id,title,url,source_type,read_scope,read_evidence,evidence_path\nS1,Shipments,https://example.org/source,primary,full_text,S1: pages 1-2,source.md\n")
        self.assertTrue(self.review(runner)["reviews_complete"])

    def test_binary_original_is_bound_with_its_readable_extract(self):
        original = self.root/"original.pdf"
        original.write_bytes(b"%PDF-synthetic-original\xff\x00")
        (self.root/"data/source_registry.csv").write_text(
            "source_id,title,url,source_type,read_scope,read_evidence,evidence_path\nS1,Shipments,original.pdf,primary,full_text,original.pdf,source.md\n", encoding="utf-8")
        runner = SyntheticRunner()
        self.assertTrue(self.review(runner)["reviews_complete"])
        packet = runner.requests[0]["assignment"]
        self.assertIn("source.md", packet["sources"])
        self.assertEqual(packet["source_files"]["original.pdf"], workflow.sha256_file(original))
        self.assertTrue(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])
        original.write_bytes(b"%PDF-changed-original\xff\x00")
        self.assertFalse(workflow.evaluate_delivery(self.root)["ok"])
        self.assertFalse(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])

    def test_source_changed_while_preparing_delivery_is_not_sealed(self):
        self.review(SyntheticRunner())
        evaluate = workflow.evaluate_delivery
        def changing_candidate(*args, **kwargs):
            result = evaluate(*args, **kwargs)
            self.assertTrue(result["ok"], result)
            (self.root/"source.md").write_text("Changed while preparing the snapshot.", encoding="utf-8")
            return result
        with patch.object(workflow, "evaluate_delivery", side_effect=changing_candidate) as candidate:
            result = legacy_finish(self.workspace, "case", "The final report is complete.")
        candidate.assert_called_once()
        self.assertFalse(result["completed"], result)
        self.assertFalse((self.root/"state/final_delivery.json").exists())

    def test_replaying_completed_review_preserves_every_file_and_receipt(self):
        runner = SyntheticRunner()
        self.review(runner)
        legacy_finish(self.workspace, "case", "The final report is complete.")
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        result = self.review(runner)
        self.assertTrue(result["reviews_complete"])
        self.assertTrue(result["reused"])
        self.assertEqual(runner.calls, ["reviewer", "auditor"])
        self.assertEqual(before, {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        self.assertTrue(workflow.evaluate_delivery(self.root)["ok"])
        (self.root/"final.md").write_text("An explicitly revised report.\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.review(runner)
        self.assertTrue(self.review(runner, revision=True)["reviews_complete"])
        self.assertEqual(workflow.load(self.root, "state/progress.json")["status"], "in_progress")
        self.assertEqual(len(runner.calls), 4)

    def test_global_audit_defect_keeps_valid_reviews_but_blocks_report_readiness(self):
        runner = SyntheticRunner()
        def global_failure(config, request, cwd):
            response = runner(config, request, cwd)
            if request["role"] == "auditor":
                value = json.loads(response["content"])
                value["global_review"] = {"result": "fail", "basis": "Required conclusion omitted.",
                                          "open_issues": ["A necessary conclusion is missing."]}
                response["content"] = json.dumps(value)
            return response
        result = self.review(global_failure)
        self.assertTrue(result["reviews_complete"])
        self.assertFalse(result["completion_check"]["ok"])
        self.assertIn("report_not_ready", result["completion_check"]["flags"])
        self.assertNotEqual(workflow.load(self.root, "state/progress.json")["next_action"], "Run delivery verification.")
        self.assertFalse(legacy_finish(self.workspace, "case", "The final report is complete.")["completed"])
        workflow.start(self.workspace, "evaluation", BRIEF)
        import shutil
        shutil.copytree(self.root, self.workspace/"evaluation", dirs_exist_ok=True)
        # Use a fresh task, retaining the same synthetic report/source; do not relabel the delivery plan.
        (self.workspace/"evaluation/state/progress.json").write_text(json.dumps({
            "brief": BRIEF, "stage": "draft", "status": "in_progress", "author_id": "author:evaluation", "open_issues": []}), encoding="utf-8")
        (self.workspace/"evaluation/logs/review.jsonl").write_text("", encoding="utf-8")
        evaluated = legacy_review(self.workspace, "evaluation", ["source.md"], purpose="evaluation", config=CONFIG, runner=global_failure)
        self.assertTrue(evaluated["evaluation_complete"], evaluated)

    def test_transport_cancellation_terminates_descendants_even_after_wrapper_exit(self):
        from review_process import run_bounded
        for wrapper_exits in (False, True):
            with self.subTest(wrapper_exits=wrapper_exits):
                marker = self.workspace/f"child-{wrapper_exits}.txt"
                child = f"import time; from pathlib import Path; time.sleep(2.5); Path({str(marker)!r}).write_text('unexpected survival')"
                worker = self.workspace/f"wrapper-{wrapper_exits}.py"
                worker.write_text("import subprocess,sys,time\n"+
                    f"subprocess.Popen([sys.executable, '-c', {child!r}], creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))\n"+
                    ("" if wrapper_exits else "time.sleep(10)\n"), encoding="utf-8")
                began = time.monotonic()
                try:
                    result = run_bounded([sys.executable, str(worker)], '{}', self.workspace, 1)
                except subprocess.TimeoutExpired:
                    pass  # An explicit transport cancellation, not a research runtime limit.
                else:
                    self.assertTrue(wrapper_exits)
                    self.assertEqual(result.returncode, 0)
                self.assertLess(time.monotonic()-began, 2.5)
                time.sleep(max(0, 3.0-(time.monotonic()-began)))
                self.assertFalse(marker.exists())

    def test_real_subprocess_transport_preserves_input_and_response(self):
        worker = self.workspace/"synthetic-worker.py"
        worker.write_text("import json,sys\nrequest=json.load(sys.stdin)\nprint(json.dumps({'execution_id':'synthetic-process-1','content':json.dumps(request,ensure_ascii=False)}))\n", encoding="utf-8")
        request = {"role": "transport-test", "source": "完整中文证据"}
        result = run_reviewer({"id": "test", "model": "synthetic", "format": "json",
                              "command": [sys.executable, "-X", "utf8", str(worker)]}, request, self.workspace)
        self.assertEqual(json.loads(result["content"]), request)
        self.assertEqual(result["capture"]["exit_code"], 0)

        import host_review
        audit = {"role": "auditor", "contract_version": 3, "input_version": "frozen",
                 "assignment_version": "signed"}
        response = run_reviewer({"backend": "command", "id": "audit", "model": "synthetic",
                                 "command": [sys.executable, "-X", "utf8", str(worker)]}, audit, self.workspace)
        wire = json.loads(response["content"])
        hints = wire.pop("response_schema_hints")
        self.assertEqual(wire, audit)
        self.assertEqual(set(hints["open_issues"][0]), {"issue", "location", "required_fix"})
        sample = hints["sample_checks"][0]
        self.assertEqual(sample["result"], "clear | defect")
        self.assertIn("open_issues: []", hints["usage"])
        self.assertIn("result 'clear'", hints["usage"])
        self.assertIn("result 'defect'", hints["usage"])
        self.assertNotIn("response_schema_hints", audit)
        host_review.check_samples([{**sample, "result": "clear"}])
        sample = {**sample, "result": "defect"}
        host_review.check_samples([sample])
        with self.assertRaisesRegex(ValueError, r"sample_checks.*expansion"):
            host_review.check_samples([{k: v for k, v in sample.items() if k != "expansion"}])
        with self.assertRaisesRegex(ValueError, r"open_issues must be a list"):
            host_review.validate_result({**audit, "basis": "Table 1", "open_issues": {}}, audit)

    def test_invalid_stderr_bytes_preserve_success_and_raw_evidence(self):
        command = [sys.executable, "-c", "import sys;sys.stderr.buffer.write(b'warning: \\xff');"
                   "print('{\"execution_id\":\"encoding-control\",\"content\":\"{}\"}')"]
        result = run_reviewer({"id": "test", "model": "synthetic", "format": "json", "command": command}, {}, self.workspace)
        self.assertEqual(result["execution_id"], "encoding-control")
        self.assertEqual(base64.b64decode(result["capture"]["raw_output_base64"]["stderr"]), b"warning: \xff")
        self.assertIn("\ufffd", result["capture"]["stderr"])

    def test_invalid_stdout_is_output_failure_with_original_bytes(self):
        command = [sys.executable, "-c", "import sys;sys.stdout.buffer.write(b'broken \\xff')"]
        with self.assertRaises(ReviewFailure) as failure:
            run_reviewer({"id": "test", "model": "synthetic", "format": "json", "command": command}, {}, self.workspace)
        capture = failure.exception.capture
        self.assertEqual(capture["status"], "invalid_output_encoding")
        self.assertEqual(capture["exit_code"], 0)
        self.assertEqual(base64.b64decode(capture["raw_output_base64"]["stdout"]), b"broken \xff")


def standard_response(request, *, verdict="pass", coverage=None):
    packet = request["assignment"]
    source = next(iter(packet["sources"]), "state/task_spec.md")
    return {
        **{key: request[key] for key in ("input_version", "assignment_version")},
        "verdict": verdict, "basis": "Compared the stated decision to the evidence and the recomputed headroom.",
        "coverage": coverage or {},
        "checks": [{"path": source, "location": "cap and current cost", "basis": "200000 - 198000 = 2000"}],
        "requirements": {},
        "findings": [{"location": "Conclusion", "table_location": "Headroom row",
                      "evidence_path": source, "basis": "200000 - 198000 = 2000",
                      "impact": "The prose incorrectly rules out additions within 2000."}] if verdict == "issues_found" else [],
    }


def import_standard(workspace, task, prepared, response, *, host_task="standard-independent"):
    root = workspace / task
    job, = prepared["assignments"]
    (root / "mock-response.json").write_text(json.dumps(response), encoding="utf-8")
    (root / "mock-execution.json").write_text(json.dumps({"status": "completed", "host_task": host_task,
        "assignment_version": job["assignment_version"]}), encoding="utf-8")
    return workflow.review(workspace, task, [], host_result={"slot_id": job["slot_id"], "host_task": host_task,
        "response_path": "mock-response.json", "execution_path": "mock-execution.json"})


class RoutedWorkflowTests(unittest.TestCase):
    def test_compact_status_defers_to_explicit_requests(self):
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            workflow.start(workspace, "case", BRIEF, route="standard")
            compact = workflow.status(workspace, "case", compact=True)
            self.assertEqual(compact["guidance"], [])
            self.assertEqual(compact["available_methods"], list(guide.METHODS))
            full = workflow.status(workspace, "case", compact=False)
            self.assertTrue(full["guidance"])
            self.assertEqual(full["guidance"], guide.guidance("collect")["guidance"])
            self.assertEqual(full, workflow.status(workspace, "case", view="full"))
            self.assertEqual(compact, workflow.status(workspace, "case", view="summary"))
            self.assertEqual(compact["view_schema_version"], 2)
            for invalid in ("", "FULL", False, [], {}):
                with self.subTest(view=invalid), self.assertRaisesRegex(ValueError, "view"):
                    workflow.status(workspace, "case", view=invalid)
            with self.assertRaisesRegex(ValueError, "compact"):
                workflow.status(workspace, "case", compact=True, view="full")
            with self.assertRaisesRegex(ValueError, "methods"):
                workflow.status(workspace, "case", view="summary", methods=["invalid"])
            for request, stage in [({"methods": ["depth"]}, "collect"),
                                   ({"work": {"question": "Which shipments?"}}, "collect"),
                                   ({"stage": "draft"}, "draft")]:
                with self.subTest(request=request):
                    result = workflow.status(workspace, "case", compact=True, **request)
                    expected = guide.guidance(stage, methods=request.get("methods"))
                    self.assertTrue(result["guidance"])
                    self.assertEqual(result["guidance"], expected["guidance"])
                    self.assertEqual(result, workflow.status(workspace, "case", **request))
            for value in ("true", 1, None):
                with self.subTest(compact=value), self.assertRaisesRegex(ValueError, "compact"):
                    workflow.status(workspace, "case", compact=value)

    def test_compact_work_and_shared_assignments(self):
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            root = workspace / "case"
            workflow.start(workspace, "case", BRIEF, route="deep")
            (root / "source.md").write_bytes(b"Twelve shipments.\n")
            saved = workflow.save_records(workspace, "case",
                sources=[dict(title="Depot", url="https://example.org", source_type="primary",
                              read_scope="full_text", read_evidence="source.md")],
                claims=[dict(claim="Twelve shipments", claim_type="verified_fact", supporting_sources=["S1"])],
                draft=dict(path="final.md", content="Twelve shipments.\n", host_task="writer", main=True, complete=True))
            self.assertTrue(saved["ok"])
            work = {"unit_id": "depot", "question": "How many?", "claim_ids": ["C1"]}
            full = workflow.status(workspace, "case", stage="analyze", work=work, compact=True)
            self.assertTrue(full["guidance"])
            for view in ("summary", "delta"):
                result = workflow.status(workspace, "case", view=view, work=work)
                self.assertEqual(result["reading_ref"], full["reading_ref"])
                self.assertEqual(result["work_summary"], {"unit_id": "depot", "source_count": 1,
                    "claim_count": 1, "input_version": full["work_context"]["input_version"]})
                self.assertNotIn("work_context", result)
                self.assertEqual(result["guidance"], [])
            refs = workflow.review(workspace, "case", [])
            self.assertNotIn("shared_inputs", refs)
            self.assertTrue(all("assignment" not in item for item in refs["assignments"]))
            pending = workflow.review(workspace, "case", [], include_assignment=True)
            self.assertEqual(len(pending["shared_inputs"]), 1)
            for item in pending["assignments"]:
                frozen = load_assignment(root, item["assignment_ref"]["path"])
                self.assertEqual(expand_assignment(pending, item), frozen)
            job = pending["assignments"][0]
            expanded = expand_assignment(pending, job)
            expanded["assignment"]["report"] = "Mutated by consumer"
            self.assertNotEqual(expanded, expand_assignment(pending, job))
            for forged in ({"shared_inputs": {}}, {"shared_instruction_prefix": "Forged instructions"}):
                with self.assertRaises(ValueError):
                    expand_assignment({**pending, **forged}, job)
            next(iter(pending["shared_inputs"].values()))["report"] = "Forged report"
            with self.assertRaises(ValueError):
                expand_assignment(pending, job)

    def test_method_index_and_opt_in_examples(self):
        self.assertEqual(guide.method_index("draft"), {
            "stage": "draft", "guidance": [], "available_methods": list(guide.METHODS)})
        with self.assertRaisesRegex(ValueError, "stage"):
            guide.method_index("unknown")
        for language, heading in [("en", "## Worked Choices in Research Prose"),
                                  ("zh", "## 研究段落的取舍示范")]:
            with self.subTest(language=language):
                examples = guide.guidance("draft", language, methods=["writing-examples"])
                content = examples["guidance"][0]["content"]
                self.assertIn(heading, content)
                self.assertEqual(content.count("\n**"), 4)
                for stage in ("draft", "revise"):
                    for item in guide.guidance(stage, language)["guidance"]:
                        self.assertNotIn(heading, item["content"])

    def test_cli_route_defaults_and_resume_preserve_legacy(self):
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            started = workflow.dispatch("start", {"task": "standard", "route": "standard",
                "brief": {"question": "Compare supplied terms", "output": "Decision memo"}}, workspace)
            self.assertTrue(started["ready_for_collection"])
            self.assertEqual(started["routing"]["source_paths"], [])
            resumed = workflow.start(workspace, "standard", {})
            self.assertEqual(resumed["routing"], started["routing"])
            self.assertEqual(workflow.status(workspace, "standard", stage="draft")["progress"]["stage"], "draft")
            with self.assertRaisesRegex(ValueError, "route"):
                workflow.start(workspace, "standard", {}, route="deep")

            legacy = workflow.start(workspace, "legacy", {"question": "Compare supplied terms"})
            self.assertNotIn("routing", legacy)
            self.assertFalse(legacy["ready_for_collection"])
            chosen = workflow.start(workspace, "legacy", {"output": "Decision memo"}, route="standard")
            self.assertTrue(chosen["ready_for_collection"])
            deep = workflow.start(workspace, "deep", BRIEF, route="deep")
            self.assertTrue(deep["routing"]["research_subagents"])
            with self.assertRaisesRegex(ValueError, "source_registry"):
                workflow.status(workspace, "deep", stage="draft")
            with self.assertRaisesRegex(ValueError, "route"):
                workflow.start(workspace, "unknown", BRIEF, route="light")

    def test_existing_review_does_not_change_contract_on_route_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            root = Path(workflow.start(workspace, "old", BRIEF)["task_directory"])
            (root / "supplied.md").write_text("Original supplied manuscript.", encoding="utf-8")
            before = workflow.review(workspace, "old", [], artifact="supplied.md", purpose="review_only")
            saved = (root / "state/progress.json").read_bytes()
            with self.assertRaisesRegex(ValueError, "route"):
                workflow.start(workspace, "old", {}, route="review_only")
            after = workflow.review(workspace, "old", [], artifact="supplied.md", purpose="review_only")
            self.assertEqual(before, after)
            self.assertEqual((root / "state/progress.json").read_bytes(), saved)

    def test_limited_revision_rejects_changed_inputs_and_seals_corrected_version(self):
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            root = workspace / "revision"
            root.mkdir()
            original = b"# Plan\r\nCapacity 50. The supplier charge is 198000.\r\n"
            (root / "original.md").write_bytes(original)
            (root / "terms.csv").write_text("cap,charge\n200000,198000\n", encoding="utf-8")
            workflow.start(workspace, "revision", BRIEF, route="standard", subject_ref="original.md",
                           source_paths=["terms.csv"])
            work = workflow.status(workspace, "revision", work={"paths": ["original.md"]})["work_context"]
            self.assertEqual(work["files"]["original.md"].encode("utf-8"), original)
            self.assertFalse(workflow.save_records(workspace, "revision", draft={
                "path": "original.md", "main": True, "content": "Replace the original."})["ok"])
            report = ("| Cap | Charge | Headroom |\n| --- | --- | --- |\n| 200000 | 198000 | 2000 |\n\n"
                      "## Conclusion\nAny addition exceeds the cap. Revised capacity is 76.\n")
            draft = {"path": "final.md", "content": report, "host_task": "report-author"}
            self.assertTrue(workflow.save_records(workspace, "revision", draft=draft)["ok"])
            with self.assertRaisesRegex(ValueError, "authorized"):
                workflow.status(workspace, "revision", work={"paths": ["private.md"]})
            with self.assertRaisesRegex(ValueError, "authorized"):
                workflow.review(workspace, "revision", ["private.md"])
            with self.assertRaisesRegex(ValueError, "audit"):
                workflow.review(workspace, "revision", [], audit=True)
            def suggested(action, result):
                return workflow.next_command(action, {"task": "revision"}, workspace, result)

            first = workflow.review(workspace, "revision", [], include_assignment=True)
            self.assertIn("review --workspace", suggested("review", first))
            request = expand_assignment(first, first["assignments"][0])
            inline = workflow.review(workspace, "revision", [])["assignments"][0]["inline_targets"]
            self.assertEqual(inline["original.md"].encode("utf-8"), original)
            self.assertNotIn("data/source_registry.csv", request["assignment"]["sources"])
            self.assertEqual(request["assignment"]["revision_original"].encode("utf-8"), original)
            self.assertIn("inequalit", request["instructions"])
            self.assertIn("headroom", request["instructions"])
            self.assertNotIn("余量", request["instructions"])
            result = import_standard(workspace, "revision", first, standard_response(request, verdict="issues_found"))
            self.assertEqual(result["verdict"], "issues_found")
            self.assertTrue(suggested("review", result).endswith("--stdin-fields --enforce-draft"))
            rejected = workflow.finish(workspace, "revision", "Delivery")
            self.assertFalse(rejected["completed"])
            self.assertIn("status --workspace", suggested("finish", rejected))
            fixed = report.replace("Any addition exceeds the cap.", "Additions up to 2,000 remain within the cap.")
            self.assertTrue(workflow.save_records(workspace, "revision", draft={**draft, "content": fixed})["ok"])
            second = workflow.review(workspace, "revision", [], include_assignment=True)
            self.assertNotEqual(first["input_version"], second["input_version"])
            with self.assertRaisesRegex(ValueError, "changed|version|assignment"):
                import_standard(workspace, "revision", first, standard_response(request, verdict="issues_found"))
            (root / "original.md").write_bytes(original.replace(b"\r\n", b"\n"))
            with self.assertRaisesRegex(ValueError, "original"):
                workflow.review(workspace, "revision", [])
            (root / "original.md").write_bytes(original)
            valid = standard_response(expand_assignment(second, second["assignments"][0]))
            self.assertTrue(import_standard(workspace, "revision", second, valid,
                                           host_task="second-independent")["delivery_ready"])
            self.assertTrue(import_standard(workspace, "revision", second, valid,
                                           host_task="second-independent")["delivery_ready"])
            ready = workflow.review(workspace, "revision", [])
            self.assertIn("finish --workspace", suggested("review", ready))
            finished = workflow.finish(workspace, "revision", "See the corrected decision memo.")
            self.assertTrue(finished["completed"])
            self.assertIn("--require-complete", suggested("finish", finished))
            (root / "final.md").write_text(fixed + "Late writer edit.", encoding="utf-8")
            self.assertEqual(workflow.status(workspace, "revision")["progress"]["status"], "stale")
            # A stale receipt must not replace earlier blockers in either compact view.
            progress = workflow.load(root, "state/progress.json")
            issues = [f"Pending decision {i}" for i in range(50)]
            workflow.save(root, "state/progress.json", {**progress, "open_issues": issues})
            ids = [f"R{i}" for i in range(50)]
            rows = [json.dumps({"requirement_id": key, "summary": key, "status": "pending"}) for key in ids]
            workflow.save_text(root, "state/requirements.jsonl", "\n".join(rows) + "\nbroken row\n")
            full = workflow.status(workspace, "revision")
            check = full["delivery_check"]
            self.assertTrue(check["flags"] and check["findings"] and full["current_work"]["warnings"])
            for view in ("summary", "delta"):
                result = workflow.status(workspace, "revision", view=view)
                blockers = result["blockers"]
                self.assertEqual(result["progress"]["status"], "stale")
                self.assertEqual(blockers["open_issues"], issues + check["findings"])
                self.assertEqual(blockers["open_requirement_ids"], ids)
                self.assertEqual(blockers["warnings"], full["current_work"]["warnings"] + check.get("warnings", []))
                self.assertEqual(blockers["delivery_flags"], check["flags"])
                self.assertEqual(blockers["delivery_findings"], check["findings"])
                self.assertEqual(result["delivery_summary"], {"ok": False, "recorded_status": "complete",
                    "flags": check["flags"], "findings": check["findings"], "receipt_path": "state/final_delivery.json"})
                self.assertFalse({"delivery_check", "changes", "current_work"}.intersection(result))
                self.assertNotIn("review_plan", result["progress"])
                if view == "delta":
                    self.assertTrue(result["changes_summary"]["artifact_changed"])
                    self.assertTrue(result["changes_summary"]["changed_since_review"])

    def test_long_manuscript_gap_cannot_pass_and_sources_are_selective(self):
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            start = workflow.start(workspace, "long", BRIEF, route="standard", source_paths=["one.md", "two.md"])
            root = Path(start["task_directory"])
            for name in ("one.md", "two.md"):
                (root / name).write_text("A supporting extract.", encoding="utf-8")
            draft = {"path": "final.md", "content": "Twenty-four reported results require review.\n" * 600,
                     "host_task": "long-author"}
            self.assertTrue(workflow.save_records(workspace, "long", draft=draft)["ok"])
            prepared = workflow.review(workspace, "long", [], include_assignment=True)
            request = expand_assignment(prepared, prepared["assignments"][0])
            self.assertEqual(request["assignment"]["targets"]["final.md"]["lines"], 600)
            gap = standard_response(request, coverage={"final.md": [[1, 290], [292, 600]]})
            result = import_standard(workspace, "long", prepared, gap)
            self.assertEqual(result["verdict"], "inconclusive")
            self.assertFalse(result["delivery_ready"])
            self.assertFalse(workflow.finish(workspace, "long", "See the draft.")["completed"])
            complete = standard_response(request, coverage={"final.md": [[1, 300], [301, 600]]})
            self.assertTrue(import_standard(workspace, "long", prepared, complete,
                                           host_task="long-recheck")["delivery_ready"])


class CodexJSONLTransportTests(unittest.TestCase):
    def events(self, text):
        return [{"type": "thread.started", "thread_id": "synthetic-jsonl"},
                {"type": "item.completed", "item": {"type": "agent_message", "text": text}},
                {"type": "turn.completed"}]

    def invoke(self, wire):
        result = SimpleNamespace(returncode=0, stdout=wire, stderr="")
        config = {"id": "transport", "model": "synthetic", "format": "codex-jsonl",
                  "command": ["synthetic-fixture"]}
        with patch("review_runner.run_bounded", return_value=result):
            return run_reviewer(config, {"role": "fixture"}, Path.cwd())

    def wire(self, events, separator="\n"):
        return separator.join(json.dumps(event, ensure_ascii=False) for event in events) + separator

    def test_unicode_characters_inside_messages_are_not_record_boundaries(self):
        for separator in ("\u2028", "\u2029", "\u0085"):
            text = json.dumps({"finding": "first" + separator + "second"}, ensure_ascii=False)
            with self.subTest(separator=repr(separator)):
                result = self.invoke(self.wire(self.events(text)))
                self.assertEqual(result["content"], text)
                self.assertEqual(result["execution_id"], "synthetic-jsonl")

    def test_lf_crlf_and_escaped_newlines_preserve_the_complete_message(self):
        text = json.dumps({"finding": "first\nsecond\r\nthird"}, ensure_ascii=False)
        for separator in ("\n", "\r\n"):
            with self.subTest(separator=repr(separator)):
                wire = self.wire(self.events(text), separator)
                result = self.invoke(wire)
                self.assertEqual(result["content"], text)
                self.assertEqual(result["capture"]["stdout"], wire)

    def test_truncated_records_and_incomplete_turns_still_fail(self):
        complete = self.events('{"finding":"complete"}')
        cases = [self.wire(complete[:-1]), self.wire(complete) + '{"type":',
                 self.wire(complete + [{"type": "turn.failed"}]),
                 self.wire([complete[0], complete[-1]])]
        for wire in cases:
            with self.subTest(wire=wire):
                with self.assertRaises(ReviewFailure) as failure:
                    self.invoke(wire)
                self.assertEqual(failure.exception.capture["stdout"], wire)


class ReadinessTests(unittest.TestCase):
    def test_missing_executable_is_reported_before_research(self):
        with patch.dict(os.environ, {"RESEARCH_TOOLKIT_REVIEW_CONFIG": "", "RESEARCH_TOOLKIT_REVIEW_BACKEND": "codex"}), patch("review_runner.shutil.which", return_value=None), patch("review_runner.subprocess.run") as run:
            result = review_readiness()
        self.assertEqual(result["status"], "blocked")
        self.assertFalse(result["model_access_verified"])
        run.assert_not_called()

    def test_login_probe_is_local_bounded_and_redacted(self):
        for code, expected in ((0, "local_checks_passed"), (1, "blocked")):
            with self.subTest(code=code), patch.dict(os.environ, {"RESEARCH_TOOLKIT_REVIEW_CONFIG": "", "RESEARCH_TOOLKIT_REVIEW_BACKEND": "codex"}), patch("review_runner.shutil.which", return_value="codex"), patch("review_runner.subprocess.run") as run:
                run.return_value.returncode = code
                run.return_value.stdout = b"private-account-detail"
                result = review_readiness()
                self.assertEqual(result["status"], expected)
                self.assertNotIn("private-account-detail", json.dumps(result))
                self.assertEqual(run.call_args.args[0], ["codex", "login", "status"])
                self.assertEqual(run.call_args.kwargs["timeout"], 10)
                self.assertEqual(run.call_count, 1)

    def test_custom_commands_are_not_executed_by_readiness(self):
        config = copy.deepcopy(CONFIG)
        for entry in [*config["reviewers"], config["auditor"]]:
            entry["command"] = [sys.executable, "custom-adapter.py"]
        with patch("review_runner.backend_configured", return_value=True), patch("review_runner.load_review_config", return_value=config), patch("review_runner.subprocess.run") as run:
            result = review_readiness()
        self.assertEqual(result["status"], "unverified")
        self.assertFalse(result["model_access_verified"])
        run.assert_not_called()

    def test_invalid_config_is_a_concrete_readiness_failure(self):
        with patch("review_runner.backend_configured", return_value=True), patch("review_runner.load_review_config", side_effect=ValueError("private configuration detail")):
            result = review_readiness()
        self.assertEqual(result["status"], "blocked")
        self.assertNotIn("private configuration detail", json.dumps(result))


if __name__ == "__main__":
    if os.environ.get("IRF_TEST_TMPDIR"):
        tempfile.tempdir = os.environ["IRF_TEST_TMPDIR"]
    unittest.main()
