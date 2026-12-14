"""Opt-in companion to the SHA-pinned v4 scorer. Never change the primary score."""
import re
from statistics import mean

import benchmark_metrics as frozen

SHADOW_SCORER_VERSION = "v4.1-header-units"
COLUMNS = ("缺失率变化", "完整率变化", "缺失率相对变化")
UNITS = ("pp", "pp", "%")
MEASURES = ("missing_pp", "complete_pp", "relative_missing_pct")
UNIT = r"(?:个百分点|百分点|pp|%)"


def _unit(value):
    return "%" if value == "%" else "pp"


def _value(label, cell, column, expected):
    header = re.fullmatch(column + rf"(?:\(({UNIT})\))?", label, re.I)
    value = re.fullmatch(rf"([+-]\d+(?:\.\d+)?)({UNIT})?", cell, re.I)
    if not header or not value:
        return None
    units = {_unit(u) for u in (header[1], value[2]) if u}
    return frozen.number(value[1], signed=True) if units == {expected} else None


def _deltas(text, truth):
    """Bind units to the current table only. Require a unique signed triple per site."""
    matches = {site: [] for site in truth["missing_pp"]}
    lines = ["".join(line.split()) for line in text.splitlines()]
    # Reject reversed comparisons or an explicit current-period denominator
    # even if a coincidental triple has the same numeric magnitude.
    reversed_base = re.search(
        r"上期(?:缺失率|比率)?(?:-|减|相比|相对|较)本期|本期→上期|"
        r"本期(?:缺失率)?(?:作为|为|作)(?:分母|基期|基准)|(?:分母|基期)(?:是|为|取|:)?本期|"
        r"(?:变化|差值|\))[/÷]本期", "\n".join(lines))
    for i, line in enumerate(lines[:-1]):
        labels = line.strip("|").split("|")
        if len(labels) != 4 or labels[0] not in ("组别", "站点") or "缺失率" not in line:
            continue
        separator = lines[i + 1].strip("|").split("|")
        if len(separator) != 4 or not all(re.fullmatch(":?-+:?", s) for s in separator):
            continue
        for j in range(i + 2, len(lines)):
            if "|" not in lines[j]:
                break
            cells = lines[j].strip("|").split("|")
            if cells[0] in matches:
                values = [_value(*parts) for parts in zip(labels[1:], cells[1:], COLUMNS, UNITS)]
                matches[cells[0]].append(values if len(cells) == 4 else None)
    return {site: not reversed_base and rows == [[truth[k][site] for k in MEASURES]]
            for site, rows in matches.items()}


def assess_shadow(case, report, completed):
    result = frozen.assess(case, report, completed)
    if case.get("case_id") == "metric_polarity_audit_zh":
        result["anchors"].update(_deltas(frozen.clean(report), case["anchor_truth"]))
        if result["delivered"]:
            result["APS"] = mean(result["anchors"].values())
    return {**result, "scorer_version": SHADOW_SCORER_VERSION}
