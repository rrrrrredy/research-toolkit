#!/usr/bin/env python3
"""Check both script trees and exercise the installed CLI without site packages."""
import ast
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/research-toolkit"
# Pin the 3.10 modules used here, including platform-specific imports. The checking
# interpreter's own stdlib may contain newer modules that would break 3.10.
STDLIB_310 = frozenset("""
__future__ argparse ast base64 builtins codecs collections concurrent contextlib copy csv ctypes decimal
dataclasses datetime difflib fcntl functools gc hashlib html http io ipaddress itertools json
keyword math msvcrt os pathlib posixpath queue random re resource runpy shlex shutil signal socket sqlite3 ssl
stat statistics subprocess sys tempfile threading time tracemalloc types typing unicodedata unittest
urllib uuid zipfile
""".split())
FORBIDDEN = {"tomllib", "mcp", "usage_events", "usage_host", "install_usage", "research_mcp"}
REMOVED = (
    "requirements-mcp.txt", ".mcp.json", "mcp.json", "examples/mcp", "hooks",
    "scripts/research_mcp.py", "scripts/check_mcp_contract.py", "scripts/check_usage_sharing.py",
    "scripts/usage_events.py", "scripts/usage_host.py", "scripts/install_usage.py",
    "scripts/usage_opencode.mjs", "docs/claims.toml", "integrations/capabilities.toml",
    "docs/en/rfcs/0003-usage-and-report-sharing.md", "docs/zh/rfcs/0003-usage-and-report-sharing.md",
)


def check_tree(root):
    scripts = root / "scripts"
    files = sorted(scripts.glob("*.py"))
    local = {file.stem for file in files}
    if not {"research_workflow", "run_observation", "check_delivery", "review_runner"} <= local:
        raise ValueError(f"Missing required local runtime modules in {scripts}")
    if ("test_controls" in local) != (root == ROOT):
        raise ValueError("Offline test helpers belong only in the source checkout")
    for path in files:
        tree = ast.parse(path.read_bytes(), filename=str(path), feature_version=(3, 10))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            elif isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            else:
                continue
            for name in names:
                top = name.split(".")[0]
                if top in FORBIDDEN or (top not in STDLIB_310 and top not in local):
                    raise ValueError(f"{path}:{node.lineno}: unsupported Python 3.10 import {name}")
        if path.stem == "check_delivery":
            if not any(isinstance(k, ast.Constant) and k.value == "delivery_observation"
                       for d in ast.walk(tree) if isinstance(d, ast.Dict) for k in d.keys):
                raise ValueError(f"{path}: missing delivery observation")
        if path.stem == "review_runner":
            if not any(isinstance(k, ast.Constant) and k.value == "--strict-mcp-config"
                       for seq in ast.walk(tree) if isinstance(seq, ast.List) for k in seq.elts):
                raise ValueError(f"{path}: missing Claude process isolation")
    for path in [*(root / name for name in REMOVED), *(root / "docs").glob("usage-data*.md")]:
        if path.exists() or path.is_symlink():
            raise ValueError(f"Retired path remains: {path}")
    return len(files)


def check_keys(obj):
    if {"mcpServers", "hooks"}.intersection(obj):
        raise ValueError("Retired plugin interface in manifest")
    return obj


# -I omits the script directory. Add just that directory, with site initialization
# also disabled by -S so a machine-wide package cannot satisfy a missing import.
BOOT = """
import runpy, sys
scripts, entry, first, *args = sys.argv[1:]
sys.path.insert(0, scripts)
if first:
    module = __import__(first)
    import host_review, review_assignment
    if host_review.assignment is not review_assignment.assignment:
        raise ValueError("Review assignment lost its profiling identity")
    if first != "legacy_contract_v1":
        for name, value in vars(module).items():
            if name.isupper() or getattr(value, "__module__", None) == first:
                if getattr(host_review, name) is not value:
                    raise ValueError(f"Facade changed {first}.{name}")
from run_observation import activity_summary, timed_capture, capture_usage
from check_delivery import evaluate_delivery
from review_runner import run_reviewer
if args:
    sys.argv = [entry, *args]
    runpy.run_path(entry, run_name="__main__")
"""


