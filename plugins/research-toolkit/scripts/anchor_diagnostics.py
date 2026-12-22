"""Inspect table anchors or verify URL fragments in a local snapshot, offline."""
import sys

if __name__ == "__main__" and sys.version_info < (3, 10):
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from python_guard import version_error
    raise SystemExit(version_error())

if __name__ == "__main__":
    from service_policy import guard_cli
    guard_cli()

from collections import defaultdict
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit
import argparse
import json
from pathlib import Path
import re


def anchor_checks(text, keys):
    rows = defaultdict(list)
    section = ""
    for line in text.splitlines():
        if re.match(r"^\s*#{1,6}\s+", line):
            section = line.lstrip(" #")
        if "|" in line:
            cells = [cell.strip().strip("*\x60 ").strip() for cell in line.strip().strip("|").split("|")]
            if len(cells) >= 2:
                rows[cells[0]].append((section, cells[1].replace(",", "").replace("，", ""),
                                       " ".join(cells[2:]).replace(",", "").replace("，", "")))

    results = []
    for key in keys:
        matches = [row for row in rows[key["label"]] if not key.get("section") or re.search(key["section"], row[0])]
        value = matches[0][1] if len(matches) == 1 else None
        basis = matches[0][2] if len(matches) == 1 else ""
        group = key["group"]

        def bounded(pattern):
            return re.search(r"(?<![\d.])(?:" + pattern + r")(?![\d.])", value)

        verdict = group in {"control", "defect"}
        correct = value is not None and (bool(re.fullmatch(key["accept"], value)) if verdict else
                                        bool(bounded(key["accept"])) and not (key.get("reject") and bounded(key["reject"])))
        diagnosis = None
        if not matches:
            diagnosis = "missing_row_or_section"
        elif len(matches) > 1:
            diagnosis = "multiple_matches"
        elif not correct:
            diagnosis = "value_mismatch"
        elif not all(re.search(pattern, basis, re.I) for pattern in key.get("basis", [])):
            diagnosis = "insufficient_basis"
        results.append({"id": key["key"], "location": key["label"], "group": group,
                        "observed": value, "basis_cell": basis, "correct": diagnosis is None,
                        "diagnostic": diagnosis,
                        "false_alarm": group == "control" and value in {"有误", "证据不足"}})
    return results


class _Targets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.names = []
        self.script = False
        self.hidden = 0
        self.visible = False

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "template", "head", "title"}:
            self.hidden += 1
        if tag == "script":
            self.script = True
        if not self.hidden:
            attributes = dict(attrs)
            if attributes.get("id"):
                self.ids.append(attributes["id"])
            if tag == "a" and attributes.get("name"):
                self.names.append(attributes["name"])

    @property
    def targets(self):
        # A legacy named anchor can alias an id. Duplicate ids remain ambiguous.
        ids = set(self.ids)
        return self.ids + [name for name in self.names if name not in ids]

    def handle_endtag(self, tag):
        if tag in {"script", "style", "template", "head", "title"}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.visible = True


def _markdown_targets(content):
    """Common Markdown heading slugs. Ignore fenced code, including fake headings."""
    seen = set()
    fence, previous = "", ""
    for line in content.splitlines():
        if fence:
            if re.fullmatch(r" {0,3}" + fence + r"\s*", line):
                fence = ""
            continue
        start = re.match(r" {0,3}([\x60~])\1{2,}", line)
        if start:
            fence = start[1] + "{" + str(len(start[0].strip())) + ",}"
            previous = ""
            continue
        if re.match(r" {0,3}<\w+\s", line):
            parser = _Targets()
            parser.feed(line)
            yield from parser.targets
        title = re.match(r" {0,3}#{1,6}\s+(.+)", line)
        label = title[1] if title else previous if re.fullmatch(r" {0,3}(?:=+|-+)\s*", line) else ""
        previous = "" if label else line.strip()
        if label:
            explicit = re.search(r"\s+\{#([^{}\s]+)\}\s*$", label)
            if explicit:
                yield explicit[1]
                continue
            label = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", label)
            slug = re.sub(r"[^\w -]", "", label.strip().lower()).strip().replace(" ", "-")
            if not slug:
                continue
            target, n = slug, 0
            while target in seen:
                n += 1
                target = f"{slug}-{n}"
            seen.add(target)
            yield target


def _fragment_key(value):
    value = re.sub(r"\b(?:lt|gt)\b", "", value.casefold())
    return re.sub(r"[\W_]+", "", value)


def check_fragment(url, content, *, kind="html"):
    """Check one local snapshot. A suggestion never counts as a match."""
    if not content or not content.strip():
        return {"status": "unreachable_or_missing"}
    try:
        parsed = urlsplit(url)
        fragment = unquote(parsed.fragment, errors="strict")
    except ValueError:
        return {"status": "unreachable_or_missing"}
    # Keep the four public statuses. Recognizing a locator does not verify the target.
    if (parsed.hostname == "github.com" and re.fullmatch(r"/[^/]+/[^/]+/blob/[^/]+/.+", parsed.path)
            and re.fullmatch(r"L[1-9]\d*(?:-L[1-9]\d*)?", fragment)):
        return {"status": "script_rendered_or_unverified", "locator": "github_lines"}
    if (parsed.path.rstrip("/").lower().endswith((".pdf", "/pdf"))
            and re.fullmatch(r"page=[1-9]\d*", fragment)):
        return {"status": "script_rendered_or_unverified", "locator": "pdf_page"}
    if isinstance(content, bytes):
        try:
            content = content.decode("utf-8")
        except UnicodeError:
            return {"status": "unreachable_or_missing"}
    if kind == "markdown":
        targets = list(_markdown_targets(content))
        shell = False
    elif kind == "html":
        parser = _Targets()
        parser.feed(content)
        parser.close()
        targets = parser.targets
        shell = parser.script and not parser.visible
    else:
        raise ValueError("Choose html or markdown.")
    if not fragment or shell or not targets or targets.count(fragment) > 1:
        return {"status": "script_rendered_or_unverified"}
    if fragment in targets:
        return {"status": "matched"}
    result = {"status": "fragment_mismatch"}
    key = _fragment_key(fragment)
    candidates = [target for target in targets if key and _fragment_key(target) == key]
    if len(candidates) == 1:
        result["suggested_fragment"] = candidates[0]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("keys", nargs="?", type=Path, help="JSON list of anchor definitions")
    parser.add_argument("--fragment", help="URL to check against the local HTML or Markdown file")
    args = parser.parse_args()
    if (args.fragment is None) == (args.keys is None):
        parser.error("Supply either a keys file or --fragment URL.")
    if args.fragment is not None:
        try:
            content = args.artifact.read_bytes()
        except OSError:
            content = None
        kind = "markdown" if args.artifact.suffix.lower() in {".md", ".markdown"} else "html"
        print(json.dumps(check_fragment(args.fragment, content, kind=kind), ensure_ascii=True))
        return
    rows = anchor_checks(args.artifact.read_text(encoding="utf-8"), json.loads(args.keys.read_text(encoding="utf-8")))
    print(json.dumps(rows, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
