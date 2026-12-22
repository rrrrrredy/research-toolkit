"""Tier 1. Compare fixed offline workflow payloads and operation counts to the checked-in caps."""
import argparse
import ast
import csv
import json
from pathlib import Path
import shutil
import sys
import tempfile
from time import perf_counter

from test_controls import complete, fixed_inputs

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "tests/fixtures/baseline-metrics.json"
P1_RESPONSES = {**{f"B.status.{stage}.True": 2500 for stage in ("draft", "review", "reviewed", "final")},
                "B.status.final.delta": 3000, "B.save": 3000, "B.review.True": 75000}
P1_SKILLS = {"SKILL.md": 5200, "SKILL.zh-CN.md": 4500}


def footprint():
    def size(path):
        return len(path.read_text(encoding="utf-8").encode())

    tools = {}
    server = ROOT / "scripts/research_mcp.py"
    if server.exists():
        tree = ast.parse(server.read_text(encoding="utf-8"))
        tools = {node.name: len(ast.get_docstring(node, clean=False).encode()) for node in tree.body
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                 and any(isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
                         and d.func.attr == "tool" for d in node.decorator_list)}
        if len(tools) != 9:
            raise ValueError("Expected the nine P0 MCP tools")
    refs = {p.name: size(p) for p in sorted((ROOT / "references").glob("*.md"))}
    return {"skills": {p.name: size(p) for p in sorted(ROOT.glob("SKILL*.md"))},
            "references": refs, "reference_bytes": sum(refs.values()),
            "mcp_docstrings": tools, "mcp_bytes": sum(tools.values())}


def measure(counts, label, function, *args, **kwargs):
    """Observe code objects, including from-import aliases, without replacing production functions."""
    import check_delivery
    import host_review
    targets = {csv.DictReader.__init__.__code__: "csv_parses", check_delivery.sha256_file.__code__: "sha256_file",
               host_review.assignment.__code__: "assignment", shutil.copytree.__code__: "copytree"}
    row = counts[label] = dict.fromkeys([*targets.values(), "copytree_roots", "copied_bytes"], 0)
    depth = 0

    def observer(frame, event, arg):
        nonlocal depth
        code = frame.f_code
        if event == "call":
            if code in targets:
                row[targets[code]] += 1
            if code is shutil.copytree.__code__:
                if not depth:
                    row["copytree_roots"] += 1
                depth += 1
            if depth and code is shutil.copyfile.__code__:
                row["copied_bytes"] += Path(frame.f_locals["src"]).stat().st_size
        elif event == "return" and code is shutil.copytree.__code__:
            depth -= 1

    old = sys.getprofile()
    sys.setprofile(observer)
    try:
        result = function(*args, **kwargs)
    finally:
        sys.setprofile(old)
    if result.get("ok") is False or result.get("completed") is False:
        raise ValueError(result)
    return result


