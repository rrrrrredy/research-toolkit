"""Offline release controls. Remote Git and GitHub commands never leave the test."""
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import verify_release as gate


class PackageTests(unittest.TestCase):
    def test_tag_ci(self):
        tag = "v" + (gate.ROOT / "VERSION").read_text().strip()
        out = io.StringIO()
        with patch.object(gate.build_plugin, "package", wraps=gate.build_plugin.package) as build, redirect_stdout(out):
            self.assertEqual(gate.main(["--stage", "tag-ci", "--expected-tag", tag, "--json"]), 0, out.getvalue())
        self.assertEqual(build.call_count, 2)
        self.assertNotEqual(build.call_args_list[0].args, build.call_args_list[1].args)
        report = json.loads(out.getvalue())
        self.assertTrue(report["package"]["identical"])
        self.assertTrue(report["package"]["payload_matches"])
        self.assertEqual(report["package"]["reviewer"], "host_native")
        with self.assertRaisesRegex(ValueError, "Expected tag"):
            gate.tag_ci(tag + "-wrong")

    def test_zip_requires_claude_manifest(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            original = gate.build_plugin.package(root)
            with zipfile.ZipFile(original) as src, zipfile.ZipFile(root / "old.zip", "w") as dst:
                for item in src.infolist():
                    if item.filename != "research-toolkit/.claude-plugin/plugin.json":
                        dst.writestr(item, src.read(item))
            with self.assertRaisesRegex(ValueError, "layout"):
                gate.unpack(root / "old.zip", root / "out")
            self.assertFalse((root / "out").exists())

    def test_zip_rejected_before_extraction(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.zip"
            dest = Path(folder) / "out"
            for name, mode, error in (("research-toolkit/../outside", 0o100644, "path"),
                                      ("/outside", 0o100644, "path"), ("..\\outside", 0o100644, "path"),
                                      ("research-toolkit/SKILL.md", 0o120777, "type"),
                                      ("research-toolkit/SKILL.md", 0o100755, "permissions"),
                                      ("research-toolkit/SKILL.md", 0o100644, "layout")):
                with self.subTest(name=name, mode=mode):
                    with zipfile.ZipFile(path, "w") as bundle:
                        entry = zipfile.ZipInfo(name)
                        entry.external_attr = mode << 16
                        bundle.writestr(entry, b"file")
                    with self.assertRaisesRegex(ValueError, error):
                        gate.unpack(path, dest)
                    self.assertFalse(dest.exists())

    def test_checksum_exact_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.zip"
            path.write_bytes(b"data")
            sums = path.with_name("SHA256SUMS")
            expected = hashlib.sha256(b"data").hexdigest().encode() + b"  test.zip\n"
            sums.write_bytes(expected)
            gate.check_sums(path)
            for bad in (expected.replace(b"  ", b" "), expected * 2, expected[:-1], b"0" * 64 + expected[64:]):
                sums.write_bytes(bad)
                with self.assertRaisesRegex(ValueError, "SHA256SUMS"):
                    gate.check_sums(path)


class ReleaseTests(unittest.TestCase):
    head, suite, obj = "1" * 40, "2" * 40, "3" * 40
    tag = "v4.1.1"
    archive = "research-toolkit-plugin-v4.1.1.zip"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name).resolve()
        (self.directory / "scripts").mkdir()
        (self.directory / "scripts/check_evals.py").touch()
        self.dirty = False
        self.local_failure = False
        self.corrupt = False
        self.latest = self.tag
        self.refs = {"refs/heads/main": self.head, "refs/heads/dev/v4.0": self.head,
                     f"refs/tags/{self.tag}": self.obj, f"refs/tags/{self.tag}^{{}}": self.head}
        self.release = dict(tagName=self.tag, isDraft=False, isPrerelease=False, url="release",
                            assets=[{"name": self.archive}, {"name": "SHA256SUMS"}])
        self.log = (f"offline\tVerify toolkit checkout\t2026-12-15T00:01:02.123Z VERIFIED_TOOLKIT_SHA={self.head}\n"
                    f"VERIFIED_EVALS_SHA={self.suite}\n")
        self.runs = {}
        for key, branch, event, tasks in ((1, "main", "push", gate.PLATFORMS), (2, self.tag, "push", ["release-metadata"]),
                                          (3, "main", "workflow_dispatch", ["offline"]), (4, "main", "push", ["offline"])):
            self.runs[key] = dict(databaseId=key, workflowDatabaseId=9, headBranch=branch, event=event,
                                  status="completed", conclusion="success", headSha=self.suite if key > 2 else self.head,
                                  displayTitle=f"Evaluation checks ({self.head})" if key == 3 else "push", url="run",
                                  jobs=[dict(name=name, conclusion="success", url="job") for name in tasks])
        self.commands = []
        for change in (patch.object(subprocess, "run", side_effect=self.process),
                       patch.object(gate, "tag_ci", return_value={"package": {"reference_commit": self.head}}),
                       patch.object(gate, "check_metadata", return_value=self.tag),
                       patch.object(gate.build_plugin, "package", side_effect=self.package),
                       patch.object(gate.check_stdlib_runtime, "isolated",
                                    side_effect=lambda root, cwd, action, *flags: (
                                        {"status": "host_native"} if action == "check-reviewer"
                                        else {"stage": "brief", "guidance": "fixture"}))):
            change.start()
            self.addCleanup(change.stop)

    def package(self, folder, corrupt=False):
        archive = folder / self.archive
        names = {*gate.build_plugin.payload(), ".generated-files.json", "plugin.json", ".codex-plugin/plugin.json", ".claude-plugin/plugin.json",
                 "README.md", "README.zh-CN.md"}
        with zipfile.ZipFile(archive, "w") as bundle:
            for name in sorted(names):
                entry = zipfile.ZipInfo("research-toolkit/" + name)
                entry.external_attr = 0o100644 << 16
                bundle.writestr(entry, b"changed" if corrupt else b"file")
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        (folder / "SHA256SUMS").write_bytes(f"{digest}  {self.archive}\n".encode())
        return archive

    def process(self, args, *, cwd, env, **kwargs):
        self.commands.append(args)

        def option(key):
            return args[args.index(key) + 1]

        def done(data="", code=0):
            return subprocess.CompletedProcess(args, code, data if isinstance(data, str) else json.dumps(data), "")

        if args[0] == sys.executable:
            if args[2].endswith("check_evals.py"):
                self.assertEqual(env["RESEARCH_TOOLKIT_ROOT"], str(gate.ROOT))
                self.assertIn("--require-local-replays", args)
                return done("22/22 passed", int(self.local_failure))
            if args[2].endswith("check_installation.py"):
                self.assertEqual(option("--reference"), self.tag)
                return done(dict(payload_matches=True, reference_commit=self.head))
            if args[2].endswith("check_project.py"):
                self.assertEqual(option("--jobs"), "4")
                return done("35/35 passed")
            self.assertEqual(args[2:], ("scripts/check_version.py", "--release", "--self-test"))
            return done("Version verified")
        if args[:2] == ("git", "status"):
            return done(" M modified" if self.dirty else "")
        if args[:2] == ("git", "rev-parse"):
            if args[-1] == f"refs/tags/{self.tag}":
                return done(self.obj)
            return done(self.suite if cwd == self.directory else self.head)
        if args[:2] == ("git", "ls-remote"):
            return done("\n".join(f"{sha}\t{ref}" for ref, sha in self.refs.items() if ref in args))
        if args[:2] == ("gh", "api"):
            if args[2].endswith("/releases/latest"):
                return done({"tag_name": self.latest})
            if args[2].endswith("/git/ref/heads/main"):
                return done({"object": {"sha": self.suite}})
            if args[2].endswith("/actions/workflows/eval-checks.yml"):
                return done({"id": 9})
        if args[:3] == ("gh", "run", "list"):
            return done([r for r in self.runs.values() if r["event"] == option("--event")
                         and r["headSha"] == option("--commit") and r["headBranch"] == option("--branch")])
        if args[:3] == ("gh", "run", "view"):
            return done(self.log if "--log" in args else self.runs[int(args[3])])
        if args[:3] == ("gh", "release", "view"):
            return done(self.release)
        if args[:3] == ("gh", "release", "download"):
            self.package(Path(option("--dir")), self.corrupt)
            return done()
        self.fail(f"Unexpected command {args}")

    def pre(self, *extra):
        return gate.pre_tag(gate.parse_args(["--stage", "pre-tag", "--evals-repo", str(self.directory),
                                             "--require-local-replays", "--check-remote-ci",
                                             "--sync-branch", "dev/v4.0", *extra]))

    def post(self, *extra):
        return gate.post_release(gate.parse_args(["--stage", "post-release", "--tag", self.tag,
                                                  "--sync-branch", "dev/v4.0", "--check-evals-pinned", *extra]))

    def test_candidate(self):
        self.assertEqual(self.pre()["candidate_ci"]["id"], 3)
        self.assertEqual(self.pre("--evals-run-id", "3")["project"], "35/35 passed")
        with self.assertRaisesRegex(ValueError, "Wrong or unsuccessful"):
            self.pre("--evals-run-id", "4")

    def test_latest_matching_candidate(self):
        older = self.runs[3]
        self.runs[5] = dict(older, databaseId=5)
        self.runs[7] = dict(older, databaseId=7, displayTitle="Another candidate")
        self.runs[8] = dict(older, databaseId=8, workflowDatabaseId=10)
        for status, conclusion in (("completed", "failure"), ("completed", "cancelled"), ("in_progress", "")):
            with self.subTest(status=status, conclusion=conclusion):
                self.runs[5].update(status=status, conclusion=conclusion)
                with self.assertRaisesRegex(ValueError, f"run 5: {status} / {conclusion}"):
                    self.pre()
        older["conclusion"] = "failure"
        self.runs[5].update(status="completed", conclusion="success")
        self.assertEqual(self.pre()["candidate_ci"]["id"], 5)

    def test_explicit_candidate_identity(self):
        with patch.dict(self.runs[3], headSha=self.obj), self.assertRaisesRegex(ValueError, "Wrong or unsuccessful"):
            self.pre("--evals-run-id", "3")
        with patch.dict(self.runs[3], displayTitle=self.obj), self.assertRaisesRegex(ValueError, "Wrong candidate"):
            self.pre("--evals-run-id", "3")
        self.log += f"VERIFIED_TOOLKIT_SHA={self.obj}\n"
        with self.assertRaisesRegex(ValueError, "conflicting VERIFIED_TOOLKIT_SHA"):
            self.pre("--evals-run-id", "3")

    def test_dirty(self):
        self.dirty = True
        with self.assertRaisesRegex(ValueError, "Uncommitted"):
            self.pre()
        self.assertEqual(len(self.commands), 1)

    def test_replay_failure(self):
        self.local_failure = True
        with self.assertRaisesRegex(ValueError, "check_evals.py"):
            self.pre()
        self.assertFalse(any(cmd[0] == "gh" for cmd in self.commands))

    def test_main_drift(self):
        self.refs["refs/heads/main"] = self.suite
        with self.assertRaisesRegex(ValueError, "refs/heads/main"):
            self.pre()

    def test_missing_windows(self):
        self.runs[1]["jobs"].pop()
        with self.assertRaisesRegex(ValueError, "windows-runtime"):
            self.pre()

    def test_candidate_marker(self):
        valid = self.log
        for log in ("", valid.replace(self.head, self.head + "a"), valid.replace("Z ", "Z echo "), valid + valid):
            self.log = log
            with self.assertRaisesRegex(ValueError, "VERIFIED_TOOLKIT_SHA"):
                self.pre()

    def test_published(self):
        result = self.post()
        self.assertTrue(result["package"]["identical"])
        self.assertEqual(result["pinned_ci"]["id"], 4)
        self.assertEqual(result["tag_ci"]["id"], 2)

    def test_lightweight_tag(self):
        self.refs["refs/tags/" + self.tag] = self.head
        del self.refs["refs/tags/" + self.tag + "^{}"]
        with self.assertRaisesRegex(ValueError, "refs/tags/"):
            self.post()

    def test_dev_drift(self):
        self.refs["refs/heads/dev/v4.0"] = self.suite
        with self.assertRaisesRegex(ValueError, "dev/v4.0"):
            self.post()

    def test_release_state(self):
        for flag in ("isDraft", "isPrerelease"):
            with patch.dict(self.release, {flag: True}), self.assertRaisesRegex(ValueError, "published stable"):
                self.post()
        self.latest = "v9.0.0"
        with self.assertRaisesRegex(ValueError, "Latest"):
            self.post()
        self.assertFalse(self.post("--no-require-latest")["latest_checked"])

    def test_replaced_artifact_with_matching_checksum(self):
        self.corrupt = True
        with self.assertRaisesRegex(ValueError, "deterministic rebuild"):
            self.post()

    def test_tag_job(self):
        self.runs[2]["jobs"][0]["conclusion"] = "skipped"
        with self.assertRaisesRegex(ValueError, "release-metadata"):
            self.post()

    def test_wrong_pin(self):
        self.log = self.log.replace(self.head, self.obj)
        with self.assertRaisesRegex(ValueError, "VERIFIED_TOOLKIT_SHA"):
            self.post()


if __name__ == "__main__":
    unittest.main(verbosity=2)
