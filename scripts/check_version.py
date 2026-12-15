#!/usr/bin/env python3
"""Check current release metadata against VERSION; --write refreshes package mirrors."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import re
import stat

ROOT = Path(__file__).resolve().parents[1]
MANIFESTS = ("plugins/research-toolkit/plugin.json", "plugins/research-toolkit/.codex-plugin/plugin.json")


def safe_repo_file(root: Path, relative: str) -> Path:
    """Validate a write target and every parent below the repository root."""
    path = root / relative
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Path escapes the repository: {relative}")
    current = root
    for component in path.relative_to(root).parts:
        current = current / component
        if current.is_symlink() or (current.exists() and getattr(current.lstat(), "st_file_attributes", 0)
                                    & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)):
            raise ValueError(f"Refusing linked repository path: {relative}")
    if path.exists() and not path.is_file():
        raise ValueError(f"Expected a regular repository file: {relative}")
    return path


def check(root: Path, write: bool = False, *, release: bool = False) -> list[str]:
    version = (root / "VERSION").read_text(encoding="utf-8").strip()
    number = r"(?:0|[1-9][0-9]*)"
    stable = rf"{number}\.{number}\.{number}"
    if not re.fullmatch(stable if release else stable + r"(?:-dev)?", version):
        return ["VERSION must be major.minor.patch" + ("" if release else " or major.minor.patch-dev")]
    errors = []
    # Validate both destinations before either manifest can be changed.
    paths = [(name, safe_repo_file(root, name)) for name in MANIFESTS]
    updates = []
    for name, path in paths:
        value = json.loads(path.read_text(encoding="utf-8"))
        if value.get("version") != version:
            if write:
                value["version"] = version
                updates.append((name, json.dumps(value, ensure_ascii=False, indent=2) + "\n"))
            else:
                errors.append(f"{name}: version must be {version}; run --write")
    for name in ("CHANGELOG.md", "CHANGELOG.zh-CN.md"):
        headings = re.findall(r"^## (?:\[)?v([^\s\]]+)", (root / name).read_text(encoding="utf-8"), re.M)
        if not headings or headings[0] != version:
            errors.append(f"{name}: first version entry must be v{version}; preserve historical entries")
    if not version.endswith("-dev"):
        for suffix in ("", ".zh-CN"):
            path = root / f"docs/releases/v{version}{suffix}.md"
            if not path.is_file() or not path.read_text(encoding="utf-8").startswith(f"# Research Toolkit v{version}\n"):
                errors.append(f"Missing release notes for v{version}: {path.relative_to(root)}")
    if not errors:
        for name, content in updates:
            safe_repo_file(root, name).write_text(content, encoding="utf-8")
    return errors


def check_upgrade_support(root):
    from host_review import NATIVE_CONTRACTS
    from research_workflow import CURRENT_REVIEW_CONTRACT
    policy = json.loads((root / "release/upgrade-support.json").read_text(encoding="utf-8"))
    current_major = int((root / "VERSION").read_text().split(".")[0])
    contracts = policy["saved_contracts"]
    implemented = policy["implemented_review_contracts"]
    if (not isinstance(implemented, list) or any(type(c) is not int or c < 1 for c in implemented)
            or implemented != [1, 2, 3, 4] or implemented != [1, *sorted(NATIVE_CONTRACTS)]):
        return ["Invalid implemented review contracts"]
    if (policy["target_major"] != current_major or CURRENT_REVIEW_CONTRACT not in implemented
            or policy["new_full_report_contract"] != CURRENT_REVIEW_CONTRACT):
        return ["Upgrade policy and current runtime version disagree"]
    # The on-disk delivery receipt uses schema 1. The checker has its own CLI contract.
    if policy["delivery_contract_version"] != 1 or 1 not in policy["receipt_schemas"]:
        return ["Unsupported delivery receipt version"]
    if set(contracts) != {str(i) for i in implemented}:
        return ["Upgrade policy omits a saved review contract"]
    for contract, rule in contracts.items():
        if not rule["continue"] or not rule["historical_receipt"] or not (root / rule["evidence"]).is_file():
            return ["Missing upgrade decision or evidence for contract "+contract]
    # Compare only schema fields. Incomplete historical samples have no progress record.
    folder = root / "tests/fixtures/receipts"
    receipts = sorted(folder.glob("*/final_delivery.json"))
    if len(receipts) != 6 or root / contracts["3"]["evidence"] not in receipts:
        return ["Missing historical receipt samples"]
    for receipt in receipts:
        schema = json.loads(receipt.read_text(encoding="utf-8-sig")).get("schema_version")
        if schema not in policy["receipt_schemas"]:
            return [f"{receipt}: unsupported archived receipt schema {schema}"]
        progress = receipt.with_name("progress.json")
        if progress.exists():
            version = json.loads(progress.read_text(encoding="utf-8-sig")).get("review_contract", 1)
            if str(version) not in contracts:
                return [f"{receipt}: unsupported archived review contract {version}"]
        elif policy["receipt_without_progress"] != "inspect_recorded_schema_only":
            return ["Missing support decision for a receipt archived without task progress"]
    return []


def self_test() -> None:
    import tempfile
    import shutil
    with tempfile.TemporaryDirectory() as tmp:
        trial = Path(tmp)
        for name in ("VERSION", *MANIFESTS, "CHANGELOG.md", "CHANGELOG.zh-CN.md"):
            dest = trial / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, dest)
        shutil.copytree(ROOT / "docs/releases", trial / "docs/releases")
        assert not check(trial)
        path = trial / MANIFESTS[0]
        value = json.loads(path.read_text(encoding="utf-8"))
        value["version"] = "0.0.0"
        path.write_text(json.dumps(value), encoding="utf-8")
        assert check(trial)
        assert not check(trial, write=True)
        (trial / "CHANGELOG.zh-CN.md").write_text("# Missing current entry\n", encoding="utf-8")
        assert check(trial, write=True), "Writing mirrors must not invent a changelog"
        for name in ("CHANGELOG.md", "CHANGELOG.zh-CN.md"):
            (trial / name).write_text("## v4.0.0-dev\n", encoding="utf-8")
        (trial / "VERSION").write_text("4.0.0-dev\n", encoding="utf-8")
        assert not check(trial, write=True) and not check(trial)
        assert check(trial, release=True)
        policy_path = trial / "release/upgrade-support.json"
        policy_path.parent.mkdir()
        policy = json.loads((ROOT / "release/upgrade-support.json").read_bytes())
        shutil.copytree(ROOT / "tests/fixtures/receipts", trial / "tests/fixtures/receipts")
        for rule in policy["saved_contracts"].values():
            dest = trial / rule["evidence"]
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rule["evidence"], dest)
        policy_path.write_text(json.dumps(policy), encoding="utf-8")
        assert not check_upgrade_support(trial)
        rule = policy["saved_contracts"].pop("4")
        policy_path.write_text(json.dumps(policy), encoding="utf-8")
        assert check_upgrade_support(trial), "Each implemented contract needs an upgrade rule"
        policy["saved_contracts"]["4"] = rule
        policy_path.write_text(json.dumps(policy), encoding="utf-8")
        assert not check_upgrade_support(trial)
        policy["new_full_report_contract"] = 4
        policy_path.write_text(json.dumps(policy), encoding="utf-8")
        assert check_upgrade_support(trial), "Supporting contract 4 must not change the default"
        for suffix in ("", ".zh-CN"):
            (trial / f"CHANGELOG{suffix}.md").write_text("## v4.0.0\n", encoding="utf-8")
            # The copied release archive may already include the test version.
            (trial / f"docs/releases/v4.0.0{suffix}.md").unlink(missing_ok=True)
        (trial / "VERSION").write_text("4.0.0\n", encoding="utf-8")
        assert check(trial, write=True, release=True), "Stable releases require both release notes"
        for suffix in ("", ".zh-CN"):
            (trial / f"docs/releases/v4.0.0{suffix}.md").write_text("# Research Toolkit v4.0.0\n", encoding="utf-8")
        assert not check(trial, write=True, release=True)
        (trial / "VERSION").write_text("0.2.3-rc1\n", encoding="utf-8")
        assert check(trial) and check(trial, release=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--release", action="store_true", help="Require a stable version and bilingual release notes.")
    args = parser.parse_args()
    try:
        errors = check(ROOT, args.write, release=args.release) + check_upgrade_support(ROOT)
        if errors:
            print("\n".join("FAIL: " + e for e in errors))
            return 1
        if args.self_test:
            self_test()
        policy = json.loads((ROOT / "release/upgrade-support.json").read_bytes())
        print(f"PASS: {(ROOT / 'VERSION').read_text().strip()} metadata, supported review contracts "
              f"{policy['implemented_review_contracts']}, default {policy['new_full_report_contract']}.")
        return 0
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"FAIL: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