def benchmark(base, cli_sizes=None):
    fixed_inputs()
    import research_workflow as w
    from check_research_workflow import BRIEF
    responses, counts = {}, {}
    from task_storage import file_io_path
    workspace = file_io_path(base / "work")

    def record(label, result, *, cli_only=False):
        def canonical(value):
            if isinstance(value, dict):
                return {key: canonical(item) for key, item in value.items()}
            if isinstance(value, list):
                return [canonical(item) for item in value]
            if isinstance(value, str):
                for path, name in ((workspace, "$WORKSPACE"), (ROOT, "$TOOLKIT")):
                    if value.startswith(str(path)):
                        return name + value[len(str(path)):].replace("\\", "/")
            return value

        if cli_sizes is not None and label.startswith("B.") and (
                ".status." not in label or label.endswith(".True")):
            action = label.split(".")[1]
            rendered = w.cli_response(action, {"task": "B"}, workspace, result)
            # Canonicalize the embedded workspace as for ordinary path fields.
            rendered["next_command"] = rendered["next_command"].replace(str(workspace), "$WORKSPACE")
            cli_sizes[label] = len(json.dumps(canonical(rendered), ensure_ascii=False, separators=(",", ":")).encode())
        if cli_only:
            return
        value = canonical(result)
        responses[label] = {"compact_json": len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()),
                            "indent_2": len(json.dumps(value, ensure_ascii=False, indent=2).encode())}

    def statuses(task, stage, label=None):
        for compact in (False, True):
            result = w.status(workspace, task, compact=compact)
            if result["progress"]["stage"] != stage or bool(result["guidance"]) == compact:
                raise ValueError(f"{task}: unexpected {stage} guidance")
            if compact and (result.get("view"), result.get("view_schema_version")) != ("summary", 2):
                raise ValueError(f"{task}: expected Compact v2 summary")
            record(f"{task}.status.{label or stage}.{compact}", result)

    def save(task, **values):
        result = w.save_records(workspace, task, **values)
        if not result["ok"]:
            raise ValueError(result)
        return result

    def records(task, n, m):
        sources, claims = [], []
        for i in range(n):
            name = f"evidence/{i:02}.txt"
            w.save_text(workspace / task, name, f"Depot {i} recorded {12+i} shipments. Revenue was not reported.\n")
            sources.append(dict(source_id=f"S{i+1}", title=f"Depot {i}", url=f"https://example.org/{i}",
                                source_type="primary", read_scope="full_text", read_evidence=name))
        for i in range(m):
            depot = i % n
            claim = f"Depot {depot}: " + (f"{12+depot} shipments." if i < n else "Revenue unknown.")
            claims.append(dict(claim_id=f"C{i+1}", claim=claim, claim_type="verified_fact",
                               supporting_sources=[f"S{depot+1}"]))
        save(task, sources=sources, claims=claims)

    record("A.start", w.start(workspace, "A", {}))
    statuses("A", "brief")
    w.start(workspace, "A", BRIEF)
    statuses("A", "collect")
    records("A", 1, 1)
    for stage in ("analyze", "draft", "revise"):
        w.status(workspace, "A", stage=stage)
        statuses("A", stage)
    save("A", draft=dict(path="final.md", content="Twelve shipments.\n", main=True, host_task="writer"))
    pending = w.review(workspace, "A", [], include_assignment=True)
    statuses("A", "review")
    complete(workspace / "A", pending)
    if not w.finish(workspace, "A", "Delivered.")["completed"]:
        raise ValueError("Fixture A did not finish")
    statuses("A", "final")

    root = workspace / "B"
    record("B.start", w.start(workspace, "B", BRIEF, route="deep"))
    records("B", 30, 50)
    for i in range(2):
        unit = f"unit-{i}"
        w.status(workspace, "B", work={"unit_id": unit, "question": f"Assess depot group {i}",
                                      "claim_ids": [f"C{k+1}" for k in range(i, 50, 2)]})
        save("B", draft={"path": unit + ".md", "content": f"Analysis of depot group {i}.\n",
                         "unit_id": unit, "kind": "analysis", "complete": True, "host_task": unit})
    report = "# Depot records\n\n" + "".join(
        f"## Lot {i}\n\nDepot {i%30} recorded {12+i%30} shipments. "
        f"Revenue cannot be inferred from batch {i}. [Record](evidence/{i%30:02}.txt)\n\n"
        for i in range(140))
    draft = dict(path="final.md", content=report, main=True, complete=True, host_task="writer")
    w.status(workspace, "B", stage="draft")
    if cli_sizes is not None:
        # A separate copy preserves the original operation and payload measurements.
        batch = base / "checked"
        shutil.copytree(root, batch / "B")
        saved = w.save_records(batch, "B", draft=draft, enforce_draft=True)
        if not saved["ok"] or not saved["preflight"]["ok"]:
            raise ValueError("Expected a clean enforced draft")
        record("B.save.enforced", saved, cli_only=True)
    receipt = measure(counts, "save", w.save_records, workspace, "B", draft=draft)
    if receipt["changes"].get("scope") != "draft_only" or receipt["draft_structure"].get("heading_count") != 141:
        raise ValueError("Expected a draft-only receipt with the original heading count")
    record("B.save", receipt)
    statuses("B", "draft")
    for include in (False, True):
        key = f"review.{include}"
        pending = measure(counts, key, w.review, workspace, "B", [], include_assignment=include)
        record("B." + key, pending)
        if include and (len(pending.get("shared_inputs", {})) != 1 or len(pending["assignments"]) != 3
                        or any("assignment" in job["assignment"] for job in pending["assignments"])):
            raise ValueError("Expected three reviewers sharing one frozen packet")
    statuses("B", "review")
    complete(root, pending)
    record("B.review.completed", measure(counts, "review.completed", w.review, workspace, "B", []))
    statuses("B", "review", "reviewed")
    timing = base / "timing"
    shutil.copytree(root, timing / "B")
    start = perf_counter()
    finished = w.finish(timing, "B", "Delivered.")
    elapsed = (perf_counter() - start) * 1000
    if not finished["completed"]:
        raise ValueError(finished)
    record("B.finish", measure(counts, "finish", w.finish, workspace, "B", "Delivered."))
    statuses("B", "final")
    delta = w.status(workspace, "B", view="delta")
    changes = delta["changes_summary"]
    for key, n in (("sources", 30), ("claims", 50)):
        if changes[key]["count"] != n or not changes[key]["truncated"] or not changes[key]["ids"]:
            raise ValueError(f"Missing bounded {key} delta")
    if changes["changed_since_review"] is not False or not delta["delivery_summary"]["ok"]:
        raise ValueError("Unexpected change to sealed delivery")
    record("B.status.final.delta", delta)
    return {"files": footprint(), "responses": responses, "operations": counts,
            "report_bytes": len(report.encode())}, round(elapsed, 3)

