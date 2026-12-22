"""Compare the retained P4.1a copy oracle with delivery from in-memory candidates."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import check_contract_v4 as layered
import check_research_workflow as controls
from check_research_workflow import BRIEF, CONFIG, SyntheticRunner
from check_saved_contracts import fixtures, materialize, snapshot
import check_delivery as delivery
from check_delivery import (OPTIONAL_HASH_INPUTS, REQUIRED_HASH_INPUTS, evaluate_delivery,
                            inspect_jsonl, inspect_length_constraints, sha256_file)
from delivery_overlay import PUBLISH_ORDER, overlay_context
from test_controls import complete, offline
import host_review as host
from record_changes import input_digest
import research_workflow as workflow
from research_workflow import (append_row, checked_review_files, completion, content_review_summary,
                               require_current_artifact, rows_for)
import review_opinion
import standard_review
from task_lock import task_lock
import task_snapshot as snapshots
from task_storage import file_io_path, load, nonempty, raw_sha256, safe_path, save, save_text, task_root


# Independent test-only copy of 2b4c4e9 finish_recorded. Keep the physical
# candidate, file serializers and publication logic independent of OverlayView.
def copy_reference(workspace, task, message, artifact):
    root = task_root(workspace, task)
    progress = load(root, "state/progress.json")
    require_current_artifact(progress, artifact)
    if progress.get("review_plan", {}).get("purpose") != "report_delivery":
        raise ValueError("Report delivery needs report_delivery reviews. Evaluations end with their review result.")
    measure = progress.get("route") == "deep"
    length_checks, length_errors = inspect_length_constraints(root, artifact, measure_pending=measure)
    if length_errors:
        return {"completed": False, "errors": length_errors, "length_checks": length_checks}
    try:
        reviewed_files = checked_review_files(root, progress, artifact)
    except (ValueError, OSError, UnicodeError) as exc:
        return {"completed": False, "error": str(exc)}
    outcome = completion(root, progress, artifact)
    if not outcome["ok"]:
        return {"completed": False, "review_check": outcome}
    if not nonempty(message):
        raise ValueError("Provide the intended user-visible delivery message.")
    # Validate a temporary candidate; persistent state is never marked final on a failed check.
    candidate_parent = str(file_io_path(workspace))
    with tempfile.TemporaryDirectory(prefix="research-delivery-", dir=candidate_parent) as tmp, ExitStack() as locks:
        candidate = Path(tmp)/"task"
        # The reference copy acquires its own lock. Windows prohibits copying the held byte.
        shutil.copytree(root, candidate, symlinks=True, ignore=shutil.ignore_patterns(".research-toolkit.lock"))
        # The copy has different inodes. Validate it under its own independent lock.
        locks.enter_context(task_lock(candidate))
        requirement_name = "state/requirements.jsonl"
        requirement_hash = sha256_file(safe_path(candidate, requirement_name)) if measure else None
        measured_requirements = None
        measured = {row["requirement_id"]: row for row in length_checks if measure and row["bounds_met"]
                    and row["status"] in {"pending", "open", "in_progress"}}
        if measured:
            requirements, errors = inspect_jsonl(safe_path(candidate, requirement_name), "Requirement")
            if errors:
                return {"completed": False, "errors": errors}
            for row in requirements:
                check = measured.get(row.get("requirement_id", row.get("id")))
                if check is not None:
                    row.update(status="satisfied",
                               evidence=f"{artifact}: {check['actual']} {check['unit']} over whole_artifact.")
            measured_requirements = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in requirements)
            save_text(candidate, requirement_name, measured_requirements)
            length_checks, length_errors = inspect_length_constraints(candidate, artifact)
            if length_errors:
                return {"completed": False, "errors": length_errors, "length_checks": length_checks}
        try:
            checked_review_files(candidate, progress, artifact)
        except (ValueError, OSError, UnicodeError) as exc:
            return {"completed": False, "error": str(exc)}
        review_log_hash = sha256_file(safe_path(candidate, "logs/review.jsonl"))
        if progress["review_plan"].get("audit_required") is False and progress["review_plan"].get("contract_version") != 4:
            history = rows_for(candidate)
            attempts = {r.get("attempt_id"): r for r in history if r.get("record_type") == "model_review"}
            selected = {sid: attempts[aid] for sid, aid in outcome["selected_attempts"].items()}
            original_summary = content_review_summary(selected, [], progress["review_plan"]["artifact_sha256"])
            latest_global = next((r for r in reversed(history) if r.get("scope") == "global_final_delivery"), None)
            # Only reconcile this executor's own raw-review summary. Never clear an unrelated later blocker.
            if latest_global == original_summary:
                summary = content_review_summary(selected, history, progress["review_plan"]["artifact_sha256"])
                if summary != original_summary:
                    summary["basis"] = "Content reviews with evidenced no-change decisions; original verdicts retained."
                    append_row(candidate, summary)
        terminal = {**progress, "stage": "final", "status": "complete", "next_action": "Delivered.", "open_issues": []}
        save(candidate, "state/progress.json", terminal)
        save_text(candidate, "delivery_message.md", message)
        required = list(dict.fromkeys([artifact, *REQUIRED_HASH_INPUTS, *sorted(reviewed_files),
                                      *[p for p in OPTIONAL_HASH_INPUTS if safe_path(candidate, p).exists()]]))
        receipt = {"schema_version": 1, "status": "pass", "scope": "global_final_delivery",
                   **({"length_checks": length_checks} if length_checks else {}),
                   "artifact": artifact, "open_issues": [],
                   "accepted_limitations": progress.get("accepted_limitations", []),
                   "reviewer": progress["review_plan"].get("reviewer", "independent"),
                   "review_strength": progress["review_plan"].get("review_strength", "independent"),
                   "artifacts": {p: sha256_file(safe_path(candidate, p)) for p in required}}
        save(candidate, "state/final_delivery.json", receipt)
        result = evaluate_delivery(candidate, artifact=artifact)
        if not result["ok"]:
            return {"completed": False, "delivery_check": result}
        # Do not publish a candidate after concurrent changes to its inputs.
        for p in required:
            if p in {"state/progress.json", "delivery_message.md"}:
                continue
            expected = (review_log_hash if p == "logs/review.jsonl" else requirement_hash
                        if p == requirement_name and measured_requirements is not None else receipt["artifacts"][p])
            if sha256_file(safe_path(root, p)) != expected:
                return {"completed": False, "error": "Task inputs changed during delivery verification."}
        if load(root, "state/progress.json") != progress:
            return {"completed": False, "error": "Task state changed during delivery verification."}
        if receipt["artifacts"]["logs/review.jsonl"] != review_log_hash:
            # Transfer the candidate log verbatim, including any pre-existing CRLF lines.
            log = safe_path(candidate, "logs/review.jsonl").read_bytes().decode("utf-8")
            save_text(root, "logs/review.jsonl", log, newline="")
        if measured_requirements is not None:
            save_text(root, requirement_name, measured_requirements)
        # A replay of an already sealed delivery must not replace the original files.
        # Compare only after all candidate and concurrent-change checks have passed.
        if progress != terminal or not all(
                safe_path(root, name).is_file() and safe_path(root, name).read_bytes() == (candidate / name).read_bytes()
                for name in ("delivery_message.md", "state/final_delivery.json", "state/progress.json")):
            save_text(root, "delivery_message.md", message)
            save(root, "state/final_delivery.json", receipt)
            save(root, "state/progress.json", terminal)
    return {"completed": True, "artifact": str(safe_path(root, artifact)),
            "delivery_check": result, "message": message}



MESSAGE = "Delivered."
PROGRESS = "state/progress.json"
RECEIPT = "state/final_delivery.json"
REQUIREMENTS = "state/requirements.jsonl"
LOG = "logs/review.jsonl"


def stamps(root):
    return {p.relative_to(root).as_posix(): (p.stat().st_ino, p.stat().st_mtime_ns)
            for p in root.rglob("*") if p.is_file()}


def run_finish(root, *, legacy=False, message=MESSAGE):
    if legacy:
        with task_lock(root):
            return workflow.finish_recorded(root.parent, root.name, message, "final.md")
    return workflow.finish(root.parent, root.name, message)


def opinion(root):
    return workflow.review(root.parent, root.name, [], purpose="review_only",
                           host_result={"slot_id": "review-only", "host_task": "independent",
                                        "response_path": "reply.json", "execution_path": "capture.json"})


def ready(root, *, contract=3, audit=None, length=False, unresolved=False, crlf=False):
    workflow.start(root.parent, root.name, BRIEF, route="deep", review_contract=contract)
    evidence = b"Twelve shipments. Revenue unknown."
    (root / "source.md").write_bytes(evidence + (b"\r\n" if crlf else b"\n"))
    source = dict(title="Log", url="https://example.org/log", source_type="primary",
                  read_scope="full_text", read_evidence="source.md")
    claim = dict(claim="Twelve shipments", claim_type="verified_fact", supporting_sources=["S1"])
    draft = dict(main=True, path="final.md", content="Twelve shipments.\nRevenue unknown.\n",
                 complete=True, host_task="writer")
    extra = {}
    if length or unresolved:
        item = dict(requirement_id="R1", summary="Keep the whole report brief.", status="pending")
        if length:
            item["length_constraint"] = dict(unit="whitespace_words", scope="whole_artifact", max=50)
        extra["requirements"] = [item]
    saved = workflow.save_records(root.parent, root.name, sources=[source], claims=[claim], draft=draft, **extra)
    if not saved["ok"]:
        raise ValueError(saved)
    if crlf:
        (root / "final.md").write_bytes(b"Twelve shipments.\r\nRevenue unknown.\r\n")
    if contract == 4:
        result = workflow.review(root.parent, root.name, [], config=CONFIG, runner=layered.Responses(), audit=audit)
        if not result["delivery_ready"]:
            raise ValueError(result["open_issues"])
    else:
        complete(root, workflow.review(root.parent, root.name, [], include_assignment=True))


def ready_opinion(root, *, ingest=True):
    workflow.start(root.parent, root.name, BRIEF, route="review_only")
    (root / "final.md").write_bytes(b"Twelve shipments.\r\n")
    pending = workflow.review(root.parent, root.name, [], purpose="review_only", include_assignment=True)
    job = pending["assignments"][0]
    request = host.expand_assignment(pending, job)
    version = request["assignment_version"]
    save(root, "reply.json", dict(input_version=request["input_version"], assignment_version=version,
                                  report_verdict="needs_revision", opinion="Check the source.\r\n"))
    save(root, "capture.json", dict(host_task="independent", status="completed", assignment_version=version))
    if not ingest:
        return
    # Begin the crash sweep after ingestion, with the original signed judgment retained.
    progress = load(root, PROGRESS)
    with task_lock(root):
        host.accept_result(root, progress, progress["review_plan"], review_opinion.SLOT, request,
                           job["assignment_ref"], dict(slot_id="review-only", host_task="independent",
                           response_path="reply.json", execution_path="capture.json"), {})


class EquivalenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        offline()
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.base = Path(temp.name).resolve()
        cases = fixtures()
        for name, item in (("contract2", ("v2.5.8", "full", "acceptance")),
                           ("standard", ("v3.4.0", "standard", "reviewer"))):
            root = cls.base / name
            materialize(root, cases[item])
            complete(root, workflow.review(cls.base, name, [], include_assignment=True))
        ready(cls.base / "deep")
        ready(cls.base / "length", length=True)
        ready(cls.base / "unresolved", unresolved=True)
        ready(cls.base / "crlf", crlf=True)
        ready(cls.base / "layer1", contract=4, audit=False)
        ready(cls.base / "layer2", contract=4, audit=True)
        ready_opinion(cls.base / "opinion")
        # Reuse the existing historical workflow control and its genuine disposition.
        legacy = controls.WorkflowTests()
        cls.addClassCleanup(legacy.doCleanups)
        legacy.setUp()
        legacy.review(SyntheticRunner(negative=True), config={"reviewers": CONFIG["reviewers"]})
        append_row(legacy.root, legacy.no_change_record())
        shutil.copytree(legacy.root, cls.base / "summary")
        legacy.doCleanups()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = file_io_path(temp.name)

    def clone(self, case, label):
        return shutil.copytree(self.base / case, self.work / label / "case")

    def compare(self, case, *, edit=None, drift=None, succeed=True, message=MESSAGE):
        results = []
        for oracle in (True, False):
            root = self.clone(case, f"{case}-{len(list(self.work.iterdir()))}")
            if edit:
                edit(root)
            before, original_stamps = snapshot(root), stamps(root)

            def evaluate(*args, **kwargs):
                nonlocal before, original_stamps
                self.assertEqual(snapshot(root), before)
                self.assertEqual(stamps(root), original_stamps)
                result = delivery.evaluate_delivery(*args, **kwargs)
                if drift:
                    self.assertTrue(result["ok"], result["findings"])
                    # An external writer must see the original disk state, never our candidate.
                    with ThreadPoolExecutor(1) as worker:
                        worker.submit(drift, root).result()
                    before, original_stamps = snapshot(root), stamps(root)
                return result

            def run():
                if oracle:
                    with task_lock(root):
                        reference = copy_reference(root.parent, root.name, message, "final.md")
                        if reference["completed"] and case != "summary":
                            reference.update(delivery_handoff="verbatim",
                                             delivery_message=(root / "delivery_message.md").read_bytes().decode("utf-8"))
                        return reference
                return run_finish(root, legacy=case == "summary", message=message)

            module = sys.modules[__name__] if oracle else workflow
            with patch.object(module, "evaluate_delivery", side_effect=evaluate) as checking, ExitStack() as guards:
                if not oracle:
                    guards.enter_context(patch("shutil.copytree", side_effect=AssertionError("directory copy")))
                    guards.enter_context(patch("tempfile.TemporaryDirectory", side_effect=AssertionError("temp tree")))
                result = run()
                if drift:
                    checking.assert_called_once()
            self.assertIs(result["completed"], succeed, result)
            final = snapshot(root)
            if succeed:
                self.assertTrue(result["delivery_check"]["ok"])
                self.assertTrue(evaluate_delivery(root, require_complete=True)["ok"])
                for name, data in before.items():
                    if name not in PUBLISH_ORDER:
                        self.assertEqual(final[name], data, name)
                sealed = stamps(root)
                self.assertEqual(run(), result)
                self.assertEqual(stamps(root), sealed)
                self.assertEqual(snapshot(root), final)
            else:
                self.assertEqual(final, before)
                self.assertEqual(stamps(root), original_stamps)
                self.assertFalse(evaluate_delivery(root, require_complete=True)["ok"])
            # Only the absolute workspace prefix differs across the two independent copies.
            rendered = json.dumps(result, ensure_ascii=False, sort_keys=True)
            for prefix in (repr(str(root))[1:-1], str(root)):
                rendered = rendered.replace(json.dumps(prefix)[1:-1], "$TASK")
            results.append((rendered, final))
        self.assertEqual(results[0], results[1])
        print(f"Equivalent {case}: completed={succeed}, {len(results[0][1])} files compared")
        return json.loads(results[0][0]), results[0][1]

    def test_contracts_and_replay(self):
        for case, version in (("contract2", 2), ("deep", 3), ("layer1", 4), ("layer2", 4),
                              ("length", 3), ("crlf", 3), ("summary", 1)):
            with self.subTest(case=case):
                result, files = self.compare(case, message="Delivered.\r\n" if case == "crlf" else MESSAGE)
                state = json.loads(files[PROGRESS])
                plan = state["review_plan"]
                self.assertEqual(plan.get("contract_version", 1), version)
                if version == 4:
                    self.assertEqual(plan["escalation"]["layer"], int(case[-1]))
                if case == "length":
                    self.assertEqual(json.loads(files[REQUIREMENTS])["status"], "satisfied")
                    self.assertTrue(result["delivery_check"]["length_checks"][0]["bounds_met"])
                if case == "summary":
                    self.assertIn(b"evidenced no-change decisions", files[LOG])
                if case == "crlf":
                    self.assertIn(b"\r\n", files["source.md"])

    def test_refusals_and_drift(self):
        result, _ = self.compare("unresolved", succeed=False)
        self.assertIn("unresolved_required_corrections", result["delivery_check"]["flags"])
        self.compare("deep", edit=lambda root: (root / "source.md").unlink(), succeed=False)
        self.compare("deep", edit=lambda root: (root / "source.md").write_bytes(b"Changed."), succeed=False)
        self.compare("deep", drift=lambda root: (root / "source.md").write_bytes(b"Concurrent."), succeed=False)
        self.compare("deep", drift=lambda root: append_row(root, {"status": "pending"}), succeed=False)
        self.compare("length", drift=lambda root: (root / REQUIREMENTS).write_bytes(b"{}\n"), succeed=False)
        self.compare("deep", drift=lambda root: save(root, PROGRESS, dict(load(root, PROGRESS), note="drift")),
                     succeed=False)

    def test_all_commit_points(self):
        core = ["delivery_message.md", RECEIPT, PROGRESS]
        standard = load(self.base / "standard", PROGRESS)["review_plan"]
        archive = standard_review.receipt_path(standard)
        archived = host.run_prefix(standard["input_version"]) + "/delivery-message.md"
        plan = load(self.base / "opinion", PROGRESS)["review_plan"]
        order = {"deep": core, "length": [REQUIREMENTS, *core], "summary": [LOG, *core],
                 "standard": [archived, archive, *core],
                 "opinion": [review_opinion.opinion_path(plan), review_opinion.receipt_path(plan), PROGRESS]}
        for case, steps in order.items():
            def publish(root):
                return opinion(root) if case == "opinion" else run_finish(root, legacy=case == "summary")

            clean = self.clone(case, case + "-clean")
            self.assertTrue(publish(clean)["completed"])
            expected = snapshot(clean)
            for i, name in enumerate(steps):
                with self.subTest(case=case, interrupt=name):
                    root = self.clone(case, f"{case}-{i}")
                    # A prior version's archived receipt must survive every interruption.
                    save(root, "reviews/plans/previous-receipt.json", {"status": "pass", "artifact": "previous.md"})
                    before = snapshot(root)
                    original = os.replace
                    attempted = []

                    def crash(src, dst):
                        attempted.append(Path(dst).relative_to(root).as_posix())
                        if len(attempted) == i + 1:
                            raise OSError("simulated crash")
                        original(src, dst)

                    with patch("os.replace", side_effect=crash), self.assertRaisesRegex(OSError, "simulated crash"):
                        publish(root)
                    self.assertEqual(attempted, steps[:i+1])
                    partial = {**before, **{p: expected[p] for p in steps[:i]}}
                    self.assertEqual(snapshot(root), partial)
                    progress = load(root, PROGRESS)
                    if case == "standard":
                        self.assertFalse(standard_review.delivery_check(root, progress, "final.md")["ok"])
                    elif case == "opinion":
                        self.assertFalse(review_opinion.delivery_check(root, progress)["ok"])
                    cli = subprocess.run([sys.executable, str(Path(delivery.__file__)), str(root),
                                          "--require-complete", "--json"], capture_output=True)
                    self.assertEqual(cli.returncode, 1, cli.stderr)
                    rejection = json.loads(cli.stdout)
                    self.assertFalse(rejection["ok"] or rejection["terminal_state"])
                    self.assertIn("incomplete_task", rejection["flags"])
                    retained = stamps(root)
                    recovered = publish(root)
                    self.assertTrue(recovered["completed"] and recovered["delivery_check"]["ok"], recovered)
                    self.assertTrue(evaluate_delivery(root, require_complete=True)["ok"])
                    self.assertEqual(snapshot(root), {**before, **expected})
                    sealed = stamps(root)
                    for key in steps[:i]:
                        if key.startswith("reviews/"):
                            self.assertEqual(sealed[key], retained[key])
                    self.assertTrue(publish(root)["completed"])
                    self.assertEqual(stamps(root), sealed)
                    self.assertEqual(snapshot(root), {**before, **expected})
                    print(f"Recovered {case} before {name}, no false completion")

    def test_first_opinion_submission_log_interruption(self):
        root = self.work / "first"
        ready_opinion(root, ingest=False)
        before = snapshot(root)
        with patch("os.replace", side_effect=OSError("simulated crash")) as replace:
            with self.assertRaisesRegex(OSError, "simulated crash"):
                opinion(root)
        self.assertEqual(replace.call_count, 1)
        self.assertEqual(replace.call_args.args[1], root / LOG)
        partial = snapshot(root)
        self.assertEqual({name: partial[name] for name in before}, before)
        captures = set(partial) - set(before)
        self.assertEqual(sorted(Path(p).name for p in captures), ["execution.json", "response.txt"])
        self.assertFalse(review_opinion.delivery_check(root, load(root, PROGRESS))["ok"])
        self.assertFalse(evaluate_delivery(root, require_complete=True)["ok"])
        result = opinion(root)
        self.assertTrue(result["completed"] and result["delivery_check"]["ok"])
        self.assertTrue(evaluate_delivery(root, require_complete=True)["ok"])
        self.assertEqual(len([row for row in rows_for(root) if row.get("status") == "completed"]), 1)
        for name, data in partial.items():
            if name not in (LOG, PROGRESS):
                self.assertEqual((root / name).read_bytes(), data, name)
        print("Recovered initial opinion submission before review log, 1 accepted judgment")

    def test_archive_conflicts_and_opinion_identity(self):
        root = self.clone("standard", "conflict")
        plan = load(root, PROGRESS)["review_plan"]
        original = host.run_prefix(plan["input_version"]) + "/delivery-message.md"
        save_text(root, original, "Other message.")
        before = snapshot(root), stamps(root)
        with self.assertRaisesRegex(ValueError, "sealed"):
            run_finish(root)
        self.assertEqual((snapshot(root), stamps(root)), before)
        root = self.clone("opinion", "changed")
        for name in ("capture.json", "reply.json"):
            data = (root / name).read_bytes()
            (root / name).write_bytes(data + b" ")
            before = snapshot(root), stamps(root)
            with self.assertRaisesRegex(ValueError, "cannot be replaced"):
                opinion(root)
            self.assertEqual((snapshot(root), stamps(root)), before)
            (root / name).write_bytes(data)
        self.assertTrue(opinion(root)["completed"])
        path = root / review_opinion.opinion_path(load(root, PROGRESS)["review_plan"])
        path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
        self.assertFalse(review_opinion.delivery_check(root, load(root, PROGRESS))["ok"])
        with self.assertRaisesRegex(ValueError, "opinion changed"):
            opinion(root)

    def test_overlay_is_private_and_hashes_exact_bytes(self):
        root = self.clone("deep", "scope")
        state = root / PROGRESS
        message = root / "delivery_message.md"
        disk = snapshot(root), stamps(root)
        with task_lock(root), ThreadPoolExecutor(1) as thread:
            base = snapshots.current_snapshot(root)
            before = load(root, PROGRESS), raw_sha256(state), sha256_file(state)
            bound = input_digest(root, "record:requirements:effective")
            source = root / "source.md"
            original = sha256_file(source)
            with self.assertRaisesRegex(RuntimeError, "abort"):
                with overlay_context(root, {PROGRESS: b'{"stage":"final"}\r\n',
                                            REQUIREMENTS: b'{"id":"R1","summary":"Check."}\r\n',
                                            "delivery_message.md": b"Done\r\n"}) as view:
                    self.assertTrue(snapshots.exists(message) and snapshots.is_file(message))
                    self.assertEqual(snapshots.read_bytes(message), b"Done\r\n")
                    self.assertEqual(delivery.read_text(message), "Done\n")
                    self.assertEqual(load(root, PROGRESS), {"stage": "final"})
                    with self.assertRaisesRegex(ValueError, "read-only"):
                        save(root, PROGRESS, {})
                    self.assertNotEqual(input_digest(root, "record:requirements:effective"), bound)
                    for name, data in view.pending().items():
                        self.assertEqual(raw_sha256(root / name), hashlib.sha256(data).hexdigest())
                        self.assertEqual(sha256_file(root / name), hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest())
                    self.assertEqual(thread.submit(load, root, PROGRESS).result(), before[0])
                    self.assertFalse(thread.submit(snapshots.exists, message).result())
                    with patch.object(delivery, "_sha256_file", side_effect=AssertionError("lost base cache")):
                        self.assertEqual(sha256_file(source), original)
                    view.stage("delivery_message.md", b"")
                    self.assertEqual(snapshots.read_bytes(message), b"")
                    self.assertEqual(raw_sha256(message), hashlib.sha256(b"").hexdigest())
                    raise RuntimeError("abort")
            self.assertFalse(view.pending())
            self.assertIs(snapshots.current_snapshot(root), base)
            self.assertEqual((load(root, PROGRESS), raw_sha256(state), sha256_file(state)), before)
            self.assertEqual(input_digest(root, "record:requirements:effective"), bound)
            self.assertFalse(snapshots.exists(message))
        self.assertEqual((snapshot(root), stamps(root)), disk)
        for name in ("source.md", "../escape", "/absolute", "state/../source.md", "state\\progress.json"):
            with self.assertRaises(ValueError), overlay_context(root, {name: b"x"}):
                self.fail("invalid staging path")
            self.assertIsNone(snapshots.current_snapshot())

    def test_output_alias_and_raw_drift(self):
        missing = self.clone("deep", "missing")
        (missing / REQUIREMENTS).unlink()
        before = snapshot(missing), stamps(missing)
        self.assertFalse(run_finish(missing)["completed"])
        self.assertEqual((snapshot(missing), stamps(missing)), before)
        root = self.clone("length", "linked")
        if os.name != "nt":
            (root / "delivery_message.md").symlink_to(root / "source.md")
            before = snapshot(root), stamps(root)
            self.assertFalse(run_finish(root)["completed"])
            self.assertEqual((snapshot(root), stamps(root)), before)
            (root / "delivery_message.md").unlink()

        def mutate(*args, **kwargs):
            result = delivery.evaluate_delivery(*args, **kwargs)
            original = root / "source.md"
            original.write_bytes(original.read_bytes().replace(b"\n", b"\r\n"))
            return result
        with patch.object(workflow, "evaluate_delivery", side_effect=mutate):
            self.assertFalse(run_finish(root)["completed"])
        self.assertFalse((root / RECEIPT).exists())
        self.assertEqual(load(root, PROGRESS)["status"], "in_progress")


if __name__ == "__main__":
    unittest.main(verbosity=2)
