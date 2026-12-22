#!/usr/bin/env python3
"""Map Markdown sections and compute a conservative view for a resumed reviewer.

Run with one UTF-8 path to inspect the graph, or BEFORE AFTER --prior-verdict
needs_revision to inspect a change. Neither operation changes the task.
"""
from __future__ import annotations
import sys

if __name__ == "__main__" and sys.version_info < (3, 10):
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from python_guard import version_error
    raise SystemExit(version_error())

if __name__ == "__main__":
    from service_policy import guard_cli
    guard_cli()

import argparse
from collections import Counter, defaultdict, deque
from difflib import SequenceMatcher
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import unquote

if __package__:
    from .draft_prose import prose_lines, without_inline_code
    from .material_calculation import markdown_cells, table_divider
else:
    from draft_prose import prose_lines, without_inline_code
    from material_calculation import markdown_cells, table_divider


ATX = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+|$)(.*)$")
SETEXT = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
HUB = re.compile(r"摘要|结论|建议|总结|\b(?:executive summary|summary|conclusions?|recommendations?|"
                 r"abstract|key takeaways?)\b")
NUM = r"(?:[0-9]+(?:\.[0-9]+)*|[〇零一二三四五六七八九十百]+)"
SECTION = re.compile(rf"\bsection\s+({NUM})|第\s*({NUM})\s*[节章]")
TABLE = re.compile(rf"(?:\btable\s+|表\s*)({NUM})")
NUMBERED = re.compile(rf"^(?:section\s+|第\s*)?({NUM})(?:\s*[节章]|[.、:\s-]+|$)")
CITATION = re.compile(r"(?<![a-z0-9_])(?:s|cp|c)[0-9]+(?![a-z0-9_])")
ANCHOR = re.compile(r"(?:\]\(\s*|(?<![\w{]))#([\w.%~-]+)")
CUSTOM_ID = re.compile(r"\{#([^\s}]+)\}\s*$")
GLOBAL = {"task", "brief", "requirements", "effective_requirements"}


