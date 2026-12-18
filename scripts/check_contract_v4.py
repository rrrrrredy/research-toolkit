#!/usr/bin/env python3
"""Offline Contract 4 controls. Replay recorded defects, never infer model recall."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Barrier, get_ident
import unittest
from unittest.mock import patch
from uuid import uuid4

from calc_ledger import LEDGER
from check_delivery import DELIVERY_CONTRACT_VERSION, evaluate_delivery
from check_research_workflow import BRIEF, CONFIG
import host_review as host
import research_workflow as workflow
import review_layers as layers
import verify_draft
from review_runner import build_review_messages
from task_storage import digest, load, save


ROOT = Path(__file__).resolve().parents[1]
HELD = ROOT / "tests/fixtures/contract_fixtures/contract4_heldout"
CASES = {case["case"]: case for case in json.loads((HELD / "cases.json").read_bytes())}
ARCHIVE = "b88f513860b339c596ca1dafa0b3fe3917a6aa3e"
CORE = list(host.CONTRACT4_GROUPS)
AUDIT = ["initial", "blind", "reconcile"]


class Responses:
    """Deterministic independent identities and case-specific responses, with no network backend."""

    def __init__(self, *, finding=None, fail=None, concurrent=False):
        self.finding = finding
        self.fail = fail
        self.requests = []
        self.threads = set()
        self.barrier = Barrier(2, timeout=12) if concurrent else None

    def steps(self):
        return [req.get("phase", req["slot_id"]) for req in self.requests]

    def __call__(self, config, request, cwd):
        self.requests.append(request)
        slot = request["slot_id"]
        if self.barrier and slot in CORE:
            self.threads.add(get_ident())
            self.barrier.wait()
        packet = request["assignment"]
        basis = packet["sources"]["source.md"]
        coverage = {d: dict(location="final.md L2", basis=basis)
                    for d in request.get("dimensions") or host.DIMENSIONS}
        sample = dict(location="final.md L2", evidence=basis, selection_reason="Check the stated scope.",
                      result="clear")
        prior = {row["attempt_id"] + "/" + row["finding"]["finding_id"]:
                 dict(decision="resolved", reason="The revised finding is limited to the source.",
                      evidence=packet["report"]) for row in packet.get("prior_required_findings", [])}
        if request["role"] == "reviewer":
            finding = self.finding if slot == CORE[0] else None
            verdict = "needs_revision" if finding and finding["severity"] == "major" else "pass"
            value = dict(report_verdict=verdict, coverage=coverage, findings=[finding] if finding else [])
        elif request["role"] == "auditor":
            checks = {key: dict(result="valid", basis=basis) for key in request["reviews"]}
            decisions = {key: dict(decision="confirmed_defect", reason=f["basis"], evidence=basis)
                         for key, f in host.current_findings(request["reviews"]).items()}
            value = dict(result="valid", basis=basis, review_checks=checks, dispositions=decisions,
                         report_verdict="needs_revision" if decisions else "pass", prior_findings=prior,
                         critical_checks=[sample], sample_checks=[sample], open_issues=list(decisions))
        else:
            value = dict(result="pass", basis=basis, coverage=coverage, sample_checks=[sample], open_issues=[])
            if request.get("phase") == "direct":
                value["prior_findings"] = prior
                if self.fail == "fail":
                    value.update(result="fail", open_issues=["The current text omits a qualification."])
                if self.fail == "defect":
                    sample.update(result="defect", expansion="Checked every occurrence in the manuscript.")
            if request.get("phase") == "reconcile":
                value["blind_reconciliation"] = {}
        value.update(input_version=request["input_version"], assignment_version=request["assignment_version"])
        return dict(execution_id=request.get("resume_host_task") or uuid4().hex, capture={"synthetic": True},
                    content=json.dumps(value))


class LayerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name)

    def create(self, name, contract=4, *, suffix="", language="en"):
        self.case = CASES[name]
        self.name = name + suffix
        self.root = self.ws / self.name
        params = dict(task=self.name, brief=dict(BRIEF, question="What does the exhibit establish?",
                      scope="Museum conservation register"), route="deep", language=language)
        if contract is not None:
            params["review_contract"] = contract
        workflow.dispatch("start", params, self.ws)
        (self.root / "source.md").write_text(self.case["source"], encoding="utf-8")
        source = dict(title="Exhibit log", url="https://example.org/exhibits", source_type="primary",
                      read_scope="full_text", read_evidence="source.md")
        claim = dict(claim=self.case["source"], claim_type="verified_fact", supporting_sources=["S1"])
        self.write(self.case["report"], sources=[source], claims=[claim])

    def write(self, report, **kwargs):
        draft = dict(path="final.md", content=report, main=True, complete=True, host_task="conservator")
        saved = workflow.save_records(self.ws, self.name, draft=draft, **kwargs)
        self.assertTrue(saved["ok"], saved.get("errors"))

    def review(self, **options):
        return workflow.review(self.ws, self.name, [], include_assignment=True, **options)

    def execute(self, replies, width=1, **options):
        config = dict(CONFIG, max_concurrency=width, cold_start_warmup=False)
        return self.review(config=config, runner=replies, **options)

    def state(self):
        return load(self.root, "state/progress.json")

    def finish(self):
        return workflow.finish(self.ws, self.name, "Delivered the conservation report.")["completed"]

    def cli(self, version=None, ok=True):
        args = [sys.executable, "-B", "scripts/check_delivery.py", str(self.root), "--require-complete", "--json"]
        if version is not None:
            args.extend(["--contract-version", str(version)])
        p = subprocess.run(args, cwd=ROOT, capture_output=True)
        self.assertEqual(p.returncode, 0 if ok else 1, p.stderr or p.stdout[:400])
        result = json.loads(p.stdout)
        self.assertIs(result["ok"], ok)
        return result

    def test_layered_rule_upgrade(self):
        for rule in verify_draft.SUPPORTED_RULE_VERSIONS:
            with self.subTest(rule=rule):
                self.create("local", suffix=rule)
                self.write(self.case["report"] + "\nThe evidence is limited.")
                with patch.object(verify_draft, "RULE_VERSION", rule):
                    pending = self.review(audit=True)
                frozen = self.state()["review_plan"]
                self.assertEqual(frozen["preflight"]["rule_version"], rule)
                self.assertTrue(pending["assignments"])
                self.assertEqual(self.review()["input_version"], pending["input_version"])
                replies = Responses()
                self.assertTrue(self.execute(replies)["delivery_ready"])
                self.assertEqual(replies.steps(), CORE + AUDIT)
                self.assertEqual(self.state()["review_plan"], frozen)
                self.assertTrue(self.finish())
                self.assertTrue(self.cli(4)["ok"])
                print(f"{rule} -> p2-v6: pending, audited, blind acceptance and delivery verified")

    def test_new_hard_error_cannot_inherit_old_approval(self):
        for rule, expr in (("p2-v1", "14 + 28 = 72"), ("p2-v2", "**14 + 28 = 72**"),
                           ("p2-v3", "20×5 = $300"), ("p2-v4", "20×5 = **$300**"),
                           ("p2-v5", "3 × 5 = 15 million rows")):
            for sealed in (False, True):
                with self.subTest(rule=rule, sealed=sealed):
                    self.create("local", suffix=rule + str(sealed))
                    self.write(self.case["report"] + "\n" + expr)
                    with patch.object(verify_draft, "RULE_VERSION", rule):
                        self.assertTrue(self.execute(Responses())["delivery_ready"])
                        if sealed:
                            self.assertTrue(self.finish())
                    plan = self.state()["review_plan"]
                    retained = self.root / host.check_layered_plan(self.root, plan)
                    before = retained.read_bytes()
                    receipt = self.root / "state/final_delivery.json"
                    if sealed:
                        original = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
                        self.assertTrue(self.cli(4)["ok"])
                        self.assertEqual(original, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
                    else:
                        with self.assertRaisesRegex(ValueError, "p2-v6 Tier A"):
                            self.review()
                        for result in (evaluate_delivery(self.root), self.cli(4, False)):
                            self.assertFalse(result["ok"])
                            self.assertIn("p2-v6 Tier A", str(result["findings"]))
                        result = workflow.finish(self.ws, self.name, "Delivered the conservation report.")
                        self.assertFalse(result["completed"])
                        self.assertIn("p2-v6 Tier A", str(result))
                        self.assertFalse(receipt.exists())
                        self.write(self.case["report"] + "\n14 + 28 = 42")
                        result = self.execute(Responses(), revision=True)
                        self.assertTrue(result["delivery_ready"])
                        self.assertEqual(result["preflight"]["rule_version"], "p2-v6")
                        self.assertNotEqual(result["input_version"], plan["input_version"])
                        self.assertTrue(self.finish())
                    self.assertEqual(retained.read_bytes(), before)
                    print(f"{rule} -> p2-v6: " + ("sealed original unchanged" if sealed else "new delivery blocked until revision"))

    def test_layered_plan_during_calculations(self):
        from concurrent.futures import ThreadPoolExecutor
        from material_calculation import calculate_in_context
        from calc_ledger import verify_calc_ledger
        self.create("local")
        self.review()
        plan = self.state()["review_plan"]
        expected = host.check_layered_plan(self.root, plan)
        barrier = Barrier(2)

        def write():
            barrier.wait(timeout=10)
            for i in range(30):
                result = calculate_in_context({}, f"20+{i}", mode="expr", root=self.root)
                self.assertTrue(result["ok"], result)

        with ThreadPoolExecutor(1) as pool:
            writer = pool.submit(write)
            barrier.wait(timeout=10)
            for _ in range(30):
                self.assertEqual(host.check_layered_plan(self.root, plan), expected)
            writer.result()
        self.assertEqual(verify_calc_ledger(self.root)["fresh"], 30)

    def test_false_block_replaced_without_overwriting_history(self):
        self.create("local")
        self.write(self.case["report"] + "\n合计（元）：20×5 = 0.1千元")
        with patch.object(verify_draft, "RULE_VERSION", "p2-v2"):
            self.assertTrue(self.review()["preflight"]["blocked"])
        plan = self.state()["review_plan"]
        retained = self.root / host.check_layered_plan(self.root, plan)
        before = retained.read_bytes()
        result = self.execute(Responses())
        self.assertNotEqual(result["input_version"], plan["input_version"])
        self.assertEqual(result["preflight"]["rule_version"], "p2-v6")
        self.assertEqual(self.state()["review_plan"]["revision_context"]["input_version"], plan["input_version"])
        self.assertTrue(result["delivery_ready"])
        self.assertTrue(self.finish())
        self.assertEqual(before, retained.read_bytes())
        self.assertTrue(load(self.root, host.retained_plan_path(plan))["preflight"]["blocked"])
        print("p2-v2 -> p2-v6: false block retained, clean replacement reviewed")

    def test_old_promoted_review_retains_its_audit(self):
        self.create("disagreement")
        with patch.object(verify_draft, "RULE_VERSION", "p2-v2"):
            self.execute(Responses(finding=self.case["finding"]))
        old = self.state()["review_plan"]
        self.assertTrue(old["audit_required"])
        self.assertNotEqual(old["review_version"], old["input_version"])
        self.assertEqual(self.review()["input_version"], old["input_version"])
        self.assertEqual(self.state()["review_plan"], old)
        self.assertFalse(self.finish())

    def test_old_layered_tampering(self):
        self.create("local")
        with patch.object(verify_draft, "RULE_VERSION", "p2-v1"):
            self.review()
        state = self.state()
        plan = state["review_plan"]
        for field in ("unknown", "missing", "rule", "current", "count", "instructions", "blind_input", "input", "slots"):
            with self.subTest(field=field):
                wrong = deepcopy(plan)
                if field == "missing":
                    del wrong["preflight"]["rule_version"]
                elif field in ("rule", "unknown", "current"):
                    wrong["preflight"]["rule_version"] = {"rule": "p2-v2", "current": "p2-v6"}.get(field, "future")
                elif field == "count":
                    wrong["preflight"]["tier_a_count"] += 1
                elif field == "instructions":
                    wrong["instructions"]["reviewer"] += " "
                elif field == "slots":
                    wrong["slots"].pop()
                else:
                    wrong[field]["sha256"] = "0" * 64
                host.frozen(self.root, host.retained_plan_path(wrong), wrong)
                save(self.root, "state/progress.json", dict(state, review_plan=wrong))
                with self.assertRaises(ValueError):
                    host.check_layered_plan(self.root, wrong)
                with self.assertRaises(ValueError):
                    self.review()
        save(self.root, "state/progress.json", state)
        manuscript = self.root / "final.md"
        original = manuscript.read_bytes()
        manuscript.write_bytes(original + b"\nchanged")
        with self.assertRaises(ValueError):
            host.check_layered_plan(self.root, plan)
        with self.assertRaises(ValueError):
            self.review()
        manuscript.write_bytes(original)
        (self.root / host.retained_plan_path(plan)).unlink()
        with self.assertRaises(ValueError):
            self.review()

    def test_default_contract_and_opt_in(self):
        self.assertEqual((workflow.CURRENT_REVIEW_CONTRACT, DELIVERY_CONTRACT_VERSION), (3, 3))
        for bad in (True, False, 0, 1, 2, 5, 3.0, 4.0, "4"):
            with self.assertRaises(ValueError):
                workflow.start(self.ws, "bad", BRIEF, review_contract=bad)
        for route in ("standard", "review_only"):
            with self.assertRaises(ValueError):
                workflow.start(self.ws, route, BRIEF, review_contract=4, route=route)
        self.create("local", None)
        runner = Responses()
        self.assertTrue(self.execute(runner)["delivery_ready"])
        self.assertEqual(runner.steps(), [*host.REVIEW_GROUPS, *AUDIT])
        self.assertEqual(self.state()["review_contract"], 3)
        with self.assertRaises(ValueError):
            workflow.start(self.ws, self.name, {}, review_contract=4)
        print("Contract 3 default: 5 slots, 6 calls including blind/reconcile")

    def test_held_out(self):
        size = sum(f.stat().st_size for f in HELD.rglob("*") if f.is_file())
        self.assertLess(size, 25000)
        self.assertEqual(set(CASES), {"headroom", "tables", "domain", "local", "disagreement", "required", "hub", "tamper"})
        passed = 0
        for name in CASES:
            with self.subTest(case=name):
                self.create(name)
                self.exercise(name)
                passed += 1
                print("PASS held-out", name, self.case["expected"])
        print(f"Held-out: {passed}/8, {size} bytes")

    def exercise(self, name):
        expected = self.case["expected"]
        options = {k: self.case[k] for k in ("domains", "audit") if k in self.case}
        replies = Responses(finding=self.case.get("finding"), concurrent=name == "disagreement")
        result = self.execute(replies, width=2 if name == "disagreement" else 1, **options)
        plan = self.state()["review_plan"]
        self.assertEqual(plan["contract_version"], 4)
        self.assertEqual(result["preflight"], plan["preflight"])
        self.assertEqual(result["escalation"], plan["escalation"])
        if name == "headroom":
            self.assertTrue(plan["preflight"]["blocked"])
            self.assertEqual((result["tier_a"][0]["rule"], result["tier_a"][0]["line"]), ("headroom", 4))
            self.assertEqual((result["assignments"], replies.requests, plan["slots"]), ([], [], []))
            self.assertFalse(result["delivery_ready"])
            self.assertFalse(self.finish())
            return
        if name in ("disagreement", "required"):
            self.assertIn(expected, plan["escalation"]["triggers"])
            self.assertEqual(plan["escalation"]["layer"], 2)
            self.assertNotEqual(plan["input_version"], plan["review_version"])
            self.assertEqual(set(replies.steps()[:2]), set(CORE))
            self.assertEqual(replies.steps()[2:], ["initial"])
            self.assertEqual(len(replies.requests[-1]["reviews"]), 2)
            self.assertEqual(result["completion_check"]["required_steps"], 5)
            self.assertFalse(result["delivery_ready"])
            self.assertFalse(self.finish())
            if name == "disagreement":
                self.assertEqual(len(replies.threads), 2)
                self.assertEqual(plan["escalation"]["triggers"],
                                 ["layer1_defect_or_needs_revision", "layer1_reviewer_disagreement"])
                self.assertFalse(self.review()["assignments"])
                state = self.state()
                forged = layers.dispatch_plan(state["review_plan"], {"role": "reviewer"})
                state["review_plan"] = forged
                save(self.root, "state/progress.json", state)
                self.assertFalse(host.inspect(self.root, state, "final.md")["ok"])
                self.assertFalse(evaluate_delivery(self.root)["ok"])
                self.assertFalse(self.finish())
                return
        if "change" in self.case:
            self.write(self.case["report"].replace(*self.case["change"]))
            replies = Responses()
            result = self.execute(replies, revision=True)
            plan = self.state()["review_plan"]
            req = replies.requests[0]
            delta = req["revision_context"]["section_delta"]
            wire = build_review_messages(req, delta_wire=True)
            if name == "hub":
                self.assertIn("hub_or_preamble_changed", delta["fallback_reasons"])
                self.assertEqual(wire, build_review_messages(req))
            else:
                self.assertEqual(delta["mode"], "delta")
                self.assertEqual(json.loads(wire[1]["content"].splitlines()[1])["report"]["mode"], "delta")
                self.assertEqual(wire[:2], build_review_messages(replies.requests[1], delta_wire=True)[:2])
                self.assertEqual(replies.steps(), CORE + ["direct"])
                self.assertEqual(replies.requests[-1]["dimensions"], host.DIMENSIONS)
                self.assertEqual(plan["escalation"], {"layer": 1, "triggers": [], "audit_required": False})
                self.assertEqual(len({r["execution_id"] for r in host.selected_results(self.root, plan).values()}), 3)
                if name == "required":
                    self.assertTrue(req["assignment"]["prior_required_findings"])
                print(f"Contract 4 {name}: 3 independent signatures, delta wire verified")
        if name in ("tables", "domain", "tamper", "hub"):
            self.assertEqual(plan["escalation"], {"layer": 2, "triggers": [expected], "audit_required": True})
            self.assertEqual(replies.steps(), CORE + (["domain-1"] if name == "domain" else []) + AUDIT)
            if name == "tables":
                self.assertEqual(plan["preflight"]["unsupported_count"], 3)
            if name == "domain":
                self.assertEqual(replies.requests[2]["domain"], "finance")
            self.assertNotIn("reviews", replies.requests[-2])
            self.assertIn("blind_assessment", replies.requests[-1])
        self.assertTrue(result["delivery_ready"], result["open_issues"])
        self.assertTrue(self.finish())
        if name == "local":
            for version in (None, 4):
                self.assertEqual(self.cli(version)["delivery_contract_version"], 4)
            for version in (1, 2, 3):
                self.assertIn("invalid_delivery_contract_version", self.cli(version, False)["flags"])
            self.assertTrue(workflow.status(self.ws, self.name)["delivery_check"]["ok"])
        if name == "tamper":
            self.tamper()

    def tamper(self):
        pristine = self.state()
        for field in ("escalation", "audit", "blind", "reconcile", "preflight", "version"):
            state = deepcopy(pristine)
            plan = state["review_plan"]
            log = self.root / "logs/review.jsonl"
            raw = log.read_bytes()
            if field == "escalation":
                plan.update(escalation=layers.escalation([]), audit_required=False,
                            slots=[s for s in plan["slots"] if s["role"] != "auditor"])
                # Even a forged, self-consistent plan copy cannot replace recomputation.
                host.frozen(self.root, host.retained_plan_path(plan), plan)
            elif field == "preflight":
                plan["preflight"]["unsupported_count"] += 1
            elif field == "version":
                plan["contract_version"] = 3
            else:
                step = {"audit": "initial", "blind": "blind", "reconcile": "reconcile"}[field]
                log.write_bytes(b"".join(line for line in raw.splitlines(True) if json.loads(line).get("phase") != step))
            save(self.root, "state/progress.json", state)
            checked = host.inspect(self.root, state, "final.md")
            self.assertFalse(checked["ok"], field)
            self.assertFalse(evaluate_delivery(self.root, require_complete=True)["ok"], field)
            self.assertFalse(self.finish(), field)
            if field == "escalation":
                self.assertIn("incomplete_independent_review", self.cli(4, False)["flags"])
            log.write_bytes(raw)
            save(self.root, "state/progress.json", pristine)
        self.assertTrue(self.cli()["ok"])

    def test_acceptance_and_cannot_skip_audit(self):
        for failure in ("defect", "fail"):
            self.create("local", suffix=failure)
            replies = Responses(fail=failure)
            result = self.execute(replies)
            self.assertEqual(result["escalation"]["triggers"], ["acceptance_defect_or_fail"])
            self.assertEqual(replies.steps(), CORE + ["direct", *AUDIT])
            self.assertIn("initial_acceptance", replies.requests[3])
            self.assertFalse(result["delivery_ready"])
            self.assertFalse(self.finish())

    def test_blind_coverage_format_repair(self):
        from check_reasoning_guard import answer, decode_review
        from check_review_concurrency import ENTRY, reply, response, runner
        keys = ["requirements", "evidence", "adversarial_reasoning", "structure_and_depth",
                "reader_usefulness", "process_language", "natural_expression"]
        invented = [f"custom_{i}" for i in range(7)]
        self.assertEqual(host.DIMENSIONS, keys)

        def exchange(config, body):
            job = decode_review(body)
            if job["role"] == "acceptance":
                calls.append((job, body["messages"][-1]["content"]))
                if job["phase"] == "blind" and len(body["messages"]) == 3:
                    original = reply(job)
                    value = json.loads(original["content"])
                    value["coverage"] = dict(zip(invented, value["coverage"].values()))
                    return json.dumps(answer(original["execution_id"], content=json.dumps(value))), None
            return response(body)

        for contract in (3, 4):
            for language in ("en", "zh"):
                with self.subTest(contract=contract, language=language):
                    calls = []
                    self.create("domain", contract, suffix=f"-{contract}-{language}", language=language)
                    with patch.object(runner, "exchange_chat", exchange):
                        result = self.review(domains=["finance"], config=dict(reviewers=[ENTRY], max_concurrency=2))
                    self.assertEqual([j["phase"] for j, _ in calls], ["blind", "blind", "reconcile"])
                    for job, _ in calls:
                        self.assertEqual(job["dimensions"], keys)
                    instructions = calls[0][0]["instructions"]
                    for field in [*keys, '{"location": "...", "basis": "..."}', "input_version",
                                  "assignment_version", "顶层" if language == "zh" else "top level"]:
                        self.assertIn(field, instructions)
                    error = calls[1][1]
                    self.assertIn("Review omitted located coverage of required dimensions.", error)
                    self.assertIn("Missing or incomplete keys: " + json.dumps(keys), error)
                    self.assertIn("Unexpected keys: " + json.dumps(invented), error)
                    self.assertTrue(result["delivery_ready"], result["open_issues"])
                    self.assertTrue(self.finish())
        print("Blind acceptance: 4/4 contract-language pairs delivered after one format repair each")

    def test_unversioned_blind_jobs(self):
        from check_saved_contracts import fixtures, materialize
        cases = fixtures()
        for tag in ("v3.3.0", "v3.4.0"):
            root = self.ws / tag
            root.mkdir()
            files = cases[tag, "deep", "blind"]
            materialize(root, files)
            plan = load(root, "state/progress.json")["review_plan"]
            self.assertNotIn("instruction_version", plan)
            selected = host.selected_results(root, plan)
            slot, = host.next_slots(plan, selected)
            name, = [p for p in files if "/jobs/acceptance-" in p]
            original = host.load_assignment(root, name)
            job, ref = host.assignment(root, plan, slot, selected, persist=False)
            self.assertEqual((job["phase"], job["dimensions"], ref["path"]), ("blind", [], name))
            self.assertEqual(job, original)

    def test_stateless_provider_and_concurrent_review(self):
        from check_review_concurrency import ENTRY, response, runner
        self.create("domain")
        with patch.object(runner, "exchange_chat", lambda config, body: response(body)):
            result = self.review(domains=["finance"], config=dict(reviewers=[ENTRY], max_concurrency=2))
        self.assertTrue(result["delivery_ready"], result["open_issues"])
        rows = host.selected_results(self.root, self.state()["review_plan"])
        final = host.load_assignment(self.root, rows["acceptance"]["input"]["path"])
        self.assertNotEqual(rows["acceptance"]["execution_id"], rows["acceptance_blind"]["execution_id"])
        self.assertEqual(final["blind_assessment"]["record"], rows["acceptance_blind"])
        self.assertTrue(self.finish())

    def test_upstream_or_ledger_changes(self):
        self.create("hub")
        self.assertTrue(self.execute(Responses())["delivery_ready"])
        (self.root / "source.md").write_text("The survey covered only pre-bell readings.", encoding="utf-8")
        revised = self.review(revision=True)
        self.assertIn("high_impact_revision_fallback", revised["escalation"]["triggers"])
        ledger = self.root / LEDGER
        ledger.parent.mkdir(exist_ok=True)
        ledger.write_bytes(b"corrupt\n")
        self.assertFalse(host.inspect(self.root, self.state(), "final.md")["ok"])
        result = self.review(revision=True)
        self.assertTrue(result["preflight"]["calc_ledger_stale"])
        self.assertIn("layer0_complex_unsupported_tables", result["escalation"]["triggers"])
        self.assertEqual(result["assignments"], [])

    def test_unit_review_does_not_approve_whole_report(self):
        self.create("local")
        workflow.status(self.ws, self.name, work={"unit_id": "meter", "question": "What was measured?"})
        unit = dict(path="readings.md", unit_id="meter", content="No heat reading was taken.",
                    kind="analysis", host_task="analyst", complete=True)
        self.assertTrue(workflow.save_records(self.ws, self.name, draft=unit)["ok"])
        runner = Responses()
        result = workflow.review(self.ws, self.name, ["source.md"], scope="meter", artifact=unit["path"],
                                 perspectives=["evidence"], domains=["metrology"], config=CONFIG, runner=runner)
        self.assertEqual(runner.steps(), [CORE[0], "domain-1", *AUDIT])
        self.assertTrue(result["unit_ready"])
        self.assertFalse(result["delivery_ready"])
        self.assertEqual(self.state()["unit_review_plans"]["meter"]["contract_version"], 4)
        self.assertFalse(self.finish())


def archive_bytes(path):
    """Only look up the pinned Git object, including its tree listings."""
    return subprocess.check_output(["git", "show", ARCHIVE + ":" + path], cwd=ROOT,
                                   env=dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0"))


def archived_hash(raw):
    return sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


class HistoricalTests(unittest.TestCase):
    """Replay the actual decision inputs in memory. No historical report is written."""

    def replay(self, report, options, judgments):
        receipt, defects = layers.preflight(report, None, options["artifact"])
        self.assertFalse(defects)
        packet = {"report": report}
        seed = dict(contract_version=4, scope=options.get("scope", "full_report"), artifact=options["artifact"],
                    perspectives=options.get("perspectives", host.DIMENSIONS), domains=options["domains"],
                    audit_requested=options.get("audit") is True, purpose="report_delivery")
        plan = host.layered_plan(ROOT, seed, packet, receipt)
        self.assertEqual(plan["escalation"]["layer"], 2)
        self.assertIn("explicit_domains_requested", plan["escalation"]["triggers"])
        if receipt["unsupported_count"] >= 3:
            self.assertIn("layer0_complex_unsupported_tables", plan["escalation"]["triggers"])
        reviewers = host.next_slots(plan, {})
        self.assertIn("domain-1", [s["slot_id"] for s in reviewers])
        self.assertTrue(all(s["role"] == "reviewer" for s in reviewers))
        # Even injecting a historical final approval cannot satisfy the missing audit.
        selected = {s["slot_id"]: {} for s in reviewers}
        selected["acceptance"] = {"result_data": {"result": "pass"}}
        self.assertEqual([s["role"] for s in host.next_slots(plan, selected)], ["auditor"])
        steps = host.assessment_steps(plan, selected)
        self.assertEqual([s.get("phase") for s in steps[-3:]], AUDIT)
        self.assertEqual({host.result_key(step) for step in steps} - selected.keys(), {"audit", "acceptance_blind"})
        # Replay the original findings against the production audit validator.
        # The test supplies decisions, never a fabricated historical signature.
        reviews = {f"historical-{i}": {"record": value} for i, value in enumerate(judgments)}
        request = dict(contract_version=4, role="auditor", phase="initial", input_version=plan["input_version"],
                       assignment=dict(packet, effective_requirements=[], prior_required_findings=[],
                                       sources={}, source_files={}), reviews=reviews)
        request["assignment_version"] = digest(request)
        issues = host.current_findings(reviews)
        sample = dict(location=options["artifact"], selection_reason="Replay recorded criticism",
                      result="clear", evidence="No additional defect injected.")
        audit = dict(input_version=request["input_version"], assignment_version=request["assignment_version"],
                     result="valid", report_verdict="needs_revision", basis="Recorded defects remain open.",
                     review_checks={key: dict(result="valid", basis="Original retained.") for key in reviews},
                     dispositions={key: dict(decision="confirmed_defect", reason=f["basis"], evidence=f["location"])
                                   for key, f in issues.items()},
                     critical_checks=[sample], sample_checks=[sample], open_issues=[])
        host.validate_result(audit, request)
        with self.assertRaisesRegex(ValueError, "Report readiness cannot pass"):
            host.validate_result(dict(audit, report_verdict="pass"), request)
        selected.pop("acceptance")
        selected["audit"] = {"result_data": dict(audit, review_checks={
            key: {"result": "valid"} for key in selected})}
        self.assertEqual(host.next_slots(plan, selected), [])
        self.assertNotIn("acceptance", selected)
        # Counterfactual control: even without the static signals, the signed
        # judgments themselves must trigger the dynamic gate.
        self.assertIn("layer1_defect_or_needs_revision", layers.dynamic_decision(judgments, None)["triggers"])
        return receipt["unsupported_count"]

    def test_all_major(self):
        folder = "evals/studies/2026-11-09-long-research/reports/"
        names = [p[:-1] for p in archive_bytes(folder).decode().splitlines()[2:] if p.endswith("/")]
        self.assertEqual(len(names), 15)
        # Locate the manuscript that was actually reviewed, never the corrected final.
        drafts = {
            "REQ-EV-01": ("draft-before-full-03.md", "full-before-maturity-volume"),
            "MB-FULL-REQ-01": ("first-draft.md", "full-first"),
            "SD-PA-01": ("report-v1.md", "full-before-author-revision"),
            "VSI-FULL-REQ-01": ("draft-v3.md", "full-first"),
            "AR-VSI-01": ("draft-v4.md", "full-before-runtime-revision"),
            "AIDD-U1-DOM-B-01": ("U1-rentosertib.md", "U1"),
        }
        counts, seen = Counter(), set()
        for name in names:
            path = folder + name + "/"
            receipt = json.loads(archive_bytes(path + "delivery/state/final_delivery.json"))
            raw = archive_bytes(path + "delivery/logs/review.jsonl")
            self.assertEqual(archived_hash(raw), receipt["artifacts"]["logs/review.jsonl"])
            for line in raw.splitlines():
                row = json.loads(line)
                for finding in row.get("findings", []):
                    if not isinstance(finding, dict) or finding.get("severity") != "major":
                        continue
                    key = finding["finding_id"]
                    self.assertNotIn(key, seen)
                    seen.add(key)
                    counts[name] += 1
                    draft, run = drafts[key]
                    original = archive_bytes(path + "analysis/" + draft)
                    self.assertEqual(archived_hash(original), row["artifact_sha256"])
                    prepared = json.loads(archive_bytes(path + "assignments/native-" + run + "-prepared.json"))
                    task, batch = prepared["request"], prepared["result"]
                    self.assertEqual(row["scope"], task.get("scope", "full_report"))
                    job, = [s for s in batch["assignments"] if s["slot_id"] == row["slot_id"]]
                    self.assertEqual(job["assignment_ref"], row["input"])
                    value = row["result_data"]
                    self.assertEqual(value["findings"], row["findings"])
                    self.assertEqual(row["input_version"], batch["input_version"])
                    self.assertEqual((row["contract_version"], row["status"], value["report_verdict"]),
                                     (2, "completed", "needs_revision"))
                    host.validate_result(value, dict(role="reviewer", contract_version=2,
                        dimensions=["domain" if row["slot_id"].startswith("domain-") else row["slot_id"]],
                        assignment_version=job["assignment_version"], input_version=batch["input_version"]))
                    count = self.replay(original.decode("utf-8-sig"), task, [value])
                    print("Major", name, key, row["scope"], "unsupported", count, "=> Layer 2, audit required")
        self.assertEqual(seen, set(drafts))
        self.assertEqual(counts, dict(ev_batteries_zh=1, model_benchmarks_en=1, personal_agents_zh=1,
                                      verifiable_self_improvement_en=2, ai_drug_discovery_en=1))
        print("PASS b88f513: 6/6 historical Major escalated (5 full, 1 unit), 6/6 false audit passes rejected")

    def test_gpai(self):
        base = "docs/case-study/v3-review/"
        index = json.loads(archive_bytes(base + "records.json"))
        receipt = json.loads(archive_bytes(base + "live/receipt.json"))
        self.assertEqual((receipt["status"], receipt["scope"]), ("pass", "global_final_delivery"))
        initial = archive_bytes(base + "reports/initial.md")
        self.assertEqual(archived_hash(initial), index["initial_artifact_sha256"])
        final = archived_hash(archive_bytes(base + "reports/final.md"))
        self.assertEqual(final, index["final_artifact_sha256"])
        self.assertEqual(final, receipt["artifacts"][receipt["artifact"]])
        values = {}
        for item in index["runs"]["live"]["responses"]:
            raw = archive_bytes(base + item["file"])
            self.assertEqual(sha256(raw).hexdigest(), item["public_sha256"])
            self.assertIn(item["original_sha256"], receipt["artifacts"].values())
            value = json.loads(raw)
            self.assertEqual(value["input_version"], item["input_version"])
            self.assertEqual(item["artifact_sha256"], final if item["role"] == "acceptance"
                             else index["initial_artifact_sha256"])
            values[item["slot"]] = value
        acceptance, audit = values.pop("acceptance"), values.pop("audit")
        self.assertEqual((audit["result"], audit["report_verdict"], acceptance["result"]),
                         ("valid", "needs_revision", "pass"))
        self.assertNotEqual(acceptance["input_version"], audit["input_version"])
        self.assertEqual(set(values), {*host.REVIEW_GROUPS, "domain-1"})
        self.assertEqual(set(audit["review_checks"]), set(values))
        self.assertEqual(sum(len(v["findings"]) for v in values.values()), 39)
        self.replay(initial.decode(), dict(domains=["domain-1"], artifact=receipt["artifact"]), list(values.values()))
        print("PASS GPAI: 4 original reviewers, 39 findings, Layer 2 required. Corrected final receipt verified.")


if __name__ == "__main__":
    unittest.main(verbosity=2)
