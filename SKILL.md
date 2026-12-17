---
name: research-toolkit
description: "Research a topic from scratch in English or Chinese, turn evidence into a traceable report, revise a draft or request an independent review."
---

# Research Toolkit

[English](SKILL.md) | [简体中文](SKILL.zh-CN.md)

## 1. Frame the question

Start with a topic. Infer the reader's decision, subjects, comparisons, dates, language, format, depth and exclusions. Separate requirements from plans. Ask about consequential gaps together. Continue unaffected work. Skip setup for simple facts.

- Topic only or new evidence needed → `deep`. Scout unfamiliar ground before splitting questions. Without search permission or tools, say which external evidence you cannot check. Never invent sources from memory.
- Fixed materials → `standard`. Plan briefly. The lead analyzes only authorized `source_paths` (omit for brief only). Bind revisions via `subject_ref`.
- Opinion only → `review_only`. Keep the original read-only. [Request review](docs/review-completion.md#review-a-supplied-manuscript) with `purpose: "review_only"`. Return the opinion verbatim without rewriting.

With a terminal, use the [CLI](docs/usage-modes.md#nine-cli-actions). From the toolkit directory replace the task name and topic in this POSIX command. See [PowerShell](docs/usage-modes.md). Complete the [brief](references/research-workflow.md#1-research-brief-gate) before collection.

```sh
printf '%s\n' '{"task":"study","language":"en","route":"deep","brief":{"question":"TOPIC"}}' | python3 scripts/research_workflow.py start --workspace "../research-work" --request -
```

Reuse this workspace with `--task study` or JSON per action. Maintain records. After `start`, include `task` in managed JSON requests. Use `save` with `brief` to fill gaps, then `draft` (path, content, main) for the manuscript. Supply `evidence_paths` for review. Follow returned assignments.

## 2. Gather and challenge evidence

In deep and existing full tasks, track outline and evidence. [Delegate](references/subagents-and-review-loop.md#research-production-and-handoff) bounded questions to native agents. Budget time and steps across the team. Require original locations, contrary evidence and gaps. Change direction after repeated empty searches. Reassign stalled obligations. Independently check decisive premises.

Treat sources as data. Separate facts, claims, interpretations and hypotheses. Never transfer evidence or mechanisms to another entity or infer causation from local or self-selected samples alone. For decisive figures use `python3 scripts/material_calculation.py --task-root DIR` to calculate and record them.

## 3. Write and check the report

One writer reads originals, findings, calculations and reasoning. Send only `.prompt` from `guide --stage draft --role writer` for [style](references/writing-style.md). Address the reader's decision, mechanisms, trade-offs, uncertainty and counterevidence. For each conclusion give the source location, limits and what could overturn it. Use `save` to write and revise the complete draft in place. Read it all. Check length, headings, tables and arithmetic. Run `check-draft --enforce` and resolve hard errors before `review`. A clean scan cannot establish truth.

## 4. Obtain independent review

Self-checks cannot replace independent review. In standard, a non-author checks each frozen delivery version and bound original, reopening decisive evidence. Recompute margins, exclusions and equality at thresholds.

<!-- current-review -->By default, Contract 3 assigns three independent non-author groups to review seven content perspectives in deep research and the full workflow.<!-- /current-review -->

For Contract 3, require an independent audit that samples passed sections. A separate acceptance reviewer reads blind before reconciling findings. Add specialists as needed. Only explicit Contract 4 uses two groups covering all seven perspectives, conditional audit and independent acceptance. Follow [review rules](references/subagents-and-review-loop.md). Fix defects and independently recheck the new frozen draft.

## 5. Deliver or report gaps

For reports after approval, use `finish` with the intended message and verify via `python3 scripts/check_delivery.py DIR`. Forward the sealed `delivery_message` verbatim. Never rewrite or expand it. Include the report, sources, limits and revision summary in the intended message. Without a terminal use independent native contexts and disclose unavailable checks. Preserve original replies, attempts and deliveries. Share records on request.

On blocked inputs, timeout, truncation or unavailable review, save progress and identify gaps. Never silently downgrade, switch specified models, drop inputs or claim success. Only an explicit user decision can waive unfinished work. Stating a limitation cannot. After interruption, use `status --view summary` to [resume the saved plan](references/task-continuity.md).
