#!/usr/bin/env python3
"""Build or verify the self-contained plugin from the shared research files."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import tempfile
import zipfile
from check_version import check as check_version, safe_repo_file

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT/"plugins/research-toolkit"
RUNTIME = ["task_storage.py", "research_guidance.py", "check_delivery.py", "check_review_completion.py", "research_workflow.py", "research_records.py", "record_changes.py", "release_updates.py", "extract_source_text.py", "run_observation.py", "review_runner.py", "review_process.py", "task_lock.py", "task_context.py", "task_reading.py", "host_review.py", "codex_session.py", "agent_session.py", "cli_agent_session.py", "research_host.py"]
RUNTIME += ["material_calculation.py", "calc_ledger.py", "review_opinion.py", "cli_spec.py"]
RUNTIME += ["research_routes.py", "standard_review.py", "reasoning_guard.py", "review_concurrency.py"]
RUNTIME += ["draft_prose.py", "anchor_diagnostics.py", "verify_draft.py", "section_graph.py", "review_layers.py"]
RUNTIME += ["task_snapshot.py", "delivery_overlay.py"]
RUNTIME += ["review_plan.py", "review_assignment.py", "review_validation.py", "review_execution.py",
            "legacy_contract_v1.py"]
MANIFEST = ".generated-files.json"
DISCOVERY_SKILL = "skills/research-toolkit/SKILL.md"
# These paths were valid in the 3.x manifest but are outside today's managed tree.
RETIRED_MANAGED = {"requirements-mcp.txt", "scripts/usage_opencode.mjs", "hooks/hooks.json", "hooks/codex.json"}


def digest(content: bytes) -> str:
    return hashlib.sha256(content.replace(b"\r\n", b"\n")).hexdigest()


def managed_name(relative: str) -> bool:
    parts = PurePosixPath(relative).parts
    return (relative in {"VERSION", "SKILL.md", "SKILL.zh-CN.md", "LICENSE", DISCOVERY_SKILL}
            or len(parts) == 2 and parts[0] in {"references", "docs", "scripts"}
            and parts[1] not in {".", ".."} and relative == "/".join(parts)
            and "\\" not in relative
            and PurePosixPath(relative).suffix == (".py" if parts[0] == "scripts" else ".md"))


def safe_target(relative: str, *, previous=False) -> Path:
    """Never read, replace or unlink through a plugin symlink/junction."""
    if relative != MANIFEST and not managed_name(relative) and not (previous and relative in RETIRED_MANAGED):
        raise ValueError(f"Not a managed plugin path: {relative!r}")
    path = PLUGIN / relative
    if not path.resolve().is_relative_to(PLUGIN.resolve()):
        raise ValueError(f"Plugin path escapes its directory: {relative}")
    if not PLUGIN.resolve().is_relative_to(ROOT.resolve()):
        raise ValueError("Plugin directory escapes the repository")
    return safe_repo_file(ROOT, path.relative_to(ROOT).as_posix())


def payload() -> dict[str, bytes]:
    paths = [ROOT/"VERSION", ROOT/"SKILL.md", ROOT/"SKILL.zh-CN.md", ROOT/"LICENSE", *sorted((ROOT/"references").glob("*.md"))]
    paths += [ROOT/"scripts"/name for name in RUNTIME]
    paths += [ROOT/"docs"/name for name in (
        "compatibility.md", "compatibility.zh-CN.md",
        "review-completion.md", "review-completion.zh-CN.md",
        "usage-modes.md", "usage-modes.zh-CN.md",
        "delivery-verification.md", "delivery-verification.zh-CN.md")]
    files = {path.relative_to(ROOT).as_posix(): path.read_bytes() for path in paths}
    skill = files["SKILL.md"].decode("utf-8").splitlines()
    if not skill or skill[0] != "---":
        raise ValueError("SKILL.md must start with YAML frontmatter")
    frontmatter = "\n".join(skill[:skill.index("---", 1) + 1])
    files[DISCOVERY_SKILL] = (
        frontmatter + "\n\n# Research Toolkit\n\n"
        "Read the bundled [research instructions](../../SKILL.md) and follow them for this task.\n"
    ).encode("utf-8")
    return files


def build(check=False) -> list[str]:
    desired = payload()
    for relative in desired:
        if not managed_name(relative):
            raise ValueError(f"Invalid generated payload: {relative}")
    manifest_path = safe_target(MANIFEST)
    previous = {}
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict) or manifest.get("schema_version") != 1 or not isinstance(manifest.get("files"), dict):
            raise ValueError("Invalid generated-file manifest")
        previous = manifest["files"]
        for relative, checksum in previous.items():
            if relative == MANIFEST:
                raise ValueError("The generated-file manifest cannot own itself")
            safe_target(relative, previous=True)
            if not isinstance(checksum, str) or len(checksum) != 64 or any(c not in "0123456789abcdef" for c in checksum):
                raise ValueError(f"Invalid generated-file checksum: {relative}")
    different = []
    removals = []
    writes = []
    # Plan and validate everything before changing any payload files.
    for relative in sorted(previous.keys() - desired.keys()):
        path = safe_target(relative, previous=True)
        different.append(relative + " (obsolete)")
        if path.exists():
            if digest(path.read_bytes()) != previous[relative]:
                raise ValueError(f"Obsolete generated file was modified; preserve and inspect it: {relative}")
            removals.append(path)
    for relative, content in sorted(desired.items()):
        path = safe_target(relative)
        matches = path.is_file() and digest(path.read_bytes()) == digest(content)
        if path.exists() and relative not in previous and not matches:
            raise ValueError(f"Unowned file conflicts with generated content; preserve and inspect it: {relative}")
        if not matches:
            different.append(relative)
            writes.append((path, content))
    manifest_bytes = (json.dumps({"schema_version": 1, "files": {name: digest(content) for name, content in sorted(desired.items())}}, indent=2) + "\n").encode("utf-8")
    if not manifest_path.exists() or digest(manifest_path.read_bytes()) != digest(manifest_bytes):
        different.append(MANIFEST)
    # Untracked content is not proof of ownership, even inside a generated folder.
    for folder in ("references", "docs", "scripts"):
        for path in sorted((PLUGIN / folder).glob("*")):
            relative = path.relative_to(PLUGIN).as_posix()
            if relative not in previous and relative not in desired and managed_name(relative):
                print(f"Preserved unmanaged file (ownership unknown): {relative}")
    if not check:
        for path in removals:
            safe_target(path.relative_to(PLUGIN).as_posix(), previous=True).unlink()
        if previous.keys() & {"hooks/hooks.json", "hooks/codex.json"}:
            hooks = safe_target("hooks/hooks.json", previous=True).parent
            if hooks.is_dir() and not any(hooks.iterdir()):
                hooks.rmdir()
        for path, content in writes:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        if MANIFEST in different:
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            manifest_path.write_bytes(manifest_bytes)
    return different


def package(output: Path) -> Path:
    """Export only verified runtime files and the plugin's public entry points."""
    different = build(check=True)
    errors = check_version(ROOT, release=True)
    if different:
        errors.append("Plugin payload differs: " + ", ".join(different))
    if errors:
        raise ValueError("\n".join(errors))
    if output.resolve().is_relative_to(PLUGIN.resolve()):
        raise ValueError("Choose a package destination outside the plugin tree.")

    # Never sweep the checkout for extra files. Normalize checked text as in digest().
    names = {*payload(), MANIFEST, "plugin.json", ".codex-plugin/plugin.json", "README.md", "README.zh-CN.md"}
    files = {}
    for name in sorted(names):
        path = safe_repo_file(ROOT, (PLUGIN / name).relative_to(ROOT).as_posix())
        files["research-toolkit/" + name] = path.read_bytes().replace(b"\r\n", b"\n")
    version = files["research-toolkit/VERSION"].decode("utf-8").strip()
    filename = f"research-toolkit-plugin-v{version}.zip"
    output.mkdir(parents=True, exist_ok=True)
    targets = (output / filename, output / "SHA256SUMS")
    for target in targets:
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise ValueError(f"Invalid package destination: {target}")

    with tempfile.TemporaryDirectory(dir=output) as folder:
        archive, sums = (Path(folder) / target.name for target in targets)
        with zipfile.ZipFile(archive, "w") as bundle:
            for name, data in files.items():
                entry = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                bundle.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
        sums.write_bytes(f"{checksum}  {filename}\n".encode("ascii"))
        with zipfile.ZipFile(archive) as bundle:
            if bundle.namelist() != list(files) or any(bundle.read(k) != v for k, v in files.items()):
                raise ValueError("Plugin ZIP contents failed verification.")
        expected = hashlib.sha256(archive.read_bytes()).hexdigest() + "  " + filename + "\n"
        if sums.read_bytes() != expected.encode("ascii"):
            raise ValueError("Plugin ZIP checksum failed verification.")
        archive.replace(targets[0])
        sums.replace(targets[1])
    return targets[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--package", type=Path, metavar="OUTPUT_DIR",
                      help="Verify a stable release and write its plugin ZIP and SHA256SUMS.")
    args = parser.parse_args()
    try:
        if args.package is not None:
            archive = package(args.package)
            print(f"Verified plugin package: {archive} and SHA256SUMS")
            return 0
        # Validate the entire generated-file plan before version synchronization writes.
        # check_version also validates every version destination before writing any of them.
        different = build(check=True)
        errors = check_version(ROOT, write=not args.check)
        if errors:
            print("\n".join(errors))
            return 1
        if not args.check:
            different = build()
    except (OSError, ValueError, TypeError, zipfile.BadZipFile) as exc:
        print(f"Plugin build blocked: {exc}")
        return 1
    if args.check and different:
        print("Plugin payload differs: "+", ".join(different))
        return 1
    print(f"Plugin payload {'verified' if args.check else 'built'}: {len(payload())} shared files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
