"""Read-only candidate bytes for a single locked delivery validation."""
from contextlib import contextmanager
import json
import os
from types import MappingProxyType

from task_lock import task_lock
from task_snapshot import TaskSnapshot, _snapshot_scope, current_snapshot
from task_storage import disk_raw_sha256, safe_path

PUBLISH_ORDER = ("logs/review.jsonl", "state/requirements.jsonl", "delivery_message.md",
                 "state/final_delivery.json", "state/progress.json")


def delivery_target(root, name):
    path = safe_path(root, name)
    if path != root.resolve() / name or (path.exists() and not path.is_file()):
        raise ValueError("Delivery files must be regular task files without links: " + name)
    return path


def original_hashes(root, names):
    """Include absent optional inputs and raw-only changes in the publication barrier."""
    result = {}
    for name in names:
        path = safe_path(root, name)
        result[name] = disk_raw_sha256(path) if path.exists() else None
    return result


def text_bytes(text):
    # Match save_text(newline=None), including Windows. Publish these bytes verbatim.
    return text.replace("\n", os.linesep).encode("utf-8")


def json_bytes(value, newline=os.linesep):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").replace("\n", newline).encode("utf-8")


class OverlayView(TaskSnapshot):
    """Keep derived checks private. Only unchanged disk reads use the parent cache."""

    def __init__(self, base):
        super().__init__(base.root)
        self._base = base
        self._files_in_memory = {}
        self.overlay = MappingProxyType(self._files_in_memory)

    def stage(self, name, data):
        if name not in PUBLISH_ORDER or not isinstance(data, bytes):
            raise ValueError("Expected a delivery-relative filename and immutable bytes.")
        path = delivery_target(self.root, name)
        self.invalidate(path)
        self._files_in_memory[path] = data

    def read(self, path, kind, compute):
        if path not in self.overlay:
            return self._base.read(path, kind, compute)
        return super().read(path, kind, compute)

    def pending(self):
        return {name: self.overlay[self.root / name] for name in PUBLISH_ORDER if self.root / name in self.overlay}


@contextmanager
def overlay_context(root, staged):
    with task_lock(root, read_only=True):
        base = current_snapshot(root)
        if base.overlay is not None:
            raise ValueError("Cannot publish a delivery from another candidate.")
        view = OverlayView(base)
        try:
            with _snapshot_scope(view.root, snapshot=view):
                for name, data in staged.items():
                    view.stage(name, data)
                yield view
        finally:
            view._files_in_memory.clear()
            view._base = None
