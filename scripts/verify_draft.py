#!/usr/bin/env python3
"""Read-only draft observations. Table indexes start at zero, manuscript lines at one."""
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
import ast
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Context, Decimal, ROUND_CEILING, ROUND_FLOOR, localcontext
import json
from pathlib import Path
import re
from time import perf_counter
import unicodedata

if __name__ == "__main__":
    sys.dont_write_bytecode = True

from anchor_diagnostics import anchor_checks
from calc_ledger import LEDGER, verify_calc_ledger
from check_delivery import inspect_csv_text
from draft_prose import PRIVATE_CITATION, prose_lines, repeated_paragraphs, without_inline_code
from material_calculation import _structure_lines, draft_structure, markdown_cells
from task_storage import safe_path

SUPPORTED_RULE_VERSIONS = ("p2-v1", "p2-v2", "p2-v3", "p2-v4", "p2-v5", "p2-v6")
RULE_VERSION = "p2-v6"
# Only released versions may occur in frozen review plans. The standalone
# verifier can also run explicitly requested preview rules.
RULE_CAPABILITIES = {"p2-v1": frozenset(), "p2-v2": frozenset({"inline", "legacy"}),
                     "p2-v3": frozenset({"inline"})}
RULE_CAPABILITIES["p2-v4"] = RULE_CAPABILITIES["p2-v3"] | {"extended"}
RULE_CAPABILITIES["p2-v5"] = RULE_CAPABILITIES["p2-v4"] | {"billing"}
RULE_CAPABILITIES["p2-v6"] = RULE_CAPABILITIES["p2-v5"] | {"magnitudes"}
RULE_CAPABILITIES["p2-v7"] = RULE_CAPABILITIES["p2-v6"] | {
    "cny_gbp_units", "cross_section_table_prose", "descriptive_table_non_additive", "structured_note_exemption"}

PLACEHOLDER = re.compile(r"(?<!\w)(?:TODO|TBD)(?!\w)|\[待补充\]|\{\{[^{}\n]+\}\}")
REFERENCE = re.compile(r"\[((?:S|CP)\d+)\](?!\(|:)")
TOTAL = {"合计", "总计", "total", "sum"}
NON_ADDITIVE = re.compile(r"率|比例|占比|均值|平均|人均|增速|增长|同比|环比|单价|指数|倍数|年份|编号|中位数|"
                          r"\b(?:rate|ratio|mean|average|avg|growth|percent\w*|index|per|price|median|year|id)\b")
UNITS = r"个百分点|百分点|百分點|percentage points?|pp|%|亿美元|万美元|美元|亿元|万元|元|万人|人|件|台|吨|kg|usd|cny|万|亿"
HEADER_UNIT = re.compile(rf"(?:\s*\(|\s+|(?<=[\u4e00-\u9fff])|(?=%))({UNITS})\)?$")
NUMBER = re.compile(rf"([+$¥-]{{0,2}})((?:[0-9]{{1,3}}(?:,[0-9]{{3}})+|[0-9]+)(?:\.[0-9]+)?)\s*({UNITS})?")
RANGE = re.compile(r"\d\s*(?:%|万元|亿元|元)?\s*(?:[-–—~至到]|\.\.)\s*[+-]?\d")
APPROX = re.compile(r"^(?:大?约|近|[~≈<>≤≥]|about\b|approx\b)")
UNIT_NAMES = {"个百分点": "pp", "百分点": "pp", "百分點": "pp", "percentage points": "pp", "percentage point": "pp",
              "$": "usd", "美元": "usd", "¥": "元", "cny": "元"}
METRIC = re.compile(r"缺失率|完整率|missing(?:ness)? rate|completeness(?: rate)?|completion rate")
CAP = {"cap", "limit", "budget", "budget cap", "上限", "预算上限", "限额", "预算"}
ACTUAL = {"current", "actual", "used", "current cost", "cost", "当前", "当前值", "当前支出", "实际", "实际值", "支出", "成本"}
PRIOR = {"prior", "previous", "base", "baseline", "previous period", "上期", "基期", "原值"}
CURRENT = {"current", "current period", "本期", "当期", "当前", "现值"}
REVENUE = {"revenue", "income", "收入", "营收"}
COST = {"cost", "costs", "成本"}
HEADROOM = {"headroom", "budget headroom", "余量", "预算余量", "剩余额度"}
NET = {"net", "net amount", "净额"}
DIFFERENCE = {"difference", "差额", "差值"}
CHANGE = {"change", "delta", "变化", "变动", "变化值", "增减", "增减额", "变化量", "变动值"}
RELATIVE = {"relative change", "growth", "growth rate", "percent change", "percentage change",
            "变化率", "增长率", "增幅", "相对变化", "相对变化率", "相对增幅", "同比增速"}


def normalize(text):
    return unicodedata.normalize("NFKC", text).strip(" *\t").casefold().replace("−", "-")


def heading(raw):
    name = normalize(raw)
    if name in {"pp", "%", "个百分点", "百分点", "百分點"}:
        unit = UNIT_NAMES.get(name, name)
        return unit, unit
    match = HEADER_UNIT.search(name)
    if match:
        name, unit = name[:match.start()].strip(), match[1]
    else:
        unit = ""
    return name, UNIT_NAMES.get(unit, unit)


def metric(name):
    match = METRIC.search(name)
    if match:
        return "missing" if match[0].startswith(("缺失", "missing")) else "complete"
    return ""


def decimal_text(value):
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


class Unsupported(ValueError):
    """A table has insufficient evidence for this calculation."""


@dataclass(frozen=True)
class Cell:
    value: Decimal
    unit: str
    radius: Decimal | None = None

    @property
    def interval(self):
        radius = Decimal("0.5").scaleb(self.value.as_tuple().exponent)
        if self.radius is not None:
            radius = self.radius
        return self.value - radius, self.value + radius


