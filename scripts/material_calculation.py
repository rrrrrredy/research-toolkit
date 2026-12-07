"""Calculate over the text already supplied in one research or review packet."""

from __future__ import annotations

import argparse
from contextlib import closing
import csv
import io
import json
import math
from pathlib import Path
import re
import sqlite3
import sys
import time


def markdown_cells(line):
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def table_divider(line):
    return "|" in line and all(re.fullmatch(r":?-{3,}:?", cell) for cell in markdown_cells(line))


def markdown_structure(text):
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
            if len(headers) == len(markdown_cells(lines[i])):
                i += 1
                rows = []
                while i < len(lines) and "|" in lines[i] and not re.match(r"^ {0,3}(?:#|\x60{3}|~{3})", lines[i]):
                    rows.append(markdown_cells(lines[i]))
                    i += 1
                tables.append((headers, rows))
        elif line.strip() and i < len(lines) and re.fullmatch(r" {0,3}(?:=+|-+)[ \t]*", lines[i]):
            headings.append(line.strip())
            i += 1
    return headings, tables


def draft_structure(text):
    headings, tables = markdown_structure(text)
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


def calculate_in_context(context, query, ref=None, *, row_path=None, table_index=0):
    # Only use text already delivered to this window. File references, including hashes,
    # cannot cause a filesystem read. The adapter supplies the same packet the agent saw.
    materials, tables = {}, {}
    try:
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
        return calculate(query, materials.get(ref), ref, tables, row_path, table_index)
    except (ValueError, csv.Error, sqlite3.Error) as exc:
        return {"ok": False, "error": str(exc), "tables": tables, "allowed_refs": sorted(materials)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", type=Path, help="JSON request file. Defaults to UTF-8 JSON on stdin.")
    args = parser.parse_args()
    try:
        raw = args.request.read_text(encoding="utf-8-sig") if args.request else sys.stdin.buffer.read().decode("utf-8-sig")
        request = json.loads(raw)
        if not isinstance(request, dict) or set(request) - {"context", "query", "ref", "row_path", "table_index"}:
            raise ValueError("Supply context, query and optionally ref, row_path or table_index.")
        result = calculate_in_context(request.get("context"), request.get("query"), request.get("ref"),
                                      row_path=request.get("row_path"), table_index=request.get("table_index", 0))
    except (ValueError, OSError) as exc:
        result = {"ok": False, "error": str(exc), "tables": {}, "allowed_refs": []}
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
