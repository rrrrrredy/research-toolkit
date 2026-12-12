"""Focused controls for release-log comparisons and public addresses; no model calls."""
import csv
import io
import json
import os
import re
from pathlib import Path
import socket
import ssl
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import URLError

import research_workflow as workflow
import release_updates

# Short verbatim headings from the real QwenWork log read on 2026-10-16.
# The bodies below are synthetic transport controls, not capability evidence.
URL = "https://docs.qwenwork.cn/release-notes/desktop"
OLD = "2026年10月09日\n千问办公 1.2.5\nPrevious release body.\n"
NEW = "2026年10月15日\n千问办公 1.3.1\nNew release body.\n" + OLD


class ReleaseUpdateTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=os.environ.get("IRF_TEST_TMPDIR"))
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name)
        self.root = self.workspace / "case"
        for folder in ("data", "sources", "logs"):
            (self.root / folder).mkdir(parents=True)
        self.baseline = self.root / "sources/log.md"
        self.baseline.write_text(OLD, encoding="utf-8")
        with (self.root / "data/source_registry.csv").open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=["source_id", "url", "source_type", "evidence_path"])
            writer.writeheader()
            writer.writerow({"source_id": "S3", "url": URL, "source_type": "official_release", "evidence_path": "sources/log.md"})
        (self.root / "data/claims_registry.csv").write_text("claim_id,claim,supporting_sources\nC5,Previous version,S3\n", encoding="utf-8")
        (self.root / "report.md").write_text(
            f"## Alibaba\nPrevious version. [Release log]({URL})\nReported availability only.\n\n"
            "Actual editing quality remains unverified.\n## Other\nUnrelated section.\n", encoding="utf-8")
        (self.root / "logs/activity.jsonl").write_text(json.dumps({"outcome": "saved", "artifact": "report.md"}) + "\n", encoding="utf-8")

    def check(self):
        return workflow.dispatch("check-updates", {"task": "case", "source_id": "S3"}, self.workspace)

    def test_single_line_release_headings(self):
        for heading in ("v3.1.2 — 2026-11-23", "3.1.2 - 2026-11-23", "v3.1.2 – 2026-11-23",
                        "[3.1.2] - 2026-11-23", "[v3.1.2] - 2026-11-23", "v3.1.2 (2026-11-23)",
                        "2026-11-23 — v3.1.2", "2026年11月23日 v3.1.2"):
            with self.subTest(heading=heading):
                entries = release_updates.release_entries(f"## {heading}\n\n- Release body.\n")
                self.assertEqual(list(entries), [("2026-11-23", "3.1.2")])
                self.assertEqual(next(iter(entries.values()))["content"], ["Release body."])

    def test_compare_single_line_log_and_reuse_returned_excerpt(self):
        saved = "## v3.1.2 — 2026-11-23\nFirst body.\n" + OLD
        current = ("## [3.1.3] - 2026-11-23\nNew body.\n"
                   "## 2026年11月23日 v3.1.2\nRevised body.\n" + OLD)
        self.baseline.write_text(saved, encoding="utf-8")
        with patch("release_updates.fetch_log", return_value=current):
            result = self.check()
            self.assertEqual(result["status"], "changed", result)
            self.assertEqual([(r["version"], r["kind"], r["added_content"], r["removed_content"])
                              for r in result["changes"]], [
                                  ("3.1.3", "new_entry", ["New body."], []),
                                  ("3.1.2", "updated_entry", ["Revised body."], ["First body."])])
            self.baseline.write_text(result["current_excerpt"], encoding="utf-8")
            self.assertEqual(self.check()["status"], "unchanged")

    def test_mixed_separators_and_bodyless_headings_do_not_form_entries(self):
        for heading in ("2026年11-23\nv3.1.2", "v3.1.2 — 2026-11月23日",
                        "2026年11-23 v3.1.2", "v3.1.2 (2026-02-30)"):
            with self.subTest(heading=heading), self.assertRaises(ValueError):
                release_updates.release_entries(OLD + heading + "\nDetails.\n")
        for text in ("## [3.1.2] - 2026-11-23\n\n", "## v3.1.2 — 2026-11-23\n" + OLD,
                     "- [v3.1.2](#v312) — 2026-11-23\nTable of contents."):
            with self.subTest(text=text), self.assertRaises(ValueError):
                release_updates.release_entries(text)

    def test_repository_changelogs(self):
        root = Path(__file__).resolve().parents[1]
        current = (root / "VERSION").read_text(encoding="utf-8").strip()
        # Undated development notes must not be reported as a published release.
        for name in ("CHANGELOG.md", "CHANGELOG.zh-CN.md"):
            with self.subTest(name=name):
                log = (root / name).read_text(encoding="utf-8")
                entries = release_updates.release_entries(log)
                latest = current
                if current.endswith("-dev"):
                    self.assertIn("## v" + current + "\n", log)
                    latest = re.search(r"^## v(\d+\.\d+\.\d+) — \d{4}-\d\d-\d\d", log, re.M)[1]
                self.assertEqual(next(iter(entries.values()))["version"], latest)
                self.assertTrue(entries["2026-11-23", "3.1.2"]["content"])
                self.assertTrue(entries["2026-09-08", "0.1.3"]["content"])

    def test_new_release_returns_content_date_and_existing_location(self):
        report_before = (self.root / "report.md").read_bytes()
        with (self.root / "data/claims_registry.csv").open("a", encoding="utf-8") as file:
            file.write("C6,Related judgment,S3\n")
        with patch("release_updates.fetch_log", return_value=NEW) as fetch:
            result = self.check()
        fetch.assert_called_once_with(URL)
        self.assertEqual(result["status"], "changed")
        self.assertEqual([(e["date"], e["version"], e["added_content"]) for e in result["changes"]],
                         [("2026-10-15", "1.3.1", ["New release body."])])
        self.assertEqual(result["affected_claims"][0]["locations"], [{
            "line": 2, "heading": "Alibaba", "matched_by": ["claim_text", "source_link:S3"],
            "text": f"Previous version. [Release log]({URL})",
            "context": {"start_line": 2, "end_line": 5,
                        "text": f"Previous version. [Release log]({URL})\nReported availability only.\n\n"
                                "Actual editing quality remains unverified."}}])
        self.assertEqual(result["affected_claims"][1], {
            "claim_id": "C6", "claim": "Related judgment", "changed_source_ids": ["S3"],
            "locations": [{"line": 2, "heading": "Alibaba", "matched_by": ["source_link:S3"],
                           "text": f"Previous version. [Release log]({URL})",
                           "context_ref": {"claim_id": "C5", "line": 2}}], "location_status": "matched"})
        self.assertEqual(self.baseline.read_text(encoding="utf-8"), OLD)
        self.assertEqual((self.root / "report.md").read_bytes(), report_before)

    def test_unchanged_ignores_web_export_markup_and_stops(self):
        self.baseline.write_text("L22: 2026年10月09日\nL24: 千问办公 1.2.5\nL26: * Previous release body.\n", encoding="utf-8")
        with patch("release_updates.fetch_log", return_value=OLD), patch("release_updates.impact_view") as locate:
            result = self.check()
        self.assertEqual(result["status"], "unchanged")
        self.assertEqual(result["changes"], [])
        locate.assert_not_called()

    def test_site_footer_changes_leave_real_release_changes_visible(self):
        page = ("<html><body><main><article><h2>2026-10-09</h2><h3>1.2.5</h3>"
                "<p>Previous release body.</p><footer>Release author: QA</footer></article></main>"
                "<footer><nav>Previous link</nav></footer></body></html>")
        self.baseline.write_text(page, encoding="utf-8")
        refreshed = page.replace("Previous link", "New link")
        with patch("release_updates.fetch_log", return_value=refreshed):
            self.assertEqual(self.check()["status"], "unchanged")
        with patch("release_updates.fetch_log", return_value=refreshed.replace("author: QA", "author: Docs")):
            change, = self.check()["changes"]
            self.assertEqual(change["added_content"], ["Release author: Docs"])
            self.assertEqual(change["removed_content"], ["Release author: QA"])

    def test_failed_read_is_not_unchanged(self):
        with patch("release_updates.fetch_log", side_effect=URLError("fixture network failure")):
            result = self.check()
        self.assertFalse(result["ok"])
        self.assertEqual((result["status"], result["phase"]), ("failed", "fetch"))
        self.assertIn("fixture network failure", result["error"])
        self.assertEqual(self.baseline.read_text(encoding="utf-8"), OLD)


