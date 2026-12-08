# Research Toolkit

[![MIT License](https://img.shields.io/badge/license-MIT-596259)](./LICENSE) [![Framework checks](https://github.com/rrrrrredy/research-toolkit/actions/workflows/framework-checks.yml/badge.svg)](https://github.com/rrrrrredy/research-toolkit/actions/workflows/framework-checks.yml)

[English](./README.md) · [简体中文](./README.zh-CN.md)

**Develop long-form research in English or Chinese from a question or existing material, with concrete judgments and traceable sources.**

Use it to research a new question, revise a report against its sources, or update a conclusion when new evidence arrives. The methods apply across fields, including industry, companies, technology, policy and science.

In the Test-Time Compute study, the draft decision diagram allocated more computation without rechecking the result. The revision checks the result and the remaining budget before another round. [Read the case online](https://rrrrrredy.github.io/research-toolkit/#case) · [See the original revision](./evals/studies/2026-11-09-long-research/reports/test_time_compute_en/analysis/change-note-full-01.md)

[**Quick start**](#quick-start) · [Choose an entry](#which-should-i-use) · [Research cases](#research-case) · [Documentation](#documentation)

## Quick start

Copy the request that fits your task and supply the details you know. If your agent cannot open the repository link, attach or paste `SKILL.md` and the references the task needs. You can use the methods without installing Python, MCP or the Skill.

<a id="usage"></a>

### Request research

```text
Use Research Toolkit (https://github.com/rrrrrredy/research-toolkit).
Read SKILL.md. Research [question] or revise [draft and requested changes].
Write for [readers and intended use]. Use [available sources and constraints].
Deliver a complete report with usable citations. For a revision, add a brief change note.
```

### Review an existing draft

```text
Use Research Toolkit (https://github.com/rrrrrredy/research-toolkit).
Read SKILL.md. Review the attached draft in a context separate from its author.
Check it against the task requirements and available sources. Preserve the original draft.
For each substantive issue, give its location, evidence, impact and smallest useful correction.
```

You can send the draft to a fresh session that did not write it. Toolkit includes the review methods. For a standalone installation, use [Research Review](https://github.com/rrrrrredy/research-review).

### Install for repeat use

[Download the compact release package](https://github.com/rrrrrredy/research-toolkit/releases/latest) and [verify and unpack it](./docs/installation-versioning.md#install-a-version-pinned-skill). Follow the project setup for [Codex](./agents/codex.md#install), [Claude Code](./agents/claude.md#install) or [another agent](./agents/README.md#choose-your-tool), then reopen the project. In Codex, select the project's `research-toolkit` Skill from `/skills`. In Claude Code, invoke `/research-toolkit`.

For saved task state or delivery checks, see [optional local tool setup](./docs/quickstart.md#install-the-local-tools-optional).

## How does a study get done?

The lead agent maintains the research question, effective requirements and overall judgment. Research agents investigate, compare, calculate and write substantial parts. A designated assembling agent reads their full work and sources, reconciles the argument and develops the main report progressively. Independent agents review the draft, audit the findings and verify the revised report. The lead agent delivers the complete report once the independent checks pass.

| Responsibility | How the work connects |
| --- | --- |
| Task and context | Keep the current brief, outline, effective requirements and dependencies together. Satisfied requirements remain visible when they still constrain later work. |
| Evidence and analysis | Give each researcher a bounded question, relevant original material and related findings. Preserve its evidence, reasoning, conditions and unresolved questions in the handoff. |
| Writing and revision | Develop meaningful research units, review premises before dependent work, and integrate their complete analysis into one owned main draft. Changes return to affected units and the outline. |
| Review and delivery | <!-- current-review -->For deep research and the existing full workflow, three independent non-author review groups cover seven content perspectives.<!-- /current-review --> Add relevant domain review, a separate audit and a final check. Agents resolve necessary findings, verify the current report and deliver it. |

These are four connected responsibilities, not four fixed agents or four independent pipelines. Codex, Claude Code and similar agent tools run the agents and carry messages; Toolkit provides shared inputs, methods, artifact relationships and completion checks. Native collaboration does not require separate API setup. For script-managed execution, the shared [Agent execution adapter](docs/usage-modes.md#agent-host-execution) connects to Claude Code, OpenCode or Codex, according to the current agent tool. [Research steps](docs/conduct-research.md#research-from-scratch) · [Handoff and calls](docs/usage-modes.md#research-delegation-and-handoff)

![Question, evidence, manuscript, independent checks and delivery](docs/assets/readme-workflow.svg)

| Working arrangement | Who connects the work | Available record |
| --- | --- | --- |
| One agent in a conversation | The same context researches, writes and revises | Host conversation and saved files |
| Multiple agents in parallel | The lead or host integrates findings and resolves disagreements | Individual outputs and any dispatch history kept by the host |
| Toolkit with the local task tools | The lead integrates research, with separate content review, audit and final checks | Sources, decisions, revisions and a receipt bound to the manuscript |

## Which should I use?

**The Skill provides research methods, CLI and MCP expose the same local tools, and the plugin bundles the Skill with MCP.** Choose an entry by your agent environment and need for saved task state; all use the same research and writing methods.

| Your situation | What to use or install | How to start |
| --- | --- | --- |
| You want your existing agent to follow the research methods | **Skill**: read the methods directly, or install them for repeated use. The methods themselves need neither Python nor MCP; no usage recording is enabled on first use. | Send a [research request](#usage). The agent uses the relevant methods with its existing research and writing capabilities. |
| You want methods and task tools together, and your agent tool supports plugins | **Plugin**: installs the Skill and MCP together; local tools need Python 3.10+ and MCP dependencies. | Follow the [plugin instructions](./docs/usage-modes.md#install-the-plugin), reopen the session, select Toolkit and describe the research. |
| You need saved task state, recovery and links between sources and drafts, and your agent tool supports local MCP | **MCP**: configure the local service and use the same Skill for methods. No separate MCP setup is needed if the plugin already supplies it. | Follow the [MCP setup](./docs/usage-modes.md#connect-mcp-separately); the agent calls `research_*` tools. |
| You work in a terminal or script, or your agent tool has no MCP support | **CLI**: download the repository and use Python 3.10+; no MCP dependencies needed. | The agent reads the same Skill and invokes the same task tools through the [command line](./docs/usage-modes.md#skill-only-and-cli-fallback). |

For a first use, start directly with the Skill. Add task tools when persistent state, tool-managed reviews or delivery checks help the work, not because a report reaches a word count. You do not need to install all four or use them in sequence. Skill-only use supports in-depth long reports without requiring the tools' CSV/JSONL registries or delivery receipts.

**Which tasks fit?** Long-form research in English or Chinese across fields, requiring multiple sources, comparison, explanation or supported recommendations. This includes developing summaries and local arguments within a long report, revising existing work and continuing it with new evidence. Simple factual questions, routine translation or minor wording edits usually need only your existing agent. The agent uses its available search and source-access capabilities to obtain and read the material.

[Research from scratch](./docs/conduct-research.md#research-from-scratch) · [Revise or update a report](./docs/conduct-research.md#revise-or-update-a-report) · [Install for your agent tool](./agents/README.md#choose-your-tool) · [Install a fixed Skill version](./docs/installation-versioning.md#install-a-version-pinned-skill)

**What happens on first use?** You can read the methods directly. Usage recording is off by default. With task tools the agent can queue review work within the host’s available capacity, revise and verify the report, and deliver the complete result. See [usage data settings](./docs/usage-data.md) and [autonomous review](./docs/review-completion.md#run-the-review-and-revision-loop).

## Research case

The [model benchmarks report](https://github.com/rrrrrredy/research-toolkit/blob/main/evals/studies/2026-11-09-long-research/reports/model_benchmarks_en/final.md) and its [audit changes](https://github.com/rrrrrredy/research-toolkit/blob/main/evals/studies/2026-11-09-long-research/reports/model_benchmarks_en/analysis/change-note-audit-01.md) show how a conclusion changed. In the [GPAI case](docs/case-study/v3-review/README.md), a two-slot run grouped 39 findings into 17 decisions, revised the report and delivered after independent review. [Results and limitations](docs/evaluation-status.md) includes the samples and historical comparisons that found no improvement.

**Test-Time Compute for Reasoning Models and Agents.** Compare sampling, search, revision, verification and tool feedback, then identify which operation should receive additional work. The report connects empirical scaling behavior to a method-and-evidence matrix, a worked allocation example and a design decision tree. Evidence cutoff: **9 November 2026**.

[**Read the full report**](https://rrrrrredy.github.io/research-toolkit/case-study/long-research-2026-11/test-time-compute.en.html) · [Independent Chinese report](https://rrrrrredy.github.io/research-toolkit/case-study/long-research-2026-11/test-time-compute.zh-CN.html) · [First draft, sources and independent reviews](./evals/studies/2026-11-09-long-research/reports/test_time_compute_en/README.md)

The other new case examines **China’s microdrama market**: growth definitions, distribution models, platform competition and value-chain cash flows. It develops platform comparisons and reproducible operating scenarios, showing how traffic, rights, contracts and cash exposure shape participants’ returns.

[**Chinese report**](https://rrrrrredy.github.io/research-toolkit/case-study/long-research-2026-11/microdrama.zh-CN.html) · [English report](https://rrrrrredy.github.io/research-toolkit/case-study/long-research-2026-11/microdrama.en.html)

The two language versions independently use each question’s frozen materials; neither author receives the other-language report. The [current benchmark](./evals/studies/2026-11-09-long-research/README.md) contains 13 independent questions and 15 report assignments, retaining first outputs, located defects and revisions. Earlier office-agent, API/browser and report-update cases remain in the [archive](https://rrrrrredy.github.io/research-toolkit/case-study/index.html).

<a id="use-as-an-mcp-server"></a>
<a id="review-and-acceptance"></a>
<a id="inside-the-toolkit"></a>

## Agent setup

| How you want to use it | Entry |
| --- | --- |
| Read the methods directly | Copy a [request above](#usage). For files or text-only chats, see [agent setup](./agents/README.md#use-without-installation). |
| Install a Skill or plugin | [Choose your agent](./agents/README.md#choose-your-tool) · [Plugin installation](./docs/usage-modes.md#install-the-plugin) |
| Save progress and call workflow tools | [MCP installation and client configuration](./docs/usage-modes.md#connect-mcp-separately) · [CLI](./docs/usage-modes.md#skill-only-and-cli-fallback) |
| Try the local tools | [Runnable MCP example and captured responses](./examples/mcp/README.md); synthetic examples explain the interface, while real execution records retain their actual review scope. |

Nine local tools provide shared task context, on-demand methods, source and analysis saving, registered release-log queries, reviews and delivery checks. CLI and MCP use the same implementation. MCP requires Python 3.10+ and a client that can launch local processes; setup covers Windows, macOS and Linux.

Independent review uses fresh agent contexts. Three groups cover seven perspectives. Audit and final checking remain separate from the content groups and writers. CLI/MCP retains the original replies and input versions through `research_review`. [Review and acceptance](./docs/review-completion.md)

<a id="evaluation-suite"></a>
<a id="evaluation-results"></a>

## Evidence and evaluations

Public records include complete reports, original failures, reviews and repairs. Case studies document report corrections, model comparisons cover their recorded tasks and conditions, and software checks cover tested workflow behavior. Broader quality or efficiency comparisons with native agents require comparable research tasks, inputs, models and execution conditions.

A four-model case study traces budget-limited delivery failures, review rework, and output truncation to changes in the released workflow. [Read the engineering retrospective](https://rrrrrredy.github.io/research-toolkit/case-study/workflow-evaluation-2026-12/).

[Current evidence and limits](./docs/evaluation-status.md) · [Complete-report version comparison](./evals/studies/2026-10-13-before-after/README.zh-CN.md) (Chinese) · [Datasets and checks](./evals/README.md) · [Historical data archive](https://github.com/rrrrrredy/agent-trajectory-data/blob/main/docs/PUBLIC-EVALUATIONS.md)

## Documentation

| Need | Entry |
| --- | --- |
| Research and writing methods | [Research guide](./docs/research-guide.md) · [Skill instructions](./SKILL.md) |
| Delegate research and integrate results | [Collaboration and requests](./docs/usage-modes.md#research-delegation-and-handoff) · [Research production and handoff](./references/subagents-and-review-loop.md#research-production-and-handoff) |
| Existing reports and source updates | [Continue existing research](./docs/usage-modes.md#continue-existing-research) |
| Installation and configuration | [Agent setup](./agents/README.md) · [Usage guide](./docs/usage-modes.md) |
| Development and changes | [Contributing](./CONTRIBUTING.md) · [Changelog](./CHANGELOG.md) |

[All documentation](./docs/README.md) · [Website](https://rrrrrredy.github.io/research-toolkit/) · [Submit a failure case](https://github.com/rrrrrredy/research-toolkit/issues/new?template=failure-case.yml)
