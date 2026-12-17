"""Only explicitly listed fields may reach workflow handlers from a JSON or CLI request."""
from typing import NamedTuple


class Action(NamedTuple):
    required: tuple[str, ...] = ()
    optional: tuple[str, ...] = ()
    one_of: tuple[str, ...] = ()
    short: tuple[str, ...] = ()


ACTIONS = {
    "start": Action(("task", "brief"), ("language", "route", "source_paths", "subject_ref", "review_contract")),
    "status": Action(("task",), ("language", "stage", "methods", "work", "compact", "view"),
                     short=("task", "stage", "language", "compact", "methods", "view")),
    "guide": Action(("stage",), ("language", "methods", "role"), short=("stage", "language", "methods", "role")),
    "review": Action(("task", "evidence_paths"),
                     ("artifact", "purpose", "revision", "reviewer", "self_review", "include_assignment",
                      "host_result", "host_results", "scope", "perspectives", "domains", "audit")),
    "finish": Action(("task",), ("message", "delivery_message", "artifact"),
                     one_of=("message", "delivery_message"), short=("task", "message", "artifact")),
    "save": Action(("task",), ("sources", "claims", "requirements", "draft", "replace", "brief",
                             "check_draft", "enforce_draft")),
    "check-draft": Action(("task",), ("artifact", "enforce"), short=("task", "artifact", "enforce")),
    "check-reviewer": Action(),
    "check-updates": Action(("task", "source_id"), short=("task", "source_id")),
}
SHORT_FIELDS = frozenset(key for spec in ACTIONS.values() for key in spec.short)


def validate(action: str, request: dict) -> None:
    if action not in ACTIONS:
        raise ValueError("Unknown workflow action. Use " + ", ".join(ACTIONS) + ".")
    if not isinstance(request, dict) or any(not isinstance(key, str) for key in request):
        raise ValueError(f"{action}: provide a JSON object with named arguments.")
    if action == "review":
        if "host_results" in request and "host_result" in request:
            raise ValueError("Use host_result for one reply or host_results for a list, never both.")
        if "host_results" in request and not isinstance(request["host_results"], list):
            raise ValueError("host_results must be a nonempty list.")
    spec = ACTIONS[action]
    allowed = spec.required + spec.optional
    missing = [key for key in spec.required if key not in request]
    if spec.one_of and not any(key in request for key in spec.one_of):
        missing.append(f"{spec.one_of[0]} (or {' or '.join(spec.one_of[1:])})")
    unknown = sorted(set(request).difference(allowed))
    if missing or unknown:
        problems = ["missing " + ", ".join(missing)] if missing else []
        if unknown:
            problems.append("unknown fields " + ", ".join(unknown))
        import json
        sample = {key: {"task": "study", "stage": "draft", "evidence_paths": ["sources/S1.md"], "brief": {"question": "Topic"}}.get(key, "...")
                  for key in (*spec.required, *spec.one_of[:1])}
        if "evidence_paths" in missing:
            problems.append("use task-relative UTF-8 extracts, or [] for already registered originals")
        raise ValueError(f"{action}: {'; '.join(problems)}. "
                         f"Supply a JSON object using --request <file.json> or stdin. Example: {json.dumps(sample)}. "
                         f"Allowed fields: {', '.join(allowed) or '(none)'}.")
