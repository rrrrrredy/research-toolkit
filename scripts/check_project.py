"""Run isolated repository checks with the Python 3.10+ standard library."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
CHECKS = (
    'scripts/check_saved_contracts.py',
    'scripts/check_context_budgets.py',
    'scripts/check_optimized_runtime.py',
    'scripts/check_markdown_links.py --self-test',
    'scripts/check_agent_matrix.py',
    'scripts/check_claim_consistency.py',
    'scripts/check_version.py --self-test',
    'scripts/run_dsh_evals.py validate',
    'scripts/check_eval_source_integrity.py',
    'scripts/check_hydrate_source_packs.py',
    'scripts/check_source_policy_contract.py',
    'scripts/check_source_extraction.py',
    'scripts/check_regression_fixtures.py',
    'scripts/check_conformance_fixtures.py',
    'scripts/check_delivery_contract.py',
    'scripts/check_review_completion_contract.py',
    'scripts/check_evaluator_contract.py',
    'scripts/check_semantic_diagnostics.py',
    'scripts/check_installation_contract.py',
    'scripts/check_semantic_review_bundle.py --self-test',
    'scripts/check_research_workflow.py',
    'scripts/check_cli_workflow_contract.py',
    'scripts/check_draft_contract.py',
    'scripts/check_verify_draft.py',
    'scripts/check_record_workflow.py',
    'scripts/check_task_continuity.py',
    'scripts/check_release_updates.py',
    'scripts/check_task_lock.py',
    'scripts/check_task_snapshot.py',
    'scripts/check_audit_optimizations.py',
    'scripts/check_delivery_equivalence.py',
    'scripts/check_profiles_reviewers.py',
    'scripts/check_host_execution.py',
    'scripts/check_reasoning_guard.py',
    'scripts/check_review_concurrency.py',
    'scripts/check_incremental_review.py',
    'scripts/check_contract_v4.py',
    'scripts/build_plugin.py --check',
    'scripts/check_plugin_build.py',
    'scripts/check_stdlib_runtime.py',
    'scripts/check_v3_2_contract.py',
    'scripts/check_material_calculation.py',
    'scripts/check_blinded_evals.py',
    'scripts/check_blinded_protocol_v2.py',
    'scripts/check_judge_calibration.py --self-test',
    'scripts/check_judge_calibration_v4.py --self-test',
    'scripts/check_run_benchmark.py',
    'scripts/check_run_phase_gate.py',
    'scripts/check_run_release_slice.py',
    'scripts/check_live_execution.py',
    'scripts/check_feedback_probes.py',
)


def run_check(command):
    start = perf_counter()
    # Repository inputs are read-only. Build/version mutations use fixture copies,
    # and loopback servers bind port 0.
    try:
        with tempfile.TemporaryDirectory(prefix="rt-", dir=os.getenv("IRF_TEST_TMPDIR")) as tmp:
            folder = str(Path(tmp).resolve())
            env = dict(os.environ, TMPDIR=folder, TEMP=folder, TMP=folder, IRF_TEST_TMPDIR=folder,
                       PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1",
                       RESEARCH_TOOLKIT_REVIEW_CONFIG="", RESEARCH_TOOLKIT_REVIEW_BACKEND="")
            result = subprocess.run([sys.executable, *command.split()], cwd=ROOT, env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            code, output = result.returncode, result.stdout.decode("utf-8", errors="backslashreplace")
    except OSError as exc:
        code, output = 1, str(exc)
    return code, output, perf_counter() - start


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--serial", action="store_true")
    mode.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1))
    args = parser.parse_args()
    if args.jobs < 1 or not __debug__:
        parser.error("Use positive --jobs and run the checker without -O.")
    jobs = 1 if args.serial else args.jobs
    start = perf_counter()
    failed = []
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        pending = {pool.submit(run_check, cmd): cmd for cmd in CHECKS}
        for future in as_completed(pending):
            command = pending[future]
            code, output, elapsed = future.result()
            print(f"+ {command} [exit={code} {elapsed:.3f}s]\n{output.rstrip()}", flush=True)
            if code:
                failed.append(command)
    print(f"{len(CHECKS)-len(failed)}/{len(CHECKS)} passed, jobs={jobs}, total={perf_counter()-start:.3f}s")
    for command in sorted(failed):
        print("FAILED:", command)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
