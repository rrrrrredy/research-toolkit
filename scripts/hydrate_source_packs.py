#!/usr/bin/env python3
"""Restore frozen, hash-bound public evaluation inputs. No network without --fetch."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import ssl
import tempfile
import time
from urllib.parse import urljoin, urlsplit

from check_delivery import CANONICAL_TEXT_HASH_SUFFIXES, sha256_file
from task_lock import task_lock
from task_storage import raw_sha256, safe_path, save

EVALS = Path(__file__).resolve().parents[1] / "evals"
INDEX = "frozen_snapshot.json"
LIMIT = 20 * 1024 * 1024
TIMEOUT = 20
REDIRECTS = 3
ORIGINS = ("downloaded_original", "historical_text_extract", "normalized_text", "curated_local_extract")


def public_address(host):
    answers = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    if not answers:
        raise ValueError("no address")
    for family, _, _, _, address in answers:
        ip = ipaddress.ip_address(address[0])
        if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local
                or ip.is_unspecified or (ip.version == 6 and (
                    ip not in ipaddress.ip_network("2000::/3") or ip.sixtofour or ip.teredo))):
            raise ValueError("non-public address")
    return answers[0][0], answers[0][4]


class PublicHTTPS(http.client.HTTPSConnection):
    """Pin the vetted address. Keep the DNS name for Host, SNI and certificate checks."""
    def connect(self):
        family, address = public_address(self.host)
        with socket.socket(family, socket.SOCK_STREAM) as sock:
            sock.settimeout(remaining(self.deadline))
            sock.connect(address)
            sock.settimeout(remaining(self.deadline))
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def remaining(deadline):
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise TimeoutError("download timeout")
    return seconds


def fetch(url):
    deadline = time.monotonic() + TIMEOUT
    for hop in range(REDIRECTS + 1):
        parts = urlsplit(url)
        if (parts.scheme != "https" or not parts.hostname or parts.username is not None
                or parts.port not in (None, 443) or "\\" in url or "%" in parts.netloc
                or any(ord(c) <= 32 or ord(c) == 127 for c in url)):
            raise ValueError("public HTTPS on port 443 required")
        connection = PublicHTTPS(parts.hostname, port=443, timeout=remaining(deadline), context=ssl.create_default_context())
        connection.deadline = deadline
        try:
            target = parts.path or "/"
            connection.request("GET", target + ("?" + parts.query if parts.query else ""))
            transport = connection.sock
            transport.settimeout(remaining(deadline))
            with connection.getresponse() as response:
                if response.status in (301, 302, 303, 307, 308):
                    location = response.getheader("Location")
                    if not location or hop == REDIRECTS:
                        raise ValueError("redirect limit or missing location")
                    url = urljoin(url, location)
                    continue
                if response.status != 200:
                    raise ValueError(f"HTTP {response.status}")
                if response.length is not None and response.length > LIMIT:
                    raise ValueError("oversized response")
                data = bytearray()
                while True:
                    transport.settimeout(remaining(deadline))
                    block = response.read1(min(65536, LIMIT + 1 - len(data)))
                    if not block:
                        return bytes(data)
                    data.extend(block)
                    if len(data) > LIMIT:
                        raise ValueError("oversized response")
                    if response.isclosed():
                        return bytes(data)
        finally:
            connection.close()


def identity(row):
    source_id, expected = row["source_id"], row["sha256"]
    if not isinstance(source_id, str) or not source_id.strip() or not re.fullmatch("[0-9a-f]{64}", expected):
        raise ValueError("invalid source identity")
    return source_id, expected


def read_index(cache):
    path = safe_path(cache, INDEX)
    if not path.exists():
        return {}
    doc = json.loads(path.read_bytes())
    if not isinstance(doc, dict) or doc.get("schema_version") != 1 or not isinstance(doc.get("records"), list):
        raise ValueError("invalid snapshot index")
    entries = {}
    for entry in doc["records"]:
        if not isinstance(entry, dict):
            raise ValueError("invalid cache entry")
        key = identity(entry)
        if key in entries:
            raise ValueError("duplicate source identity")
        entries[key] = entry
    return entries


def text_capture(row):
    return Path(row["evidence_path"]).suffix.lower() in CANONICAL_TEXT_HASH_SUFFIXES


def object_path(cache, row):
    # Only the frozen record determines the object path and text/binary hash rule.
    suffix = ".txt" if text_capture(row) else ".bin"
    return safe_path(cache, "objects/" + identity(row)[1] + suffix)


def verified_object(cache, index, row):
    source_id, expected = identity(row)
    entry = index.get((source_id, expected))
    if entry is None or entry.get("status") != "verified":
        raise ValueError(entry.get("status", "unavailable") if entry else "unavailable")
    path = object_path(cache, row)
    if (entry.get("origin_kind") not in ORIGINS or entry.get("canonical_sha256") != expected
            or not path.is_file() or path.stat().st_size > LIMIT
            or raw_sha256(path) != entry.get("raw_sha256") or sha256_file(path) != expected):
        raise ValueError("mismatch")
    return path


def local_bytes(directory, pack, row):
    relative = row["evidence_path"]
    name = Path(relative).name
    for candidate in (relative, f"{pack}/{name}", name, row["source_id"] + Path(name).suffix, row["sha256"]):
        path = safe_path(directory, candidate)
        if path.is_file():
            with path.open("rb") as stream:
                data = stream.read(LIMIT + 1)
            if len(data) > LIMIT:
                raise ValueError("oversized local input")
            return data
    raise FileNotFoundError("local original unavailable")


def import_record(cache, pack, row, data, origin):
    source_id, expected = identity(row)
    dest = object_path(cache, row)
    pdf = data.lstrip().startswith(b"%PDF-")
    # A fetched PDF cannot substitute for a previously extracted text snapshot.
    suffix = ".pdf" if pdf else dest.suffix
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        incoming = Path(tmp) / ("capture" + suffix)
        incoming.write_bytes(data)
        raw = hashlib.sha256(data).hexdigest()
        canonical = sha256_file(incoming)
        entry = dict(pack_id=pack, source_id=source_id, sha256=expected, raw_sha256=raw,
                     canonical_sha256=canonical, origin_kind=origin, status="mismatch")
        if pdf and text_capture(row):
            entry["reason"] = "PDF bytes require the original verified text extract via --from-local-dir"
            return entry
        if canonical != expected:
            return entry
        if dest.exists():
            if sha256_file(dest) != expected:
                entry["reason"] = "existing object changed"
                return entry
            retained = raw_sha256(dest)
            if retained != raw:
                # Equivalent LF/CRLF acquisitions share the first immutable object.
                entry.update(acquired_raw_sha256=raw, raw_sha256=retained)
        else:
            os.replace(incoming, dest)
        entry["status"] = "verified"
        return entry


def records(evals, pack, case):
    from check_eval_source_integrity import read_json, read_jsonl, read_source_policy
    policies = read_source_policy(evals / "source_policy.json")
    if case is not None:
        path = next((p for p in (evals / "cases").glob("*.json") if p.stem == case), None)
        if path is None:
            raise ValueError("unknown case")
        pack = read_json(path)["source_pack"]
    seen = set()
    for name, policy in sorted(policies.items()):
        if (pack is not None and name != pack) or policy["kind"] != "public_sources":
            continue
        directory = safe_path(evals / "source_packs", name)
        rows = read_jsonl(directory / "sources.jsonl")
        manifest = read_json(directory / "manifest.json")
        if (not rows or manifest["source_pack_id"] != name or manifest["source_count"] != len(rows)
                or manifest["source_ids"] != [r["source_id"] for r in rows]):
            raise ValueError(f"{name}: inconsistent source manifest")
        for row in rows:
            key = identity(row)
            if key in seen:
                raise ValueError("duplicate source identity")
            seen.add(key)
            yield name, row
    if not seen:
        raise ValueError("no eligible public source pack")


def run(args):
    cache = args.cache_dir.resolve()
    rows = list(records(args.evals_dir.resolve(), args.pack, args.case))
    writing = args.fetch or args.from_local_dir is not None
    if writing:
        cache.mkdir(parents=True, exist_ok=True)
    stats = Counter()
    with task_lock(cache, read_only=not writing):
        index = read_index(cache)
        for pack, row in rows:
            key = identity(row)
            if writing:
                origin = "downloaded_original" if args.fetch else args.origin_kind or (
                    "historical_text_extract" if text_capture(row) and row.get("capture_format") == "txt"
                    else "curated_local_extract")
                try:
                    data = fetch(row["url"]) if args.fetch else local_bytes(args.from_local_dir.resolve(), pack, row)
                    index[key] = import_record(cache, pack, row, data, origin)
                except (OSError, ValueError, http.client.HTTPException) as exc:
                    # A partial local import must not erase an earlier verification or mismatch.
                    if key not in index or not isinstance(exc, FileNotFoundError):
                        index[key] = dict(pack_id=pack, source_id=key[0], sha256=key[1], origin_kind=origin,
                                          raw_sha256=None, canonical_sha256=None, status="unavailable",
                                          reason=type(exc).__name__)
            try:
                verified_object(cache, index, row)
                stats["verified"] += 1
            except (OSError, ValueError) as exc:
                status = "mismatch" if str(exc) == "mismatch" else "unavailable"
                stats[status] += 1
                if writing:
                    index[key]["status"] = status
                print(f"{pack}/{key[0]}: {status}")
        if writing:
            save(cache, INDEX, {"schema_version": 1, "records": [index[k] for k in sorted(index)]})
    print(json.dumps({"records": len(rows), "unique_sha256": len({r["sha256"] for _, r in rows}),
                      **{s: stats[s] for s in ("verified", "mismatch", "unavailable")}}, sort_keys=True))
    return int(stats["verified"] != len(rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--evals-dir", type=Path, default=EVALS)
    parser.add_argument("--cache-dir", type=Path, default=EVALS / "cache/source_originals")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--pack")
    selection.add_argument("--case")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--from-local-dir", type=Path)
    mode.add_argument("--verify-only", action="store_true", help="Read-only audit (default)")
    mode.add_argument("--fetch", action="store_true", help="Allow public HTTPS retrieval for this invocation")
    parser.add_argument("--origin-kind", choices=ORIGINS, help="Provenance of a local import")
    args = parser.parse_args()
    if args.origin_kind and not args.from_local_dir:
        parser.error("--origin-kind requires --from-local-dir")
    try:
        return run(args)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.exit(1, f"Source cache error: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
