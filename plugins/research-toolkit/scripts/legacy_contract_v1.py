"""Read Contract 1 snapshots and preserve their original delivery receipts on revision."""
from __future__ import annotations

from check_delivery import sha256_file
from check_review_completion import content_review_issues, finding_dispositions
from task_storage import digest, load, safe_path, save_text


def preserve_receipt(root, previous, scope, *, native):
    # Successful delivery replaces the live receipt. Preserve the exact v1 bytes first.
    receipt_path = safe_path(root, "state/final_delivery.json")
    if not native and scope == "full_report" and receipt_path.is_file():
        archive = f"reviews/plans/{digest(previous)}-receipt.json"
        original = receipt_path.read_bytes()
        if not safe_path(root, archive).exists():
            save_text(root, archive, original.decode("utf-8"), newline="")
        if safe_path(root, archive).read_bytes() != original:
            raise ValueError("Historical receipt differs from its retained copy.")


def checked_review_files(root, progress, artifact, *, required_source_inputs, requirement_input):
    required_sources, originals = required_source_inputs(root)
    plan = progress["review_plan"]
    reviewed_files = set()
    for slot in plan.get("slots", []):
        frozen = load(root, slot["input"]["path"])
        reviewed_files.update(frozen["sources"])
        reviewed_files.update(frozen.get("source_files", {}))
        if (any(frozen["sources"].get(name) != content for name, content in required_sources.items())
                or any(frozen.get("source_files", {}).get(name) != value for name, value in originals.items())
                or any(not safe_path(root, name).is_file() or sha256_file(safe_path(root, name)) != value
                       for name, value in frozen.get("source_files", {}).items())
                or frozen["task"] != safe_path(root, "state/task_spec.md").read_text(encoding="utf-8")
                or frozen.get("requirements", "") != requirement_input(root)
                or frozen["report_path"] != artifact
                or frozen["report"] != safe_path(root, artifact).read_text(encoding="utf-8")
                or any(safe_path(root, name).read_text(encoding="utf-8") != content
                       for name, content in frozen["sources"].items())):
            raise ValueError("Current task or evidence differs from the reviewed input.")
    return reviewed_files


def content_review_summary(reviews: dict, rows: list[dict], artifact_hash: str) -> dict:
    pending = {sid: content_review_issues(r, finding_dispositions(rows, r["attempt_id"]))
               for sid, r in reviews.items()}
    # Preserve the original verdict-first summary ordering for saved tasks.
    issues = [f"{sid}: {r['report_verdict']}" for sid, r in reviews.items()
              if r["report_verdict"] in pending[sid]]
    issues.extend(f"{sid}/{issue}" for sid, r in reviews.items() for issue in pending[sid]
                  if issue != r["report_verdict"])
    return {"scope": "global_final_delivery", "artifact_sha256": artifact_hash,
            "result": "fail" if issues else "pass", "open_issues": issues,
            "basis": "Summary of the declared full-report content reviews.",
            **({"reviewer": "self", "review_strength": "degraded", "independent_review": False}
               if any(r.get("reviewer") == "self" for r in reviews.values()) else {}),
            "review_evidence": {sid: r["response"] for sid, r in reviews.items()},
            "reviewer_contexts": [r["execution_id"] for r in reviews.values()]}
