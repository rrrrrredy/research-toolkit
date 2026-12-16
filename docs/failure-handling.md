# Handling failed checks and reports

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

When a managed draft needs mechanical inspection, save `{"task":"comparison","artifact":"final.md"}` as a request file and run:

```bash
python scripts/research_workflow.py check-draft --workspace ../research-work --request check-draft.json
```

This local command checks the brief fields, source/claim record prerequisites, readable nonempty draft and explicit `length_constraint` records. It returns whole-artifact word/character counts, `length_checks`, errors and warnings. CLI exit 1 means these checks failed. `ok: true` means only these checks passed: `semantic_quality` and `delivery_status` remain `not_assessed`. Other requirements, source truth and actual reading still need the normal checks. No range is inferred from prose; an absent range produces a warning. Register only the actual agreed rule; body-only limits need a separate appropriate measurement. See the [counting contract](delivery-verification.md#explicit-length-requirements).

The check uses the shared task lock and changes no progress, report, review or receipt. The normal empty lock file may be created for an older task. It does not call a model, revise text, satisfy a pending requirement or authorize delivery. Results describe the checked version, not a later edit; `finish` recomputes its own checks.

For an ordinary report:

1. Preserve the original review and identify the defect, report version, passage, requirement/source, consequence and proposed correction in the existing conversation or files. Keep a separate draft copy before editing if an original report is not already retained.
2. Correct the affected text and claims, checking unfinished requirements against the evidence; never change the agreed bounds merely to make the count pass. For CLI-managed tasks, update the relevant records and use `check-draft` when the correction affects its mechanical checks.
3. Check the final decision against the same numbers and conditions as the comparison. Treat missing observations as unknown. Inspect required coverage after shortening.
4. Return the revised report to the affected independent reviewers, resolve necessary findings, and complete current-version independent content review, audit and final acceptance. Skill-only work uses agent tool collaboration and existing files; CLI-managed tasks call `review` with `revision: true`, then `finish` after acceptance. Already authorized repairs need no extra permission.

## Correct the cause and continue

Locate the actual defect, affected input and report version. Use existing task and review records to preserve the original judgment, proposed correction and its evidence; do not add a separate repair protocol.

If a targeted correction leaves the same necessary defect, inspect the source and the edited text and change the approach. Repeating the same unchanged prompt or negative review adds no resolution. Continue the substantive work and independent assessment required by the task, without a default time, token or call ceiling. Ask the user only for a consequential scope or access decision the agents cannot make.

Frozen evaluation originals, first valid judgments and execution records remain untouched. Save repaired reports or clearly labelled examples separately. Verification follows the changed behavior and actual task, not an automatic new comparison or a replay of every prior case.

## Check the affected source

Recalculate each threshold, checking the sign and the equality case. Distinguish an observed change from an unrecorded condition. Measure the delivered file with the agreed length unit and scope. Keep the first independent finding alongside any correction and recheck the affected conclusion.
