"""Calculate over the text already supplied in one research or review packet."""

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
import builtins
from contextlib import closing
import csv
from decimal import Context, Decimal, DecimalException, ROUND_HALF_UP, Underflow, localcontext
import hashlib
import io
import json
import keyword
import math
from pathlib import Path
import re
import sqlite3
import time


def markdown_cells(line):
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def table_divider(line):
    return "|" in line and all(re.fullmatch(r":?-{3,}:?", cell) for cell in markdown_cells(line))


def markdown_structure(text, *, locations=False):
    return _structure_lines(text.splitlines(), locations=locations)


def _structure_lines(lines, *, locations, masked=False, cells=markdown_cells):
    """Pre-masked drafts share the prose scanner's block boundaries."""
    headings, tables = [], []
    fence = None
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        delimiter = None if masked else re.match(r"^ {0,3}(\x60{3,}|~{3,})(.*)$", line)
        if fence:
            if delimiter and delimiter[1].startswith(fence) and not delimiter[2].strip():
                fence = None
            continue
        if delimiter:
            fence = delimiter[1]
            continue
        heading = re.match(r"^ {0,3}#{1,6}[ \t]+(.*)", line)
        if heading:
            headings.append(re.sub(r"[ \t]+#+[ \t]*$", "", heading[1]).strip())
        elif ("|" in line and i < len(lines) and "|" in lines[i]
              and (divider := cells(lines[i])) and all(re.fullmatch(r":?-{3,}:?", c) for c in divider)):
            headers = cells(line)
            header_line, divider_width = i, len(divider)
            if locations or len(headers) == divider_width:
                i += 1
                rows = []
                while i < len(lines) and "|" in lines[i] and not re.match(r"^ {0,3}(?:#|\x60{3}|~{3})", lines[i]):
                    rows.append(cells(lines[i]))
                    i += 1
                tables.append((header_line, divider_width, headers, rows) if locations else (headers, rows))
        elif line.strip() and i < len(lines) and re.fullmatch(r" {0,3}(?:=+|-+)[ \t]*", lines[i]):
            headings.append(line.strip())
            i += 1
    return headings, tables


def draft_structure(text, *, parsed=None):
    headings, tables = markdown_structure(text) if parsed is None else parsed
    return {"nonspace_chars": sum(not char.isspace() for char in text),
            "count_basis": "Unicode code points excluding whitespace, including punctuation and Markdown",
            "headings": headings,
            "tables": [{"headers": header, "data_rows": len(rows)} for header, rows in tables]}


def table_rows(text, ref, row_path, table_index):
    text = text.removeprefix("\ufeff")
    suffix = Path(ref).suffix.lower()
    if suffix == ".json" or suffix not in {".csv", ".tsv"} and text.lstrip().startswith(("[", "{")):
        def decimal_input(token):
            value = float(token)
            if not math.isfinite(value) or Decimal(str(value)) != Decimal(token):
                raise ValueError("JSON number would lose precision before SQL validation.")
            return value
        data = json.loads(text, parse_float=decimal_input)
        if row_path:
            for key in row_path.split("."):
                if not isinstance(data, dict) or key not in data:
                    raise ValueError(f"JSON row_path not found: {row_path}.")
                data = data[key]
        if isinstance(data, dict):
            data = [data]
        if isinstance(data, list) and data and all(isinstance(row, dict) for row in data):
            keys = list(dict.fromkeys(key for row in data for key in row))
            return keys, ([json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value
                           for value in (row.get(key) for key in keys)] for row in data)
        return [], []
    if row_path:
        raise ValueError("row_path selects a dot-separated key in JSON.")
    if suffix in {".csv", ".tsv"}:
        rows = csv.reader(io.StringIO(text, newline=""), delimiter="\t" if suffix == ".tsv" else ",")
        return next(rows, []), rows
    _, tables = markdown_structure(text)
    if tables:
        if not 0 <= table_index < len(tables):
            raise ValueError("Markdown table_index is outside this document.")
        header, rows = tables[table_index]
        def unescape(row):
            return [re.sub(r"\\([\\|])", r"\1", v) for v in row]
        return unescape(header), map(unescape, rows)
    lines = text.splitlines()
    if lines and ("," in lines[0] or "\t" in lines[0]):
        rows = csv.reader(io.StringIO(text, newline=""), delimiter="\t" if "\t" in lines[0] else ",")
        return next(rows), rows
    return [], []