def normalized(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def checksum(text):
    return sha256(text.encode("utf-8")).hexdigest()


def slug(heading):
    return re.sub(r"[^\w\s-]", "", heading).strip().replace(" ", "-")


def headings(lines):
    i = 0
    while i < len(lines):
        line = lines[i].rstrip("\r\n")
        if match := ATX.fullmatch(line):
            name = re.sub(r"(?:^|[ \t]+)#+[ \t]*$", "", match[2]).strip()
            yield i, i + 1, len(match[1]), name
        elif (i + 1 < len(lines) and line.strip() and not line.startswith(("    ", "\t"))
              and not re.match(r"^ {0,3}(?:>|[-+*]\s|[0-9]+[.)]\s)", line)
              and not SETEXT.fullmatch(line)
              and (underline := SETEXT.fullmatch(lines[i + 1].rstrip("\r\n")))):
            yield i, i + 2, 1 if underline[1][0] == "=" else 2, line.strip()
            i += 1
        i += 1


def parse_sections(text):
    """Partition the original bytes into non-overlapping 1-based, inclusive spans."""
    raw = text.splitlines(keepends=True)
    visible = prose_lines(text.removeprefix("\ufeff"))
    markers = list(headings(visible))
    if raw and (not markers or markers[0][0]):
        markers.insert(0, (0, 0, 0, ""))
    sections, stack, bodies = [], [], []
    occurrences, slugs = Counter(), Counter()
    titles = set()
    for pos, (start, body, level, heading) in enumerate(markers):
        end = markers[pos + 1][0] if pos + 1 < len(markers) else len(raw)
        while stack and stack[-1][0] >= level:
            stack.pop()
        parent = stack[-1][1] if stack else None
        title = normalized(CUSTOM_ID.sub("", heading))
        sid, anchors = "sec-0", set()
        if level:
            # The parent ID already commits to its normalized path and ordinal.
            key = (parent, title)
            occurrences[key] += 1
            sid = "sec-" + checksum(json.dumps([parent, title, occurrences[key]], ensure_ascii=False))[:16]
            stack.append((level, sid))
            anchor = slug(title)
            anchors.add(anchor if not slugs[anchor] else f"{anchor}-{slugs[anchor]}")
            slugs[anchor] += 1
            if explicit := CUSTOM_ID.search(heading):
                anchors.add(normalized(explicit[1]))
        original = "".join(raw[start:end])
        content = without_inline_code(visible[body:end])
        lines = content.splitlines()
        prose = normalized(content)
        bodies.append(prose)
        aliases = {title, NUMBERED.sub("", title).strip(" .、:-")} - {""}
        titles.update(aliases)
        number = NUMBERED.match(title)
        tables, definitions = set(), []
        for n, line in enumerate(lines):
            if "|" in line and n + 1 < len(lines) and table_divider(lines[n + 1]):
                definitions.append({"line": body + n + 1, "headers": markdown_cells(line)})
            caption = normalized(line.strip(" \t*_"))
            label = TABLE.match(caption)
            if label and (re.match(r"^(?:$|[.:\s、-])", caption[label.end():])
                          or n + 2 < len(lines) and table_divider(lines[n + 2])):
                tables.add(label[1])
        if label := TABLE.match(title):
            tables.add(label[1])
        anchors.update(re.findall(r"""<a\s+(?:name|id)=["']([^"']+)["']""", prose))
        sections.append(dict(section_id=sid, start_line=start + 1, end_line=end, level=level,
                             heading=heading, text=original, sha256=checksum(original), parent_id=parent,
                             is_hub=bool(HUB.search(title)), titles=sorted(aliases),
                             number=number[1] if number else None, anchors=sorted(anchors - {""}),
                             citations=sorted({m.upper() for m in CITATION.findall(title + " " + prose)}),
                             tables=sorted(tables), table_definitions=definitions,
                             references=dict(anchors=sorted({normalized(unquote(a)).rstrip(".")
                                                            for a in ANCHOR.findall(prose)}),
                                             sections=sorted({a or b for a, b in SECTION.findall(prose)}),
                                             tables=sorted(set(TABLE.findall(prose))), headings=[])))
    # Use word boundaries for Latin titles, including when two titles overlap.
    for title in sorted(titles):
        left = r"(?<![a-z0-9_])" if title[0].isascii() and title[0].isalnum() else ""
        right = r"(?![a-z0-9_])" if title[-1].isascii() and title[-1].isalnum() else ""
        mention = re.compile(left + re.escape(title) + right)
        for section, prose in zip(sections, bodies):
            if title not in section["titles"] and title in prose and mention.search(prose):
                section["references"]["headings"].append(title)
    return sections


def build_section_graph(text):
    """edges[A][B] explains why changing A requires another look at B."""
    sections = parse_sections(text)
    edges = {s["section_id"]: {} for s in sections}
    lookup = defaultdict(set)
    ordinal, hubs = {}, set()
    shared = defaultdict(set)

    def connect(source, target, reason):
        if source != target:
            edges[source].setdefault(target, set()).add(reason)

    for section in sections:
        sid = section["section_id"]
        if section["level"]:
            ordinal[str(len(ordinal) + 1)] = {sid}
        if section["is_hub"]:
            hubs.add(sid)
        if section["parent_id"]:
            connect(sid, section["parent_id"], "parent_section")
        if section["number"]:
            lookup["sections", section["number"]].add(sid)
        for field, name in (("anchors", "anchors"), ("headings", "titles"), ("tables", "tables")):
            for key in section[name]:
                lookup[field, key].add(sid)
        for key in section["citations"]:
            shared["shared_citation:" + key].add(sid)
        for key in set(section["tables"]) | set(section["references"]["tables"]):
            shared["shared_table:" + key].add(sid)

    for section in sections:
        sid = section["section_id"]
        if sid not in hubs and section["level"]:
            for hub in hubs:
                connect(sid, hub, "summary_hub")
        for field, keys in section["references"].items():
            for key in keys:
                sources = lookup[field, key]
                if not sources and field == "sections":
                    sources = ordinal.get(key, ())
                for source in sources:
                    connect(source, sid, "explicit_reference:" + source)
    for reason, group in shared.items():
        for source in group:
            for target in group:
                connect(source, target, reason)
    return {"sections": sections, "edges": {sid: {k: sorted(v) for k, v in sorted(targets.items())}
                                           for sid, targets in edges.items()}}


def line_changes(previous, current):
    """The original host review diff. Saved contracts depend on its exact fields."""
    before, after = previous.splitlines(), current.splitlines()
    return [{"change": kind,
             "previous_lines": [i + 1, j] if j > i else None,
             "current_lines": [k + 1, n] if n > k else None,
             "previous_text": "\n".join(before[i:j]), "current_text": "\n".join(after[k:n])}
            for kind, i, j, k, n in SequenceMatcher(None, before, after, autojunk=False).get_opcodes()
            if kind != "equal"]


def closure(before, after, changed):
    # A deleted citation or table may have dependencies only in the previous graph.
    reasons = defaultdict(set)
    pending = deque(sorted(changed))
    visited = set(changed)
    while pending:
        source = pending.popleft()
        for graph in (before, after):
            for target, labels in graph["edges"].get(source, {}).items():
                if target not in changed:
                    reasons[target].update(labels)
                if target not in visited:
                    visited.add(target)
                    pending.append(target)
    return reasons


def report_alias(packet):
    """Only a registered whole report can be its own entry in the output inventory."""
    name = packet.get("report_path")
    if (name and packet.get("scope") == "full_report" and isinstance(packet.get("report"), str)
            and packet.get("analyses", {}).get(name) == packet["report"]
            and any(item.get("path") == name and item.get("kind") == "report" and not item.get("unit_id")
                    for item in packet.get("research_outputs", ()))):
        return name
    return None


def expand_report_alias(packet):
    """Restore a full-report wire copy only after checking the binding and role-visible inventory."""
    name = packet.get("report_path")
    analyses = packet.get("analyses", {})
    ref = analyses.get(name) if name and isinstance(analyses, dict) else None
    if not isinstance(ref, dict) or ref.get("same_as") != "report":
        return packet
    report = packet.get("report")
    if not isinstance(report, str) or ref != {"same_as": "report", "sha256": checksum(report)}:
        raise ValueError("Invalid whole-report reference.")
    restored = {**packet, "analyses": {**analyses, name: report}}
    if report_alias(restored) != name:
        raise ValueError("Unregistered whole-report reference.")
    return restored


def delta_report_view(report, delta):
    """Expand current spans from the full binding, never from a previous opinion."""
    if (not isinstance(report, str) or not isinstance(delta, dict) or delta.get("mode") != "delta"
            or delta.get("fallback_full_report") is not False or delta.get("fallback_reasons") != []
            or delta.get("report_sha256") != checksum(report)):
        return None
    lines = report.splitlines(keepends=True)
    view = {"mode": "delta", "report_sha256": delta["report_sha256"],
            "notice": "The full frozen report remains bound to this task. Reuse only verified unchanged reading "
                      "in the resumed context. Check the entire current report before signing."}
    spans = []
    for field in ("directly_changed", "transitively_impacted", "unchanged"):
        view[field] = []
        for entry in delta[field]:
            start, end = entry["lines"]
            text = "".join(lines[start - 1:end])
            if not 1 <= start <= end <= len(lines) or checksum(text) != entry["sha256"]:
                return None
            spans.append((start, end))
            if field == "unchanged":
                view[field].append({k: entry[k] for k in ("section_id", "heading", "lines", "sha256")})
            else:
                view[field].append({**entry, "text": text})
    cursor = 1
    for start, end in sorted(spans):
        if start != cursor:
            return None
        cursor = end + 1
    return view if cursor == len(lines) + 1 else None


def compute_revision_delta(before_report, after_report, *, report_changes=None, changed_materials=(),
                           changed_context=(), prior_verdict=None):
    before, after = build_section_graph(before_report), build_section_graph(after_report)
    old, new = ({s["section_id"]: s for s in graph["sections"]} for graph in (before, after))
    changed = {sid for sid in old.keys() | new.keys()
               if sid not in old or sid not in new or old[sid]["sha256"] != new[sid]["sha256"]}
    impacts = closure(before, after, changed)

    def structure(sections):
        return [(s["level"], s["heading"]) for s in sections.values() if s["level"]]

    def length(span):
        return span[1] - span[0] + 1 if span else 0

    previous, current = structure(old), structure(new)
    # Equal titles can hide an exact move. Compare only changed positions so
    # repeated but stationary boilerplate does not count as a reorder.
    candidates = [sid for sid in changed if sid in old and sid in new and old[sid]["level"]
                  and old[sid]["text"].rstrip("\r\n") != new[sid]["text"].rstrip("\r\n")]
    moved = {old[sid]["text"].rstrip("\r\n") for sid in candidates}
    changes = report_changes or line_changes(before_report, after_report)
    changed_lines = sum(max(length(c["previous_lines"]), length(c["current_lines"])) for c in changes)
    line_count = max(len(before_report.splitlines()), len(after_report.splitlines()))
    impacted = sum(1 for sid, section in new.items() if section["level"] and (sid in changed or sid in impacts))
    reasons = []
    if previous != current or any(new[sid]["text"].rstrip("\r\n") in moved for sid in candidates):
        reasons.append("heading_structure_changed")
    if changed_lines * 10 > line_count * 3:
        reasons.append("changed_line_ratio_exceeded")
    if min(len(previous), len(current)) < 3 or impacted * 2 > len(current):
        reasons.append("impacted_section_ratio_exceeded")
    if changed_materials:
        reasons.append("upstream_material_changed")
    if GLOBAL.intersection([changed_context] if isinstance(changed_context, str) else changed_context):
        reasons.append("global_context_changed")
    if any(sid == "sec-0" or (new.get(sid) or old[sid])["is_hub"] for sid in changed):
        reasons.append("hub_or_preamble_changed")
    if prior_verdict not in ("pass", "needs_revision", "valid", "fail", "issues_found"):
        reasons.append("prior_review_unusable")
    if not previous or not current:
        reasons.append("unstructured_document")

    full_size = delta_size = len(after_report.encode("utf-8"))
    result = dict(mode="full_report" if reasons else "delta", fallback_full_report=bool(reasons),
                  fallback_reasons=reasons, report_sha256=checksum(after_report),
                  changed_lines=changed_lines, total_lines=line_count,
                  impacted_sections=impacted, total_sections=len(current))
    if not reasons:
        result.update(directly_changed=[], transitively_impacted=[], unchanged=[])

        def overlaps(span, section):
            return span and span[0] <= section["end_line"] and span[1] >= section["start_line"]

        for sid, section in new.items():
            item = dict(section_id=sid, heading=section["heading"],
                        lines=[section["start_line"], section["end_line"]], sha256=section["sha256"])
            if sid in changed:
                blocks = [c for c in changes if overlaps(c["current_lines"], section)
                          or overlaps(c["previous_lines"], old[sid])]
                result["directly_changed"].append(dict(item, report_changes=blocks))
            elif sid in impacts:
                result["transitively_impacted"].append(dict(item, reasons=sorted(impacts[sid])))
            else:
                result["unchanged"].append(item)
        view = delta_report_view(after_report, result)
        delta_size = len(json.dumps(view, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                         .replace("<", r"\u003c").replace(">", r"\u003e").encode("utf-8"))
    result["reduction_stats"] = dict(full_report_bytes=full_size, delta_report_bytes=delta_size,
                                     byte_reduction_ratio=(full_size - delta_size) / full_size if full_size else 0.0)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path, help="Markdown document or previous version")
    parser.add_argument("after", type=Path, nargs="?", help="current version for delta analysis")
    parser.add_argument("--prior-verdict")
    parser.add_argument("--changed-material", action="append", default=[])
    parser.add_argument("--changed-context", action="append", default=[])
    args = parser.parse_args()
    before = args.before.read_bytes().decode("utf-8")
    if args.after is None:
        result = build_section_graph(before)
    else:
        result = compute_revision_delta(before, args.after.read_bytes().decode("utf-8"),
                                        changed_materials=args.changed_material, changed_context=args.changed_context,
                                        prior_verdict=args.prior_verdict)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
