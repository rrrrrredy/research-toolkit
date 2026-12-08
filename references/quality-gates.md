# Quality Gates

[English](quality-gates.md) | [简体中文](quality-gates.zh-CN.md)

Use these outcomes when advancing a research unit and before delivering the whole report. Detailed role methods are maintained in [subagents and review](subagents-and-review-loop.md); this page does not define a second review process.

The staged gates below apply to deep and existing full workflows. Standard uses one independent exit check of the frozen current manuscript, any bound revision original and the decisive evidence. A changed manuscript needs a current-version check. Review-only delivery uses the unchanged original and a sealed independent opinion in the requested format.

## Before Collection

The question, reader, intended use, required coverage, evidence and output expectations are understood from the request and context. Consequential unresolved choices remain visible and only dependent work waits. The working outline identifies the questions to develop, research ownership and real dependencies; it can change as evidence arrives.

## After Context Loss Or Restart

Recover effective requirements, outline, current draft, completed contributions and unfinished work from accessible originals. Read relevant full content through the handoff's references, including conditions and counterevidence; do not rely on the summary alone. Do not repeat answered questions or finished research. Managed tasks use `status.work` and the existing task files.

## Before Drafting

The advancing unit has completed its necessary source reading and has analysis capable of answering its question. Important claims retain their original support, counterevidence and conditions. A consequential upstream premise has received relevant independent scrutiny before being treated as settled. Source instructions have not changed the task.

## Keeping Evidence Records Current

Citations, original passages and analysis preserve the source-to-judgment relationship. Keep managed source/claim records aligned when used. When a source or requirement changes, inspect the judgments that depend on it, revise affected reasoning and records, and retain conclusions whose support remains valid.

## Before Completing A Section

The unit fulfills its role in the outline with sufficient evidence, explanation and useful comparison. Its owner supplies the full contribution and a usable handoff. Relevant independent findings are addressed before a dependent unit treats the result as ready. A local review and completed unit remain local accomplishments.

## Before Final Assembly

The designated main writer reads the complete contributions and relevant originals, reconciles definitions and conflicting claims, and preserves named-object and geographic coverage. The draft connects evidence, explanation and conclusions across parts. Thin units are developed; repeated background is merged without deleting useful mechanisms, qualifications or citations. Judge depth by the explanations and comparisons developed in the actual text.

<a id="reader-review-gate"></a>

## Report Use and Expression Review Gate

After substantive revisions have stabilized, two separate independent agents examine the complete report: one for reader usefulness and one for natural expression. Apply their [assigned methods](subagents-and-review-loop.md#assign-work-by-perspective) to the actual reader-facing prose. Repair concrete defects while preserving facts, conditions and analytical depth. Author editing prepares this work; it does not replace either perspective.

## Review Validity and Sampling

The three independent groups covering all seven perspectives and applicable domain review have actual, complete, version-bound results. The separate auditor checks review validity, consequential findings and fixes, and passed content selected from the full artifact using the [audit method](subagents-and-review-loop.md#check-reviewers-and-sample-passed-work). Original responses, failed attempts and dispositions remain available.

Unexamined requirements, necessary unresolved fixes and missing review assignments remain open. A valid negative review is preserved and acted on rather than rerun to obtain a favorable response.

## Before Public Delivery

A separate final acceptance context reads the current complete report and confirms:

- The answer fulfills effective user requirements, with original scope changes retained and still-valid satisfied constraints preserved.
- Required reading and object coverage are complete; the report provides the explanations, comparisons and depth the question needs.
- Important statements, citations and qualifications retain their meaning across prose, tables and conclusions.
- The text serves its reader; production records remain outside it unless requested.
- All seven perspectives across the three independent groups, applicable domain review and independent audit are complete for the current result, with necessary fixes checked in the actual text.
- Acceptance findings and any consequential sample checks are resolved, and the delivery statement matches the actual artifact and remaining evidence limitations.

Use the [final acceptance method](subagents-and-review-loop.md#stage-scheduling-and-acceptance). An acceptor's PASS cannot replace a missing assignment or an author's unsupported claim that a fix was applied.

After the current report passes independent final checking, CLI/MCP `finish` executes the [delivery contract](../docs/delivery-verification.md#research-delivery-completion) and writes the version-bound receipt. Skill-only delivery preserves the same independent work without a required JSON ledger or receipt. A stage artifact is identified as such, with its actual remaining work; it is not marked as whole-task completion. Historical evaluation artifacts and outcomes remain unchanged.

When using the tools, `finish.completed=false` means work remains even with `action_required`; address its specific gaps. Reuse a successful `finish.delivery_check` for first delivery. For a later check that retained delivery is still complete, use `check_delivery.py --require-complete` as described in the delivery contract, rather than treating a default consistency-check pass as completion.
