"""Offline test inputs shared by saved-contract replay and budget measurements."""
from datetime import datetime, timedelta, timezone
from itertools import count
import json
import os
import uuid


def offline():
    os.environ.update(RESEARCH_TOOLKIT_REVIEW_CONFIG="",
                      RESEARCH_TOOLKIT_REVIEW_BACKEND="", PYTHONDONTWRITEBYTECODE="1")


def fixed_inputs(sequence=0):
    """Run only in a dedicated test process, before importing the chosen engine."""
    import run_observation
    offline()
    ticks, ids = count(sequence * 1000), count(sequence * 1000)
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    run_observation.now = lambda: (start + timedelta(microseconds=next(ticks))).isoformat(timespec="microseconds")
    uuid.uuid4 = lambda: uuid.uuid5(uuid.NAMESPACE_URL, f"offline-control/{next(ids)}")


def submit(root, job, **options):
    """Send a synthetic host reply through the engine's unmodified import path."""
    import research_workflow as workflow
    import check_research_workflow as controls
    request = job["assignment"]
    if request.get("route") == "standard":
        response = controls.standard_response(request)
    elif request.get("purpose") == "review_only":
        response = {key: request[key] for key in ("assignment_version", "input_version")}
        response.update(report_verdict="needs_revision", opinion="收入无依据。\r\nCheck the source.\r\n")
    else:
        response = controls.SyntheticRunner().current_contract(request)
    host = "synthetic-" + job["slot_id"]
    execution = {"host_task": host, "status": "completed", "synthetic": True,
                 "assignment_version": request["assignment_version"]}
    for name, data in (("response.json", response), ("execution.json", execution)):
        (root / name).write_bytes(json.dumps(data, ensure_ascii=False).encode())
    return workflow.review(root.parent, root.name, [], include_assignment=True, **options,
                           host_result={"slot_id": job["slot_id"], "host_task": host,
                                        "response_path": "response.json", "execution_path": "execution.json"})


def complete(root, result, **options):
    from host_review import expand_assignment, load_assignment
    for _ in range(16):
        if not result["assignments"]:
            if not (result.get("delivery_ready") or result.get("completed") or result.get("unit_ready")):
                raise ValueError(result.get("open_issues", result.get("completion_check")))
            return result
        job = result["assignments"][0]
        request = expand_assignment(result, job)
        stored = load_assignment(root, job["assignment_ref"]["path"])
        if json.dumps(request, sort_keys=True) != json.dumps(stored, sort_keys=True):
            raise ValueError("Expanded assignment differs from the frozen job.")
        result = submit(root, {**job, "assignment": request}, **options)
    raise ValueError("Synthetic review did not converge.")