class PublicReleaseAddressTests(unittest.TestCase):
    def test_rejects_local_names_and_non_public_dns_before_connecting(self):
        public = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("93.184.216.34", 443))
        private = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 443))
        private_v6 = (socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("::1", 443, 0, 0))
        with patch("release_updates.socket.socket") as connect:
            with patch("release_updates.socket.getaddrinfo") as resolve:
                for url in ("https://127.0.0.1./log", "https://service.internal./log"):
                    with self.subTest(url=url), self.assertRaisesRegex(ValueError, "url:"):
                        release_updates.fetch_log(url)
                resolve.assert_not_called()
            for addresses in ([private], [public, private], [private_v6]):
                with self.subTest(addresses=addresses), patch("release_updates.socket.getaddrinfo", return_value=addresses):
                    with self.assertRaisesRegex(ValueError, "non-public address"):
                        release_updates.fetch_log("https://updates.example.org/log")
            connect.assert_not_called()

    def test_public_fetch_pins_address_and_preserves_https_hostname(self):
        public = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("93.184.216.34", 443))
        changed_dns = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 443))
        body = b"Public release notes."
        response = (b"HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\n"
                    b"Connection: close\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)
        with patch("release_updates.socket.socket") as create, \
                patch("release_updates.socket.getaddrinfo", side_effect=[[public], [changed_dns]]) as resolve, \
                patch("ssl.SSLContext.wrap_socket", autospec=True) as tls, \
                patch.dict(os.environ, {"https_proxy": "http://127.0.0.1:8080", "HTTPS_PROXY": "http://127.0.0.1:8080"}):
            connection = create.return_value
            connection.makefile.return_value = io.BytesIO(response)
            tls.return_value = connection
            self.assertEqual(release_updates.fetch_log("https://Updates.Example.org./log?channel=stable"), body.decode())
            resolve.assert_called_once_with("updates.example.org", 443, type=socket.SOCK_STREAM)
            connection.connect.assert_called_once_with(public[4])
            connection.settimeout.assert_called_once_with(20)
            context = tls.call_args.args[0]
            self.assertTrue(context.check_hostname)
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
            self.assertEqual(tls.call_args.kwargs["server_hostname"], "updates.example.org")
            request = b"".join(call.args[0] for call in connection.sendall.call_args_list)
            self.assertIn(b"GET /log?channel=stable HTTP/1.1\r\n", request)
            self.assertIn(b"Host: updates.example.org\r\n", request)


if __name__ == "__main__":
    unittest.main()