FUNCTIONS = {"sum", "avg", "count", "total", "min", "max", "abs", "round", "length", "nullif", "coalesce",
             "sqrt", "pow", "ln", "exp", "json_extract", "json_array_length", "substr", "instr",
             "replace", "trim", "lower", "upper"}


def authorize(operation, first, second, database, trigger):
    return sqlite3.SQLITE_OK if operation in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ) or (
        operation == sqlite3.SQLITE_FUNCTION and second in FUNCTIONS) else sqlite3.SQLITE_DENY


_CURRENCY = r"HK\$|[$€£¥￥]|CNY|RMB|人民币|GBP|USD|EUR|HKD|美元|欧元|港元|英镑|元"
_SCALE = r"[百千万亿KMB]"
_AMOUNT = re.compile(
    rf"(?P<sign>[+-]?)\s*(?P<prefix>{_CURRENCY})?\s*"
    r"(?P<value>[+-]?(?:0|[1-9][0-9]*|[1-9][0-9]{0,2}(?:,[0-9]{3})+)(?:\.[0-9]+)?)"
    rf"\s*(?P<scale>{_SCALE})?\s*(?P<suffix>{_CURRENCY}|%|pp|bps)?", re.I)
_HEADER = re.compile(rf"(?:[（(]\s*|\s+|(?<=[\u4e00-\u9fff])|(?=[$€£¥￥%]))"
                     rf"({_CURRENCY}|%|pp|bps)?\s*({_SCALE})?\s*({_CURRENCY})?\s*[)）]?$", re.I)
_UNIT = {"$": "USD", "美元": "USD", "€": "EUR", "欧元": "EUR", "£": "GBP", "英镑": "GBP",
         "HK$": "HKD", "港元": "HKD", **dict.fromkeys(("元", "人民币", "¥", "￥", "RMB", "CNY"), "CNY")}
_NON_NUMERIC = {"text", "identifier_text", "mixed"}


def _cell(raw, header=()):
    if raw is None or isinstance(raw, str) and not raw.strip():
        return None, None
    if isinstance(raw, bool):
        return "text", str(raw)
    prefix, scale, suffix = header or (None, None, None)
    labels = [prefix, suffix]
    if isinstance(raw, (int, float)):
        value = Decimal(str(raw))
    else:
        text = str(raw).strip()
        if re.fullmatch(r"0[0-9]+", text):
            return "identifier_text", raw
        m = _AMOUNT.fullmatch(text)
        if not m or m["sign"] and m["value"][0] in "+-":
            return "text", raw
        labels.extend([m["prefix"], m["suffix"]])
        if scale and m["scale"] and scale.upper() != m["scale"].upper():
            return "mixed", raw
        scale = scale or m["scale"]
        value = Decimal(m["sign"] + m["value"].replace(",", ""))
    units = {_UNIT.get(u.upper(), u.upper()) for u in labels if u}
    if len(units) > 1 or scale and units & {"%", "PP", "BPS"}:
        return "mixed", raw
    return next(iter(units), "dimensionless") + (scale or "").upper(), value


def _sqlite_number(value):
    # NUMERIC affinity converts long decimal strings to binary floats *before*
    # the aggregate sees them. Only admit reversible decimal representations.
    if value == value.to_integral_value() and -(2**63) <= value < 2**63:
        return int(value)
    number = float(value)
    if not math.isfinite(number) or Decimal(str(number)) != value or abs(number) >= 2**53:
        raise ValueError("SQL numeric precision exceeded. Use an exact decimal expression.")
    return number


def _typed_data(db, text, ref, tables, row_path, table_index):
    columns, rows = table_rows(text, ref, row_path, table_index)
    if not columns:
        return {}
    if len(columns) > 256:
        raise ValueError("Too many input columns.")
    tables["data"] = columns
    # Two streaming passes avoid storing every CSV cell as a Python object.
    units = dict.fromkeys(columns)
    headers = {name: match.groups() if (match := _HEADER.search(name.strip())) else () for name in columns}
    for row in rows:
        if not row:
            continue
        if len(row) != len(columns):
            raise ValueError("Inconsistent input row width.")
        for name, value in zip(columns, row):
            kind, _ = _cell(value, headers[name])
            if kind and units[name] != kind:
                units[name] = "mixed" if units[name] else kind
    numeric = [units[name] not in _NON_NUMERIC for name in columns]
    names = ['"' + name.replace('"', '""') + ('" NUMERIC' if ok else '" TEXT')
             for name, ok in zip(columns, numeric)]
    db.execute("CREATE TABLE data (" + ", ".join(names) + ")")

    def typed_rows():
        for row in table_rows(text, ref, row_path, table_index)[1]:
            if not row:
                continue
            values = []
            for name, value, ok in zip(columns, row, numeric):
                _, parsed = _cell(value, headers[name])
                values.append(None if parsed is None else _sqlite_number(parsed) if ok else value)
            yield values
    db.executemany("INSERT INTO data VALUES (" + ",".join("?" for _ in columns) + ")", typed_rows())
    return units


