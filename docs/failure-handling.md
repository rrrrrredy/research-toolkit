# Handling failed checks and reports

[English](failure-handling.md) | [简体中文](failure-handling.zh-CN.md)

Preserve the failure, identify its cause, make a specific correction, and verify that correction. Repeatedly generating or judging an unchanged sample until it passes is not a repair. Distinguish ordinary report delivery from frozen evaluation evidence.

## Route the failure

| Observed problem | Action and owner | Acceptance evidence |
| --- | --- | --- |
| Reproducible runtime, parsing, state or checker defect | Maintainer: reproduce with a minimal case, fix in a PR, retain a valid control, run relevant tests and CI, then merge. | The failure is caught or corrected, the valid control still works, and the merged commit is identified. |
| Draft violates a declared length range | Author: measure the actual artifact, edit for the agreed coverage and range, then recheck. | Current-file counts meet the original rule; required content remains covered. A short but wrong report still fails content review. |
| Wrong recommendation, calculation, attribution or causal claim | Author and applicable reviewer: compare the exact passage with sources, correct the decision and affected claims/citations, then review the new version. | Located source evidence and a justified decision; a model PASS or agreement between models alone is insufficient. |
| Reviewer error or label/order disagreement | An independent reviewer/auditor checks the underlying passage and source. Retain the original judgment and the evidenced disposition for delivery; report disagreement in an evaluation. | The reason and material evidence are recorded. Do not discard a negative review because it is inconvenient. |
| Timeout, quota, missing access or malformed output | Preserve raw output and execution status; diagnose before another attempt. | Any later attempt is separately identified and addresses the observed cause; it does not replace the failure. |

## Check before delivery

When a managed draft needs mechanical inspection, call `research_check_draft(task, artifact="final.md")`, or save `{"task":"comparison","artifact":"final.md"}` as a request file and run:

```bash
python scripts/research_workflow.py check-draft --workspace ../research-work --request check-draft.json
```

This local command checks the brief fields, source/claim record prerequisites, readable nonempty draft and explicit `length_constraint` records. It returns whole-artifact word/character counts, `length_checks`, errors and warnings. CLI exit 1 means these checks failed. `ok: true` means only these checks passed: `semantic_quality` and `delivery_status` remain `not_assessed`. Other requirements, source truth and actual reading still need the normal checks. No range is inferred from prose; an absent range produces a warning. Register only the actual agreed rule; body-only limits need a separate appropriate measurement. See the [counting contract](delivery-verification.md#explicit-length-requirements).

The check uses the shared task lock and changes no progress, report, review or receipt. The normal empty lock file may be created for an older task. It does not call a model, revise text, satisfy a pending requirement or authorize delivery. Results describe the checked version, not a later edit; `finish` recomputes its own checks.

For an ordinary report:

1. Preserve the original review and identify the defect, report version, passage, requirement/source, consequence and proposed correction in the existing conversation or files. Keep a separate draft copy before editing if an original report is not already retained.
2. Correct the affected text and claims, checking unfinished requirements against the evidence; never change the agreed bounds merely to make the count pass. For CLI/MCP-managed tasks, update the relevant records and use `check-draft` when the correction affects its mechanical checks.
3. Check the final decision against the same numbers and conditions as the comparison. Treat missing observations as unknown. Inspect required coverage after shortening.
4. Return the revised report to the affected independent reviewers, resolve necessary findings, and complete current-version independent content review, audit and final acceptance. Skill-only work uses agent tool collaboration and existing files; CLI/MCP-managed tasks call `research_review` with `revision: true`, then `finish` after acceptance. Already authorized repairs need no extra permission.

## Correct the cause and continue

Locate the actual defect, affected input and report version. Use existing task and review records to preserve the original judgment, proposed correction and its evidence; do not add a separate repair protocol.

If a targeted correction leaves the same necessary defect, inspect the source and the edited text and change the approach. Repeating the same unchanged prompt or negative review adds no resolution. Continue the substantive work and independent assessment required by the task, without a default time, token or call ceiling. Ask the user only for a consequential scope or access decision the agents cannot make.

Frozen evaluation originals, first valid judgments and execution records remain untouched. Save repaired reports or clearly labelled examples separately. Verification follows the changed behavior and actual task, not an automatic new comparison or a replay of every prior case.

## Current failures and source checks

The [eight feedback probes](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/diagnostics/2026-10-13-feedback-probes/README.md) are exposed development evidence: eight parsed, three met length, all four Toolkit reports missed the range. These findings remain open as model-quality limitations even after the tool PR is merged.

| Failure | Concrete source check for a correction | Interpretation and follow-up |
| --- | --- | --- |
| Storage recommendation says no option qualifies, including the false comparison 14 < 12 | In the fictional Maple sources, C costs 6 + 2 = 8 within the cap 10, holds 14 TB against current 12 TB, and restores in 3 hours within 4. A costs 11; B takes 5 hours. Next year's 16 TB forecast does not invalidate today's eligibility; expansion terms remain unknown. | Reliability on new drafts remains unmeasured; recheck eligibility against each task's conditions. |
| Rinsing report converts unlogged soil conditions into an observed change | Brook sources: both months use 180,000 L; 1,200 to 1,500 boxes means 150 to 120 L/box, a 20% intensity reduction. July soil is unlogged; changed staffing and missing quality data prevent a nozzle-only causal claim and approval. | Nozzle causality and quality remain unresolved; compare soil, staffing and quality before rollout. |
| Over/under-length reports with plausible self-check claims | Run the real artifact through the declared rule, preserve a failing result, then edit and measure again. Five archived failures are rejected and two separately labeled editorial controls pass in offline tests. | Check recommendations, calculations and source support separately in content review. |

Both corrected reports passed [Astra review in separate contexts](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/repairs/2026-10-13-astra/README.md). The storage repair retains its initial negative review and the later pass after completing the comparison. The [improvement plan](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/docs/improvement-plan.md) tracks concrete errors, changes and acceptance without outside-reviewer or task-collection prerequisites.
