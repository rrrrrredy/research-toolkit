#!/usr/bin/env python3
"""Offline contract for the two marketplaces and three native plugin manifests."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import build_plugin as build
import check_version as versions


class ManifestChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for name in versions.MANIFESTS:
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(build.ROOT / name, target)

    def test_live_manifests_and_single_bundled_skill(self):
        build.validate_manifests(build.ROOT)
        self.assertEqual(versions.check(build.ROOT), [])
        plugin = build.PLUGIN
        self.assertEqual((plugin / "VERSION").read_bytes(), (build.ROOT / "VERSION").read_bytes())
        entry = plugin / build.DISCOVERY_SKILL
        self.assertEqual(list((plugin / "skills").rglob("SKILL.md")), [entry])
        text = entry.read_text(encoding="utf-8")
        self.assertEqual(text.count("\nname: research-toolkit\n"), 1)
        self.assertEqual(text.count("](../../SKILL.md)"), 1)
        self.assertEqual((entry.parent / "../../SKILL.md").resolve(strict=True), plugin / "SKILL.md")
        self.assertEqual(text, build.payload()[build.DISCOVERY_SKILL].decode().replace("\r\n", "\n"))

    def test_reject_metadata_drift_duplicate_or_escaping_source(self):
        shared, codex, claude = versions.PLUGIN_MANIFESTS
        for name, location, value in (
            (shared, ("homepage",), "http://example.org"), (shared, ("repository",), "../repo"),
            (shared, ("author",), {}), (shared, ("name",), "other"),
            (codex, ("skills",), "../skills"), (claude, ("skills",), ["./skills/"]),
            (claude, ("description",), "drift"), (versions.CLAUDE_MARKET, ("plugins", 0, "source"), "../"),
            (versions.CODEX_MARKET, ("plugins", 0, "source", "path"), "/tmp/plugin"),
            (versions.CODEX_MARKET, ("plugins", 0, "name"), "other"),
            (versions.CODEX_MARKET, ("plugins",), []), (versions.CLAUDE_MARKET, ("plugins",), []),
        ):
            with self.subTest(name=name, location=location):
                path = self.root / name
                original = path.read_bytes()
                obj = target = json.loads(original)
                for key in location[:-1]:
                    target = target[key]
                target[location[-1]] = target["plugins"] * 2 if location == ("plugins",) else value
                path.write_text(json.dumps(obj), encoding="utf-8")
                with self.assertRaises(ValueError):
                    build.validate_manifests(self.root)
                path.write_bytes(original)

    def test_reject_additional_discovery(self):
        for name in ("plugin.json", "skills/other/SKILL.md", ".cursor-plugin/marketplace.json",
                     ".antigravity-plugin/plugin.json", "gemini-extension.json",
                     ".extra/marketplace.json", "plugins/research-toolkit/skills/alias/SKILL.md"):
            with self.subTest(name=name):
                path = self.root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
                with self.assertRaises(ValueError):
                    build.validate_manifests(self.root)
                path.unlink()
                while path.parent != self.root and not any(path.parent.iterdir()):
                    path = path.parent
                    path.rmdir()
                build.validate_manifests(self.root)

    def test_failed_version_replacement_rolls_back(self):
        updates = [(name, "{}") for name in (*versions.PLUGIN_MANIFESTS, versions.CLAUDE_MARKET)]
        replace = Path.replace

        def fail_last(source, target):
            if target == self.root / versions.CLAUDE_MARKET:
                raise OSError("simulated write failure")
            return replace(source, target)

        with patch.object(Path, "replace", fail_last), self.assertRaises(OSError):
            versions.sync_versions(self.root, updates)
        for name, _ in updates:
            self.assertEqual((self.root / name).read_bytes(), (build.ROOT / name).read_bytes())


if __name__ == "__main__":
    unittest.main()
