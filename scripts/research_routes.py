"""Explicit route selection. Saved tasks without a route use the legacy contract."""

from research_guidance import BRIEF_FIELDS
from task_storage import nonempty, raw_sha256, safe_path


ROUTES = ("review_only", "standard", "deep")
ROUTE_POLICY_VERSION = 1


def material_path(root, name):
    path = safe_path(root, name)
    relative = path.relative_to(root.resolve()).as_posix()
    if any(part.split("/", 1)[0] in {"state", "logs", "reviews"}
           for part in (name, relative)) or relative == "delivery_message.md":
        raise ValueError("Use an original material path, outside task state, logs and review records.")
    return path, relative


def select_route(root, progress, route, source_paths, subject_ref):
    if route is not None and route not in ROUTES:
        raise ValueError("route must be review_only, standard or deep.")
    stored = progress.get("route")
    if stored is not None:
        if route is not None and route != stored:
            raise ValueError("The task's route is fixed. Start a separate task to change it.")
        route = stored
    if route != "standard" and (source_paths is not None or subject_ref is not None):
        raise ValueError("source_paths and subject_ref are available with route=standard.")
    if route is None:
        return {}
    if stored is None:
        from host_review import history_activity
        if (progress.get("stage", "brief") != "brief"
                or progress.get("review_plan") or progress.get("unit_reviews") or progress.get("current_artifact")
                or safe_path(root, "state/final_delivery.json").exists()
                or safe_path(root, "state/final_checklist.json").exists()
                or any(row.get("operation") in {"prepare_work", "host_execution"}
                       or row.get("unit_id") for row in history_activity(root))):
            raise ValueError("This task already has work or a review contract in progress. Use a new task for the requested route.")
    result = {"route": route, "route_policy_version": ROUTE_POLICY_VERSION}
    if route != "standard":
        return result
    names = progress.get("source_paths", []) if source_paths is None else source_paths
    if not isinstance(names, list) or any(not nonempty(name) for name in names):
        raise ValueError("source_paths must list task-relative original files. Use [] for material supplied in the brief.")
    paths = list(dict.fromkeys(material_path(root, name)[1] for name in names))
    subject = progress.get("subject")
    if subject_ref is not None:
        path, relative = material_path(root, subject_ref)
        if not path.is_file() or not path.stat().st_size:
            raise ValueError("subject_ref must point to the supplied, nonempty original manuscript already in the task directory.")
        subject = {"path": relative, "sha256": raw_sha256(path)}
    if stored and (paths != progress.get("source_paths", []) or subject != progress.get("subject")):
        raise ValueError("The standard route's original material paths and subject are fixed. Start a new task for a different scope.")
    return {**result, "source_paths": paths, "subject": subject}


def brief_missing(progress):
    required = {"review_only": (), "standard": ("question", "output")}.get(progress.get("route"), BRIEF_FIELDS)
    return [key for key in required if not nonempty(progress.get("brief", {}).get(key))]


def routing_view(progress):
    route = progress.get("route")
    if route is None:
        return {}
    return {"routing": {
        "route": route, "route_policy_version": progress["route_policy_version"],
        "research_subagents": route == "deep",
        "verification": {"review_only": "independent_opinion", "standard": "current_manuscript",
                         "deep": ("layered_review_and_acceptance" if progress.get("review_contract") == 4
                                  else "complete_review_audit_and_acceptance")}[route],
        **({"source_paths": progress["source_paths"], "subject": progress["subject"],
            "external_search": False} if route == "standard" else {})}}


def standard_paths(root, progress, requested, *, with_subject=False):
    if not isinstance(requested, list) or any(not nonempty(name) for name in requested):
        raise ValueError("evidence_paths must list authorized task-relative files.")
    allowed = list(progress["source_paths"])
    if with_subject and progress.get("subject"):
        allowed.append(progress["subject"]["path"])
    for name in [*allowed, *requested]:
        _, relative = material_path(root, name)
        if relative != name or relative not in allowed:
            raise ValueError(f"Material is outside the authorized standard source_paths: {name}.")
    return allowed


def protected_material(root, progress, target):
    names = [*progress["source_paths"]]
    if progress.get("subject"):
        names.append(progress["subject"]["path"])
    for name in names:
        original, _ = material_path(root, name)
        if target == original or (target.is_file() and original.is_file() and target.samefile(original)):
            raise ValueError(f"The original material {name} is read-only. Select a distinct manuscript path.")


def standard_work(root, progress, work):
    import hashlib
    from task_context import task_inputs
    if not isinstance(work, dict) or set(work) - {"question", "paths"}:
        raise ValueError("Standard work accepts question and authorized paths. Use deep for research units and dependencies.")
    names = standard_paths(root, progress, work.get("paths", []), with_subject=True)
    files, bindings = {}, {}
    for name in work.get("paths") or names:
        data = safe_path(root, name).read_bytes()
        checksum = hashlib.sha256(data).hexdigest()
        subject = progress.get("subject")
        if subject and name == subject["path"] and checksum != subject["sha256"]:
            raise ValueError("The bound revision original changed. Restore the supplied original bytes.")
        files[name], bindings[name] = data.decode("utf-8"), checksum
    inputs = task_inputs(root)
    return {"task": inputs["task"], "requirements": inputs["requirements"],
            "question": work.get("question", progress["brief"].get("question")),
            "files": files, "inputs": bindings}