def limits(data):
    if isinstance(data, dict):
        return {key: limits(value) for key, value in data.items()}
    return data * 102 // 100


def differences(observed, caps, path=""):
    if isinstance(caps, dict):
        if not isinstance(observed, dict) or caps.keys() != observed.keys():
            yield f"{path}: metric set changed"
            return
        for key, cap in caps.items():
            yield from differences(observed[key], cap, path + "/" + key)
    elif type(observed) is not int or observed < 0 or observed > caps:
        yield f"{path}: {observed} exceeds {caps}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", action="store_true", help="Print measurements as JSON, including on regression")
    args = parser.parse_args()
    baseline = json.loads(BASELINE.read_bytes())["b1_measured_offline"]
    with tempfile.TemporaryDirectory() as tmp:
        cli_sizes = {}
        metrics, elapsed = benchmark(Path(tmp).resolve(), cli_sizes)
    caps = baseline["ceilings"]
    errors = list(differences(caps, limits(baseline["metrics"])))
    if not (ROOT / "scripts/research_mcp.py").exists():
        # Retire only the per-tool keys. Keep the aggregate and every other ceiling.
        caps = {**caps, "files": {**caps["files"], "mcp_docstrings": {}}}
    # New standalone cards count against the unchanged aggregate reference cap.
    refs = {**caps["files"]["references"], "cli-quick-card.md": 2499, "cli-quick-card.zh-CN.md": 2499}
    caps = {**caps, "files": {**caps["files"], "references": refs}}
    # Compare every original metric, including indentation and operation counts.
    original = {k: v for k, v in metrics["responses"].items() if k != "B.status.final.delta"}
    errors.extend(differences({**metrics, "responses": original}, caps))
    for key, limit in P1_RESPONSES.items():
        size = metrics["responses"].get(key, {}).get("compact_json")
        errors.extend(differences(size, limit, f"/responses/{key}/compact_json"))
    for key, size in cli_sizes.items():
        source = key.removesuffix(".enforced")
        limit = min(caps["responses"][source]["compact_json"], P1_RESPONSES.get(source, sys.maxsize))
        errors.extend(differences(size, limit, f"/cli_compact_json/{key}"))
    for key, limit in P1_SKILLS.items():
        errors.extend(differences(metrics["files"]["skills"].get(key), limit, f"/files/skills/{key}"))
    if args.report:
        print(json.dumps({"metrics": metrics, "p1_ceilings": {**P1_RESPONSES, **P1_SKILLS},
                          "cli_compact_json": cli_sizes, "finish_ms": elapsed, "violations": errors},
                         ensure_ascii=False, indent=2))
    elif errors:
        print(*errors, sep="\n", file=sys.stderr)
    else:
        print(f"PASS: offline context and operation ceilings. mcp_bytes={metrics['files']['mcp_bytes']}. Uninstrumented finish: {elapsed:.3f} ms.")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