# Decimal strings are safe only at the output boundary. In a HAVING clause,
# subquery, ORDER BY or further expression SQLite compares TEXT above numbers.
_SIMPLE_AGG = r'(?:sum|total|avg|min|max|count)\s*\(\s*(?:\w+|\*|"(?:""|[^"])+")\s*\)(?:\s+as\s+\w+)?'
_FINAL_AGGS = re.compile(rf"\s*select\s+{_SIMPLE_AGG}(?:\s*,\s*{_SIMPLE_AGG})*\s+from\s+data\s*;?\s*", re.I)


def _aggregate(name, *, terminal):
    class Aggregate:
        def __init__(self):
            self.value = None
            self.count = 0

        def step(self, value):
            if value is None:
                return
            if isinstance(value, str):
                if name not in ("min", "max"):
                    raise ValueError("Unverified text in numeric aggregate.")
            else:
                value = Decimal(str(value))
                if not value.is_finite():
                    raise ValueError("Nonfinite SQL value.")
            if not self.count:
                self.value = value
            elif name == "min":
                self.value = min(self.value, value)
            elif name == "max":
                self.value = max(self.value, value)
            else:
                self.value += value
            self.count += 1

        def finalize(self):
            if not self.count:
                return 0.0 if name == "total" else None
            if isinstance(self.value, str):
                return self.value
            with localcontext(Context(prec=28)):
                value = self.value / self.count if name == "avg" else self.value
            if value == value.to_integral_value() and -(2**63) <= value < 2**63:
                return int(value)
            if terminal:
                return format(value.normalize(), "f")
            number = float(value)
            if not math.isfinite(number):
                raise ValueError("Nonfinite aggregate result.")
            return number
    return Aggregate


# SQLite converts text to a number before calling SUM(v+0). Check the
# expression's inputs as well as the runtime aggregate arguments. SQLite's
# authorizer resolves aliases, subqueries, quoting and case for us.
_SQL_TOKEN = re.compile(
    r"""--[^\n]*|/\*[\s\S]*?(?:\*/|$)|'(?:''|[^'])*'|"(?:""|[^"])*"|"""
    r"`(?:``|[^`])*`|\[[^\]]*\]|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?|[\w$]+|!=|<>|==|<=|>=|<<|>>|\|\||\S")


def _sql_groups(query):
    """Group already SQLite-validated tokens. Never execute rewritten expressions."""
    stack = [[]]
    for token in _SQL_TOKEN.findall(query):
        if token.startswith(("--", "/*")) or token == ";":
            continue
        token = token.lower()
        if token in ("(", "case"):
            stack.append([] if token == "(" else ["case"])
        elif token == ")" or token == "end" and len(stack) > 1 and stack[-1][:1] == ["case"]:
            group = stack.pop()
            stack[-1].append(tuple(group))
        else:
            stack[-1].append(token)
    if len(stack) != 1:
        raise ValueError("Unresolved SQL grouping.")
    return stack[0]


def _parts(tokens, separators):
    start = 0
    for i, token in enumerate(tokens):
        if token in separators:
            yield tokens[start:i]
            start = i + 1
    yield tokens[start:]


def _identifier(token):
    if not isinstance(token, str):
        return ""
    return token[1:-1].replace('""', '"').replace("``", "`") if token[0] in '"[`' else token


def _compatible(kinds):
    known = set(kinds) - {None}
    if len(known) > 1:
        raise ValueError("Incompatible units or scales. Convert and verify the inputs separately.")
    return next(iter(known), None)


def _numeric(kind):
    if kind in _NON_NUMERIC:
        raise ValueError("Unverified text, identifier or mixed-unit column in numeric operation.")
    return kind


def _ordered(kind):
    if kind in ("mixed", "identifier_text"):
        raise ValueError("No verified ordering for mixed units or identifiers.")
    return kind


