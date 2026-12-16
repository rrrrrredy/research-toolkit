#!/usr/bin/env python3
"""Isolated controls for ownership-aware plugin synchronization (no model calls)."""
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
import zipfile

import build_plugin as b


class PackagedInterfaceChecks(unittest.TestCase):
    def test_only_current_interfaces_are_packaged(self):
        for name in (".mcp.json", "mcp.json", "requirements-mcp.txt", "scripts/research_mcp.py",
                     "hooks", "scripts/usage_opencode.mjs", "scripts/usage_events.py", "scripts/usage_host.py",
                     "scripts/install_usage.py", "docs/usage-data.md", "docs/usage-data.zh-CN.md"):
            self.assertFalse((b.PLUGIN / name).exists(), name)
        for name in ("plugin.json", ".codex-plugin/plugin.json", ".claude-plugin/plugin.json"):
            def check_keys(data):
                self.assertTrue({"hooks", "mcpServers"}.isdisjoint(data), name)
                return data
            json.loads((b.PLUGIN / name).read_bytes(), object_hook=check_keys)


class PluginBuildChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="toolkit-plugin-control-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.plugin = self.root / "plugins/research-toolkit"
        self.files = {"references/probe.md": b"first\n", "VERSION": b"1.0.0\n"}
        for name, value in (("ROOT", self.root), ("PLUGIN", self.plugin), ("payload", lambda: self.files)):
            mock = patch.object(b, name, value)
            mock.start()
            self.addCleanup(mock.stop)
        b.build()

    def snapshot(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def old_manifest(self):
        path = self.plugin / b.MANIFEST
        old = json.loads(path.read_bytes())
        for name in ("requirements-mcp.txt", "scripts/usage_opencode.mjs", "hooks/hooks.json", "hooks/codex.json"):
            target = self.plugin / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(name.encode())
            old["files"][name] = b.digest(target.read_bytes())
        path.write_text(json.dumps(old), encoding="utf-8")

    def test_retire_registered_files_only(self):
        self.old_manifest()
        before = self.snapshot()
        self.assertEqual(len(b.build(check=True)), 5)
        self.assertEqual(before, self.snapshot())
        b.build()
        self.assertFalse((self.plugin / "hooks").exists())
        for name in b.RETIRED_MANAGED:
            self.assertFalse((self.plugin / name).exists())
        self.assertEqual(b.build(check=True), [])
        self.old_manifest()
        note = self.plugin / "hooks/local.json"
        note.write_bytes(b"unmanaged")
        b.build()
        self.assertEqual(note.read_bytes(), b"unmanaged")

    def test_retirement_refuses_modified_files_without_partial_writes(self):
        self.old_manifest()
        self.files["VERSION"] = b"4.0.0-dev\n"
        for name in sorted(b.RETIRED_MANAGED):
            with self.subTest(name=name):
                path = self.plugin / name
                path.write_bytes(b"edited locally")
                before = self.snapshot()
                for check in (True, False):
                    with self.assertRaisesRegex(ValueError, "modified"):
                        b.build(check=check)
                    self.assertEqual(self.snapshot(), before)
                path.write_bytes(name.encode())

    def test_retired_paths_cannot_be_reintroduced_or_claimed(self):
        for name in b.RETIRED_MANAGED:
            path = self.plugin / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"user")
            self.assertEqual(b.build(), [])
            self.files[name] = b"user"
            with self.assertRaisesRegex(ValueError, "Invalid generated payload"):
                b.build()
            self.assertEqual(path.read_bytes(), b"user")
            del self.files[name]

    def test_add_modify_delete_rename_readonly_and_idempotence(self):
        for action in ("add", "modify", "delete", "rename"):
            if action == "add":
                self.files["references/added.md"] = b"added\n"
            elif action == "modify":
                self.files["references/probe.md"] = b"edited\n"
            elif action == "delete":
                del self.files["references/added.md"]
            else:
                self.files["references/renamed.md"] = self.files.pop("references/probe.md")
            before = self.snapshot()
            self.assertTrue(b.build(check=True), action)
            self.assertEqual(before, self.snapshot(), action)
            self.assertTrue(b.build(), action)
            self.assertEqual(b.build(check=True), [], action)
            after = self.snapshot()
            self.assertEqual(b.build(), [], action)
            self.assertEqual(after, self.snapshot(), action)
        self.assertFalse((self.plugin / "references/probe.md").exists())
        self.assertFalse((self.plugin / "references/added.md").exists())

    def test_manual_metadata_and_unknown_files_preserved(self):
        for relative in (".codex-plugin/plugin.json", ".mcp.json", "notes.txt", "references/manual.md"):
            path = self.plugin / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"hand written\n")
        before = self.snapshot()
        self.assertEqual(b.build(), [])
        self.assertEqual(before, self.snapshot())

    def test_modified_obsolete_file_is_not_deleted_and_plan_does_not_partially_write(self):
        del self.files["references/probe.md"]
        self.files["references/new.md"] = b"new\n"
        (self.plugin / "references/probe.md").write_bytes(b"local edit\n")
        before = self.snapshot()
        for check in (True, False):
            with self.assertRaisesRegex(ValueError, "modified"):
                b.build(check)
            self.assertEqual(before, self.snapshot())

    def test_bootstrap_only_adopts_matching_files(self):
        (self.plugin / b.MANIFEST).unlink()
        self.assertEqual(b.build(True), [b.MANIFEST])
        b.build()
        (self.plugin / b.MANIFEST).unlink()
        (self.plugin / "references/probe.md").write_bytes(b"unknown content")
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "Unowned file"):
            b.build()
        self.assertEqual(before, self.snapshot())

    def test_newline_equivalence(self):
        (self.plugin / "references/probe.md").write_bytes(b"first\r\n")
        self.assertEqual(b.build(True), [])
        del self.files["references/probe.md"]
        b.build()
        self.assertFalse((self.plugin / "references/probe.md").exists())

    def test_invalid_manifest_cannot_claim_metadata_or_outside_paths(self):
        for relative in ("../outside.md", "/outside.md", "references/../manual.md", "references\\probe.md", ".mcp.json", ".codex-plugin/plugin.json"):
            with self.subTest(relative=relative):
                (self.plugin / b.MANIFEST).write_text(json.dumps({"schema_version": 1, "files": {relative: "0" * 64}}), encoding="utf-8")
                before = self.snapshot()
                with self.assertRaises(ValueError):
                    b.build()
                self.assertEqual(before, self.snapshot())

    def test_linked_obsolete_file_and_parent_are_not_followed(self):
        outside = self.root / "outside.md"
        outside.write_bytes(b"first\n")
        path = self.plugin / "references/probe.md"
        path.unlink()
        try:
            path.symlink_to(outside)
        except OSError as exc:
            self.skipTest(f"Creating symlinks is unavailable: {exc}")
        del self.files["references/probe.md"]
        with self.assertRaises(ValueError):
            b.build()
        self.assertTrue(path.is_symlink())
        self.assertEqual(outside.read_bytes(), b"first\n")
        path.unlink()
        (self.plugin / "references").rmdir()
        target = self.root / "other-references"
        target.mkdir()
        (target / "probe.md").write_bytes(b"first\n")
        (self.plugin / "references").symlink_to(target, target_is_directory=True)
        with self.assertRaises(ValueError):
            b.build()
        self.assertTrue((target / "probe.md").is_file())


