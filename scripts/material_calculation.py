"""Calculate over the text already supplied in one research or review packet."""

from __future__ import annotations
import sys

if __name__ == "__main__" and sys.version_info < (3, 10):
    raise SystemExit(f"Python {sys.version.split()[0]} detected. Research Toolkit requires Python 3.10+. "
                     "Run with a newer interpreter such as /usr/local/bin/python3.")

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
    lines = text.splitlines()
    headings, tables = [], []
    fence = None
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        delimiter = re.match(r"^ {0,3}(\x60{3,}|~{3,})(.*)$", line)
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
        elif "|" in line and i < len(lines) and table_divider(lines[i]):
            headers = markdown_cells(line)
            header_line, divider_width = i, len(markdown_cells(lines[i]))
            if locations or len(headers) == divider_width:
                i += 1
                rows = []
                while i < len(lines) and "|" in lines[i] and not re.match(r"^ {0,3}(?:#|\x60{3}|~{3})", lines[i]):
                    rows.append(markdown_cells(lines[i]))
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
        data = json.loads(text)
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
        return tables[table_index]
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


def calculate(query, text, ref, tables, row_path, table_index):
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
        tables["document"] = ["text"]
        if text is not None:
            if len(text.encode("utf-8")) > 16 * 1024 * 1024:
                raise ValueError("Supply up to 16 MiB of UTF-8 material for calculation.")
            db.execute("INSERT INTO document VALUES (?)", (text,))
            columns, rows = table_rows(text, ref, row_path, table_index)
            if columns:
                if len(columns) > 256:
                    raise ValueError("Too many input columns.")
                names = ", ".join('"' + name.replace('"', '""') + '"' for name in columns)
                db.execute("CREATE TABLE data (" + names + ")")
                tables["data"] = columns
                placeholders = ",".join("?" for _ in columns)
                db.executemany("INSERT INTO data VALUES (" + placeholders + ")", rows)
        for name, fn, arity in (("sqrt", math.sqrt, 1), ("pow", math.pow, 2), ("ln", math.log, 1), ("exp", math.exp, 1)):
            db.create_function(name, arity, fn, deterministic=True)
        db.execute("PRAGMA query_only=ON")
        db.set_authorizer(authorize)
        deadline = time.monotonic() + 5
        db.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
        result = db.execute(query)
        columns = [column[0] for column in result.description]
        rows, size = [], 0
        for row in result:
            values = list(row)
            if any(isinstance(value, bytes) for value in values):
                raise ValueError("Return text or numeric SQL results.")
            size += len(str(values))
            if len(rows) >= 100 or size > 64_000:
                raise ValueError("Return at most 100 bounded result rows.")
            rows.append(values)
        return {"ok": True, "columns": columns, "rows": rows}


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
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