def isolated(root, cwd, *args, first=""):
    scripts = root / "scripts"
    env = {k: os.environ[k] for k in ("SystemRoot", "PATH", "TMP", "TEMP", "TMPDIR") if k in os.environ}
    env.update(HOME=cwd, USERPROFILE=cwd, RESEARCH_TOOLKIT_WORKSPACE=cwd)
    result = subprocess.run([sys.executable, "-I", "-B", "-S", "-X", "utf8", "-c", BOOT,
                             str(scripts), str(scripts / "research_workflow.py"), first, *args],
                            cwd=cwd, env=env, input=b"", capture_output=True, timeout=30)
    if result.returncode:
        raise ValueError(f"Isolated runtime failed {first} {args}: {result.stderr.decode(errors='replace')}")
    if args:
        return json.loads(result.stdout)


def check_python_guard():
    from python_guard import find_python, version_error
    if find_python([Path("python3")]) or find_python([Path(sys.executable)]) != Path(sys.executable):
        raise ValueError("Interpreter probe must verify an absolute Python 3.10+ executable.")
    hint = version_error().split("Python 3.10+. ", 1)[1].encode()
    entries = [p.name for p in (PLUGIN / "scripts").glob("*.py")
               if 'if __name__ == "__main__":' in p.read_text(encoding="utf-8")]
    entries.extend(("build_plugin.py", "verify_release.py", "check_project.py", "check_version.py",
                    "check_installation.py", "smoke_standard_review.py"))
    # Exercise the actual entry points before imports, including on hosts without 3.9.
    probe = ("import runpy, sys; sys.version_info = (3, 9, 6); sys.version = '3.9.6'; "
             "runpy.run_path(sys.argv[1], run_name='__main__')")
    for name in entries:
        result = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", probe, str(ROOT / "scripts" / name)],
                                capture_output=True, timeout=10)
        if (result.returncode != 1 or result.stdout or len(result.stderr.splitlines()) != 1
                or not all(s in result.stderr for s in (b"3.9.6", b"Python 3.10+", hint))):
            raise ValueError(f"Missing early Python guard in {name}")
    print(f"PASS: {len(entries)} CLI entry points reject unsupported Python before imports.")


def main():
    check_python_guard()
    counts = [check_tree(root) for root in (ROOT, PLUGIN)]
    for name in ("plugin.json", ".codex-plugin/plugin.json", ".claude-plugin/plugin.json"):
        json.loads((PLUGIN / name).read_bytes(), object_hook=check_keys)
    with tempfile.TemporaryDirectory() as tmp:
        isolated(ROOT, tmp)
        # Start each module in a fresh interpreter so import order cannot mask a cycle.
        for root in (ROOT, PLUGIN):
            for first in ("review_plan", "review_assignment", "review_validation", "review_execution",
                          "legacy_contract_v1"):
                isolated(root, tmp, first=first)
        guide = isolated(PLUGIN, tmp, "guide", "--stage", "brief")
        reviewer = isolated(PLUGIN, tmp, "check-reviewer")
        if guide.get("stage") != "brief" or not guide.get("guidance") or reviewer.get("status") != "host_native":
            raise ValueError("Unexpected isolated CLI response")
    print(f"PASS: Python 3.10 syntax and stdlib imports ({counts[0]} repository, {counts[1]} plugin).")
    print("PASS: retired paths and manifest keys absent. Local evidence and Claude isolation retained.")
    print("PASS: independent review imports and facade identity in both isolated trees.")
    print("PASS: isolated plugin CLI (-I -B -S): guide --stage brief, check-reviewer.")


if __name__ == "__main__":
    main()
