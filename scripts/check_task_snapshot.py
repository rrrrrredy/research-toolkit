"""Offline differential controls for lock-local reuse, invalidation and sealing."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import calc_ledger
import check_delivery as delivery
from check_research_workflow import BRIEF
from test_controls import complete, offline
import host_review as host
import record_changes as changes
import research_workflow as workflow
from run_observation import record_event
from task_lock import task_lock
from task_snapshot import _fingerprint, current_snapshot, invalidate_path
import task_storage as storage


def outcome(call):
    try:
        return call()
    except (OSError, ValueError) as exc:
        return type(exc), str(exc)


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        offline()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.workspace = storage.file_io_path(tmp.name)
        self.root = self.workspace / "case"
        self.root.mkdir()

    def test_budget_refunds_and_uncached_fallback(self):
        from task_snapshot import read_bytes, read_text
        from delivery_overlay import overlay_context
        large, small = self.root / "large", self.root / "small"
        large.write_bytes(b"x"*500000)
        small.write_bytes(b"y"*80)
        with task_lock(self.root):
            snap = current_snapshot()
            snap._byte_budget = 100
            self.assertEqual(len(read_bytes(large)), 500000)
            self.assertEqual(len(read_text(large)), 500000)
            self.assertFalse(snap._files.get(large))
            for _ in range(9):
                with overlay_context(self.root, {}):
                    self.assertEqual(read_text(small), "y"*80)
                self.assertEqual(snap._byte_budget, 20)
                snap.invalidate(small)
                self.assertEqual(snap._byte_budget, 100)
            self.assertEqual(read_bytes(small), b"y"*80)
            small.write_bytes(b"z"*95)
            self.assertEqual(read_bytes(small), b"z"*95)
            self.assertEqual(snap._byte_budget, 5)
            snap.invalidate()
            self.assertEqual(snap._byte_budget, 100)
            with patch.object(Path, "read_bytes", return_value=b"g"*5000):
                self.assertEqual(len(read_bytes(small)), 5000)
            self.assertEqual(snap._byte_budget, 100)
            self.assertFalse(snap._files.get(small))

    def test_symlink_fingerprint(self):
        target = self.root / "source"
        target.write_bytes(b"content")
        link = self.root / "alias"
        try:
            link.symlink_to(target)
        except OSError as exc:
            if os.name != "nt":
                raise
            self.skipTest(str(exc))
        self.assertEqual(_fingerprint(link), _fingerprint(target))
        direct = _fingerprint(link, follow=False)
        self.assertIsNotNone(direct)
        self.assertNotEqual(direct, _fingerprint(target))
        target.unlink()
        self.assertIsNone(_fingerprint(link))
        self.assertEqual(_fingerprint(link, follow=False), direct)

    def hashes(self, path):
        data = path.read_bytes()
        canonical = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        self.assertEqual(delivery.sha256_file(path), hashlib.sha256(canonical).hexdigest())
        self.assertEqual(storage.raw_sha256(path), hashlib.sha256(data).hexdigest())

    def test_hash_spaces_and_manual_eviction(self):
        for suffix in (".md", ".csv", ".json", ".bin"):
            path = self.root / ("input" + suffix)
            path.write_bytes(b'{"value":42}\r\n')
            expected = delivery.sha256_file(path), storage.raw_sha256(path)
            self.assertEqual(expected[0] == expected[1], suffix == ".bin")
            with task_lock(self.root), patch.object(delivery, "_sha256_file", wraps=delivery._sha256_file) as lf, \
                    patch.object(storage, "_raw_sha256", wraps=storage._raw_sha256) as raw:
                if suffix == ".csv":
                    storage.raw_sha256(path)
                for i in range(1, 4):
                    for _ in range(2):
                        self.assertEqual((delivery.sha256_file(path), storage.raw_sha256(path)), expected)
                    self.assertEqual((lf.call_count, raw.call_count), (i, i))
                    invalidate_path(self.root, path.name if i == 1 else None)

    def test_single_stream_and_independent_publication(self):
        from delivery_overlay import original_hashes
        from task_snapshot import read_bytes, read_text
        path = self.root / "large.md"
        data = b"a" * (1024 * 1024 - 1) + b"\r\nb\rc\n\r"
        canonical = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        path.write_bytes(data)
        original = Path.open
        opened = []

        def count(file, *args, **kwargs):
            if file == path:
                opened.append(file)
            return original(file, *args, **kwargs)

        for first in (read_bytes, read_text, storage.raw_sha256, delivery.sha256_file):
            with task_lock(self.root), patch.object(Path, "open", count):
                opened.clear()
                first(path)
                self.assertEqual(storage.raw_sha256(path), hashlib.sha256(data).hexdigest())
                self.assertEqual(delivery.sha256_file(path), hashlib.sha256(canonical).hexdigest())
                self.assertEqual(read_bytes(path), data)
                self.assertEqual(read_text(path), canonical.decode())
                self.assertEqual(len(opened), 1)
        with task_lock(self.root), patch.object(Path, "open", count):
            current_snapshot()._byte_budget = 0
            opened.clear()
            self.assertEqual(delivery.sha256_file(path), hashlib.sha256(canonical).hexdigest())
            self.assertEqual(storage.raw_sha256(path), hashlib.sha256(data).hexdigest())
            self.assertEqual(len(opened), 1)
        with task_lock(self.root), patch("task_snapshot._fingerprint", return_value=(1, 2, 3, 4, 5)):
            before = original_hashes(self.root, [path.name])
            self.assertEqual(storage.raw_sha256(path), before[path.name])
            changed = data.replace(b"\rc", b"\nc")
            self.assertNotEqual(changed, data)
            self.assertEqual(changed.replace(b"\r\n", b"\n").replace(b"\r", b"\n"), canonical)
            path.write_bytes(changed)
            self.assertNotEqual(original_hashes(self.root, before), before)

    def test_scope_archive_thread_and_exception(self):
        root = self.root
        path = root / "x.json"
        path.write_bytes(b'{"n":1}')
        other = self.workspace / "other"
        other.mkdir()

        def reader():
            self.assertIsNone(current_snapshot())
            with task_lock(root, read_only=True):
                return current_snapshot(root)

        for archive in (True, False):
            with self.assertRaisesRegex(RuntimeError, "abort"):
                with task_lock(root, read_only=archive):
                    first = current_snapshot(root)
                    with task_lock(other, read_only=True):
                        self.assertIsNot(first, current_snapshot(other))
                        with task_lock(root, read_only=True):
                            self.assertIs(first, current_snapshot())
                    self.hashes(path)
                    self.assertTrue(first.raw_sha256)
                    raise RuntimeError("abort")
            self.assertIsNone(current_snapshot())
            self.assertFalse(first.raw_sha256 or first.lf_sha256)
            self.assertEqual((root / ".research-toolkit.lock").exists(), not archive)
            path.write_bytes(b'{"n":2}')
            with task_lock(root, read_only=True), ThreadPoolExecutor(1) as pool:
                self.assertIsNot(first, current_snapshot(root))
                self.assertIsNot(current_snapshot(root), pool.submit(reader).result())
                self.assertEqual(storage.load(root, path.name), {"n": 2})
                self.hashes(path)
            path.write_bytes(b'{"n":1}')
            self.assertEqual(storage.load(root, path.name), {"n": 1})

    def test_writes_even_when_all_stat_fields_look_identical(self):
        root = self.root
        name = "state/progress.json"
        log = root / "logs/review.jsonl"
        events = root / "logs/activity.jsonl"
        ledger = root / calc_ledger.LEDGER
        with task_lock(root), patch("task_snapshot._fingerprint", return_value=(1, 2, 3, 4, 5)):
            for n in (1, 2, 3):
                if n == 2:
                    storage.save_text(root, name, '{"brief":{"n":2}}\r\n', newline="")
                else:
                    storage.save(root, name, {"brief": {"n": n}})
                self.hashes(root / name)
                self.assertEqual(changes.input_digest(root, name), delivery.sha256_file(root / name))
                storage.load(root, name)["brief"].clear()
                self.assertEqual(storage.load(root, name), {"brief": {"n": n}})
                workflow.append_row(root, {"nested": [n]})
                record_event(root, {"index": n})
                calc_ledger.record_calculation(root, dict(mode="expr", query=str(n), result={"ok": True}))
                for path in (log, events, ledger):
                    self.hashes(path)
                    rows, errors = delivery.inspect_jsonl(path, "Records")
                    self.assertEqual((len(rows), errors), (n, []))
                workflow.rows_for(root)[0]["nested"].clear()
                self.assertEqual(workflow.rows_for(root)[0]["nested"], [1])
            self.assertEqual(calc_ledger.verify_calc_ledger(root)["fresh"], 3)

    def test_parse_once_per_lock_and_never_memoize_bad_records(self):
        root = self.root
        storage.save(root, "x.json", {"row": [1]})
        with patch.object(storage, "_load", wraps=storage._load) as load, \
                patch.object(delivery, "_parse_csv", wraps=delivery._parse_csv) as csv, \
                patch.object(delivery, "_parse_jsonl", wraps=delivery._parse_jsonl) as lines:
            def read():
                storage.load(root, "x.json")["row"].clear()
                delivery.inspect_csv_text("id\n1\n", "sheet")[0].clear()
                delivery.inspect_jsonl_text('{"list":[1]}', "log")[0].clear()

            read()
            read()
            self.assertEqual((load.call_count, csv.call_count, lines.call_count), (2, 2, 2))
            with task_lock(root):
                read()
                read()
                self.assertEqual((load.call_count, csv.call_count, lines.call_count), (3, 3, 3))
                for _ in range(2):
                    self.assertTrue(delivery.inspect_csv_text("id\n1,2\n", "sheet")[1])
                    self.assertTrue(delivery.inspect_jsonl_text("invalid", "log")[1])
                self.assertEqual((csv.call_count, lines.call_count), (5, 5))

    def test_registry_reuse_and_replacements(self):
        root = self.root
        name, identity = changes.REGISTRIES["sources"]
        path = root / name
        path.parent.mkdir()
        path.write_bytes(b"source_id,title\r\nS1,one\r\n")
        ref = "record:sources:S1"

        def check(title):
            self.hashes(path)
            expected = {"source_id": "S1", "title": title}
            rows = workflow.registry_rows(root, name, (identity,))
            self.assertEqual(rows, [expected])
            rows[0].clear()
            indexed = changes.rows_from(path.read_bytes(), "sources")
            self.assertEqual(indexed, {"S1": expected})
            indexed["S1"].clear()
            self.assertEqual(changes.input_digest(root, ref), storage.digest(expected))

        with task_lock(root), patch.object(changes, "_input_digest", wraps=changes._input_digest) as count:
            check("one")
            check("one")
            self.assertEqual(count.call_count, 1)
            old = path.stat()
            tmp = root / "next"
            tmp.write_bytes(path.read_bytes().replace(b"one", b"two"))
            os.utime(tmp, ns=(old.st_atime_ns, old.st_mtime_ns))
            os.replace(tmp, path)
            check("two")
            path.write_bytes(path.read_bytes().replace(b"two", b"six"))
            os.utime(path, ns=(old.st_atime_ns, old.st_mtime_ns + 2_000_000_000))
            check("six")
            self.assertEqual(count.call_count, 3)
            path.unlink()
            with self.assertRaises(ValueError):
                changes.input_digest(root, ref)

    def test_batch_replace_and_rollback(self):
        root = self.root
        workflow.start(self.workspace, "case", BRIEF, route="deep")
        name = "data/source_registry.csv"
        source = dict(title="Log", url="https://example.org/log", source_type="primary", source_id="S1")
        with task_lock(root), patch("task_snapshot._fingerprint", return_value=(1, 2, 3, 4, 5)):
            for title in ("Log", "New"):
                saved = workflow.save_records(self.workspace, "case", sources=[dict(source, title=title)])
                self.assertTrue(saved["ok"], saved)
                self.hashes(root / name)
                self.assertEqual(workflow.registry_rows(root, name, ("source_id",))[0]["title"], title)
                version = changes.input_digest(root, "record:sources:S1")
            replace = os.replace

            def fail_second(src, dst):
                if dst == root / "data/claims_registry.csv":
                    self.assertNotEqual(changes.input_digest(root, "record:sources:S1"), version)
                    raise OSError("injected failure")
                return replace(src, dst)

            claim = dict(claim="Twelve shipments", claim_type="verified_fact", supporting_sources=["S1"])
            with patch("research_records.os.replace", side_effect=fail_second):
                result = workflow.save_records(self.workspace, "case", sources=[source], claims=[claim])
            self.assertFalse(result["ok"])
            self.assertIn("injected failure", str(result["errors"]))
            self.hashes(root / name)
            self.assertEqual(changes.input_digest(root, "record:sources:S1"), version)

    def test_malformed_data_and_stricter_validation_are_not_cached_as_success(self):
        root = self.root
        name = "data/source_registry.csv"
        for filename, good, bad, check in (
            (name, "source_id,title\nS1,one\n", "source_id,title\nS1,one\nS1,two\n",
             lambda: changes.input_digest(root, "record:sources:S1")),
            ("logs/review.jsonl", '{"x":1}\n', '{"x":1}\nbroken\n', lambda: workflow.rows_for(root)),
            ("state/progress.json", '{"brief":{}}', '{"brief":[]}', lambda: storage.load(root, "state/progress.json")),
            ("state/other.json", '{"ok":true}', '{"ok":', lambda: storage.load(root, "state/other.json")),
        ):
            storage.save_text(root, filename, bad)
            failure = outcome(check)
            self.assertIs(failure[0], ValueError)
            storage.save_text(root, filename, good)
            expected = check()
            with task_lock(root):
                self.assertEqual(check(), expected)
                (root / filename).write_bytes(bad.encode())
                self.assertEqual(outcome(check), failure)
                self.assertEqual(outcome(check), failure)
                storage.save_text(root, filename, good)
                self.assertEqual(check(), expected)
        with task_lock(root):
            text = "source_id,title\nS1,one\nS1,two\n"
            self.assertFalse(delivery.inspect_csv_text(text, name)[1])
            self.assertTrue(delivery.inspect_csv_text(text, name, ("extra",), "source_id")[1])

    def reviewed(self, opinion=False):
        root = self.root
        workflow.start(self.workspace, root.name, BRIEF, route="review_only" if opinion else "deep")
        options = {}
        if opinion:
            (root / "final.md").write_bytes(b"Twelve shipments.\r\n")
            options["purpose"] = "review_only"
        else:
            (root / "source.md").write_bytes(b"Twelve shipments.\n")
            source = dict(title="Log", url="https://example.org/log", source_type="primary",
                          read_scope="full_text", read_evidence="source.md")
            claim = dict(claim="Twelve shipments", claim_type="verified_fact", supporting_sources=["S1"])
            draft = dict(main=True, path="final.md", content="Twelve shipments.\n", complete=True, host_task="writer")
            saved = workflow.save_records(self.workspace, root.name, sources=[source], claims=[claim], draft=draft)
            self.assertTrue(saved["ok"], saved)
        pending = workflow.review(self.workspace, root.name, [], include_assignment=True, **options)
        complete(root, pending, **options)
        self.assertTrue(workflow.finish(self.workspace, root.name, "Delivered.")["completed"])
        return storage.load(root, "state/progress.json")["review_plan"]

    def test_selection_check_reuse_and_invalidation(self):
        root, plan = self.root, self.reviewed()
        selected = host.selected_results(root, plan)
        files = host.checked_files(root, plan)
        with task_lock(root), patch.object(host, "_selected_results", wraps=host._selected_results) as select, \
                patch.object(host, "_checked_files", wraps=host._checked_files) as check:
            def verify(n):
                host.selected_results(root, plan)["audit"]["input"].clear()
                host.checked_files(root, plan).clear()
                self.assertEqual(host.selected_results(root, plan), selected)
                self.assertEqual(host.checked_files(root, plan), files)
                self.assertEqual((select.call_count, check.call_count), (n, n))

            verify(1)
            workflow.append_row(root, {"status": "pending"})
            verify(2)
            state = root / "state/progress.json"
            state.write_bytes(state.read_bytes() + b" ")
            verify(3)
            invalidate_path(root, "source.md")
            verify(4)
            for n, name in enumerate(("source.md", "state/requirements.jsonl",
                                      selected["audit"]["execution"]["path"],
                                      selected["audit"]["response"]["path"]), 5):
                path = root / name
                stamp = path.stat()
                os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 2_000_000_000))
                verify(n)
            with self.assertRaises(ValueError):
                host.selected_results(root, dict(plan, instructions={}))

    def tamper(self, plan, name, alter, *, drops_audit=False):
        root = self.root
        path = root / name
        good = path.read_bytes()

        def inspect():
            return (outcome(lambda: host.selected_results(root, plan)),
                    outcome(lambda: host.checked_files(root, plan)),
                    delivery.evaluate_delivery(root, require_complete=True))

        expected = inspect()
        self.assertTrue(expected[-1]["ok"], name)
        try:
            with task_lock(root):
                self.assertEqual(inspect(), expected)
                self.assertEqual(inspect(), expected)
                path.write_bytes(alter(good))
                changed = inspect()
                self.assertFalse(changed[-1]["ok"], name)
                if drops_audit:
                    self.assertEqual(set(expected[0]) - set(changed[0]), {"audit", "acceptance"})
                    self.assertLess(changed[1], expected[1])
                else:
                    self.assertIs(changed[1][0], ValueError, name)
            self.assertEqual(inspect(), changed, name)
        finally:
            path.write_bytes(good)

    def test_sealed_review_originals_and_bindings(self):
        plan = self.reviewed()
        row = host.selected_results(self.root, plan)["audit"]
        self.tamper(plan, row["input"]["path"], lambda data: data + b" ", drops_audit=True)
        for name in (row["response"]["path"], row["execution"]["path"],
                     plan["input"]["path"], "source.md", "data/claims_registry.csv"):
            with self.subTest(path=name):
                self.tamper(plan, name, lambda data: data + b" ")
        self.tamper(plan, "logs/review.jsonl", lambda data: data + b"invalid\n")

    def test_review_only_crlf_raw_binding(self):
        plan = self.reviewed(opinion=True)
        self.tamper(plan, "final.md", lambda data: data.replace(b"\r\n", b"\n"))

    def test_fixture_b_fewer_operations(self):
        before = {"save": (160, 69), "review.False": (244, 190), "review.True": (244, 192),
                  "review.completed": (244, 234), "finish": (160, 550)}  # 6d58ca8, unchanged profiler
        # P4.1b (1e3fce2), including calls observed via host_review.assignment.__code__.
        expected = {"save": (2, 36, 0), "review.False": (5, 88, 3), "review.True": (5, 90, 3),
                    "review.completed": (5, 120, 9), "finish": (2, 328, 21)}
        report = json.loads(subprocess.check_output([
            sys.executable, str(Path(__file__).with_name("check_context_budgets.py")), "--report"]))
        self.assertEqual(report["violations"], [])
        self.assertEqual(report["metrics"]["operations"].keys(), expected.keys())
        for name, (csv, hashes) in before.items():
            counts = report["metrics"]["operations"][name]
            self.assertTrue(0 < counts["csv_parses"] < csv, name)
            self.assertTrue(0 < counts["sha256_file"] < hashes, name)
            self.assertEqual((counts["csv_parses"], counts["sha256_file"], counts["assignment"]), expected[name], name)
            for key in ("copytree_roots", "copytree", "copied_bytes"):
                self.assertEqual(counts[key], 0, (name, key))
            print(f"B.{name} csv_parses={counts['csv_parses']} sha256_file={counts['sha256_file']} "
                  f"assignment={counts['assignment']}")
        print(f"Fixture B finish_ms={report['finish_ms']} (time is diagnostic only)")


if __name__ == "__main__":
    unittest.main(verbosity=2)
