#!/usr/bin/env python3
"""Offline cache and source-policy integration controls. No live HTTP or DNS."""
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import hydrate_source_packs as h
from check_eval_source_integrity import local_capture

HERE = Path(__file__).resolve().parent
DATA = b"line one\r\nline two\r\n"
SHA = hashlib.sha256(DATA.replace(b"\r\n", b"\n")).hexdigest()


class CacheTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cache = self.root / "cache"
        self.local = self.root / "local"
        self.local.mkdir()
        self.pack = self.root / "source_packs/p"
        self.pack.mkdir(parents=True)
        (self.root / "cases").mkdir()
        policy = dict(kind="public_sources", allowed_purposes=["workflow", "factual"],
                      factual_authority=False, provenance_status="test", rights_status="test")
        self.write("source_policy.json", dict(schema_version=1, packs={"p": policy}))
        self.write("cases/demo.json", dict(source_pack="p", source_ids=["one", "two"]))
        self.write("source_packs/p/manifest.json", dict(source_pack_id="p", source_count=2, source_ids=["one", "two"]))
        self.rows = [dict(source_id=s, url="https://example.org/p", date="2026-01-01",
                          retrieved_at="2026-01-01", summary="Test", read_evidence="Page 1",
                          evidence_path=f"evals/runs/p/{s}.txt", sha256=SHA, capture_format="txt")
                     for s in ("one", "two")]
        (self.pack / "sources.jsonl").write_text("".join(json.dumps(r) + "\n" for r in self.rows), encoding="utf-8")
        for row in self.rows:
            (self.local / (row["source_id"] + ".txt")).write_bytes(DATA)

    def write(self, name, value):
        (self.root / name).write_text(json.dumps(value), encoding="utf-8")

    def run_cli(self, *args, check=False, expected=0):
        script = "check_eval_source_integrity.py" if check else "hydrate_source_packs.py"
        cmd = [sys.executable, "-B", str(HERE / script), "--evals-dir", str(self.root), *args]
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(res.returncode, expected, res.stdout + res.stderr)
        self.assertNotIn("Traceback", res.stderr)
        return res.stdout

    def hydrate(self, *args, expected=0):
        return self.run_cli("--cache-dir", str(self.cache), "--from-local-dir", str(self.local), *args, expected=expected)

    def factual(self, expected=0):
        return self.run_cli("--case", "demo", "--cache-dir", str(self.cache),
                            "--purpose", "factual", check=True, expected=expected)

    def test_verified_dedup_read_only_and_factual(self):
        self.run_cli("--cache-dir", str(self.cache), "--verify-only", expected=1)
        self.assertFalse(self.cache.exists())
        self.hydrate("--case", "demo")
        rows = h.read_index(self.cache)
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(list((self.cache / "objects").iterdir())), 1)
        self.assertEqual(rows["one", SHA]["raw_sha256"], hashlib.sha256(DATA).hexdigest())
        self.assertEqual(rows["one", SHA]["canonical_sha256"], SHA)
        self.assertEqual(rows["one", SHA]["origin_kind"], "historical_text_extract")
        def state():
            return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.cache.rglob("*") if p.is_file()}
        before = state()
        self.run_cli("--cache-dir", str(self.cache), "--verify-only", "--pack", "p")
        self.assertIn("2 local originals", self.factual())
        self.assertEqual(state(), before)
        self.assertIn("missing", self.run_cli("--purpose", "factual", check=True, expected=1))
        h.object_path(self.cache, self.rows[0]).write_bytes(DATA.replace(b"\r\n", b"\n"))
        self.assertIn("mismatch", self.factual(1))  # identical canonical digest, changed raw bytes

    def test_mismatch_and_missing_do_not_borrow_a_digest(self):
        (self.local / "two.txt").unlink()
        self.hydrate(expected=1)
        self.assertIn("unavailable", self.factual(1))
        (self.local / "two.txt").write_bytes(b"replacement")
        self.hydrate(expected=1)
        self.assertIn("mismatch", self.factual(1))
        self.assertEqual(h.read_index(self.cache)["two", SHA]["status"], "mismatch")
        self.assertEqual(h.object_path(self.cache, self.rows[0]).read_bytes(), DATA)
        self.run_cli("--cache-dir", str(self.cache), "--verify-only", expected=1)
        self.run_cli("--cache-dir", str(self.cache), "--pack", "unknown", expected=1)

    def test_pdf_is_binary_not_an_extract(self):
        pdf = b"%PDF-1.7\r\nsynthetic\r\n"
        (self.local / "two.txt").write_bytes(pdf)
        self.hydrate(expected=1)
        entry = h.read_index(self.cache)["two", SHA]
        self.assertEqual(entry["raw_sha256"], hashlib.sha256(pdf).hexdigest())
        self.assertIn("extract", entry["reason"])
        row = dict(self.rows[1], evidence_path="runs/f.pdf", sha256=entry["raw_sha256"])
        result = h.import_record(self.cache, "p", row, pdf, "downloaded_original")
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["canonical_sha256"], entry["raw_sha256"])

    def test_path_scanner(self):
        self.assertFalse(local_capture({"items": ["https://example.org/Users/x", "http://site/root/y"]}))
        for value in ("C:\\Users\\x", "D:/docs", "/root/run", "/Users/user", "session /home/guest"):
            self.assertTrue(local_capture({"items": [{"x": value}]}))
        (self.pack / "reading").mkdir()
        self.write("source_packs/p/reading/a.json", {"nested": ["http://site/foo", "/home/mock"]})
        self.assertIn("local absolute path", self.run_cli(check=True, expected=1))

    def test_url_policy(self):
        with self.assertRaises(TimeoutError):
            h.remaining(0)
        with patch.object(socket, "getaddrinfo", side_effect=AssertionError("live DNS")):
            for url in ("http://example.org", "https://u:p@example.org", "https://example.org:8443", "file:///tmp"):
                with self.assertRaises(ValueError):
                    h.fetch(url)
        for ip in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "::ffff:127.0.0.1", "fc00::2", "224.0.0.1"):
            with patch.object(socket, "getaddrinfo", return_value=[(2, 1, 6, "", (ip, 443))]), \
                    patch.object(socket, "socket", side_effect=AssertionError("live connection")):
                with self.assertRaisesRegex(ValueError, "non-public"):
                    h.fetch("https://example.org")
        addresses = [(2, 1, 6, "", (ip, 443)) for ip in ("8.8.8.8", "192.168.0.2")]
        with patch.object(socket, "getaddrinfo", return_value=addresses), \
                patch.object(socket, "socket", side_effect=AssertionError("live connection")):
            with self.assertRaisesRegex(ValueError, "non-public"):
                h.fetch("https://example.org")

    def test_digest_named_import_and_identity_binding(self):
        for p in self.local.iterdir():
            p.unlink()
        (self.local / SHA).write_bytes(DATA)
        self.hydrate("--origin-kind", "normalized_text")
        self.factual()
        doc = json.loads((self.cache / h.INDEX).read_bytes())
        doc["records"][0]["source_id"] = "unrelated"
        self.write("cache/" + h.INDEX, doc)
        self.assertIn("unavailable", self.factual(1))

    def test_redirect_and_size_limits(self):
        with patch.object(h, "PublicHTTPS") as connection, patch.object(h, "LIMIT", 8):
            reply = MagicMock(status=302)
            connection.return_value.getresponse.return_value.__enter__.return_value = reply
            reply.getheader.return_value = "/next"
            with self.assertRaisesRegex(ValueError, "redirect limit"):
                h.fetch("https://example.org")
            self.assertEqual(connection.call_count, 4)
            reply.getheader.return_value = "http://127.0.0.1/"
            with self.assertRaisesRegex(ValueError, "HTTPS"):
                h.fetch("https://example.org")
            reply.status = 200
            for size in (9, None):
                reply.length = size
                reply.read1.return_value = b"123456789"
                with self.assertRaisesRegex(ValueError, "oversized"):
                    h.fetch("https://example.org")


if __name__ == "__main__":
    unittest.main(verbosity=2)