def _expression(tokens, columns, tables):
    """Infer a unit per expression. Only numeric literals and NULL have no fixed unit."""
    if not tokens:
        return None
    first = tokens[0]
    if first in {"distinct", "all"}:
        return _expression(tokens[1:], columns, tables)
    if first == "select" or first == "with":
        return _projection(tokens, columns, tables)[0][1]
    if first == "case":
        branches = []
        begin = tokens.index("when")
        test = _expression(tokens[1:begin], columns, tables)
        for part in _parts(tokens[begin+1:], {"when", "else"}):
            if "then" in part:
                pos = part.index("then")
                _compatible([test, _expression(part[:pos], columns, tables)])
                part = part[pos+1:]
            if part:
                branches.append(_expression(part, columns, tables))
        return _compatible(branches)
    if len(tokens) == 1:
        if isinstance(first, tuple):
            return _expression(first, columns, tables)
        if first.startswith("'"):
            return "text"
        if first in {"null", "*"} or first[0].isdigit() or first.startswith("."):
            return None
        key = _identifier(first)
        if key not in columns:
            raise ValueError("Cannot establish numeric column provenance.")
        return columns[key]
    if len(tokens) == 3 and tokens[1] == ".":
        return _expression(tokens[2:], columns, tables)
    if len(tokens) == 2 and isinstance(tokens[1], tuple) and first not in ("+", "-", "~"):
        fn = _identifier(first)
        args = tokens[1]
        if fn == "cast":
            return _numeric(_expression(args[:args.index("as")], columns, tables))
        values = [_expression(arg, columns, tables) for arg in _parts(args, {","})]
        if fn in {"count", "length", "instr", "json_array_length"}:
            return "dimensionless"
        if fn in {"substr", "replace", "lower", "upper", "trim", "json_extract"}:
            return "mixed" if any(v in ("mixed", "identifier_text") for v in values) else "text"
        if fn in {"min", "max"}:
            return _ordered(_compatible(values))
        if fn in {"coalesce", "nullif"}:
            return _compatible(values)
        return _numeric(_compatible(values))

    # BETWEEN owns the next AND at this nesting level. Both bounds are
    # operands of the comparison, even when another predicate follows.
    separators = {tokens.index("and", i + 1) for i, t in enumerate(tokens) if t == "between"}
    for ops in ({"or", "and"}, {"=", "==", "!=", "<>", "<", ">", ">=", "<=", "is", "in", "between"},
                {"+", "-", "&", "|", "<<", ">>", "||"}, {"*", "/", "%"}):
        positions = [i for i, t in enumerate(tokens) if t in ops and i and i not in separators and
                     not (t in {"+", "-"} and tokens[i-1] in {"+", "-", "*", "/", "%"})]
        if not positions:
            continue
        i = positions[-1]
        op = tokens[i]
        negated = op in {"between", "in"} and tokens[i-1] == "not"
        left = _expression(tokens[:i-1 if negated else i], columns, tables)
        rest = tokens[i+1:]
        if op == "between":
            split = rest.index("and")
            low = _expression(rest[:split], columns, tables)
            high = _expression(rest[split+1:], columns, tables)
            _numeric(_compatible([left, low, high]))
            return "dimensionless"
        if op == "in" and len(rest) == 1 and isinstance(rest[0], tuple):
            right = _compatible(_expression(t, columns, tables) for t in _parts(rest[0], {","}))
        else:
            right = _expression(rest[1:] if op == "is" and rest and rest[0] == "not" else rest, columns, tables)
        if op in {"and", "or"}:
            return "dimensionless"
        if op == "||":
            return "mixed" if {left, right} & {"identifier_text", "mixed"} else "text"
        if op in {"=", "==", "!=", "<>", "<", ">", ">=", "<=", "is", "in", "between"}:
            if op == "is" and right is None:
                return "dimensionless"
            if left in _NON_NUMERIC or right in _NON_NUMERIC:
                if left not in _NON_NUMERIC or right not in _NON_NUMERIC or op in {"<", ">", ">=", "<=", "between"}:
                    raise ValueError("Unverified comparison.")
            else:
                _compatible([left, right])
            return "dimensionless"
        _numeric(left)
        _numeric(right)
        if op in {"*", "/"}:
            if right in {None, "dimensionless"}:
                return left
            if left in {None, "dimensionless"}:
                return right if op == "*" else "1/" + right
            if op == "/" and left == right:
                return "dimensionless"
            raise ValueError("Cannot verify compound units.")
        return _compatible([left, right])
    if first in {"+", "-", "~"}:
        return _numeric(_expression(tokens[1:], columns, tables))
    raise ValueError("Cannot establish SQL operand units.")


