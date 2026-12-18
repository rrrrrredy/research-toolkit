"""Task-local calculation receipts. Verification never executes a saved query."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import threading

from task_lock import task_lock
from task_storage import parse_json_object, raw_sha256, safe_path, save_text

LEDGER = "analysis/calc_ledger.jsonl"


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def checksum(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def confined(root, name):
    path = safe_path(root, name)
    if path != root / name:
        raise ValueError("Calculation paths must not follow links.")
    return path


def receipt(root, entry):
    """Derive both input identity and a separate checksum covering the returned result."""
    if not isinstance(entry, dict):
        raise ValueError("Expected a calculation object.")
    mode, query, result = (entry.get(k) for k in ("mode", "query", "result"))
    variables, material = entry.get("variables", {}), entry.get("material")
    row_path, index = entry.get("row_path"), entry.get("table_index", 0)
    if (mode not in ("sql", "expr") or not isinstance(query, str) or not isinstance(variables, dict)
            or not isinstance(result, dict) or type(result.get("ok")) is not bool
            or (row_path is not None and not isinstance(row_path, str)) or type(index) is not int or index < 0):
        raise ValueError("Invalid calculation fields.")
    ref = ref_hash = None
    if material is not None:
        if (not isinstance(material, dict) or set(material) != {"ref", "sha256"}
                or not isinstance(material["sha256"], str) or not re.fullmatch("[0-9a-f]{64}", material["sha256"])):
            raise ValueError("Invalid calculation material.")
        ref, ref_hash = material["ref"], material["sha256"]
        if confined(root, ref) == root / LEDGER:
            raise ValueError("A calculation cannot bind its own ledger.")
    inputs = dict(mode=mode, query=query, variables=variables, row_path=row_path, table_index=index)
    calc_id = checksum(dict(inputs, ref=ref, ref_sha256=ref_hash))
    row = dict(schema_version=1, calc_id=calc_id, **inputs, material=material,
               status="ok" if result["ok"] else "error", result=result)
    row["record_sha256"] = checksum(row)
    if any(k not in row or canonical(v) != canonical(row[k]) for k, v in entry.items()):
        raise ValueError("Calculation identity, status or receipt checksum conflict.")
    return row


def read_rows(root, *, numbered=False):
    path = confined(root, LEDGER)
    if not path.exists():
        return "", [], []
    return _parse_rows(root, path.read_bytes(), numbered)


def _parse_rows(root, raw, numbered=False):
    # Keep line boundaries even if one receipt has damaged UTF-8.
    text = raw.decode("utf-8", errors="surrogateescape")
    lines = text.removesuffix("\n").split("\n") if text else []
    rows, errors, seen = [], [], set()
    if text and not text.endswith("\n"):
        errors.append("Incomplete final ledger line.")
    for number, line in enumerate(lines, 1):
        try:
            if re.search(r"[\udc80-\udcff]", line):
                raise ValueError("Invalid UTF-8 in calculation ledger.")
            if not line.lstrip().startswith("{"):
                raise ValueError("Expected a JSON object.")
            row = parse_json_object(line)
            expected = receipt(root, row)
            if row.keys() != expected.keys() or row["calc_id"] in seen:
                raise ValueError("Incomplete or duplicate calculation.")
            seen.add(row["calc_id"])
            rows.append((number, row) if numbered else row)
        except (ValueError, TypeError, RecursionError, OSError) as exc:
            errors.append(f"Line {number}: {exc}")
    return text, rows, errors


# Bound retention to one validated ledger per writer thread. Never reuse a
# filesystem decision (including the confinement of previously bound inputs).
_last = threading.local()
_roots = {}
_roots_lock = threading.Lock()


@contextmanager
def _ledger_lock(root):
    # Register waiters before blocking. Never hold the registry lock during I/O.
    with _roots_lock:
        lock, count = _roots.get(root, (None, 0))
        lock = lock or threading.RLock()
        _roots[root] = lock, count + 1
    try:
        with lock:
            yield
    finally:
        with _roots_lock:
            _, count = _roots[root]
            if count == 1:
                del _roots[root]
            else:
                _roots[root] = lock, count - 1


def record_calculation(root, entry):
    """Return the stable ID. Identical repeats do not replace the file."""
    root = Path(root).resolve()
    with _ledger_lock(root), task_lock(root):
        row = receipt(root, entry)
        path = confined(root, LEDGER)
        raw = path.read_bytes() if path.exists() else b""
        key = (path, hashlib.sha256(raw).digest())
        cached = getattr(_last, "ledger", None)
        if cached and cached[0] == key:
            _, index, refs = cached
            for ref in refs:
                confined(root, ref)
            text = raw.decode("utf-8")
        else:
            text, rows, errors = _parse_rows(root, raw)
            if errors:
                raise ValueError("Refusing to replace an invalid calculation ledger. " + errors[0])
            index = {r["calc_id"]: canonical(r) for r in rows}
            refs = {r["material"]["ref"] for r in rows if r["material"]}
        cid, line = row["calc_id"], canonical(row)
        if cid in index:
            if index[cid] != line:
                raise ValueError("Conflicting calculation for the same calc_id.")
            return cid
        text += line + "\n"
        save_text(root, LEDGER, text, newline="")
        key = path, hashlib.sha256(text.encode("utf-8")).digest()
        if row["material"]:
            refs = refs | {row["material"]["ref"]}
        _last.ledger = key, {**index, cid: line}, refs
        return cid


def verify_calc_ledger(root, *, details=False):
    """Check receipts and compare each distinct original once, without creating a lock file."""
    total = fresh = stale = 0
    errors, hashes, stale_rows = [], {}, []
    try:
        root = Path(root).resolve()
        with _ledger_lock(root), task_lock(root, read_only=True):
            text, rows, errors = read_rows(root, numbered=True)
            total = text.count("\n") + int(bool(text) and not text.endswith("\n"))
            for number, row in rows:
                material = row["material"]
                if material is not None:
                    ref = material["ref"]
                    if ref not in hashes:
                        path = confined(root, ref)
                        hashes[ref] = raw_sha256(path) if path.is_file() else None
                    if hashes[ref] != material["sha256"]:
                        stale += 1
                        if details:
                            stale_rows.append(dict(line=number, calc_id=row["calc_id"], ref=ref,
                                                   expected_sha256=material["sha256"], actual_sha256=hashes[ref]))
                        continue
                fresh += 1
    except (ValueError, OSError) as exc:
        errors.append(str(exc))
    result = dict(ok=not errors and not stale, total=total, fresh=fresh, stale=stale, errors=errors)
    if details:
        result["stale_rows"] = stale_rows
    return result