class PluginEntrypointChecks(unittest.TestCase):
    """Exercise the real CLI, including version writes before payload generation."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="toolkit-cli-control-")
        self.addCleanup(temp.cleanup)
        self.trial = Path(temp.name).resolve()
        self.root = self.trial / "repo"
        self.plugin = self.root / "plugins/research-toolkit"
        desired = b.payload()
        for relative, content in desired.items():
            for path in (self.root / relative, self.plugin / relative):
                if relative == b.DISCOVERY_SKILL and path == self.root / relative:
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
        for relative in ("scripts/build_plugin.py", "scripts/check_version.py", "CHANGELOG.md"):
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(b.ROOT / relative, path)
        shutil.copytree(b.ROOT / "docs/releases", self.root / "docs/releases")
        for name in b.MANIFESTS:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            value = json.loads((b.ROOT / name).read_bytes())
            for field in b.version_fields(name, value):
                field["version"] = "0.0.0"
            path.write_text(json.dumps(value), encoding="utf-8")
        (self.plugin / b.MANIFEST).write_text(json.dumps({"schema_version": 1, "files": {
            name: b.digest(content) for name, content in desired.items()}}), encoding="utf-8")

    def snapshot(self):
        return {p.relative_to(self.trial): p.read_bytes() for p in self.trial.rglob("*") if p.is_file()}

    def command(self, script, *args):
        return subprocess.run([sys.executable, "-B", "-X", "utf8", str(self.root / "scripts" / script), *args],
                              cwd=self.root, capture_output=True, text=True, encoding="utf-8", timeout=30)

    def link(self, relative, junction=False):
        path = self.root / relative
        outside = self.trial / ("outside-" + path.name)
        directory = path.is_dir()
        path.rename(outside)
        if junction:
            helper = self.trial / "link.ps1"
            helper.write_text("param([string]$LinkPath,[string]$TargetPath)\n$ErrorActionPreference='Stop'\n"
                              "New-Item -ItemType Junction -Path $LinkPath -Target $TargetPath | Out-Null\n", encoding="utf-8")
            result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                     "-File", str(helper), str(path), str(outside)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.addCleanup(os.rmdir, path)  # Remove only the junction, before TemporaryDirectory cleanup.
        else:
            try:
                path.symlink_to(outside, target_is_directory=directory)
            except OSError as exc:
                if os.name == "nt" and exc.winerror == 1314:
                    self.skipTest(f"Local Windows symlink privilege unavailable; Linux CI must run this: {exc}")
                raise
            self.addCleanup(path.unlink)

    def assert_rejected_without_writes(self, include_version=True):
        commands = [("build_plugin.py",), ("build_plugin.py", "--check")]
        if include_version:
            commands += [("check_version.py", "--write"), ("check_version.py",)]
        before = self.snapshot()
        for command in commands:
            with self.subTest(command=command):
                result = self.command(*command)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertEqual(before, self.snapshot(), result.stdout + result.stderr)

    def test_real_cli_updates_versions_and_check_is_readonly(self):
        before = self.snapshot()
        self.assertEqual(self.command("build_plugin.py", "--check").returncode, 1)
        self.assertEqual(before, self.snapshot())
        result = self.command("build_plugin.py")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        version = (self.root / "VERSION").read_text().strip()
        for name in ("plugin.json", ".codex-plugin/plugin.json", ".claude-plugin/plugin.json"):
            self.assertEqual(json.loads((self.plugin / name).read_text())["version"], version)
        after = self.snapshot()
        self.assertEqual(self.command("build_plugin.py", "--check").returncode, 0)
        self.assertEqual(self.command("build_plugin.py").returncode, 0)
        self.assertEqual(after, self.snapshot())

    def test_package_is_reproducible_and_installable(self):
        for name in ("README.md", "README.zh-CN.md"):
            shutil.copyfile(b.PLUGIN / name, self.plugin / name)
        (self.plugin / "local.txt").write_bytes(b"unmanaged")
        built = self.command("build_plugin.py")
        self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
        version = (self.root / "VERSION").read_text(encoding="utf-8").strip()
        filename = f"research-toolkit-plugin-v{version}.zip"
        files = {*b.payload(), b.MANIFEST, "README.md", "README.zh-CN.md", "plugin.json", ".codex-plugin/plugin.json", ".claude-plugin/plugin.json"}
        expected = ["research-toolkit/" + name for name in sorted(files)]
        outputs = []
        for i in (1, 2):
            out = self.trial / f"release {i}"
            readme = self.plugin / "README.md"
            readme.write_bytes(readme.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n" if i == 1 else b"\n"))
            os.utime(readme, (1700000000 + 10 * i,) * 2)
            result = self.command("build_plugin.py", "--package", str(out))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            outputs.append((out / filename).read_bytes())
            digest = hashlib.sha256(outputs[-1]).hexdigest()
            self.assertEqual((out / "SHA256SUMS").read_bytes(), f"{digest}  {filename}\n".encode("ascii"))
            with zipfile.ZipFile(out / filename) as archive:
                self.assertEqual(archive.namelist(), expected)
                for entry in archive.infolist():
                    self.assertEqual(entry.date_time, (1980, 1, 1, 0, 0, 0))
                    self.assertEqual(entry.external_attr >> 16, 0o100644)
                    path = self.plugin / entry.filename.removeprefix("research-toolkit/")
                    self.assertEqual(archive.read(entry), path.read_bytes().replace(b"\r\n", b"\n"))
        self.assertEqual(*outputs)

    def test_package_never_repairs_stale_inputs(self):
        for name in ("README.md", "README.zh-CN.md"):
            shutil.copyfile(b.PLUGIN / name, self.plugin / name)
        output = self.trial / "dist"
        for failure in ("version", "payload"):
            if failure == "payload":
                self.assertEqual(self.command("build_plugin.py").returncode, 0)
                (self.plugin / "SKILL.md").write_bytes(b"stale")
            before = self.snapshot()
            result = self.command("build_plugin.py", "--package", str(output))
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("version must be" if failure == "version" else "payload differs", result.stdout)
            self.assertEqual(before, self.snapshot())
            self.assertFalse(output.exists())

    def test_first_manifest_file_symlink_is_rejected(self):
        self.link("plugins/research-toolkit/plugin.json")
        self.assert_rejected_without_writes()

    def test_second_manifest_file_symlink_cannot_partially_update_first(self):
        self.link("plugins/research-toolkit/.codex-plugin/plugin.json")
        self.assert_rejected_without_writes()

    def test_manifest_parent_symlink_is_rejected(self):
        self.link("plugins/research-toolkit/.codex-plugin")
        self.assert_rejected_without_writes()

    def test_plugin_directory_symlink_is_rejected(self):
        self.link("plugins/research-toolkit")
        self.assert_rejected_without_writes()

    def test_plugins_parent_symlink_is_rejected(self):
        self.link("plugins")
        self.assert_rejected_without_writes()

    def test_generated_file_symlink_prevents_earlier_version_writes(self):
        self.link("plugins/research-toolkit/SKILL.md")
        self.assert_rejected_without_writes(include_version=False)

    @unittest.skipUnless(os.name == "nt", "Windows junction control")
    def test_manifest_parent_junction_is_rejected(self):
        self.link("plugins/research-toolkit/.codex-plugin", junction=True)
        self.assert_rejected_without_writes()

    @unittest.skipUnless(os.name == "nt", "Windows junction control")
    def test_plugin_directory_junction_is_rejected(self):
        self.link("plugins/research-toolkit", junction=True)
        self.assert_rejected_without_writes()

    def test_invalid_release_metadata_does_not_partially_update_versions(self):
        (self.root / "CHANGELOG.md").write_text("# No version entry\n", encoding="utf-8")
        self.assert_rejected_without_writes()


if __name__ == "__main__":
    unittest.main(verbosity=2)