def _projection(tokens, source, tables=None):
    """Keep projection, filters and ordering separate. Resolve derived column aliases."""
    if "union" in tokens or "except" in tokens or "intersect" in tokens:
        arms = [_projection(part[1:] if part[0] == "all" else part, source, tables)
                for part in _parts(tokens, {"union", "except", "intersect"})]
        return [(items[0][0], _compatible(kind for _, kind in items)) for items in zip(*arms, strict=True)]
    tables = dict(tables or {"data": source, "document": {"text": "text"}})
    columns = source
    start = tokens.index("select") + 1
    if tokens[0] == "with":
        for cte in _parts(tokens[1:start-1], {","}):
            projected = _projection(cte[-1], source, tables)
            if isinstance(cte[1], tuple):
                keys = [_identifier(t) for t in cte[1] if t != ","]
                projected = [(k, pair[1]) for k, pair in zip(keys, projected, strict=True)]
            tables[_identifier(cte[0])] = dict(projected)
    clauses = {"from", "where", "group", "having", "order", "limit", "on"}
    bounds = [i for i in range(start, len(tokens)) if tokens[i] in clauses] + [len(tokens)]
    for a, b in zip(bounds, bounds[1:]):
        if tokens[a] == "from":
            # Never let a derived column inherit a same-named base column's type.
            if any(t in {"join", ","} for t in tokens[a+1:b]):
                raise ValueError("Ambiguous units across joined inputs. Check each input separately.")
            relation = tokens[a+1]
            if isinstance(relation, tuple):
                columns = dict(_projection(relation, source, tables))
            else:
                name = _identifier(relation)
                if name not in tables:
                    raise ValueError("Cannot establish table units.")
                columns = tables[name]
    result = []
    for part in _parts(tokens[start:bounds[0]], {","}):
        if part[-1] == "*":
            result.extend(columns.items())
            continue
        name = _identifier(part[-1]) if len(part) == 1 or "as" in part else ""
        if "as" in part:
            part = part[:part.index("as")]
        elif len(part) == 2 and _identifier(part[-1]) and part[0] not in {"+", "-", "~", "distinct", "all"}:
            name = _identifier(part[-1])
            part = part[:-1]
        if name.startswith("'"):  # SQLite accepts single-quoted aliases.
            name = name[1:-1].replace("''", "'")
        kind = _expression(part, columns, tables)
        if name and any(alias == name and prev != kind for alias, prev in result):
            raise ValueError("Duplicate aliases with different units.")
        result.append((name, kind))
    aliases = {key: kind for key, kind in result if key}
    for a, b in zip(bounds, bounds[1:]):
        clause = tokens[a]
        if clause in {"from", "limit"}:
            continue
        order = clause == "order"
        for part in _parts(tokens[a+(2 if order or clause == "group" else 1):b], {","}):
            if order and part[-1] in {"asc", "desc"}:
                part = part[:-1]
            while order and len(part) == 1 and isinstance(part[0], tuple):
                part = part[0]
            if order and len(part) == 1 and isinstance(part[0], str) and part[0].isdigit():
                kind = result[int(part[0])-1][1]
            else:
                # SQLite prefers the output alias for a bare ORDER BY name.
                # Qualified names and expressions resolve against the input first.
                scope = {**columns, **aliases} if order and len(part) == 1 else {**aliases, **columns}
                kind = _expression(part, scope, tables)
            if order:
                _ordered(kind)
    return result


def _check_units(query, reads, units):
    used = {units[name] for name in reads if name in units}
    opaque = bool(used & _NON_NUMERIC)
    if opaque or len(used - {None}) > 1:
        try:
            _projection(_sql_groups(query), {name.lower(): unit for name, unit in units.items()})
        except (IndexError, TypeError, RecursionError) as exc:
            raise ValueError("Cannot establish SQL operand provenance.") from exc
    return opaque