# Scan backward only from printed results. A failed parse never retries on a smaller
# suffix, which could turn a variable, date or unit conversion into a false equation.
_INLINE_RESULT = re.compile(r"(约为?|[=≈~])\s*(?:\*\*)?([+\-−–]?\s*[0-9]+(?:,[0-9]+)*(?:\.[0-9]+)?)")
_INLINE_CHARS = frozenset("0123456789., \t()+-*/×÷−–")
_INLINE_OPS = str.maketrans("×÷−–", "*/--")
_LITERAL = re.compile(r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?")
_DATE = re.compile(r"\b[0-9]{4}[-/][0-9]{1,2}[-/][0-9]{1,2}\b")
_OPS = {ast.Add: "add", ast.Sub: "subtract", ast.Mult: "multiply", ast.Div: "divide"}


def _inline_bounds(expr, *, exact=False, factors=None, displayed=False):
    """Propagate each printed literal's rounding radius with outward rounding."""
    tree = ast.parse(expr, mode="eval").body
    if sum(1 for _ in ast.walk(tree)) > 64:
        raise Unsupported("expression_limit")
    down = Context(prec=256 if exact else 96, rounding=ROUND_FLOOR)
    up = Context(prec=down.prec, rounding=ROUND_CEILING)

    def visit(node, depth):
        if depth > 12:
            raise Unsupported("expression_limit")
        if isinstance(node, ast.Constant):
            # Recover the printed scale (including trailing zeros), never the Python float.
            literal = expr[node.col_offset:node.end_col_offset]
            if len(literal) > 40 or not _LITERAL.fullmatch(literal):
                raise Unsupported("unsupported_literal")
            value = Decimal(literal)
            # Unscaled cent prices and integer amounts are exact. A scaled
            # display (millions, etc.) retains the precision printed in the draft.
            fixed = displayed and ("." not in literal or
                                   (value.as_tuple().exponent <= -2 and node.end_col_offset not in (factors or {})))
            bounds = (value, value) if exact or fixed else Cell(value, "").interval
            if factors and node.end_col_offset in factors:
                # Scale the printed precision as well as the center. The power of ten is exact.
                factor = factors[node.end_col_offset]
                return bounds[0] * factor, bounds[1] * factor
            return bounds
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            low, high = visit(node.operand, depth + 1)
            return (high.copy_negate(), low.copy_negate()) if isinstance(node.op, ast.USub) else (low, high)
        if not isinstance(node, ast.BinOp) or type(node.op) not in _OPS:
            raise Unsupported("unsupported_operator")
        left, right = visit(node.left, depth + 1), visit(node.right, depth + 1)
        if isinstance(node.op, ast.Div) and right[0] <= 0 <= right[1]:
            raise Unsupported("division_by_zero_or_uncertain")
        method = _OPS[type(node.op)]
        lower, upper = getattr(down, method), getattr(up, method)
        return min(lower(a, b) for a in left for b in right), max(upper(a, b) for a in left for b in right)

    if not any(isinstance(n, ast.BinOp) for n in ast.walk(tree)):
        return None
    return visit(tree, 0)


_SCALES = {"十": 10, "百": 100, "千": 1000, "万": 10000, "亿": 10**8,
           "k": 1000, "K": 1000, "M": 10**6, "B": 10**9}
_BASE_UNIT = re.compile(r"[（(]\s*([^\W\d_]{1,8})\s*[）)]\s*[:：]?\s*$")
_V3_RESULT = re.compile(r"(约为?|[=≈~])\s*([+\-−–]?\s*(?:[0-9]{1,3}(?:,[0-9]{3})+(?![0-9])|[0-9]+)(?:\.[0-9]+)?)")
_TEX = re.compile(r"\${1,2}[^$\n]+\${1,2}|\\[([]|\\[A-Za-z]+|[_^](?=\{)")


def _inline_text(raw):
    """Mask TeX and paired emphasis in place. Indices still address raw."""
    chars = list(raw)
    end = 0
    unmatched = set()
    for token in _TEX.finditer(raw):
        if token.start() < end:
            continue
        end = token.end()
        if token[0] in (r"\(", r"\["):
            if token[0] in unmatched:
                continue
            closing = raw.find(r"\)" if token[0] == r"\(" else r"\]", end)
            if closing < 0:
                unmatched.add(token[0])
                continue
            end = closing + 2
        while end < len(raw) and raw[end] == "{":
            depth = 1
            end += 1
            while depth and end < len(raw):
                depth += (raw[end] == "{") - (raw[end] == "}")
                end += 1
        chars[token.start():end] = "\\" * (end - token.start())
    _mask_emphasis(raw, chars)
    text = "".join(chars)
    # Split only after a result. Do not salvage the tail of malformed 12,34 + 50.
    for result in _V3_RESULT.finditer(text):
        end = result.end()
        while end < len(text) and text[end].isspace():
            end += 1
        if text.startswith(",", end) and _V3_RESULT.search(text, end + 1, end + 258):
            chars[end] = "，"
    return "".join(chars)


def _mask_emphasis(raw, chars):
    stack = []
    for token in re.finditer(r"\*+|_+", "".join(chars)):
        a, b = token.span()
        left = raw[a - 1] if a else " "
        right = raw[b] if b < len(raw) else " "
        if stack and stack[-1][0] == token[0] and not left.isspace() and not right.isdigit():
            _, start = stack.pop()
            chars[start:start + len(token[0])] = " " * len(token[0])
            chars[a:b] = " " * len(token[0])
        elif not right.isspace() and not left.isdigit() and left not in ".)":
            stack.append((token[0], a))


# Keep character offsets while making prices, quantities and unit rates
# readable by the same bounded numeric parser. Do not evaluate conversions.
_AMOUNTS = {"$": "usd", "美元": "usd", "usd": "usd", "€": "eur", "欧元": "eur", "eur": "eur",
            "gb": "gb", "秒": "s", "s": "s", "second": "s", "seconds": "s"}
_CURRENCY = r"[$€]|美元|欧元|(?:usd|eur)(?![a-z])"
_QUANTITY = r"gb(?![a-z])|秒|s(?:econds?)?(?![a-z])"
_V4_SUFFIX = re.compile(rf"(?<=\d)\s*({_CURRENCY}|{_QUANTITY})(?:\s*/\s*({_QUANTITY}))?", re.I)
_V4_RATE = re.compile(rf"(?<=\d)\s*/\s*({_QUANTITY})", re.I)
_V4_PREFIX = re.compile(r"[$€]|(?<![a-z])(?:usd|eur)", re.I)
_SUSPECT = re.compile(r"约为?|[=≈~]")


_ALLOWANCE = re.compile(r"(?<=\d)\s+(?:free(?: allowance)?|免费(?:额度)?)(?=\s*[)×*÷/+\-−–])", re.I)
_RESULT_NOTE = re.compile(r"\((?:(?:before|after|including|excluding|with|without)\s+[a-z ]{2,48}"
                          r"|(?:about|approx\.?)\s+[$€]?\d[\d,.]{0,32}|税前|税后|含开销|含税|不含税)\)", re.I)


_MONEY = {"¥": "元", "￥": "元", "元": "元", "人民币": "元", "cny": "元", "rmb": "元",
          "£": "gbp", "gbp": "gbp", "英镑": "gbp", "hk$": "hkd"}
_MONEY_UNIT = r"hk\$|[¥￥£]|人民币|英镑|(?<![美欧])元|(?<![a-z])(?:cny|rmb|gbp)(?![a-z])"
_MONEY_TOKEN = re.compile(_MONEY_UNIT, re.I)
_MONEY_AFFIX = re.compile(rf"(?:{_MONEY_UNIT})(?=\s*[+\-−]?\d)|(?<=[\d百千万亿])\s*(?:{_MONEY_UNIT})", re.I)


def _amount_text(raw, *, billing=False, money=False):
    if money:
        raw = _MONEY_AFFIX.sub(lambda m: " " * len(m[0]), raw)
    # A closing dollar delimiter can mark TeX. Keep such pairs opaque.
    if re.search(r"\$(?!\s*[+\-−]?\d)", raw):
        return _inline_text(raw)
    def mask(match):
        return " " * len(match[0])
    if billing:
        # Pair markers against the original edges, before a currency or unit becomes whitespace.
        chars = list(raw)
        _mask_emphasis(raw, chars)
        raw = _ALLOWANCE.sub(mask, "".join(chars))
    text = re.sub(rf"(?:{_V4_PREFIX.pattern})(?=\s*[+\-−]?\d)", mask, raw, flags=re.I)
    text = _V4_RATE.sub(mask, _V4_SUFFIX.sub(mask, text))
    return _inline_text(text)


def _compatible_units(source):
    """Accept a single family or a price times its matching quantity."""
    amounts = {_AMOUNTS[m[0].casefold()] for m in _V4_PREFIX.finditer(source)}
    quantities, rates = set(), set()
    for m in _V4_SUFFIX.finditer(source):
        unit = _AMOUNTS[m[1].casefold()]
        (amounts if unit in {"usd", "eur"} else quantities).add(unit)
        if m[2]:
            rates.add(_AMOUNTS[m[2].casefold()])
    rates.update(_AMOUNTS[m[1].casefold()] for m in _V4_RATE.finditer(source))
    if len(amounts) > 1 or len(quantities | rates) > 1:
        return False
    if rates and (not amounts or rates != quantities):
        return False
    if amounts and quantities:
        # No implicit price/size conversion or adding unlike dimensions.
        if not rates or not re.search(r"[×*]", source):
            return False
        for term in re.split(r"[+−=≈~\-]", source):
            if (_V4_RATE.search(term) or any(m[2] for m in _V4_SUFFIX.finditer(term))) and not re.search(r"[×*]", term):
                return False
    return True


def _suspects(part):
    """Count possible calculations, including formulas we cannot evaluate."""
    start = 0
    for token in _SUSPECT.finditer(part):
        left = part[max(start, token.start() - 256):token.start()]
        start = token.end()
        if (re.search(r"[+*/×÷−–-]", left) and re.search(r"\d", left)
                and not _DATE.search(left)):
            yield token.start()


_MAGNITUDES = {"hundred": 100, "thousand": 1000, "million": 10**6, "billion": 10**9,
               "trillion": 10**12, "mn": 10**6, "bn": 10**9, "tn": 10**12,
               "k": 1000, "m": 10**6, "b": 10**9, "t": 10**12}
_MAGNITUDE = r"(?:(?i:hundred|thousand|million|billion|trillion|mn|bn|tn)|[kKMBT])(?:\b|(?=[\u4e00-\u9fff]))"
_SCALE_AFTER_NUMBER = re.compile(rf"(?<=\d)\s*({_MAGNITUDE}|[十百千万亿])")
_UNCLEAR_SCALE = re.compile(rf"(?:{_MAGNITUDE}|[十百千万亿]|(?i:ms|min|[kmgt]i?b|mhz|mbps)\b)")


def _mask_scales(text):
    """Keep original offsets. Key each multiplier by the end of its literal."""
    scales = {}

    def mask(m):
        scales[m.start()] = (m.end(), m[1])
        return " " * len(m[0])

    masked = _SCALE_AFTER_NUMBER.sub(mask, text)
    # A result followed by a scale word can also end a comma-separated equation.
    if scales and "," in text:
        chars = list(masked)
        for end, _ in scales.values():
            if masked.startswith(",", end) and _V3_RESULT.search(masked, end + 1, end + 258):
                chars[end] = "，"
        masked = "".join(chars)
    return masked, scales


def _inline_pair(text, match, *, raw=None, extended=False, billing=False, scales=None, money=False):
    start = match.start()
    while start and text[start - 1] in _INLINE_CHARS:
        start -= 1
        if match.start() - start > 256:
            return None
    span = text[start:match.start()]
    left = span.strip()
    if not left or not any(c in left for c in "+-*/×÷−–"):
        return None
    before = text[max(0, start - 256):start]
    if raw is not None and re.search(r"\\\s*=$", before):
        return None
    if (re.search(r"[A-Za-z0-9_\\^%％$}万亿]$|[0-9][:：]$|\^\s*$", before)
            and not text[start].isspace()):
        return None
    if before.endswith("^"):
        return None
    if left[0] in "+-−–" and re.search(r"[A-Za-z_}%％万亿]\s*$", before):
        return None
    if _DATE.search(left) or re.fullmatch(r"\d+(?:\.\d+)?–\d+(?:\.\d+)?", left):
        return None
    end = match.end()
    suffix = text[end:].removeprefix("**").lstrip() if raw is None else text[end:end + 256].lstrip()
    scale = 1
    factors = {}
    if scales:
        # The left side will be an ASCII expression without comma separators.
        offset = start + len(span) - len(span.lstrip())
        for number in re.finditer(r"[0-9][0-9.,]*", left):
            token = scales.get(offset + number.end())
            if token:
                factor = _MAGNITUDES.get(token[1].casefold())
                if money and token[1] in "百千万亿":
                    factor = _SCALES[token[1]]
                if not factor:
                    raise Unsupported("ambiguous_scale")
                factors[number.end() - left.count(",", 0, number.end())] = factor
        if end in scales:
            end, token = scales[end]
            suffix = text[end:end + 256].lstrip()
            if money and token in "百千万亿":
                scale = _SCALES[token]
            elif token in "十百千万亿":
                unit = _BASE_UNIT.search(before)
                if not unit or not suffix.startswith(unit[1]):
                    raise Unsupported("ambiguous_scale")
                scale = _SCALES[token]
                end += len(text[end:end + 256]) - len(suffix) + len(unit[1])
                suffix = text[end:end + 256].lstrip()
            else:
                scale = _MAGNITUDES[token.casefold()]
    if scales is not None and _UNCLEAR_SCALE.match(suffix):
        if scale != 1 or factors:
            raise Unsupported("ambiguous_scale")
        return None
    if scales is None and raw is not None and suffix and suffix[0] in _SCALES:
        # Only compare scaled results when the base unit is explicit on both sides.
        unit = _BASE_UNIT.search(before)
        if not unit or not suffix[1:].startswith(unit[1]):
            return None
        scale = _SCALES[suffix[0]]
        end += len(text[end:end + 256]) - len(suffix) + 1 + len(unit[1])
        suffix = text[end:end + 256].lstrip()
    if billing and suffix.startswith("("):
        note = _RESULT_NOTE.match(suffix)
        if note:
            suffix = suffix[note.end():].lstrip()
    if re.match(r"(?:[+\-*/×÷−–^%％万亿‰(\\]|[.,:]\d|[eE][+-]?\d)", suffix):
        return None
    op, right = match.groups()
    right = right.translate(_INLINE_OPS).replace(" ", "").replace("\t", "")
    if len(right) > 40 or not _LITERAL.fullmatch(right.lstrip("+-")):
        return None
    # Validate every comma group before dropping separators for the ASCII AST.
    if "," in left and any(not _LITERAL.fullmatch(n) for n in re.findall(r"[0-9.,]+", left)):
        return None
    expr = left.translate(_INLINE_OPS).replace(",", "")
    if raw is not None:
        while end < len(raw) and raw[end] in "*_" and text[end] == " ":
            end += 1
    if extended:
        if money:
            amount = _MONEY_AFFIX.match(raw, end)
            if amount:
                end = amount.end()
        suffix = _V4_SUFFIX.match(raw, end)
        if suffix:
            end = suffix.end()
            if billing:
                while end < len(raw) and raw[end] in "*_" and text[end] == " ":
                    end += 1
    source = (raw if raw is not None else text)[start:end].strip()
    if extended and re.match(r"\s*(?:[kmgt]i?b|ms|min|hours?|[千百]?万|亿|分钟|小时|分币|美分|英镑)\b",
                             text[end:end + 32], re.I):
        return None
    if money:
        currencies = {_MONEY[m[0].casefold()] for m in _MONEY_TOKEN.finditer(source)}
        if currencies and (len(currencies) != 1 or re.search(
                rf"{_CURRENCY}|{_QUANTITY}", _MONEY_TOKEN.sub("", source), re.I)):
            raise Unsupported("mixed_units")
        if currencies:
            left_side = re.split(r"[=≈~约]", source, maxsplit=1)[0]
            for term in re.split(r"[+−-]", left_side):
                factors_with_units = sum(bool(_MONEY_TOKEN.search(x)) for x in re.split(r"[*×÷/]", term))
                if factors_with_units > 1:
                    raise Unsupported("compound_currency")
    if extended and not _compatible_units(source):
        return None
    return expr, op, right.replace(",", ""), source, scale, factors


def inline_arithmetic_checks(lines, findings, skipped, *, legacy=False, coverage=None, billing=False, magnitudes=False, money=False):
    """Check numeric equations within a single prose line or Markdown cell."""
    with localcontext(Context(prec=96)):
        for line, text in enumerate(lines, 1):
            if not any(c in text for c in "=≈~约"):
                continue
            text = re.sub(r"(?:https?://|www\.)[^\s|]+", " ", text)
            text = re.sub(r"^\s*(?:[-+*]|\d+[.)])\s+", "", text)
            for raw in text.split("|"):
                if legacy and re.search(r"\\[A-Za-z]+|[_^]\{", raw):
                    continue
                if coverage is None:
                    part = raw if legacy else _inline_text(raw)
                else:
                    part = _amount_text(raw, billing=billing, money=money)
                    pending = set(_suspects(part))
                    coverage["unresolved_equations"] += len(pending)
                scales = None
                if magnitudes:
                    part, scales = _mask_scales(part)
                for match in (_INLINE_RESULT if legacy else _V3_RESULT).finditer(part):
                    try:
                        pair = _inline_pair(part, match, raw=None if legacy else raw,
                                            extended=coverage is not None, billing=billing, scales=scales, money=money)
                        if pair is None:
                            continue
                        expr, op, right, source, scale, factors = pair
                        if money and "–" in source and re.search(r"(?:\btable|表)\s*\d+\s*–\s*\d+\s*$",
                                                                 raw[:match.start()], re.I):
                            continue
                        exact = not legacy and op == "=" and "/" not in expr and "." not in expr + right
                        # In an itemized price calculation, use the printed rates.
                        # Only the final displayed amount gets a rounding allowance.
                        priced = (coverage is not None and op == "=" and "/" not in expr
                                  and (re.search(_CURRENCY, source, re.I) or expr.count("*") >= 2))
                        displayed = money and (_MONEY_TOKEN.search(source) is not None or
                                               bool(factors and re.search(_CURRENCY, source, re.I)))
                        if displayed and op == "=":
                            # Exact prices and integer amounts have no input rounding budget.
                            priced = "*" in expr or "/" in expr or "." not in expr
                        interval = _inline_bounds(expr, exact=exact or priced, factors=factors, displayed=displayed)
                    except Unsupported as exc:
                        if magnitudes:
                            pending.discard(match.start())
                        skipped.append(dict(reason=str(exc), line=line, rule="inline_arithmetic"))
                        continue
                    except (SyntaxError, RecursionError, ArithmeticError):
                        continue
                    if interval is None:
                        continue
                    if coverage is not None:
                        coverage["checked_inline_equations"] += 1
                        if match.start() in pending:
                            coverage["unresolved_equations"] -= 1
                            pending.remove(match.start())
                    low, high = interval
                    observed = Decimal(right) * scale
                    radius = Decimal(0) if exact else Decimal("0.5").scaleb(observed.as_tuple().exponent) * scale
                    if op != "=":
                        radius = max(2 * radius, Decimal("0.005") * max(abs(low), abs(high)))
                        if "." not in right and observed:
                            zeros = len(right) - len(right.rstrip("0"))
                            radius = max(radius, Decimal("0.5").scaleb(zeros))
                    elif "/" in expr and scale == 1:
                        # Scaled display precision already spans a multiple of
                        # the base unit. Keep extra division tolerance unscaled.
                        radius *= 3
                    actual_low, actual_high = observed - radius, observed + radius
                    if actual_high < low or actual_low > high:
                        findings.append(dict(rule="inline_arithmetic", line=line, expression=source, operator=op,
                                             observed=str(observed),
                                             expected_interval=[decimal_text(low), decimal_text(high)],
                                             observed_interval=[decimal_text(actual_low), decimal_text(actual_high)]))
                # A unit or qualifier between a scaled operand and an operator
                # can prevent parsing. Disclose it without treating prose 约 as an equation.
                if scales:
                    for pos in sorted(pending):
                        if part[pos] in "=≈~":
                            fragment = re.split(r"[=≈~，。；;]", raw[max(0, pos-256):pos])[-1]
                            result = _V3_RESULT.match(part, pos)
                            if (result and result.end() in scales) or _SCALE_AFTER_NUMBER.search(fragment):
                                skipped.append(dict(reason="ambiguous_scale", line=line, rule="inline_arithmetic"))


def cell(raw, header_unit):
    text = normalize(raw)
    if RANGE.search(text):
        raise Unsupported("range")
    if APPROX.search(text):
        raise Unsupported("approximation")
    match = NUMBER.fullmatch(text)
    if not match or len(match[2]) > 40:
        raise Unsupported("non_numeric_or_unknown_unit")
    prefix, digits, suffix = match.groups()
    sign = prefix.strip("$¥")
    if sign not in ("", "-", "+") or len(prefix) - len(sign) > 1:
        raise Unsupported("invalid_number")
    units = {UNIT_NAMES.get(u, u) for u in (prefix.strip("+-"), suffix, header_unit) if u}
    if len(units) > 1:
        raise Unsupported("mixed_units")
    return Cell(Decimal(sign + digits.replace(",", "")), next(iter(units), ""))


def bounds(kind, inputs):
    if kind in ("total", "subtotal"):
        return tuple(sum(column) for column in zip(*(x.interval for x in inputs)))
    (low, high), (base_low, base_high) = (x.interval for x in inputs)
    if kind == "relative_change":
        if base_low <= 0:
            raise Unsupported("nonpositive_or_uncertain_base")
        # Round lower endpoints down and upper endpoints up even for recurring ratios.
        with localcontext() as ctx:
            ctx.rounding = ROUND_FLOOR
            minimum = min((low - b) * 100 / b for b in (base_low, base_high))
            ctx.rounding = ROUND_CEILING
            maximum = max((high - b) * 100 / b for b in (base_low, base_high))
        return minimum, maximum
    return low - base_high, high - base_low


def arithmetic(kind, inputs, output, *, itemized=False, **position):
    if len({x.unit for x in inputs}) != 1:
        raise Unsupported("mixed_units")
    unit = inputs[0].unit
    if kind == "relative_change":
        if output.unit != "%":
            raise Unsupported("ambiguous_relative_scale")
    elif kind == "percentage_points":
        if unit != "%" or output.unit != "pp":
            raise Unsupported("ambiguous_percentage_scale")
    elif unit != output.unit:
        raise Unsupported("mixed_units")
    if itemized:
        # Bill line items are the charges being added. Round only the displayed total.
        low = high = sum(x.value for x in inputs)
    else:
        low, high = bounds(kind, inputs)
    actual_low, actual_high = output.interval
    if actual_high < low or actual_low > high:
        return dict(rule=kind, **position, unit=output.unit, observed=str(output.value),
                    expected_interval=[decimal_text(low), decimal_text(high)],
                    observed_interval=[decimal_text(actual_low), decimal_text(actual_high)])


def relation(columns, target, unit):
    """Resolve exactly one ordered pair. Never choose operands by column order."""
    name, _ = columns[target]
    subject = metric(name)
    label = METRIC.sub("", name).strip(" ()")
    pairs = []
    if label in HEADROOM | DIFFERENCE:
        pairs.append(("headroom", CAP, ACTUAL))
    if label in NET | DIFFERENCE:
        pairs.append(("net", REVENUE, COST))
    if label in CHANGE | RELATIVE | DIFFERENCE or label in ("pp", "%") or (not label and unit == "pp"):
        kind = "percentage_points" if unit == "pp" or label == "pp" else (
            "relative_change" if unit == "%" or label in RELATIVE else "change")
        pairs.append((kind, CURRENT, PRIOR))
    if not pairs:
        return None

    def positions(names):
        return [i for i, (title, _) in enumerate(columns) if i != target
                and METRIC.sub("", title).strip(" ()") in names
                and (not subject or not metric(title) or metric(title) == subject)]

    match = None
    for kind, left, right in pairs:
        lhs, rhs = positions(left), positions(right)
        if not lhs or not rhs:
            continue
        if match or len(lhs) != 1 or len(rhs) != 1:
            raise Unsupported("ambiguous_operands")
        a, b = lhs[0], rhs[0]
        metrics = {metric(columns[i][0]) for i in (a, b)} - {""}
        if len(metrics) > 1:
            raise Unsupported("incompatible_metrics")
        match = kind, a, b
    return match


_V4_UNITS = re.compile(rf"(?:\s*\(|\s+|(?<=[\u4e00-\u9fff]))({_CURRENCY}|{_QUANTITY})\)?$")
_SUBTOTAL = {"小计", "subtotal"}
_COMPONENT = re.compile(r"(?:费|费用|金额|成本|支出|税|用量|流量|容量|时长|耗时)$|\b(?:costs?|fees?|charges?|amount|tax|storage|egress|requests|transfer|duration)$")


def _v4_heading(raw):
    text = normalize(raw)
    unit = _V4_UNITS.search(text)
    if unit:
        name, scale = text[:unit.start()].strip(), _AMOUNTS[unit[1]]
    else:
        name, scale = heading(raw)
    aliases = {"容量上限": "上限", "实际用量": "实际", "已用": "实际", "可用余量": "余量",
               "capacity limit": "limit", "usage": "used", "remaining capacity": "headroom"}
    return aliases.get(name, name), scale


def _v4_cell(raw, unit):
    text = normalize(raw)
    prefix = re.match(r"([+-]?)(€|eur|usd)\s*(?=[+\-]?\d)", text)
    suffix = re.search(rf"(?<=\d)\s*({_CURRENCY}|{_QUANTITY})$", text)
    if not prefix and not suffix:
        return cell(raw, unit)
    if suffix:
        text = text[:suffix.start()]
    if prefix:
        text = prefix[1] + text[prefix.end():]
    value = cell(text, "")
    units = {unit, value.unit, _AMOUNTS[prefix[2]] if prefix else "", _AMOUNTS[suffix[1]] if suffix else ""} - {""}
    if len(units) != 1:
        raise Unsupported("mixed_units")
    return Cell(value.value, units.pop())


_BILL_TOTALS = {"total to cents", "monthly total", "total cost", "月度合计", "月度总计", "费用合计"}
_NOT_A_SUM = re.compile(r"阈值|门槛|上限|下限|情景|场景|假设|人均|单价|中位|"
                        r"\b(?:thresholds?|limits?|caps?|scenarios?|assumptions?|unit prices?|"
                        r"years?|multiples?|means?|averages?|rates?|ratios?|median)\b")


_TABLE_UNIT = rf"(?:{_CURRENCY}|{_MONEY_UNIT})"
_TABLE_CURRENCIES = {k: v for k, v in {**_AMOUNTS, **_MONEY}.items() if v not in {"s", "gb"}}
_MONEY_HEADER = re.compile(rf"(?:\s*\(|\s+|(?<=[\u4e00-\u9fff]))([百千万亿]?)({_TABLE_UNIT})\)?$", re.I)
_MONEY_NUMBER = re.compile(
    rf"([+-]?)\s*({_TABLE_UNIT})?\s*([+-]?)(\d{{1,3}}(?:,\d{{3}})+|\d+)(\.\d+)?"
    rf"\s*([百千万亿]?)\s*({_TABLE_UNIT})?", re.I)


def _money_heading(raw):
    name = normalize(raw)
    match = _MONEY_HEADER.search(name)
    if not match:
        return _v4_heading(raw)
    return _v4_heading(name[:match.start()])[0], match[1] + _TABLE_CURRENCIES[match[2]]


def _money_cell(raw, unit):
    text = normalize(raw).strip("_")
    if text.startswith("(") and text.endswith(")") and unit and text[1:2].isdigit():
        text = "-" + text[1:-1]
    match = _MONEY_NUMBER.fullmatch(text)
    header_scale = unit[:1] if unit and unit[0] in "百千万亿" else ""
    currency = unit[len(header_scale):]
    if not match or not (header_scale or match[6] or match[2] in _MONEY or match[7] in _MONEY
                         or currency in _MONEY.values()):
        # Preserve v4 display precision for unscaled USD/EUR bills (e.g. a rounded invoice total).
        return _v4_cell(text, unit)
    sign, prefix, inner, digits, fraction, scale, suffix = match.groups()
    units = {currency, _TABLE_CURRENCIES.get(prefix, ""), _TABLE_CURRENCIES.get(suffix, "")} - {""}
    if len(units) > 1 or (header_scale and scale and scale != header_scale):
        raise Unsupported("mixed_units")
    if (sign and inner) or len(digits) + len(fraction or "") > 40:
        raise Unsupported("invalid_number")
    amount = Decimal((sign or inner) + digits.replace(",", "") + (fraction or ""))
    factor = _SCALES.get(scale or header_scale, 1)
    rounded = fraction and (factor != 1 or len(fraction) == 2)
    radius = Decimal("0.5").scaleb(amount.as_tuple().exponent) * factor if rounded else Decimal(0)
    return Cell(amount * factor, next(iter(units), ""), radius)


def _bill_cell(raw, unit, *, money=False):
    # A printed line item may include its calculation. Check that arithmetic
    # independently in the inline pass, never infer a value from prose.
    text = raw.strip()
    if text.count("=") == 1:
        part = _amount_text(text, billing=True, money=money)
        match = _V3_RESULT.search(part)
        if (not match or match[1] != "=" or part[match.end():].strip()
                or not _inline_pair(part, match, raw=text, extended=True, billing=True, money=money)):
            raise Unsupported("ambiguous_line_item")
        text = text.split("=")[1].strip()
    text = re.sub(r"^(?:all )?free,\s*(?=[$€]0(?:\.0+)?$)", "", text, flags=re.I)
    return (_money_cell if money else _v4_cell)(text.strip("_"), unit)


def _sum_columns(columns, labels, *, billing=False, money=False):
    """Only sum named components. A subtotal replaces the preceding group."""
    indexes = []
    for col, (title, unit) in enumerate(columns):
        if title in labels | {"plan", "service", "服务", "套餐", "类别", "category", "费项", "费用项"}:
            continue
        if title in TOTAL | _SUBTOTAL:
            if len(indexes) >= 2:
                yield col, indexes
            indexes = [col]
        elif (not title or NON_ADDITIVE.search(title) or (billing and _NOT_A_SUM.search(title))
              or title in CAP | ACTUAL | PRIOR | CURRENT | REVENUE
              or not (_COMPONENT.search(title) or unit in {"usd", "eur", "gb", "s", "元"}
                      or (money and unit.lstrip("百千万亿") in {"gbp", "hkd", "元"}))):
            break
        else:
            indexes.append(col)


def table_checks(index, table, findings, skipped, facts, *, extended=False, billing=False,
                 money=False, classified=None):
    first, width, headers, rows = table
    parse = _money_cell if money else _v4_cell if extended else cell
    parse_header = _money_heading if money else _v4_heading if extended else heading
    columns = [parse_header(raw) for raw in headers]
    names = [title for title, _ in columns]
    checked = 0
    initial = len(skipped)

    def position(line, col):
        return dict(table_index=index, line=line, column=headers[col], column_index=col)

    def skip(reason, line=first, col=0):
        skipped.append(dict(reason=str(reason), **position(line, col)))

    def verify(kind, inputs, result, line, col, *, itemized=False):
        nonlocal checked
        error = arithmetic(kind, inputs, result, itemized=itemized, **position(line, col))
        checked += 1
        if error:
            findings.append(error)
        return not error

    if not headers or width != len(headers):
        skip("column_mismatch", first + 1)
        return 0
    for n, row in enumerate(rows, first + 2):
        if len(row) != width:
            skip("column_mismatch", n)
            return 0

    if billing:
        row_labels = [parse_header(normalize(row[0]).strip("_")) for row in rows]
        totals = [i for i, (label, _) in enumerate(row_labels) if label in TOTAL | _SUBTOTAL | _BILL_TOTALS]
    else:
        totals = [i for i, row in enumerate(rows) if normalize(row[0]) in TOTAL]
    if totals:
        if totals != [len(rows) - 1] or len(rows) < 2 or any(
                normalize(row[0]) in {"小计", "subtotal", "其中", "其中:"} for row in (rows[:-1] if billing else rows)):
            skip("ambiguous_total_scope")
        else:
            unit_columns = [i for i, label in enumerate(names) if label in {"单位", "unit", "units"}]
            units = {normalize(row[i]) for row in rows for i in unit_columns if row[i].strip()}
            for col in range(1, width):
                name, unit = columns[col]
                if col in unit_columns:
                    continue
                if len(units) > 1:
                    skip("mixed_units", first, col)
                    continue
                if not name:
                    skip("unknown_header", first, col)
                    continue
                label = ""
                if billing:
                    if _NOT_A_SUM.search(name) or _NOT_A_SUM.search(names[0]):
                        skip("non_additive", first, col)
                        continue
                    label, label_unit = row_labels[-1]
                    if label_unit and unit and unit != label_unit:
                        skip("mixed_units", first, col)
                        continue
                    unit = unit or label_unit
                line = first
                try:
                    values = []
                    for line, row in enumerate(rows, first + 2):
                        values.append(_bill_cell(row[col], unit, money=money) if billing else parse(row[col], unit))
                    if NON_ADDITIVE.search(name) or any(x.unit in ("%", "pp") for x in values):
                        skip("non_additive", first, col)
                        continue
                    itemized = billing and (label == "total to cents" or values[-1].unit in {"usd", "eur", "元"})
                    kind = "subtotal" if label in _SUBTOTAL else "total"
                    verify(kind, values[:-1], values[-1], line, col, itemized=itemized)
                except Unsupported as exc:
                    skip(exc, line, col)

    labels = {"对象", "站点", "站", "方案", "名称", "项目", "指标", "site", "option", "name", "item", "metric"}
    if extended:
        for col, operands in _sum_columns(columns, labels, billing=billing, money=money):
            for line, row in enumerate(rows, first + 2):
                try:
                    inputs = [parse(row[i], columns[i][1]) for i in operands]
                    result = parse(row[col], columns[col][1])
                    if result.unit in ("%", "pp"):
                        raise Unsupported("non_additive")
                    verify("subtotal" if names[col] in _SUBTOTAL else "total", inputs, result, line, col)
                except Unsupported as exc:
                    skip(exc, line, col)
    identity = next((i for i, name in enumerate(names) if name in labels - {"指标", "metric"}), None)
    indicator = next((i for i, name in enumerate(names) if name in {"指标", "metric"}), None)
    if identity is None and (names[0] not in CAP | ACTUAL | REVENUE | PRIOR | CURRENT | COST
                             and not metric(names[0]) and indicator != 0):
        identity = 0
    for col, (name, unit) in enumerate(columns):
        label = METRIC.sub("", name).strip(" ()")
        if label not in HEADROOM | NET | DIFFERENCE | CHANGE | RELATIVE | {"pp", "%"} and not (
                not label and unit == "pp"):
            continue
        pairs = {}
        for line, row in enumerate(rows, first + 2):
            try:
                result = parse(row[col], unit or ("pp" if label == "pp" else ""))
                if result.unit not in pairs:
                    pairs[result.unit] = relation(columns, col, result.unit)
                pair = pairs[result.unit]
                subject = metric(name) or (metric(normalize(row[indicator])) if indicator is not None else "")
                if pair:
                    kind, left, right = pair
                    subject = subject or metric(names[left]) or metric(names[right])
                    inputs = [parse(row[i], columns[i][1]) for i in (left, right)]
                    if not verify(kind, inputs, result, line, col):
                        continue
                else:
                    skip("unknown_operands", line, col)
                # A signed change can support a prose comparison even without source operands.
                if label in HEADROOM or (pair and pair[0] == "headroom"):
                    subject = "headroom"
                elif label not in CHANGE | RELATIVE | DIFFERENCE | {"pp", "%", ""}:
                    continue
                obj = row[identity] if identity is not None and identity != col else ""
                if subject and (identity is None or obj) and normalize(obj) not in TOTAL:
                    facts[(normalize(obj), subject)].append(
                        dict(object=obj, metric=subject, observed=str(result.value), table_line=line,
                             table_index=index, column=headers[col]))
            except Unsupported as exc:
                skip(exc, line, col)

    if not checked and len(skipped) == initial:
        for line, row in enumerate(rows, first + 2):
            for col, raw in enumerate(row):
                value = normalize(raw)
                if RANGE.search(value) or APPROX.search(value):
                    skip("range" if RANGE.search(value) else "approximation", line, col)
                    return 0
        # A single observation is not an attribute comparison. Keep isolated
        # measurements and unresolved numeric relationships on the escalation path.
        if (classified is not None and len(rows) >= 2 and not totals and width >= 2
                and len({normalize(row[0]) for row in rows if row[0].strip()}) == len(rows)
                and not any(_RELATION.search(x) for x in names + [normalize(r[0]) for r in rows])
                and all(not re.search(r"[\d=≈×÷%]", REFERENCE.sub("", c)) for r in rows for c in r[1:])):
            classified["checked_non_additive"] += 1
        else:
            skip("unknown_relation")
    return checked


# Only explicit verdicts in prose. Uncertain scopes are left for the reviewer.
LIMIT_VERDICT = re.compile(
    r"(?P<within>(?:未|没有|不)(?:超限|超出上限|超过上限|超标|超预算)|"
    r"合规(?=$|[,，:。 ])|符合(?:上限|要求|规定)|通过(?=$|[,，:。 ]|预算检查|上限检查)|"
    r"\b(?:within (?:budget|(?:the )?(?:limit|cap))|passes?|compliant)\b)"
    r"|(?P<over>超限|超出上限|超过上限|超标|超预算|超出预算|(?:余量|差额|额度|预算|资金)不足|"
    r"[不非]合规|(?:未|不|没有)通过|"
    r"\b(?:over (?:budget|the cap)|exceeds? (?:the )?(?:cap|limit|budget)|insufficient headroom|fails?)\b)")
DIRECTIONS = re.compile(r"上升|增加|升高|提高|上涨|升至|增至|下降|降低|减少|下跌|降至|减至|改善|好转|恶化|"
                        r"\b(?:rose|fell|increased|decreased|improved|worsened)\b")
QUANTITY = re.compile(r"缺失数|应交数|分母|分子|样本|单量|数量|件数|人数|总数|"
                      r"\b(?:counts?|denominators?|numerators?|volumes?|samples?)\b")
SCENARIO = re.compile(r"(?:上期|固定|同|不变)\s*权重|按[^按]*权重|反事实|模拟|情景|假定|假设|"
                      r"(?:构成|结构)\s*(?:保持\s*)?不变|"
                      r"\b(?:counterfactual|(?:fixed|prior|constant)[- ]weights?|(?:weighted )?scenarios?|"
                      r"holding\b.*?\bconstant|assuming|simulated)\b")
RATE_STEP = re.compile(r"(?:由|从|(?:went\s+)?from\b)\s*(\d+(?:\.\d+)?)\s*%\s*"
                       r"(?:(?:上升|下降|增加|减少|升|降|增|减)?(?:至|到)|to\b)\s*(\d+(?:\.\d+)?)\s*%")
RATE_PREFIX = re.compile(r"^(?:(?:反而|也|则|已|均|却|仍|实际|仅|also\b|instead\b|actually\b)\s*)*")
INCLUSIVE = re.compile(r"<=|≤|不超过|不得超过|至多|含等号|含上限|\b(?:at most|no more than|inclusive)\b")
UNCERTAIN = re.compile(r"假设|如果|可能|或许|若|预计|能否|是否|不能|并非|未必|一旦|[?？]|"
                       r"\b(?:if|may|might|would|could|not|unless|possibly)\b")
SENTENCES = re.compile(r"[。；;！!\n]|(?<!\d)\.|\.(?!\d)")
# normalize() folds the full-width comma. Keep thousands separators and the adverb 反而 intact.
CLAUSES = re.compile(r"(?<!\d),|,(?!\d{3}(?!\d))|但|然而|(?<!反)而|因此|所以|\b(?:whereas|while|but|however)\b")


def verdict(clause, subject, obj):
    directions = set()
    if subject == "headroom":
        # Match whole negated phrases first. "通过调整" and "样本不足" are not limit verdicts.
        for match in LIMIT_VERDICT.finditer(clause):
            directions.add(1 if match["within"] else -1)
        if obj and clause.replace(obj, "").strip(" :") in ("不足", "仍不足"):
            directions.add(-1)
    else:
        mentions = list(METRIC.finditer(clause))
        if len(mentions) != 1 or QUANTITY.search(clause):
            return None
        # Read only a predicate attached to this rate, never a verb elsewhere in the sentence.
        tail = RATE_PREFIX.sub("", clause[mentions[0].end():].strip(" :*"))
        verb = DIRECTIONS.match(tail)
        transition = RATE_STEP.match(tail[verb.end():].lstrip() if verb else tail)
        if not verb and not transition:
            return None
        if transition:
            before, after = map(Decimal, transition.groups())
            if before == after:
                return None
            directions.add(1 if after > before else -1)
        for word in DIRECTIONS.findall(tail):
            if word in ("改善", "好转", "improved", "恶化", "worsened"):
                up = (subject == "complete") == (word in ("改善", "好转", "improved"))
            else:
                up = word in ("上升", "增加", "升高", "提高", "上涨", "升至", "增至", "rose", "increased")
            directions.add(1 if up else -1)
    return directions.pop() if len(directions) == 1 else None


def direction_checks(prose, facts, findings, skipped):
    if not facts:
        return
    objects = {obj: re.compile(r"(?<![a-z0-9_])" + re.escape(obj) + r"(?![a-z0-9_])")
               for obj, _ in facts if obj}
    has_limits = any(subject == "headroom" for _, subject in facts)

    def named_objects(text):
        return {obj for obj, pattern in objects.items() if pattern.search(text)}

    inclusive, claims = [], []
    for line, raw in enumerate(prose, 1):
        if not raw or "|" in raw or raw.lstrip().startswith("#"):
            continue
        for sentence in SENTENCES.split(normalize(raw)):
            if not sentence:
                continue
            # Qualifiers can precede the subject by a comma or follow the claim.
            if SCENARIO.search(sentence):
                scope = named_objects(sentence)
                tables = {entry["table_index"] for (obj, _), rows in facts.items()
                          if not scope or obj in scope for entry in rows}
                for index in sorted(tables):
                    skipped.append(dict(reason="scenario_or_counterfactual", table_index=index, line=line))
                continue
            # Only resolve objects and split clauses for a claim the tables can address.
            rate = METRIC.search(sentence)
            threshold = has_limits and INCLUSIVE.search(sentence)
            if not (rate or threshold or (has_limits and (
                    "不足" in sentence or "通过" in sentence or "合规" in sentence or LIMIT_VERDICT.search(sentence)))):
                continue
            uncertain = bool(UNCERTAIN.search(sentence))
            if (threshold and not uncertain and not rate
                    and re.search(r"上限|预算|限额|规则|cap\b|budget|limit|rule", sentence)):
                inclusive.append(named_objects(sentence))

            owners = set()
            for part in CLAUSES.split(sentence):
                clause = part.strip(" *:")
                if not clause:
                    continue
                named = named_objects(clause)
                if named:
                    owners = named
                elif owners:
                    # Carry an omitted subject only for an explicit continuation within this sentence.
                    rest = re.sub(r"^(?:其|该站|本站|the\b|its\b)\s*", "", clause)
                    if METRIC.match(rest) or LIMIT_VERDICT.match(rest):
                        named = owners
                subjects = {metric(m) for m in METRIC.findall(clause)}
                if subjects:
                    if not (DIRECTIONS.search(clause) or RATE_STEP.search(clause)):
                        continue
                elif has_limits and (LIMIT_VERDICT.search(clause) or "不足" in clause):
                    subjects = {"headroom"}
                else:
                    continue
                claims.append((line, clause, named, subjects, uncertain))

    for line, clause, named, subjects, uncertain in claims:
        for subject in sorted(subjects):
            candidates = [entry for obj in sorted(named or {""}) for entry in facts.get((obj, subject), ())]
            if not candidates:
                continue
            entry = candidates[0]
            obj = normalize(entry["object"])
            decision = verdict(clause, subject, obj)
            # Percentage points and relative change can describe the same row. Compare signs only.
            if subject != "headroom" and len(candidates) > 1:
                evidence = {(c["table_index"], c["table_line"], Decimal(c["observed"]).compare(0))
                            for c in candidates}
                if len(evidence) == 1:
                    candidates = [entry]
            if len(candidates) != 1 or len(subjects) != 1 or len(named) > 1 or decision is None or uncertain:
                skipped.append(dict(reason="ambiguous_claim", table_index=entry["table_index"], line=line))
                continue
            value = Decimal(entry["observed"])
            if value == 0 and subject == "headroom":
                if decision < 0 and any(not scope or scope == {obj} for scope in inclusive):
                    findings.append(dict(rule="equality_boundary", line=line, **entry))
                elif decision < 0:
                    skipped.append(dict(reason="unclear_boundary", table_index=entry["table_index"], line=line))
            elif value * decision < 0:
                findings.append(dict(rule="direction_conflict", line=line, **entry))


def source_ids(root):
    name = "data/source_registry.csv"
    try:
        path = safe_path(root, name)
        if not path.is_file():
            return set()
        rows, errors = inspect_csv_text(path.read_text(encoding="utf-8-sig"), name, ("source_id",), "source_id")
        return set() if errors else {row["source_id"].strip() for row in rows}
    except (OSError, ValueError, RuntimeError):
        return set()


def ledger_checks(root, findings, notes):
    try:
        if not safe_path(root, LEDGER).is_file():
            return None
        result = verify_calc_ledger(root, details=True)
    except (ValueError, OSError, RuntimeError):
        notes.append(dict(rule="ledger_unavailable", file=LEDGER))
        return None
    for row in result["stale_rows"]:
        findings.append(dict(rule="ledger_stale", file=LEDGER, **row))
    for error in result["errors"]:
        match = re.match(r"Line (\d+): ", error)
        if match or error == "Incomplete final ledger line.":
            line = int(match[1]) if match else result["total"]
            findings.append(dict(rule="ledger_corrupt", file=LEDGER, line=line, reason=error))
        else:
            notes.append(dict(rule="ledger_unavailable", file=LEDGER, reason=error))
    return result


_LIST_ITEM = re.compile(r"^ {0,3}(?:[-*+]|[0-9]{1,9}[.)])[ \t]+(\S.*)$")
_SECTION = re.compile(r"^ {0,3}#{1,6}[ \t]+\S")


def _distinct_list_intro(block, locations, lines):
    label = block.strip()
    if (len(label) > 80 or not label.endswith((":", "：")) or re.search(r"[。！？.!?；;%％]", label)
            or any(c.isnumeric() or unicodedata.category(c) == "Sc" for c in label)):
        return False
    sections, lists = set(), set()
    for heading, first, last in locations:
        if first != last or heading == "(before first heading)" or heading in sections:
            return False
        sections.add(heading)
        i = last  # locations are one-based, so this is the next line
        if i < len(lines) and not lines[i].strip():
            i += 1
        items = []
        while i < len(lines):
            match = _LIST_ITEM.match(lines[i])
            if match:
                items.append(match[1].strip())
            elif items and lines[i].startswith(("  ", "\t")) and lines[i].strip():
                items.append(lines[i].strip())
            else:
                break
            i += 1
        # Changing only the bullet or numbering does not make the evidence distinct.
        identity = tuple(items)
        if not items or identity in lists:
            return False
        lists.add(identity)
    return True


def _repeated_prose(lines):
    # Keep one-based source positions. An adjacent list must not make its
    # introductory paragraph disappear into the excluded list block.
    paragraphs = [line.rstrip("\r\n") for line in lines]
    for i, line in enumerate(lines):
        if _SECTION.match(line):
            paragraphs[i] = f"# {i}"
        elif line.startswith("#"):
            paragraphs[i] = " " + paragraphs[i]
        elif i and lines[i-1].rstrip().endswith((":", "：")) and _LIST_ITEM.match(line):
            paragraphs[i] = ""
    for block, locations in repeated_paragraphs(paragraphs):
        if not _distinct_list_intro(block, locations, lines):
            yield block, locations


_RELATION = re.compile(r"合计|总计|小计|差额|增长|变化|同比|环比|上期|本期|预算|余量|占比|比率|加总|总额|"
                       r"\b(?:total|sum|subtotal|change|delta|growth|difference|prior|current|net|budget|headroom)\b")
_SUMMARY = re.compile(r"(?:(?:\d+(?:\.\d+)*|[一二三四五六七八九十]+)[.、)]?\s*)?"
                      r"(?:摘要|结论|总结|(?:executive )?summary|conclusions?)$")
_DIRECTION = re.compile(r"(上升|增长|增加|下降|减少|下跌|rose\b|fell\b|increased\b|decreased\b)\s*")
_OTHER_PERIOD = re.compile(r"历史|上期|往年|预测|场景|压力测试|(?:19|20)\d\d|"
                           r"\b(?:historical|history|prior|previous|forecast|stress test)\b")


def _summary_checks(ir, findings):
    """Compare explicit current claims only, preserving section ancestry and original line numbers."""
    summaries, sections, section_of, excluded = [], {}, {}, set()
    for line, raw in enumerate(ir.prose, 1):
        title = re.match(r"^ {0,3}(#{1,6})[ \t]+(\S.*)", raw)
        underline = (line < len(ir.prose) and raw.strip() and "|" not in raw and
                     re.fullmatch(r" {0,3}(=+|-+)\s*", ir.prose[line]))
        if title or underline:
            level = len(title[1]) if title else (1 if underline[1][0] == "=" else 2)
            name = normalize((title[2] if title else raw).rstrip("#"))
            sections = {depth: info for depth, info in sections.items() if depth < level}
            sections[level] = (line, bool(_SUMMARY.fullmatch(name)),
                               bool(SCENARIO.search(name) or _OTHER_PERIOD.search(name)))
            continue
        if any(ignore for _, _, ignore in sections.values()):
            excluded.add(line)
            continue
        section = sections[max(sections)][0] if sections else 0
        section_of[line] = section
        if raw.strip() and "|" not in raw and any(summary for _, summary, _ in sections.values()):
            cleaned = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", raw)
            summaries.append((section, line, normalize(REFERENCE.sub("", cleaned).replace("**", ""))))
    if not summaries:
        return
    facts = defaultdict(list)
    for index, (first, width, headers, rows) in enumerate(ir.tables):
        if first in excluded or width != len(headers) or width < 2 or any(len(r) != width for r in rows):
            continue
        cols = [_money_heading(h) for h in headers]
        names = [n for n, _ in cols]
        if names[0] not in {"公司", "企业", "实体", "名称", "对象", "站点", "产品", "项目", "方案",
                            "company", "entity", "name", "site", "product", "item", "option"}:
            continue
        if any(re.search(r"年度|年份|期间|情景|场景|\b(?:year|period|scenario)\b", n) for n in names):
            continue
        paired = (len(names) == 4 and names[1] in {"指标", "metric"}
                  and names[2] in PRIOR and names[3] in CURRENT)
        for row in rows:
            owner = normalize(row[0])
            if not owner or owner in TOTAL | _SUBTOTAL:
                continue
            for col in ([3] if paired else range(1, width)):
                label, unit = cols[col]
                if paired:
                    label, metric_unit = _money_heading(row[1])
                    if metric_unit and any(u and u != metric_unit for u in (cols[2][1], unit)):
                        continue
                    unit = unit or metric_unit
                if not label or label in PRIOR | CURRENT:
                    continue
                try:
                    current = _money_cell(row[col], unit)
                    prior = _money_cell(row[2], cols[2][1] or metric_unit) if paired else None
                    if prior and prior.unit != current.unit:
                        continue
                except Unsupported:
                    continue
                facts[owner, label].append((index, first, prior, current))
    for (owner, label), candidates in facts.items():
        if len(candidates) != 1:
            continue
        index, first, prior, current = candidates[0]
        claim = re.compile(rf"{re.escape(owner)}(?:的|'s|’s)?\s*{re.escape(label)}\s*(.+)")
        for start, line, text in summaries:
            if section_of.get(first) == start or UNCERTAIN.search(text) or SCENARIO.search(text):
                continue
            for clause in (part for sentence in SENTENCES.split(text) for part in CLAUSES.split(sentence)):
                match = claim.fullmatch(clause.strip())
                if not match:
                    continue
                tail = match[1]
                direction = _DIRECTION.match(tail)
                if direction:
                    endpoint = re.match(r"(?:至|到|to\b)\s*(.+)", tail[direction.end():])
                else:
                    endpoint = re.match(r"(?:为|是|:|is\b)\s*(.+)", tail)
                if endpoint:
                    try:
                        stated = _money_cell(endpoint[1], "")
                    except Unsupported:
                        stated = None
                    if stated and stated.unit == current.unit and (
                            stated.interval[0] > current.interval[1] or stated.interval[1] < current.interval[0]):
                        findings.append(dict(rule="table_prose_value", line=line, table_index=index,
                                             entity=owner, metric=label))
                if prior and direction:
                    up = direction[1] in {"上升", "增长", "增加", "rose", "increased"}
                    if (up and current.interval[1] < prior.interval[0]
                            or not up and current.interval[0] > prior.interval[1]):
                        findings.append(dict(rule="table_prose_direction", line=line, table_index=index,
                                             entity=owner, metric=label))


class DocumentIR:
    """Reuse only position-free tokenization. Always bind coordinates in document order."""

    def __init__(self, text, previous=None):
        self.lines = prose_lines(text)
        self.prose = without_inline_code(self.lines).splitlines()
        self._cells = {}
        old = previous._cells if previous is not None else {}

        def cells(raw):
            values = old.get(raw) or self._cells.get(raw)
            if values is None:
                values = tuple(markdown_cells(raw))
            self._cells[raw] = values
            return list(values)

        self.headings, self.tables = _structure_lines(
            "".join(self.lines).splitlines(), locations=True, masked=True, cells=cells)
        self.table_ends = {first + 1 + len(rows) for first, _, _, rows in self.tables}

    def table_note(self, block, locations):
        if not re.fullmatch(r"(?:Note|Source|注|数据来源)[:：][ \t]*\S[^\r\n]{0,159}", block, re.I):
            return False
        for _, first, last in locations:
            prior = first - 1
            if prior and not self.lines[prior-1].strip():
                prior -= 1
            if first != last or prior not in self.table_ends:
                return False
        return True


def verify_draft(text, *, root=None, artifact="final.md", anchor_keys=None, mode="observe",
                 rule_version=None, previous_ir=None):
    """Enforcement is opt-in. A clean preflight never certifies claims or delivery."""
    start = perf_counter()
    if rule_version is None:
        rule_version = RULE_VERSION
    if not isinstance(rule_version, str) or rule_version not in RULE_CAPABILITIES:
        raise ValueError("Unknown preflight rule version.")
    if mode not in ("observe", "enforce"):
        raise ValueError("Choose observe or enforce mode.")
    findings, notes, skipped = [], [], []
    if root is not None:
        root = Path(root).resolve()
    ledger = ledger_checks(root, findings, notes) if root else None
    sources = source_ids(root) if root else set()
    ir = DocumentIR(text, previous_ir)
    lines, prose = ir.lines, ir.prose
    capabilities = RULE_CAPABILITIES[rule_version]
    magnitudes = "magnitudes" in capabilities
    billing = "billing" in capabilities
    extended = "extended" in capabilities
    money = "cny_gbp_units" in capabilities
    coverage = dict(checked_inline_equations=0, numeric_tables=0, unresolved_equations=0) if extended else {}
    if "inline" in capabilities:
        inline_arithmetic_checks(prose, findings, skipped, legacy="legacy" in capabilities, money=money,
                                 coverage=coverage if extended else None, billing=billing, magnitudes=magnitudes)
    for line, content in enumerate(prose, 1):
        for rule, pattern in (("private_citation", PRIVATE_CITATION), ("placeholder", PLACEHOLDER)):
            for match in pattern.finditer(content):
                findings.append(dict(rule=rule, line=line, column=match.start() + 1))
        if sources:
            for ref in sorted(set(REFERENCE.findall(content)) - sources):
                notes.append(dict(rule="undefined_source", source_id=ref, line=line))
    for block, locations in _repeated_prose(lines):
        if "structured_note_exemption" in capabilities and ir.table_note(block, locations):
            continue
        _, first, last = locations[0]
        # Preserve the existing standalone bold-label exception.
        if first == last and re.fullmatch(r"(\*\*|__)(?!\s)(?:(?!\1)[^。！？.!?；;]){1,100}(?<!\s)\1", block.strip()):
            continue
        if any(s.strip() for s in prose[first - 1:last]):
            findings.append(dict(rule="repeated_paragraph", lines=[[a, b] for _, a, b in locations]))

    if anchor_keys is not None:
        notes.extend(dict(rule="anchor", **row) for row in anchor_checks(text, anchor_keys))
    headings, tables = ir.headings, ir.tables
    facts = defaultdict(list)
    with localcontext(Context(prec=96)):
        descriptive = "descriptive_table_non_additive" in capabilities
        if descriptive:
            coverage["checked_non_additive"] = 0
        checked = 0
        for i, table in enumerate(tables):
            checked += table_checks(i, table, findings, skipped, facts,
                                    extended=extended, billing=billing, money=money,
                                    classified=coverage if descriptive else None)
        if "cross_section_table_prose" in capabilities:
            _summary_checks(ir, findings)
        direction_checks(prose, facts, findings, skipped)
    if extended:
        coverage["numeric_tables"] = sum(any(re.search(r"\d", value) for row in rows for value in row)
                                         for _, _, _, rows in tables)
        if (not checked and not coverage["checked_inline_equations"]
                and (coverage["numeric_tables"] or coverage["unresolved_equations"])):
            notes.insert(0, dict(rule="arithmetic_coverage_zero",
                                 message="No arithmetic verified. Check numeric tables and equations independently."))
    reasons = dict(Counter(row["reason"] for row in skipped))
    if reasons:
        notes.append(dict(rule="unsupported_summary", reasons=reasons))
    parsed = headings, [(h, rows) for _, width, h, rows in tables if width == len(h)]
    structure = draft_structure(text, parsed=parsed)
    counts = dict(tier_a=len(findings), tier_b=len(notes), unsupported=len(skipped),
                  unsupported_reasons=reasons, checked_cells=checked, **coverage)
    gate = dict(blocked=bool(findings), ok=not findings) if mode == "enforce" else {}
    return dict(rule_version=rule_version, mode=mode, artifact=str(artifact), would_block=bool(findings), **gate,
                tier_a=findings, tier_b=notes, unsupported=skipped, counts=counts, structure=structure,
                calc_ledger=ledger, elapsed_ms=round((perf_counter() - start) * 1000, 3))


def compact_preflight(report):
    """Show at most eight examples per list. Counts always cover the whole draft."""
    result = {key: report[key] for key in ("rule_version", "mode", "would_block", "elapsed_ms")}
    if "checked_inline_equations" in report["counts"]:
        for key in ("checked_cells", "checked_inline_equations", "numeric_tables", "unresolved_equations"):
            result[key] = report["counts"][key]
    if "checked_non_additive" in report["counts"]:
        result["checked_non_additive"] = report["counts"]["checked_non_additive"]
    if report["mode"] == "enforce":
        result["blocked"] = report["blocked"]
    for key in ("tier_a", "tier_b", "unsupported"):
        result[key + "_count"] = report["counts"][key]
        result[key] = report[key][:8]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", type=Path, help="UTF-8 draft path, or - for stdin")
    parser.add_argument("--root", type=Path, help="task root for the registry and calculation ledger")
    parser.add_argument("--artifact", help="task-relative draft when using --root (default final.md)")
    parser.add_argument("--rule-version", choices=tuple(RULE_CAPABILITIES), default=RULE_VERSION)
    parser.add_argument("--anchor-keys", type=Path, help="JSON list of anchor definitions")
    parser.add_argument("--mode", choices=("observe", "enforce"), default="observe")
    args = parser.parse_args()
    try:
        artifact = args.artifact or "final.md"
        path = args.path
        if path is None and args.root is not None:
            path = safe_path(args.root, artifact)
        elif path is None and args.artifact:
            path = Path(args.artifact)
        text = sys.stdin.read() if path in (None, Path("-")) else path.read_text(encoding="utf-8")
        keys = json.loads(args.anchor_keys.read_text(encoding="utf-8")) if args.anchor_keys else None
        report = verify_draft(text, root=args.root, artifact=args.path or artifact,
                              anchor_keys=keys, mode=args.mode, rule_version=args.rule_version)
    except (OSError, ValueError, TypeError, KeyError, re.error) as exc:
        parser.error(str(exc))
    print(json.dumps(report, ensure_ascii=False, separators=(",", ":")))
    return int(report.get("blocked", False))


if __name__ == "__main__":
    raise SystemExit(main())
