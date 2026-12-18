# 工作流请求字段

[English](cli-quick-card.md) · [启动与 JSON](../docs/usage-modes.zh-CN.md#cli-速查卡)

运行 `python3 scripts/research_workflow.py ACTION --workspace DIR --request -`，从标准输入传一个 JSON 对象。斜线表示二选一。独立审阅结果单条用 `host_result`，同轮批量用 `host_results`。

| 动作 | 必填 | 可选 |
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

调取进度用 `status --workspace ../research-work --task TASK --view summary`。深度研究先登记来源和主张，稿件写入时使用 `save --enforce-draft`。