def calculate(query, text, ref, tables, row_path, table_index):
    tables["document"] = ["text"]
    if not isinstance(query, str) or not query.strip() or len(query) > 16_384:
        raise ValueError("Use a bounded SQL SELECT.")
    if row_path is not None and not isinstance(row_path, str):
        raise ValueError("row_path must be a JSON key path.")
    if type(table_index) is not int or table_index < 0:
        raise ValueError("table_index must be a nonnegative integer.")
    with closing(sqlite3.connect(":memory:")) as db:
        # Python 3.10 lacks setlimit. Bound its input text before insertion as well.
        if hasattr(db, "setlimit"):
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 16 * 1024 * 1024)
        db.execute("CREATE TABLE document(text)")
        units = {}
        if text is not None:
            if len(text.encode("utf-8")) > 16 * 1024 * 1024:
                raise ValueError("Supply up to 16 MiB of UTF-8 material for calculation.")
            db.execute("INSERT INTO document VALUES (?)", (text,))
            units = _typed_data(db, text, ref, tables, row_path, table_index)
        terminal = _FINAL_AGGS.fullmatch(query) is not None
        for name in ("sum", "total", "avg", "min", "max"):
            # SQLite does not instantiate a Python aggregate for an empty set.
            if name != "total" or terminal:
                db.create_aggregate(name, 1, _aggregate(name, terminal=terminal))
        totals = [i for i, m in enumerate(re.finditer(_SIMPLE_AGG, query, re.I))
                  if m[0].lower().startswith("total")] if terminal else []
        for name, fn, arity in (("sqrt", math.sqrt, 1), ("pow", math.pow, 2), ("ln", math.log, 1), ("exp", math.exp, 1)):
            db.create_function(name, arity, fn, deterministic=True)
        db.execute("PRAGMA query_only=ON")
        reads = set()
        document_read = False

        def guard(op, table, field, database, trigger):
            nonlocal document_read
            if op == sqlite3.SQLITE_READ and table == "document":
                document_read = True
            if op == sqlite3.SQLITE_READ and table == "data":
                reads.add(field)
            return authorize(op, table, field, database, trigger)

        db.set_authorizer(guard)
        deadline = time.monotonic() + 5
        db.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
        if units:
            db.execute("EXPLAIN " + query).close()
        text_read = _check_units(query, reads, units)
        # Up to 16 MiB of reversible binary64 values, including subnormals.
        with localcontext(Context(prec=384)):
            result = db.execute(query)
            columns = [column[0] for column in result.description]
            rows, size = [], 0
            for row in result:
                values = list(row)
                for i in totals:
                    if values[i] is None:
                        values[i] = 0.0
                if any(isinstance(v, bytes) or isinstance(v, float) and not math.isfinite(v) for v in values):
                    raise ValueError("Return text or finite numeric SQL results.")
                size += len(str(values))
                if len(rows) >= 100 or size > 64_000:
                    raise ValueError("Return at most 100 bounded result rows.")
                rows.append(values)
        out = {"ok": True, "columns": columns, "rows": rows}
        if units or document_read:
            out.update(column_units=units, dimensionally_verified=bool(reads & units.keys()) and not text_read and not document_read)
            if text_read:
                out["unverified_text_order"] = True
        return out


def bounded(value):
    if not value.is_finite() or not -324 <= value.adjusted() <= 308:
        raise ValueError("Number outside the finite output range.")
    return value


def number(value, literal=None):
    if type(value) is int:
        if value.bit_length() > 1024:
            raise ValueError("Integer too large.")
        return bounded(Decimal(value))
    if type(value) is float and math.isfinite(value):
        # Recover decimal literals from source, before binary float rounding.
        return bounded(Decimal(literal if literal is not None else str(value)))
    raise ValueError("Use finite numeric values only.")


def power(base, exponent):
    if exponent.copy_abs() > 100 or (not base and exponent <= 0):
        raise ValueError("Invalid power or exponent outside [-100, 100].")
    if base:
        # Bound the result before exponentiation, including reciprocal powers.
        magnitude = base.copy_abs().log10() * exponent
        if not -324 <= magnitude < 309:
            raise ValueError("Power outside the finite output range.")
    return base ** exponent


