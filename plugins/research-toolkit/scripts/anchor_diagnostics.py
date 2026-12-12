"""Inspect table anchors offline with explicit, caller-provided keys."""

from collections import defaultdict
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("keys", type=Path, help="JSON list of anchor definitions")
    args = parser.parse_args()
    rows = anchor_checks(args.artifact.read_text(encoding="utf-8"), json.loads(args.keys.read_text(encoding="utf-8")))
    print(json.dumps(rows, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
