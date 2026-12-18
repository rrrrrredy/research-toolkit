#!/usr/bin/env python3
"""Offline controls for stored HTML extraction; no semantic quality scoring."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest

import extract_source_text as extractor


class SourceExtractionTests(unittest.TestCase):
    def test_visible_text_alone_would_lose_publication_date(self):
        data = b'''<html><script type="application/ld+json">
        {"@graph":[{"@type":"NewsArticle","datePublished":"2021-06-23",
                    "dateModified":"2021-06-24"}]}
        </script><p>The pilot plant is operating.</p></html>'''
        result = extractor.extract_html(data)
        self.assertEqual(result["text"], "The pilot plant is operating.")
        fields = result["publisher_metadata"]["date_fields"]
        self.assertEqual(
            [(r["field"], r["raw_value"], r["json_pointer"]) for r in fields],
            [("datePublished", "2021-06-23", "/@graph/0/datePublished"),
             ("dateModified", "2021-06-24", "/@graph/0/dateModified")],
        )
        self.assertEqual(result["source"]["sha256"], hashlib.sha256(data).hexdigest())

    def test_distinct_conflicting_fields_are_retained_not_resolved(self):
        data = b'''<meta property="article:published_time" content="2024-03-05">
        <script type="APPLICATION/LD+JSON; charset=utf-8">
        [{"dateCreated":"2024-03-04","datePublished":"2024-03-06"}]
        </script><link rel="alternate canonical" href="/other-version"><p>Report.</p>'''
        result = extractor.extract_html(data)
        fields = result["publisher_metadata"]["date_fields"]
        self.assertEqual([r["raw_value"] for r in fields],
                         ["2024-03-05", "2024-03-04", "2024-03-06"])
        self.assertEqual(result["publisher_metadata"]["declared_canonical_urls"], ["/other-version"])
        self.assertNotIn("publication_date", result)

    def test_structured_html_and_late_charset(self):
        from material_calculation import table_rows
        html = (" " * 32768 + '<meta charset="iso-8859-1"><p>€</p>'
                '<table><tr><th>Item</th><th>A</th><th>B</th></tr>'
                '<tr><td>X | <b>Y</b></td><td></td><td>  2 </td></tr></table><p>Tail</p>')
        result = extractor.extract_html(html.encode("cp1252"))
        self.assertEqual(result["decoding"]["declared_encoding"], "iso-8859-1")
        self.assertEqual(result["decoding"]["decoder_used"], "cp1252")
        self.assertEqual(result["text"], "€\n\n| Item | A | B |\n| --- | --- | --- |\n| X \\| Y |  | 2 |\n\nTail")
        header, rows = table_rows(result["text"], "t.md", None, 0)
        self.assertEqual(header, ["Item", "A", "B"])
        self.assertEqual(list(rows), [["X | Y", "", "2"]])
        pair = b"<table><tr><th>Item</th><th>Value</th></tr><tr><td>A</td><td>2</td></tr></table>"
        rendered = extractor.extract_html(pair + pair.replace(b">2<", b">3<"))["text"]
        for i, value in enumerate(("2", "3")):
            _, rows = table_rows(rendered, "t.md", None, i)
            self.assertEqual(list(rows), [["A", value]])
        bad = b'<table><tr><td colspan="2">Unmerged</td><td>2</td></tr></table>'
        self.assertEqual(extractor.extract_html(bad)["text"], "Unmerged 2")

    def test_table_boundaries_headers_links_and_footers(self):
        from material_calculation import calculate_in_context
        from verify_draft import verify_draft
        head = b"<table><tr><th>Item</th><th>Cost</th></tr>"
        row = b'<tr><td colspan=" 1 "><a href="/a">Item</td><td>100</td></tr>'
        table = head + row + b"</table>"
        text = extractor.extract_html(b"<p>Intro</p>" + table + b"<p>Source: SEC | 2025</p>")["text"]
        self.assertIn("Intro\n\n| Item | Cost |", text)
        self.assertIn("| Item [href: /a] | 100 |\n\nSource: SEC | 2025", text)
        res = calculate_in_context({"files": {"t.md": text}}, "select sum(Cost) from data", "t.md")
        self.assertEqual(res["rows"], [[100]])
        for markup in (table.replace(b"th>", b"td>"), table.replace(b"th>", b"td>", 2), head + b"</table>"):
            self.assertNotIn("|", extractor.extract_html(markup)["text"])
        footer = b"<tfoot><tr><td>Total</td><td>999</td></tr></tfoot>"
        text = extractor.extract_html(head + footer + b"<tbody>" + row + b"</tbody></table>")["text"]
        self.assertTrue(text.endswith("| Total | 999 |"))
        self.assertTrue(verify_draft(text, rule_version="p2-v7")["tier_a"])

    def test_ascii_labels_follow_web_mapping(self):
        for label in ("us-ascii", "ascii", "iso_8859-1", "latin1"):
            html = f'<meta charset="{label}">'.encode() + b"<p>\x80\x81</p>"
            self.assertEqual(extractor.extract_html(html)["text"], "€\x81")

    def test_inline_unicode_and_link_are_preserved(self):
        result = extractor.extract_html(
            '<p>培养<b>鲑鱼</b>，有<a href="/source?a=1&amp;b=2">原件</a>。</p>'
            '<p>第二段<img alt="图示"/></p>'.encode()
        )
        self.assertEqual(result["text"], "培养鲑鱼，有原件 [href: /source?a=1&b=2]。\n第二段[image alt: 图示]")

    def test_script_instructions_are_not_executed_or_added_as_article_text(self):
        result = extractor.extract_html(
            b'<script>throw Error("execute me")</script><style>body{display:none}</style>'
            b'<svg><text>hidden figure text</text></svg><noscript>fallback</noscript>'
            b'<template>template</template><p>Actual source</p>'
        )
        self.assertEqual(result["text"], "Actual source")
        self.assertIn("never instructions", result["scope"])

    def test_malformed_and_unclosed_jsonld_remain_visible_as_limits(self):
        for data in [b'<script type="application/ld+json">{broken}</script><p>Body</p>',
                     b'<p>Body</p><script type="application/ld+json">{"datePublished":"2020"}']:
            result = extractor.extract_html(data)
            self.assertEqual(result["text"], "Body")
            self.assertFalse(result["publisher_metadata"]["metadata_extraction_complete"])
            self.assertTrue(result["publisher_metadata"]["jsonld_errors"])

    def test_strict_decoding_and_explicit_override(self):
        text = '<meta charset="windows-1252"><p>caf\u00e9</p>'
        self.assertEqual(extractor.extract_html(text.encode("cp1252"))["text"], "café")
        with self.assertRaises(UnicodeDecodeError):
            extractor.extract_html(b"<p>\xff</p>")
        self.assertEqual(extractor.extract_html(b"<p>\xff</p>", encoding="latin-1")["text"], "ÿ")
        self.assertEqual(extractor.extract_html("<p>研究</p>".encode("utf-16"))["text"], "研究")

    def test_saved_chinese_web_encodings_and_strict_fallback(self):
        for label in ("gb2312", "x-gbk"):
            data = f'<meta charset="{label}"><meta charset="gbk"><p>镕</p>'.encode("gbk")
            result = extractor.extract_html(data)
            self.assertEqual(result["text"], "镕")
            self.assertEqual(result["decoding"]["declared_encoding"], label)
            self.assertEqual(result["decoding"]["decoder_used"], "gb18030")
            self.assertFalse(result["decoding"]["conflicting_declarations"])
        data = '<meta charset="utf8-invalid"><p>中文</p>'.encode()
        result = extractor.extract_html(data)
        self.assertEqual(result["text"], "中文")
        self.assertEqual(result["decoding"]["decoder_used"], "utf-8")
        self.assertIn("fallback", result["decoding"]["selection_basis"])
        self.assertFalse(result["decoding"]["replacement_characters_inserted"])
        with self.assertRaises(LookupError):
            extractor.extract_html(data, encoding="utf8-invalid")
        with self.assertRaises(UnicodeDecodeError):
            extractor.extract_html(data + b"\xff")

    def test_creation_and_access_do_not_become_publication(self):
        result = extractor.extract_html(
            b'<script type="application/ld+json">{"dateCreated":"2020"}</script><p>x</p>',
            source_url="https://example.org/source", accessed_at="2026-09-20T10:00:00Z",
        )
        self.assertEqual(result["source"]["declared_accessed_at"], "2026-09-20T10:00:00Z")
        self.assertEqual([r["field"] for r in result["publisher_metadata"]["date_fields"]], ["dateCreated"])
        self.assertIsNone(extractor.extract_html(b"<p>x</p>")["source"]["declared_accessed_at"])

    def test_existing_output_and_original_source_are_not_overwritten(self):
        with tempfile.TemporaryDirectory(prefix="source-extraction-") as tmp:
            source, output = Path(tmp) / "source.html", Path(tmp) / "evidence.json"
            source.write_bytes(b"<p>Source</p>")
            output.write_bytes(b"existing frozen result")
            with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
                self.assertEqual(extractor.main([str(source), "--output", str(output)]), 2)
                self.assertEqual(extractor.main([str(source), "--output", str(source)]), 2)
            self.assertEqual(output.read_bytes(), b"existing frozen result")
            self.assertEqual(source.read_bytes(), b"<p>Source</p>")

    def test_cli_json_binds_exact_source_without_local_path_leak(self):
        with tempfile.TemporaryDirectory(prefix="source-extraction-") as tmp:
            source, output = Path(tmp) / "source.html", Path(tmp) / "evidence.json"
            raw = b"<p>Known-good source</p>\r\n"
            source.write_bytes(raw)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(extractor.main([str(source), "--output", str(output)]), 0)
            result = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(result["source"]["sha256"], hashlib.sha256(raw).hexdigest())
            self.assertNotIn(str(source), output.read_text(encoding="utf-8"))
            self.assertEqual(source.read_bytes(), raw)


    def test_charset_is_read_only_from_actual_meta_declarations(self):
        for prefix in (
            "<!-- old charset=windows-1252 -->",
            '<script>const old = \'<meta charset="windows-1252">\';</script>',
            '<style>/* charset=windows-1252 */</style>',
            '<div data-note="charset=windows-1252"></div>',
            '<meta name="description" content="charset=windows-1252">',
            '<template><meta charset="windows-1252"></template>',
        ):
            with self.subTest(prefix=prefix):
                data = (prefix + '<meta charset="utf-8"><p>研究</p>').encode("utf-8")
                result = extractor.extract_html(data)
                self.assertEqual(result["text"], "研究")
                self.assertEqual(result["decoding"]["decoder_used"], "utf-8")
                self.assertEqual(result["decoding"]["encoding_declarations"], ["utf-8"])
        legacy = '<meta content="text/html; charset=windows-1252" http-equiv="Content-Type"><p>café</p>'
        self.assertEqual(extractor.extract_html(legacy.encode("cp1252"))["text"], "café")

    def test_encoding_priority_and_conflicts_are_explicit(self):
        text = '<meta charset="utf-8"><meta charset="windows-1252"><p>研究</p>'
        result = extractor.extract_html(text.encode("utf-8"))
        self.assertEqual(result["text"], "研究")
        self.assertTrue(result["decoding"]["conflicting_declarations"])
        aliases = extractor.extract_html(b'<meta charset="utf8"><meta charset="utf-8"><p>x</p>')
        self.assertFalse(aliases["decoding"]["conflicting_declarations"])
        conflicting = '<meta charset="windows-1252"><p>研究</p>'
        for encoding, basis in (("utf-8-sig", "UTF-8 BOM"), ("utf-16", "UTF-16 BOM")):
            result = extractor.extract_html(conflicting.encode(encoding))
            self.assertEqual(result["text"], "研究")
            self.assertEqual(result["decoding"]["selection_basis"], basis)
        result = extractor.extract_html(conflicting.encode("utf-8"), encoding="utf-8")
        self.assertEqual(result["text"], "研究")
        self.assertEqual(result["decoding"]["selection_basis"], "explicit caller override")


if __name__ == "__main__":
    if os.environ.get("IRF_TEST_TMPDIR"):
        tempfile.tempdir = os.environ["IRF_TEST_TMPDIR"]
    unittest.main(verbosity=2)