def decimal_call(name, args):
    if name == "sum":
        return sum(args, Decimal(0))
    if name in ("min", "max") and args:
        return min(args) if name == "min" else max(args)
    if name == "round" and len(args) in (1, 2):
        digits = args[1] if len(args) == 2 else Decimal(0)
        if digits != digits.to_integral_value() or not -12 <= digits <= 12:
            raise ValueError("round requires integer digits between -12 and 12.")
        return args[0].quantize(Decimal(1).scaleb(-int(digits)), rounding=ROUND_HALF_UP)
    if name == "pow" and len(args) == 2:
        return power(*args)
    if len(args) == 1:
        x = args[0]
        if name == "abs":
            return x.copy_abs()
        if name == "sqrt" and x >= 0:
            return x.sqrt()
        if name == "ln" and x > 0:
            return x.ln()
        if name == "exp" and -744 <= x <= 709:
            return x.exp()
    raise ValueError("Unsupported function, arguments or numeric domain.")


def expression_value(node, source, names):
    def visit(child):
        return bounded(expression_value(child, source, names))

    if isinstance(node, ast.Constant):
        return number(node.value, ast.get_source_segment(source, node))
    if isinstance(node, ast.Name) and node.id in names and ast.get_source_segment(source, node) == node.id:
        return names[node.id]
    if isinstance(node, ast.UnaryOp):
        # Decimal unary +/- round to the active precision. Keep exact operands for limit checks.
        if isinstance(node.op, ast.UAdd):
            return visit(node.operand)
        if isinstance(node.op, ast.USub):
            return visit(node.operand).copy_negate()
    if isinstance(node, ast.BinOp):
        left, right = visit(node.left), visit(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, (ast.FloorDiv, ast.Mod)):
            quotient, remainder = divmod(left, right)
            # Decimal truncates towards zero. Preserve Python floor and modulus semantics.
            if remainder and (remainder < 0) != (right < 0):
                quotient, remainder = quotient - 1, remainder + right
            return quotient if isinstance(node.op, ast.FloorDiv) else remainder
        if isinstance(node.op, ast.Pow):
            return power(left, right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        name, args = node.func.id, node.args
        if ast.get_source_segment(source, node.func) != name:
            raise ValueError("Use an exact function name.")
        if name in ("sum", "min", "max") and len(args) == 1 and isinstance(args[0], (ast.List, ast.Tuple)):
            args = args[0].elts
        elif name == "sum" or (name in ("min", "max") and len(args) < 2):
            raise ValueError("Use a list or tuple for the aggregate.")
        return decimal_call(name, [visit(arg) for arg in args])
    raise ValueError("Unsupported arithmetic expression or unknown variable.")


def expression_inputs(expr, variables):
    if not isinstance(expr, str) or not 1 <= len(expr) <= 2048:
        raise ValueError("Use an expression of 1 to 2048 characters.")
    if not isinstance(variables, dict) or len(variables) > 64:
        raise ValueError("Supply up to 64 named variables.")
    names = {}
    for key, value in variables.items():
        if (not isinstance(key, str) or not key.isidentifier() or "__" in key
                or keyword.iskeyword(key) or key in vars(builtins)):
            raise ValueError("Invalid or reserved variable name.")
        names[key] = number(value)
    return names


def calculate_expression(expr, variables=None, *, precision=28):
    """Evaluate a bounded numeric tree without resolving Python objects or names."""
    variables = {} if variables is None else variables
    try:
        if type(precision) is not int or not 1 <= precision <= 100:
            raise ValueError("Use a decimal precision between 1 and 100.")
        names = expression_inputs(expr, variables)
        source = expr.strip()
        # Redundant parentheses disappear from the syntax tree. Bound these before parsing too.
        nesting = 0
        for char in source:
            nesting += (char in "([") - (char in ")]")
            if nesting > 16:
                raise ValueError("Expression nesting exceeds 16.")
        tree = ast.parse(source, mode="eval")
        pending, count = [(tree, 0)], 0
        while pending:
            node, depth = pending.pop()
            count += 1
            if count > 128 or depth > 16:
                raise ValueError("Expression exceeds 128 nodes or depth 16.")
            pending.extend((child, depth + 1) for child in ast.iter_child_nodes(node))
        with localcontext(Context(prec=precision, Emin=-324, Emax=308)) as ctx:
            ctx.traps[Underflow] = True
            result = bounded(+expression_value(tree.body, source, names))
            numeric = float(result)
            if not math.isfinite(numeric) or (result and not numeric):
                raise ValueError("Result cannot be represented as a finite number.")
            text = format(result, "f") if result else "0"
            if "." in text:
                text = text.rstrip("0").rstrip(".")
        return {"ok": True, "mode": "expr", "value": text, "numeric": numeric,
                "expression": expr, "variables": variables, "ref": None}
    except (DecimalException, SyntaxError, OverflowError, RecursionError, ZeroDivisionError):
        return {"ok": False, "error": "Invalid expression or arithmetic outside numeric limits."}
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}


