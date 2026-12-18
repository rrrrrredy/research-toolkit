"""Private, thread-local read reuse for one outer task lock."""
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import io
import os
from pathlib import Path
import threading

_local = threading.local()


def _fingerprint(path, *, follow=True):
    try:
        stat = os.stat(path, follow_symlinks=follow)
    except FileNotFoundError:
        return None
    except OSError:
        # Never turn an inaccessible dependency into a reusable result.
        return object()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


class TaskSnapshot:
    overlay = None
    review_batch = None

    def __init__(self, root):
        self.root = root
        self.lf_sha256 = {}
        self.raw_sha256 = {}
        self._files = {}
        self._byte_budget = 16 * 1024 * 1024
        self._stamps = {}
        self._parsed = {}
        self._checks = {}
        self._watching = []

    def invalidate(self, path=None):
        self._checks.clear()
        for dependencies in self._watching:
            dependencies[None] = None  # A write during a check prevents publication.
        self._evict_file(path)

    def _evict_file(self, path):
        entries = self._files.values() if path is None else (self._files.get(path, {}),)
        self._byte_budget += sum(len(item["shared_content"]) for item in entries if "shared_content" in item)
        if path is None:
            self._parsed.clear()
        elif path.suffix.lower() in (".csv", ".jsonl"):
            # An activity-log append should not evict the source and claim indexes.
            self._parsed.pop(path.suffix.lower(), None)
        for bucket in (self.lf_sha256, self.raw_sha256, self._files, self._stamps):
            if path is None:
                bucket.clear()
            else:
                bucket.pop(path, None)

    def read(self, path, kind, compute):
        """Only publish a successful read of an unchanged file, never an exception."""
        stamp = _fingerprint(path)
        if path in self._stamps and self._stamps[path] != stamp:
            # A fresh check may already have observed this new fingerprint.
            # Drop only old entries. In-flight checks compare their own stamps.
            self._evict_file(path)
            for key, (deps, _) in list(self._checks.items()):
                if path in deps and deps[path] != stamp:
                    del self._checks[key]
        if kind == "lf_sha256":
            bucket, key = self.lf_sha256, path
        elif kind == "raw_sha256":
            bucket, key = self.raw_sha256, path
        else:
            bucket, key = self._files.get(path, {}), kind
        if key in bucket:
            return deepcopy(bucket[key])
        if kind == "shared_content" and path.stat().st_size > self._byte_budget:
            return None
        value = compute()
        if stamp is not None and _fingerprint(path) == stamp:
            if kind == "shared_content":
                if len(value) > self._byte_budget:
                    return value
                self._byte_budget -= len(value)
            if kind not in ("lf_sha256", "raw_sha256"):
                bucket = self._files.setdefault(path, {})
            self._stamps[path] = stamp
            bucket[key] = deepcopy(value)
        return value

    def parsed(self, key, parse):
        """Text parsers are pure. Include the full input and validation policy in key."""
        cache = self._parsed.setdefault(key[0], {})
        if key in cache:
            return deepcopy(cache[key])
        rows, errors = parse()
        if not errors:
            cache[key] = deepcopy(rows), []
        return rows, errors

    def index(self, key, compute, only):
        cache = self._parsed.setdefault(key[0], {})
        if key not in cache:
            cache[key] = compute()
        rows = cache[key]
        # Never copy a whole registry once per ID when validating many bindings.
        if only is not None:
            rows = {only: rows[only]} if only in rows else {}
        return deepcopy(rows)

    def uncacheable(self):
        if self._watching:
            self._watching[-1][None] = None

    def watch(self, name, path):
        # safe_path has already checked confinement. Track parent entries as
        # well so substituting a link cannot preserve a cached path decision.
        if not self._watching:
            return
        deps = self._watching[-1]
        if self.root / name != path:
            self.uncacheable()  # Revalidate links from scratch.
            return
        while path not in deps and path != self.root:
            deps[path] = _fingerprint(path, follow=False)
            path = path.parent

    def validated(self, key, check):
        """Capture the transitive safe_path reads of a complete, successful check."""
        def stable(deps):
            return None not in deps and all(_fingerprint(p, follow=False) == s for p, s in deps.items())

        def propagate(deps):
            if self._watching:
                for path, stamp in deps.items():
                    self._watching[-1].setdefault(path, stamp)

        entry = self._checks.get(key)
        if entry is not None and stable(entry[0]):
            deps, result = entry
            propagate(deps)
            return deepcopy(result)
        self._checks.pop(key, None)
        deps = {}
        self._watching.append(deps)
        try:
            result = check()
        finally:
            self._watching.pop()
            propagate(deps)
        if stable(deps):
            self._checks[key] = deps, deepcopy(result)
        return result


