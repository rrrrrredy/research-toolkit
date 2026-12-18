# Workflow request fields

[简体中文](cli-quick-card.zh-CN.md) · [Startup and JSON](../docs/usage-modes.md#cli-quick-card)

Use `python3 scripts/research_workflow.py ACTION --workspace DIR --request -`. Supply one JSON object. A slash means choose one field. Return one independent reply in `host_result` or batch replies in `host_results`.

| Action | Required | Optional |
| --- | --- | --- |
| `start` | task, brief | language, route, source_paths, subject_ref, review_contract |
| `status` | task | language, stage, methods, work, compact, view |
| `guide` | stage | language, methods, role |
| `review` | task, evidence_paths | artifact, purpose, revision, reviewer, self_review, include_assignment, host_result, host_results, scope, perspectives, domains, audit |
| `finish` | task, message/delivery_message | artifact |
| `save` | task | sources, claims, requirements, draft, replace, brief, check_draft, enforce_draft |
| `check-draft` | task | artifact, enforce |
| `check-reviewer` | — | — |
| `check-updates` | task, source_id | — |

Resume with `status --workspace ../research-work --task TASK --view summary`. In deep research register sources and claims before `save --enforce-draft`.