def calculate_in_context(context, query, ref=None, *, row_path=None, table_index=0,
                         mode="sql", variables=None, root=None):
    # Only use text already delivered to this window. File references, including hashes,
    # cannot cause a material read. Only a trusted caller can supply the task root for recording.
    materials, tables = {}, {}
    try:
        if mode not in ("sql", "expr"):
            raise ValueError("Use sql or expr mode.")
        if mode == "expr" and context is None and ref is None:
            context = {}
        if not isinstance(context, dict):
            raise ValueError("Supply the current work_context or review assignment object.")
        packet = context.get("work_context", context.get("assignment", context))
        if not isinstance(packet, dict):
            raise ValueError("The supplied work or review packet must be an object.")
        texts = packet.get("files", packet.get("sources", {}))
        if not isinstance(texts, dict):
            raise ValueError("Supply the packet's inline source or work files.")
        materials = {name: value for name, value in texts.items() if isinstance(value, str)}
        report = packet.get("report_path")
        if isinstance(report, str) and isinstance(packet.get("report"), str):
            materials[report] = packet["report"]
        if ref is not None and (not isinstance(ref, str) or ref not in materials):
            raise ValueError("Unknown or unauthorized material reference in this packet.")
        if mode == "expr" and ref is not None:
            if ":" in ref or "\\" in ref or any(part in ("", ".", "..") for part in ref.split("/")):
                raise ValueError("Use a task-relative material reference.")
    except ValueError as exc:
        error = {"ok": False, "error": str(exc)}
        return {**error, "tables": tables, "allowed_refs": sorted(materials)} if mode == "sql" else error
    if mode == "expr":
        if row_path is not None or type(table_index) is not int or table_index != 0:
            return {"ok": False, "error": "Table selectors apply only to SQL."}
        result = calculate_expression(query, variables)
        if result["ok"]:
            result["ref"] = ref
        elif root is not None:
            # Domain errors are recordable. Reject malformed or non-finite inputs before JSONL.
            try:
                expression_inputs(query, {} if variables is None else variables)
            except ValueError:
                return result
    else:
        try:
            if variables is not None:
                raise ValueError("Variables apply only to expr mode.")
            result = calculate(query, materials.get(ref), ref, tables, row_path, table_index)
        except (ValueError, csv.Error, sqlite3.Error) as exc:
            result = {"ok": False, "error": str(exc), "tables": tables, "allowed_refs": sorted(materials)}
    if root is not None:
        from calc_ledger import record_calculation
        material = None if ref is None else {
            "ref": ref, "sha256": hashlib.sha256(materials[ref].encode("utf-8")).hexdigest()}
        record_calculation(root, dict(mode=mode, query=query, variables={} if variables is None else variables,
                                      material=material, row_path=row_path, table_index=table_index, result=result))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", type=Path, help="JSON request file. Defaults to UTF-8 JSON on stdin.")
    parser.add_argument("--task-root", type=Path, help="Record this calculation in an existing task directory.")
    args = parser.parse_args()
    mode = "sql"
    try:
        raw = (args.request.read_text(encoding="utf-8-sig") if args.request and str(args.request) != "-"
               else sys.stdin.buffer.read().decode("utf-8-sig"))
        request = json.loads(raw)
        if isinstance(request, dict):
            mode = request.get("mode", "sql")
        if not isinstance(request, dict) or set(request) - {"context", "query", "ref", "row_path", "table_index",
                                                           "mode", "variables"}:
            raise ValueError("Supply context, query and optionally ref, row_path or table_index.")
        result = calculate_in_context(request.get("context"), request.get("query"), request.get("ref"),
                                      row_path=request.get("row_path"), table_index=request.get("table_index", 0),
                                      mode=mode, variables=request.get("variables"), root=args.task_root)
    except (ValueError, OSError) as exc:
        result = {"ok": False, "error": str(exc)}
        if mode == "sql":
            result.update(tables={}, allowed_refs=[])
    # Preserve the compact historical CLI response for unitless integer rows.
    if (result.get("dimensionally_verified") and set(result["column_units"].values()) == {"dimensionless"}
            and all(type(v) is int for row in result["rows"] for v in row)):
        result = {k: result[k] for k in ("ok", "columns", "rows")}
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