def _active():
    if getattr(_local, "pid", None) != os.getpid():
        _local.pid, _local.stack = os.getpid(), []
    return _local.stack


def current_snapshot(root=None):
    stack = _active()
    if not stack:
        return None
    if root is None:
        return stack[-1]
    for snapshot in reversed(stack):
        if snapshot.root == root:
            return snapshot
    resolved = Path(root).resolve()
    return next((s for s in reversed(stack) if s.root == resolved), None)


@contextmanager
def _snapshot_scope(root, *, snapshot=None):
    """Called only after task_lock has obtained ownership, including archived reads."""
    stack = _active()
    if snapshot is None:
        snapshot = current_snapshot(root)
    if snapshot is None:
        snapshot = TaskSnapshot(root)
    stack.append(snapshot)
    try:
        yield
    finally:
        stack.pop()
        if snapshot not in stack:
            snapshot.invalidate()


def require_writable(root):
    snapshot = current_snapshot(root)
    if snapshot is not None and snapshot.overlay is not None:
        raise ValueError("The delivery candidate is read-only.")


def invalidate_path(root, path=None):
    snapshot = current_snapshot(root)
    if snapshot is not None:
        snapshot.invalidate(None if path is None else (snapshot.root / path).resolve())


def _owner(path):
    stack = _active()
    if stack:
        path = path.absolute()
        for snapshot in reversed(stack):
            if path.is_relative_to(snapshot.root) and ".." not in path.parts:
                return snapshot
    return None


def file_value(path, kind, compute):
    owner = _owner(path)
    return owner.read(path.absolute(), kind, compute) if owner else compute()


def _staged(path):
    owner = _owner(path)
    if owner and owner.overlay is not None:
        return owner.overlay.get(path.absolute())
    return None


def exists(path):
    return _staged(path) is not None or path.exists()


def is_file(path):
    return _staged(path) is not None or path.is_file()


def open_binary(path):
    data = _staged(path)
    return io.BytesIO(data) if data is not None else path.open("rb")


def _shared_content(path):
    """Bound extra bytes retained for later text/hash consumers to one input allowance per lock."""
    data = _staged(path)
    if data is not None:
        return data
    owner = _owner(path)
    return owner.read(path.absolute(), "shared_content", path.read_bytes) if owner else None


def snapshot_hashes(path):
    """Compute both digests from one stream, splitting only at the first CR."""
    if _owner(path) is None:
        return None

    def compute():
        raw, lf = hashlib.sha256(), None
        data = _shared_content(path)
        pending = False
        with (io.BytesIO(data) if data is not None else open_binary(path)) as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                if lf is None and b"\r" in chunk:
                    lf = raw.copy()
                raw.update(chunk)
                if lf is not None:
                    if pending:
                        chunk = b"\r" + chunk
                    pending = chunk.endswith(b"\r")
                    if pending:
                        chunk = chunk[:-1]
                    lf.update(chunk.replace(b"\r\n", b"\n").replace(b"\r", b"\n"))
        if pending:
            lf.update(b"\n")
        return raw.hexdigest(), (lf or raw).hexdigest()

    return file_value(path, "digest_pair", compute)


def read_bytes(path):
    data = _shared_content(path)
    if data is not None:
        return data
    return path.read_bytes()


def read_text(path):
    data = _shared_content(path)
    if data is None:
        return path.read_text(encoding="utf-8")
    return data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
