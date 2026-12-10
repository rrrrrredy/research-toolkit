"""Run the repository checks with Python 3.11+ and requirements-mcp.txt."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
CHECKS = (
    'scripts/check_markdown_links.py --self-test',
    'scripts/check_agent_matrix.py',
    'scripts/check_claim_consistency.py',
    'scripts/check_version.py --self-test',
    'scripts/run_dsh_evals.py validate',
    'scripts/check_eval_source_integrity.py',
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
    'scripts/check_draft_contract.py',
    'scripts/check_record_workflow.py',
    'scripts/check_task_continuity.py',
    'scripts/check_release_updates.py',
    'scripts/check_task_lock.py',
    'scripts/check_profiles_reviewers.py',
    'scripts/check_usage_sharing.py',
    'scripts/check_host_execution.py',
    'scripts/check_reasoning_guard.py',
    'scripts/build_plugin.py --check',
    'scripts/check_plugin_build.py',
    'scripts/check_mcp_contract.py',
    'scripts/check_v3_2_contract.py',
    'scripts/check_blinded_evals.py',
    'scripts/check_blinded_protocol_v2.py',
    'scripts/check_judge_calibration.py --self-test',
    'scripts/check_live_execution.py',
    'scripts/check_feedback_probes.py',
)


def main():
    env = {**os.environ, "PYTHONUTF8": "1", "RESEARCH_TOOLKIT_TELEMETRY": "off"}
    for command in CHECKS:
        print("+ " + command, flush=True)
        result = subprocess.run([sys.executable, *command.split()], cwd=ROOT, env=env)
        if result.returncode:
            return result.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
