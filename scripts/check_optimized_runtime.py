"""Exercise actual CLI entry points with and without optimization. Keep the driver unoptimized."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from check_research_workflow import BRIEF, SyntheticRunner
from host_review import expand_assignment, load_assignment

SCRIPTS = Path(__file__).resolve().parent
# Freeze volatile inputs BEFORE hashing. Never mask version, hash or verdict fields.
BOOT = """
import runpy, sys
scripts, mode, sequence = sys.argv[1:4]
if sys.flags.optimize != int(mode):
    raise RuntimeError("unexpected interpreter mode")
sys.path.insert(0, scripts)
from test_controls import fixed_inputs
fixed_inputs(int(sequence))
sys.argv = sys.argv[4:]
if sys.argv[1] == "check-draft":
    import verify_draft
    verify_draft.perf_counter = iter((1.0, 1.001)).__next__
if sys.argv[1] == "check-updates":
    import release_updates
    release_updates.fetch_log = lambda url: "## v1.0 - 2026-01-01\\nRelease body.\\n"
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def exercise(workspace, optimized):
    root = workspace / "case"
    rows = []
    flags = ["-O"] if optimized else []

    def run(action, *options, expected=0, **request):
        stdin = b"not JSON"
        if action.endswith(".py"):
            args = [str(SCRIPTS / action), str(root)]
            if action == "check_delivery.py":
                args.extend(["--json", "--require-complete"])
        else:
            args = [str(SCRIPTS / "research_workflow.py"), action, "--workspace", str(workspace), *options]
            if not options or options == ("--request", "-"):
                if action not in {"guide", "check-reviewer"}:
                    request["task"] = "case"
                stdin = json.dumps(request, ensure_ascii=False).encode("utf-8-sig" if options else "utf-8")
        cmd = [sys.executable, "-I", "-B", "-X", "utf8", *flags, "-c", BOOT,
               str(SCRIPTS), str(int(optimized)), str(len(rows)), *args]
        result = subprocess.run(cmd, input=stdin, capture_output=True, timeout=60)
        if result.returncode != expected or result.stderr:
            raise AssertionError((action, optimized, result.returncode, result.stderr, result.stdout[:500]))
        value = json.loads(result.stdout)
        if not action.endswith(".py"):
            fmt = {"indent": 2} if "--pretty" in options else {"separators": (",", ":")}
            expected_text = json.dumps(value, ensure_ascii=False, **fmt) + "\n"
            if result.stdout.decode("utf-8").replace("\r\n", "\n") != expected_text:
                raise AssertionError((action, options, "unexpected CLI JSON formatting"))
        # Canonical JSON comparison also distinguishes bool/int and absent/null.
        normalized = json.dumps(value, sort_keys=True, ensure_ascii=False)
        # FileNotFoundError embeds repr(path), escaping Windows separators twice.
        for prefix in (repr(str(workspace))[1:-1], str(workspace)):
            normalized = normalized.replace(json.dumps(prefix)[1:-1], "$WORKSPACE")
        rows.append((action, result.returncode, normalized))
        return value

    run("start", brief=BRIEF, route="deep")
    run("status", compact=1, expected=1)
    run("guide", stage="invalid", expected=1)
    run("guide", stage="draft", methods=["writing-examples"], language="zh")
    run("save", draft={"path": "../escape.md", "content": "x"}, expected=1)
    run("check-draft", expected=1)
    (root / "source.md").write_bytes(b"Twelve shipments.\n")
    run("save", sources=[dict(title="Depot", url="https://example.org", source_type="primary",
                              read_scope="full_text", read_evidence="source.md")],
        claims=[dict(claim="Twelve shipments", claim_type="verified_fact", supporting_sources=["S1"])],
        draft=dict(path="final.md", content="Twelve shipments.\n", host_task="writer", main=True, complete=True))
    for compact in (False, True):
        status = run("status", compact=compact)
        assert bool(status["guidance"]) != compact
    run("check-draft")
    compact = run("status", "--task", "case", "--compact")
    full = run("status", "--task", "case")
    for view in ("summary", "delta", "full"):
        options = ("--task", "case", "--view", view)
        result = run("status", *options)
        assert run("status", *options, "--pretty") == result
        if view == "delta":
            assert result["changes_summary"]["sources"]["ids"] == ["S1"]
        else:
            assert result == (compact if view == "summary" else full)
    for pretty in ((), ("--pretty",)):
        error = run("status", "--task", "case", "--compact", "--view", "full", *pretty, expected=1)
        assert "compact" in error["error"] and "full" in error["error"]
    run("guide", "--stage", "draft", "--language", "zh", "--method", "write", "--method", "evidence")
    run("check-draft", "--task", "case", "--artifact", "final.md")
    invalid = run("check-updates", "--task", "case", "--source-id", "S1", expected=1)
    assert "S1.source_type" in invalid["error"]
    updates = workspace / "updates"
    (updates / "data").mkdir(parents=True)
    (updates / "data/source_registry.csv").write_bytes(
        b"source_id,url,source_type,evidence_path\nS1,https://example.org/log,changelog,log.md\n")
    (updates / "log.md").write_bytes(b"## v1.0 - 2026-01-01\nRelease body.\n")
    comparison = run("check-updates", "--task", "updates", "--source-id", "S1")
    assert comparison["ok"] and comparison["status"] == "unchanged"
    run("finish", "--task", "case", expected=1)
    run("status", "--request", "-", language="zh")
    for key in ("config", "runner", "budget", "workspace"):
        rejected = run("review", "--request", "-", evidence_paths=[], expected=1, **{key: {}})
        assert "unknown fields " + key in rejected["error"]
    run("review", reviewer="self", evidence_paths=[], expected=1)
    run("finish", message="Premature.", expected=1)
    run("check_delivery.py", expected=1)
    pending = run("review", evidence_paths=[], include_assignment=True)
    run("check_review_completion.py", expected=1)
    for _ in range(6):
        job = pending["assignments"][0]
        request = expand_assignment(pending, job)
        assert request == load_assignment(root, job["assignment_ref"]["path"])
        if job["role"] == "auditor":
            options = ("--task", "case", "--scaffold-audit")
            template = run("review", *options)
            assert template == run("review", *options, "--pretty")
            assert template["assignment_version"] == job["assignment_version"]
        reply = SyntheticRunner().current_contract(request)
        who = "synthetic-" + job["slot_id"]
        execution = dict(host_task=who, assignment_version=job["assignment_version"], status="completed")
        for name, data in (("execution.json", execution), ("response.json", reply)):
            (root / name).write_bytes(json.dumps(data).encode())
        pending = run("review", evidence_paths=[], include_assignment=True, host_result={
            "slot_id": job["slot_id"], "host_task": who, "execution_path": "execution.json",
            "response_path": "response.json"})
    assert pending["delivery_ready"] and not pending["assignments"]
    run("check_review_completion.py")
    delivered = run("finish", message="Delivered.")
    assert delivered["completed"]
    repeated = run("finish", "--task", "case", "--message", "Delivered.", "--artifact", "final.md")
    assert repeated == delivered
    run("check_delivery.py")
    (root / "source.md").write_bytes(b"Changed source.\n")
    run("check_review_completion.py", expected=1)
    run("check_delivery.py", expected=1)
    run("finish", message="Stale.", expected=1)
    return rows


def main():
    if not __debug__:
        raise SystemExit("Do not optimize the checker. Only its CLI subprocesses may use -O.")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        normal, optimized = (exercise(base / mode, mode == "optimized") for mode in ("normal", "optimized"))
        assert len(normal) == len(optimized)
        for index, (left, right) in enumerate(zip(normal, optimized), 1):
            if left != right:
                offset = next((i for i, (a, b) in enumerate(zip(left[2], right[2])) if a != b),
                              min(len(left[2]), len(right[2])))
                raise AssertionError((index, left[:2], right[:2], "JSON offset", offset,
                                      left[2][offset:offset+120], right[2][offset:offset+120]))
    print(f"PASS: {len(normal)} normal/-O CLI pairs, {sum(r[1] != 0 for r in normal)} rejection paths, "
          "all exit codes and JSON fields match.")


if __name__ == "__main__":
    main()
