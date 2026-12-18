"""Shared task-local reads and writes; no research or orchestration decisions."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import tempfile

from task_snapshot import current_snapshot, file_value, invalidate_path, read_text, require_writable, snapshot_hashes


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def parse_json_object(text):
    """Parse one review object, optionally fenced. Never rewrite the captured response."""
    if not isinstance(text, str):
        raise ValueError("Review response must be text.")
    body = text.strip().removeprefix("\ufeff").strip()
    if body.startswith("```"):
        match = re.fullmatch(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n```", body,
                             flags=re.IGNORECASE | re.ASCII | re.DOTALL)
        if not match:
            raise ValueError("Expected one complete JSON fence without surrounding prose.")
        body = match[1]

    def unique(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError("Duplicate JSON object key.")
            obj[key] = value
        return obj

    def finite(token):
        value = float(token)
        if not math.isfinite(value):
            raise ValueError("Non-finite JSON number.")
        return value

    value = json.loads(body, object_pairs_hook=unique, parse_constant=finite, parse_float=finite)
    if not isinstance(value, dict):
        raise ValueError("Review response must be a JSON object.")
    return value


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


def raw_sha256(path):
    return file_value(path, "raw_sha256", lambda: _raw_sha256(path))


def _raw_sha256(path):
    pair = snapshot_hashes(path)
    if pair is not None:
        return pair[0]
    return disk_raw_sha256(path)


def disk_raw_sha256(path):
    """Publication barrier. Never consult a snapshot or a staged overlay."""
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def file_io_path(path):
    """Keep Windows task files and their longer backup paths accessible."""
    value = str(Path(path).resolve())
    if os.name == 'nt' and not value.startswith('\\\\?\\'):
        value = '\\\\?\\UNC\\' + value[2:] if value.startswith('\\\\') else '\\\\?\\' + value
    return Path(value)


def safe_path(root: Path, name: str) -> Path:
    if not isinstance(name, str) or not name or ':' in name or '\\' in name:
        raise ValueError('Use a task-relative path with forward slashes.')
    if name.startswith('/') or any(p in {'.', '..', ''} for p in name.split('/')):
        raise ValueError('Path must stay inside the task directory.')
    snapshot = current_snapshot(root)
    try:
        path = (root / name).resolve()
        path.relative_to(root.resolve())
    except (OSError, ValueError, RuntimeError):
        if snapshot is not None:
            snapshot.uncacheable()
        raise
    if snapshot is not None:
        snapshot.watch(name, path)
    return path


def load(root, name):
    path = safe_path(root, name)
    return file_value(path, ("json", name), lambda: _load(path, name))


def _load(path, name):
    try:
        value = json.loads(read_text(path))
    except json.JSONDecodeError as exc:
        raise ValueError(f'{name}: invalid JSON at line {exc.lineno}, column {exc.colno}. Preserve the file and recover its saved version.') from None
    if name == 'state/progress.json':
        if not isinstance(value, dict):
            raise ValueError(f'{name}: expected a JSON object, not {type(value).__name__}.')
        if 'brief' in value and not isinstance(value['brief'], dict):
            raise ValueError(f'{name}: brief must be a JSON object.')
    return value


def task_root(workspace: Path, task: str, *, create=False) -> Path:
    if not isinstance(task, str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}', task):
        raise ValueError('Task ID must use letters, numbers, underscores or hyphens.')
    workspace = workspace.expanduser().resolve()
    root = (workspace / task).resolve()
    root.relative_to(workspace)
    root = file_io_path(root)
    if create:
        root.mkdir(parents=True, exist_ok=True)
    elif not root.is_dir():
        raise ValueError('Task does not exist. Start it first.')
    return root


def save(root, name, data):
    save_text(root, name, json.dumps(data, ensure_ascii=False, indent=2) + '\n')


@contextmanager
def review_batch(root):
    """Publish the review log once, under the caller's exclusive task lock."""
    snapshot = current_snapshot(root)
    if snapshot is None or snapshot.review_batch is not None:
        raise ValueError("A review batch needs its own locked task.")
    rows, originals = [], {}
    created = set()
    snapshot.review_batch = rows, originals, created
    try:
        yield
        snapshot.review_batch = None
        if rows:
            path = safe_path(root, "logs/review.jsonl")
            prefix = path.read_bytes().decode("utf-8") if path.exists() else ""
            if prefix and not prefix.endswith("\n"):
                prefix += "\n"
            save_text(root, "logs/review.jsonl", prefix + "".join(
                json.dumps(row, ensure_ascii=False) + "\n" for row in rows), newline="")
    except BaseException:
        snapshot.review_batch = None
        for path, previous in reversed(originals.items()):
            if previous is None:
                path.unlink(missing_ok=True)
            else:
                save_text(root, path.relative_to(root).as_posix(), previous.decode("utf-8"), newline="")
        for parent in sorted(created, key=lambda path: len(path.parts), reverse=True):
            if parent.is_dir() and not any(parent.iterdir()):
                parent.rmdir()
        snapshot.invalidate()
        raise
    finally:
        snapshot.review_batch = None


def _remember(root, path):
    snapshot = current_snapshot(root)
    if snapshot is not None and snapshot.review_batch is not None:
        _, originals, created = snapshot.review_batch
        parent = path.parent
        while parent != root and parent.is_relative_to(root) and not parent.exists():
            created.add(parent)
            parent = parent.parent
        if path not in originals:
            originals[path] = path.read_bytes() if path.exists() else None


def write_bytes(root, path, data):
    require_writable(root)
    _remember(root, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.write_bytes(data)
    finally:
        invalidate_path(root, path)


def save_text(root, name, content, *, newline=None):
    require_writable(root)
    path = safe_path(root, name)
    _remember(root, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', newline=newline,
                                         dir=path.parent, prefix='.' + path.name + '.', suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        if path.exists():
            shutil.copymode(path, temporary)
        os.replace(temporary, path)
        invalidate_path(root, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
