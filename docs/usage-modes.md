# Usage and integration

[English](usage-modes.md) | [简体中文](usage-modes.zh-CN.md)

<a id="start-from-a-topic"></a>

## CLI Quick Card

[Request fields for all nine actions](../references/cli-quick-card.md)

To start a deep report, run one example from the toolkit directory. Replace the topic and choose a fresh task name. Keep the workspace outside the repository.

**POSIX**

```sh
printf '%s\n' '{"task":"study","language":"en","route":"deep","brief":{"question":"Replace with your topic"}}' | python3 scripts/research_workflow.py start --workspace ../research-work --request -
```

**Windows PowerShell**

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
'{"task":"study","language":"en","route":"deep","brief":{"question":"Replace with your topic"}}' | python -X utf8 scripts/research_workflow.py start --workspace ../research-work --request -
```

Follow `next_command`. With `--stdin-fields`, send one JSON object containing only the remaining fields. With `--request -`, send the full request including `task`.

| When | What to do |
| --- | --- |
| Plan and collect | If `ready_for_collection` is false, resolve `missing_fields` first. One `save` can combine `brief`, `sources`, `claims`, `requirements` and an outline. Put the outline in `draft.content` with `draft.path="outline.md"` and `draft.main=false`. Omit `--enforce-draft`. |
| Write or revise | Once the evidence is ready, enter drafting with `status --stage draft`. Use `save --enforce-draft` with `draft: {path, content, main, host_task}`. Set `main=true` and identify the actual writer in `host_task`. Recheck with `check-draft --enforce`. |
| Review | Give `review` task-relative `evidence_paths` to readable UTF-8 extracts such as `sources/S1.md`. URLs alone are insufficient. Batch completed independent replies from the same round in `host_results: [...]`. |
| Deliver | Once `review` returns `delivery_ready: true`, send the intended message to `finish`. Confirm `completed: true` and run `python3 scripts/check_delivery.py DIR --require-complete` on the task directory. Only after it passes, forward the sealed `delivery_message` verbatim. |

## Use the research methods

Give the agent a direction. Scout primary sources and counterevidence before dividing the work. Choose `deep` for a topic or new evidence, `standard` to write or revise from fixed materials, or `review_only` to obtain an independent opinion on a read-only manuscript.

Read the Skill directly or install the complete plugin in a compatible host. Use the CLI to manage local tasks.

- **Repository link:** send the [quick start](https://github.com/rrrrrredy/research-toolkit/blob/main/README.md#usage) to an agent that can read GitHub.
- **Files or attachments:** download the repository, provide `SKILL.md`, and make the required reference files available.
- **Text-only input:** paste the complete entry instructions and relevant method sections. See [chat-only use](https://github.com/rrrrrredy/research-toolkit/blob/main/agents/README.md#chat-only-use).
- **Native Skill:** install the complete toolkit through the agent tool's supported mechanism. See [agent setup](https://github.com/rrrrrredy/research-toolkit/blob/main/agents/README.md).

Reading the methods needs no installation. For a local audit trail and sealed delivery, use the Python engine from a terminal. Use the Agent tool for retrieval and file access, and organize the independent content reviews, audit and acceptance described below.

## Nine CLI actions

Keep the same workspace and task name. The agent maintains the records below. Omitting `route` preserves the full workflow or the saved route.

The table describes the nine actions of the [shared CLI](#skill-only-and-cli-fallback). Skill-only use keeps the same research and independent assessment responsibilities without creating these registries or receipts.

| Action | When it is needed | When you can skip the call |
| --- | --- | --- |
| `start` | Create a managed task and brief with optional `route`. Standard accepts `source_paths` (omit for brief-only material) and `subject_ref` for a revision original. | Resume an existing task with `status`, or apply the Skill directly without a managed task. |
| `save` | Save/update sources, claims, requirements and drafts; correct located format errors. | No record or draft changes. |
| `status` | Resume a managed task, inspect saved progress, or change its recorded stage. | You do not need to read or update progress; a methods-only session can use its own notes. |
| `guide` | Retrieve the method for a stage when it is not already available in context. | Read the relevant `SKILL.md` and `references/` files directly. |
| `review` | Prepare the independent assignment for the current route and retain the real response and version-bound inputs. | Reuse valid complete results for unchanged inputs or continue unfinished work. |
| `check-updates` | Read a registered public release log and locate affected claims/report passages. | No new-source question or no registered release log. |
| `check-draft` | Check current draft records and explicit length bounds without model calls or a delivery receipt. | Use `save --enforce-draft` when saving, or `check-draft --enforce` separately. Fix hard errors before review. Verify sources and meaning separately. |
| `finish` | Complete a managed task by checking the current report and its delivery requirements. | For Skill-only use, complete independent review, audit and acceptance and deliver the requested report and citations; no tool receipt is required. |
| `check-reviewer` | Diagnose configuration and dependencies for an explicitly selected external backend. | Native subagents need no external service configuration check. |

### Fewer CLI calls

Choose either `--stdin-fields` or `--request` as shown in the quick card. Omit `--task` with `--request`. A standard task can go straight from a complete brief to writing.

Use `save --check-draft` to observe or `save --enforce-draft` to enforce the preflight in the same call. JSON accepts `check_draft` or `enforce_draft`. On rejection, `saved: true` means the draft remains available for correction. Read the coverage counts even on a clean result. A Tier B `arithmetic_coverage_zero` calls for independent verification.

For native review, submit either `host_result` or a nonempty ordered `host_results` list. A rejected entry rolls back its list. Keep the same task and inputs. With `review --workspace DIR --stream`, send a full review request with `host_results` per line, read its JSON reply, then obtain the next independent results against the new bindings. Each line commits separately. For a clean Contract 3 run this permits three reviewers, audit, blind read and reconciliation in four batches through one process. Never anticipate later assignments. Use `review --details` or `finish --details` outside the stream to include the complete selection of attempt IDs.

## Writer instructions and revision budget

Run `python3 scripts/research_workflow.py guide --stage draft --role writer`. Send only the returned JSON field `.prompt` to the writer. The envelope, `guidance[0].content` and the builder's `writing` field duplicate the same prose. Supply the study's evidence and analysis separately.

Callers using a configured model backend can select `prompt_reservation="calibrated"` instead of the default `strict` byte reservation. Excess reported input stops the call sequence with `reservation_exceeded`. Python callers managing both revision and independent exit review can use `reasoning_guard.check_revision_budget()` to check that the rewrite and minimum review output fit together. It spends nothing, schedules no revision and grants no extra budget.

## Save research records and drafts

Optional `requirements[].unit_ids` records an explicit assignment to research units, for example `["domestic"]`; omit it or use `[]` for global requirements such as audience, overall scope and format. Unit IDs follow the same format as `draft.unit_id`. Preserve the actual instruction; do not turn a global requirement into a local one merely because one agent handles it. `work.requirement_ids` selects records to read, not their applicability.

The agent uses `save` to save source, claim and requirement objects. Users describe the research and make scope/use decisions; they do not manage CSV, IDs or review-response JSON. The tool merges partial updates by ID, retains other rows/columns, and writes the existing CSV/JSONL formats. If an ID is omitted, it matches a unique URL/claim/summary or assigns an ID and returns it. Use that ID for later edits. The agent still reads sources and supplies accurate content.

For required reading, `requirements[].reading_requirement` specifies `full_text` or `relevant_sections`; `sources[].read_scope` records what was actually read and cannot replace it. An active mandatory-reading requirement needs both `reading_requirement` and `required_source_ids` after merging with its saved row. `required_source_ids` is a nonempty list of distinct source IDs, such as `["S1"]`, referring to source records. Partial updates may omit already-saved fields; requirements without mandatory reading need neither field.

For a local file, prefer `read_evidence: "sources/S1.md"`, a task-relative path to an existing nonempty file. Put page/section locations, reading scope and notes in the existing `locator` field, for example `"pp. 2-4; relevant sections only"`, rather than appending prose to the path. URL/page locators and already-supported local-reference forms remain valid. Optional `evidence_path` still locates local UTF-8 source text when needed; it does not replace or repair an invalid `read_evidence` value.

Example request for the agent, after saving the source text in the task directory:

```json
{
  "task": "study",
  "sources": [{"source_id":"S1","title":"Source title","url":"https://example.org/source","source_type":"primary","read_scope":"relevant_sections","read_evidence":"sources/source.md","locator":"pp. 2-4; relevant sections only"}],
  "claims": [{"claim":"The source-backed finding","claim_type":"fact","supporting_sources":["S1"]}],
  "requirements": [{"summary":"Read the relevant sections of S1 and explain the comparison","status":"pending","reading_requirement":"relevant_sections","required_source_ids":["S1"]}],
  "draft": {"path":"first-draft.md","complete":true}
}
```

Omit a collection when it does not change. `draft` may include `content` to write the report and create its parent directory; omit content to register an existing UTF-8 file without copying it through the conversation. `complete: true` records that the agent has saved a complete draft, not that its quality passed. A partial update such as `{"requirements":[{"requirement_id":"R1","status":"satisfied","evidence":"final.md, comparison section"}]}` preserves the other fields; the agent supplies status and evidence after checking the requirement.

```bash
python3 scripts/research_workflow.py save --workspace ../research-work --request save.json
```

Format errors identify the collection, row and field. The agent fixes those inputs and retries; the whole request is validated before records are replaced. To recover a malformed existing collection, send its complete recovered rows with, for example, `"replace":["sources"]`. The tool preserves the original bytes under `logs/record-backups/`. This is explicit replacement, not silent removal of unparsed rows. Saved input changes continue to invalidate earlier checks normally.

In the full view, explicit `status --task TASK --stage analyze` or `--stage draft` calls return saved supplemental requirements as JSONL text in `requirements`, retaining their statuses and handling evidence. The agent can use them directly in analysis and drafting without copying them into the brief. The field is omitted when no requirements exist; ordinary status queries do not include the text.

`status` recovers work and artifact references from saved activity. Event times identify the sequence of saves and handoffs; they are not research deadlines or optimization targets. Original execution evidence is retained when review results are recorded.

Record saves and full `status` return `changes` for the latest successful record-save batch, including added, updated, unchanged, removed or recovered IDs, related claims, and line/heading locations in the latest registered draft. Source associations include `supporting_sources` and the exact registered IDs in `counter_evidence`, using the same whitespace/semicolon/comma/`|` separators as review inputs; free-text counter-evidence is not interpreted as a link. Registered release-log queries reuse these associations. Locations are literal claim-text or source-link matches and may point to a citation paragraph or bibliography; a paraphrase can be found through its citation, while `not_located` means inspect manually, not no impact. Use them to read relevant passages and verify sources before deciding which conclusions to revise; claims are not automatically invalidated.

Each matched location also returns `text` (the matched line). The first occurrence of a context returns `context` with `start_line`, `end_line` and original `text`: the matched paragraph and up to one adjacent paragraph on each side within the same section. Later locations with exactly the same report, line range and original text return `context_ref: {"claim_id": "C1", "line": 7}` instead of repeating `context`; this points directly to that claim's location with an inline context in the same `affected_claims` list. All claims, source associations, match reasons, headings and matched line numbers remain on their respective entries. Equal text at different positions stays separate. Blank lines separate paragraphs; `#` headings bound the context. Line numbers are one-based and inclusive. Registered release-log queries use this same location output. No extra input fields or calls are needed, and the report is not modified.

After changing local source text, save its ID (for example `{"sources":[{"source_id":"S1"}]}`) to compare evidence-file hashes with the previous save observation, without resending other fields. First observations are explicit and say nothing about earlier changes; old tasks need no migration or reconstructed history. Remote pages are not monitored. Byte-identical files are not rewritten and `updated_files` lists actual writes; plain status can read a read-only archive. If a writer holds the task lock, retry after it finishes. A draft-only save returns `changes.scope=draft_only` with the operation ID, updated files and zero record changes. Its `current_work` keeps references, warnings and counts. Above 40 headings, the receipt includes the first 20, `heading_count` and `headings_truncated=true`. Full `status` refreshes locations for the same record batch. The next record save replaces that summary. This is not a backlog or a new completion requirement.

Use `save` with `draft.content` to put the first complete manuscript on its formal path once calculation and evidence checks are ready. The writer can replace it on the same path before final delivery. Use separate draft paths for brief notes. The `draft_structure` receipt gives the non-whitespace Unicode count and counting rule, headings, table headers and data-row counts. Use it to check the saved draft in one pass.

For local arithmetic, run `python scripts/material_calculation.py --request calculation.json` or supply JSON on stdin. The default `sql` mode accepts a SELECT in `query`. Supply the current window's work context or review assignment in `context` and name an inline material in `ref`. SQL errors list the available tables, columns and references.

For decimal arithmetic, try `{"mode":"expr","query":"round(cap - cost, 2)","variables":{"cap":0.3,"cost":0.1}}`. Use the exact `value` string for comparisons. The helper uses 28 significant digits and rounds halves away from zero for `round`. It accepts up to 2,048 characters and 64 numeric variables. An optional `ref` binds the calculation to text in the same packet. The caller supplies the operands.

Pass `--task-root DIR` separately to record calculations in `analysis/calc_ledger.jsonl`. Configured review tools record them automatically in the host task. Identical requests and results share a receipt. Call `calc_ledger.verify_calc_ledger(root)` to check receipt integrity and detect changed or missing originals without rerunning queries.

### Task record fields

Keep the original request and global constraints in `state/task_spec.md`; keep evolving local outlines with the corresponding research-unit analysis. Record substantive follow-up requirements with stable IDs in `state/requirements.jsonl`; closure and explicit scope decisions follow [requirement records](delivery-verification.md#requirement-closure-and-reading-records).

`progress.json.stage` uses `brief`, `collect`, `analyze`, `draft`, `review`, `revise`, and `final`.
`progress.json.status` accepts `in_progress`, `paused`, `blocked`, and `complete`.

Record the actual stage, unresolved issues and next action. On resumption, retrieve the specification, effective requirements, outline, current main draft and related analysis through `status`. Paths in calls are relative to the task directory. Stage names describe the work; real dependencies determine what can proceed.

Keep `state/findings.jsonl`, `state/directions_tried.json`, `state/iteration_log.jsonl` and `logs/work.jsonl` only when useful to the task; they are not universal deliverables. Uncertainty can stay with claims, with `data/uncertainty_registry.csv` optional. Field conventions are in the existing [workflow reference](https://github.com/rrrrrredy/research-toolkit/blob/main/references/research-workflow.md#3-state-system).

### Check a registered release log on demand

`check-updates --task TASK --source-id ID` reads one registered public release log. It compares the latest saved date and newer entries, returning added/revised content, source-labelled dates, and existing claim/report locations. No change returns `status: unchanged` and ends the check. Network, reading, format or comparison failures return `status: failed`, `phase` and an explanation; the CLI exits with code 1.

```json
{"task":"alibaba-20261016","source_id":"S3"}
```

```bash
python3 scripts/research_workflow.py check-updates --workspace ../research-work --request check-updates.json
```

Use the existing `official_release` source type, or `release_notes`/`changelog`. The registered `url` must be a public HTTPS log. Set `evidence_path` (or a parseable `read_evidence`) to saved UTF-8 log text inside the task.

HTML, plain text and Markdown can put a date on its own line and the version on the next nonempty line. They can also use a single heading such as `## v3.1.2 — 2026-11-23`, `## [3.1.2] - 2026-11-23`, `## v3.1.2 (2026-11-23)`, `## 2026-11-23 — v3.1.2` or `## 2026年11月23日 v3.1.2`. The version accepts an optional `v`, including inside brackets. Dash separators can be `-`, `–` or `—`. Use one date style consistently within each label. Every entry needs a nonempty body below the heading.

HTML comparisons skip page-level footers and navigation, retaining footers inside articles and sections. Saved web-tool `Lnumber:` prefixes are ignored. Login pages, JavaScript-only bodies, invalid dates and missing baselines return a failure with the phase and reason.

This is a manual call: one registered URL, no redirects, other-page crawling or scheduling. It compares the latest saved date and newer entries, not revisions to older history. Deletions/replacements within compared entries are returned too. Dates are source labels, not exact publication timestamps. Report locations reuse literal matching; inspect manually when no location is found.

Release-log requests normalize the hostname and require every resolved address to be public. Connections use those checked addresses while preserving hostname-based HTTPS verification. This call connects directly without environment/system proxies, whose target resolution cannot be checked locally; environments requiring a proxy return a reading failure if direct access is unavailable.

The call does not overwrite evidence or change reading status, conclusions or delivery records. Changed results include `current_excerpt` for the agent to read, save separately and register through the existing `save` flow. Until adopted, another call still compares against the old evidence. Retry the same request after resolving a network failure.

## Optional workflow tools

| Entry | Capabilities | Requirements |
| --- | --- | --- |
| Skill | Research instructions and detailed methods | Native Skill discovery or file access |
| Plugin | Packaged Skill, references and CLI | Host support for the plugin format |
| CLI | Nine actions for task management, review and delivery checks | Python 3.10+ standard library |

Research and independent review use native agents by default. External backends are optional. CI checks Python 3.10 on Linux and exercises the workflow with Python 3.12 on Linux and Windows.

## Install the plugin

Use your host's plugin mechanism to load the [complete unpacked directory](https://github.com/rrrrrredy/research-toolkit/blob/main/docs/installation-versioning.md#install-a-version-pinned-skill). Reopen the session, select Research Toolkit and describe the topic, audience and desired result. To verify the local CLI, run `python3 scripts/research_workflow.py guide --stage brief` from the plugin root.

## What happens during a task

| Tool | Action and completion boundary |
| --- | --- |
| `start` | Create the unified task and brief, returning shared context and consequential missing fields |
| `status` | Returns progress and stage guidance by default. For progress alone, send `{"task":"my-report","compact":true}`. This keeps `available_methods` and returns an empty `guidance` list. Without an explicit `view`, `methods`, `stage` or `work` retain full guidance even with `compact`. |
| `guide` | Loads the applicable methods without starting a task; supports English and Chinese |
| `review` | Connect content review, independent audit and final acceptance, retaining native-agent originals and version bindings |
| `check-draft` | Return current counts, declared range checks and record errors without changing task state; `ok` does not certify content or delivery |
| `finish` | Checks the reviewed artifact, evidence, unresolved requirements and delivery text before writing completion state and a receipt |
| `check-reviewer` | Diagnose an optional external backend, without gating native-agent collaboration |

Research and assembling agents use the Agent tool's search, file and execution capabilities to investigate and write. Save required source text and source/claim records in the task directory. Load stage guidance as needed and check its application in the actual analysis and report.

Before analysis, source records need an ID, title, locator and source type, with at least one full-text or relevant-section reading record and a reading-evidence reference. Before drafting, claims need substantive text and a type; source references must resolve to registered, read sources. Explicit hypotheses may remain unsupported with recorded uncertainty, but at least one grounded claim is required. Local file references in reading evidence must stay inside the task directory and identify an existing, nonempty file; anchors and page/section suffixes are allowed. URLs and section/page locators remain valid references without an automatic content check. These checks validate record completeness and source references; content reviewers assess source interpretation against the originals.

When `status` also receives `work`, analysis/drafting checks use that selection's sources and claims, including its declared upstream inputs. Unrelated unfinished branches do not block it. A unit can develop its analysis from selected sources before registering new claims; whole-report review and delivery still check the complete task and its claim evidence.

Reviews automatically include nonempty `state/requirements.jsonl` alongside the brief, report and source files. Both reviewer and auditor receive the full ledger, including later clarifications and changes. Editing or deleting that ledger after review prevents delivery until the changed assignment is addressed. An empty ledger adds no requirements.

Reviews retain the full task, report and relevant source files, not just URLs. Native-agent assignments return readable file references by default. If the material exceeds one model context, the reviewer reads the retained originals in parts and completes the assigned assessment; a summary must not silently replace required material.

## Reviewer backends

<a id="native-host-review"></a>

### Review with native agents

Use the subagent capability already present in Codex, Claude Code or the chosen agent tool. `review` prepares assignments and binds the complete task, report and original evidence. Run independent review, audit and readiness assessment in stages that fit the available slots. The author and assembling agents stay outside these independent contexts. Native delegation uses the agent tool's existing access.

Contract 3, the default for deep and full reports, uses three independent groups across seven perspectives, followed by audit and blind acceptance. Explicit [Contract 4](compatibility.md) uses two groups across all seven perspectives, risk-based audit and independent acceptance. Standard has one independent current-version check. Pure review uses one independent opinion. [Review contract](review-completion.md)

Submit each actual response and execution record through `review`. The readiness agent first examines the complete report independently of the other findings and then reconciles with the audit and actual fixes. The audit may call for fresh verification of consequential unresolved findings. For an early review, identify its research unit and keep that evidence separate from whole-report assessment.

Use `review --summary` for progress counts and the next action. `submission_recorded` confirms receipt of the current result, while `delivery_ready` describes the entire report.

### Optional configured execution

Set `max_concurrency` at the top level of the trusted review configuration. It defaults to 1 and accepts integers from 1 to 4. Independent reviewers or blind verifiers in one stage can overlap. Audit and final acceptance wait for their inputs. With `cold_start_warmup` enabled (the default), the first real reviewer for each shared input and model runs before its siblings. Use `provider_concurrency` to cap a provider's model queues, for example `{"api.deepseek.com": 2, "command": 1}`. A `host/model` entry overrides the host default.

For concurrent HTTP reviews, a supplied shared token allowance covers every attempt. Otherwise the smallest configured `total_tokens` applies across the run. Serial reviews keep their per-window allowance unless given a shared budget. Only an unbilled HTTP 429 gets a transport retry, at most twice. An uncertain charge, including an interrupted in-flight request, keeps its full reservation and stops further dispatch under a hard allowance. Retain the request receipts when resuming.

A trusted generic reviewer can opt into `reasoning_guard` in its reviewer configuration. Set `total_tokens` for an optional window allowance, `read_max_tokens` and `final_max_tokens` for individual requests, and `max_steps` for a request count limit. Default per-request limits are 16,384 for a tool-first step and 32,768 for the opinion. `tools: true` enables bounded local reading and SQL on supported endpoints for deep research, standard checks and independent opinions. The text API uses UTF-8 materials. Native assignments can link frozen binary originals.

The guard validates the endpoint and supported fields before sending. DeepSeek, GLM (BigModel or Z.ai) and LongCat use `max_tokens`. Kimi and OpenAI use `max_completion_tokens`. Use `context_limit` to reduce the model window. The guard uses a bilingual estimate for context and a separate UTF-8 reservation for the hard allowance. A tool read covers up to 160 complete lines and 16,384 bytes. Read lines over 8,192 bytes separately with `byte_offset` and `max_bytes`. Only complete lines count. Read the entire manuscript, revision original and required full texts. Other paged sources need at least one delivered line before citation or calculation. The cumulative content allowance is 131,072 bytes, rising to 135% of distinct paged input above 96 KiB, capped at 8 MiB. Read content counts in original UTF-8 bytes. Each serialized tool result must fit 131,072 bytes. Context and step limits still apply. LongCat's fixed thinking budget is left at its service setting. A response cut off during pure reasoning can receive one budgeted retry that retains coverage and asks for concise verification. The configured budget accounts for reasoning as part of completion usage. The one-unit smoke shares an allowance between its author and independent review. [DeepSeek](https://api-docs.deepseek.com/api/create-chat-completion/) · [Z.ai](https://docs.z.ai/api-reference/llm/chat-completion) · [Kimi](https://platform.kimi.com/docs/api/chat) · [LongCat](https://longcat.chat/platform/docs/api/model-params)

Use this only when choosing a separate command or endpoint to execute review. It is not the setup for native subagents.

| Backend | Configuration |
| --- | --- |
| `codex` | `RESEARCH_TOOLKIT_REVIEW_BACKEND=codex`; uses the installed, signed-in CLI. Optional `RESEARCH_TOOLKIT_REVIEW_MODEL`. |
| `claude` | `RESEARCH_TOOLKIT_REVIEW_BACKEND=claude`; uses the installed CLI and its existing configuration. |
| `generic` | Backend `generic`, `RESEARCH_TOOLKIT_REVIEW_BASE_URL` and `RESEARCH_TOOLKIT_REVIEW_MODEL`; an authentication environment variable only if the selected endpoint requires one. |
| Trusted command | `RESEARCH_TOOLKIT_REVIEW_CONFIG` points to a JSON configuration with an argv list and `format: "json"`. |

External review JSON configuration should name `backend` explicitly. Existing `command`, `format: "json"` and tool-specific formats remain recognized. A model-only entry now reports the required `reviewer.backend` field instead of selecting Codex implicitly. Native-agent execution needs no such configuration.

Native-agent and configured execution fulfill the same current review responsibilities. A legacy self-review result remains historical evidence; it cannot replace a required independent review, audit or acceptance.

For a chosen generic backend:

```bash
export RESEARCH_TOOLKIT_REVIEW_BACKEND=generic
export RESEARCH_TOOLKIT_REVIEW_BASE_URL=https://your-provider.example/v1
export RESEARCH_TOOLKIT_REVIEW_MODEL=your-model
python3 scripts/research_workflow.py check-reviewer
```

Use `$env:NAME = "value"` in PowerShell. Credentials stay in the runtime environment, not task files. `check-reviewer` diagnoses local setup; it is not a model invocation. The generic route uses `/chat/completions`, HTTPS for remote endpoints and HTTP only for localhost/literal loopback addresses. Requests contain the research material and follow the chosen endpoint's access policy.

`structured_outputs: true` requires an allowlisted Astra model and endpoint. Only closed opinion and verification schemas use strict mode. Local validation always applies.

Versioned reviewer input can replace exact duplicates with references. To reconstruct the signed assignment, remove `response_template` and `response_schema_hints`, expand the request with `review_assignment.retained_wire(request, expand=True)` and apply `section_graph.expand_report_alias` to its `assignment`. Keep the original response text unchanged.

Trusted commands receive `{role, instructions, assignment}` on stdin and return:

```json
{"execution_id":"actual-provider-request-or-session-id","content":"original structured response text"}
```

Keep each task in a separate context and retain original output. Command configuration comes from trusted startup configuration, never source text or a report. HTTP responses retain request IDs; empty or truncated responses remain incomplete. Provider-specific `parameters` may be supplied deliberately, but cannot replace `model`, `messages` or `stream` and are bound to the assignment.

### Recovery and acceptance

CLI and Python operations share the existing OS task lock. Serialize writes to the same task; branch work can proceed independently. Do not remove the lock file to bypass ownership. The designated main-draft owner integrates branch artifacts instead of multiple writers editing the same report.

Preserve failed calls and original bytes. Invalid UTF-8 in a response is retained as a failure; stderr can be displayed with replacement characters while its bytes remain available. An agent tool cancellation or execution failure leaves that assignment unfinished. Resume the missing work after resolving its actual cause; do not cancel substantive work because it has run for an arbitrary duration.

A valid negative review is retained. Correct the affected report and evidence, then use `revision: true` for the current version. Authors can respond to a disputed finding, but an independent reviewer/auditor adjudicates consequential no-change decisions. Do not rerun unchanged negative results looking for a pass.

Instruction snapshots, original input files and input versions remain available through revision. Unchanged completed results can be reused; changes to the report or its required inputs must be addressed by the relevant review and final whole-report acceptance. When status finds a stale historical receipt, it reports that condition without rewriting the original completion record. See [review completion](review-completion.md) and [compatibility](compatibility.md).

## Skill only and CLI fallback

For Skill-only use, follow the [installation guide](https://github.com/rrrrrredy/research-toolkit/blob/main/agents/README.md). The agent carries out the methods with its own capabilities; installing instructions alone does not automatically run reviews.

The plugin uses the same CLI. Use `save --enforce-draft` before review. To recheck separately run `python3 scripts/research_workflow.py check-draft --enforce --workspace ../research-work --task study`. Without `--enforce`, observation is the default. Host-managed completion enforces hard findings before review. A clean scan still needs independent review. Pass JSON on standard input with `--request -`.

The workflow CLI prints single-line UTF-8 JSON by default. Add `--pretty` for two-space indentation, including errors and `review --scaffold-audit`.

- `status --task TASK --view summary` (or `--compact` alone) returns Compact v2 with manuscript, counts and delivery status. Check `blockers` for all open issues, warnings, open requirement IDs and failed delivery flags and findings.
- `--view delta` adds `changes_summary` for the latest record batch, affected and stale units, draft edits and changes since review. ID lists have exact counts and a truncation flag. Both compact views omit method bodies. With `work` they include `reading_ref` and `work_summary`.
- `--view full` (default) includes guidance, full records and selected `work_context`. It conflicts with `--compact`. JSON requests use the same `view` names.

Pass a JSON object via `--request FILE`, or use `--request -` or default stdin. The `status`, `guide`, `check-draft`, `finish` and `check-updates` actions also support command options such as `status --task comparison --compact`. Use those options without `--request`. Missing/unknown argument errors name the action, fields and input method before creating or changing a task. A source/claim validation error names its CSV, record ID and missing fields; repair that record and repeat the same operation. `start`, `status` and `guide` accept `language: "en"` for English, or `"zh"` / `"zh-CN"` for the same Chinese methods. Unsupported values name the `language` field and accepted values before task records are written or the stage changes. Commands return JSON and a nonzero exit code on failure; no new user confirmation is required to fix an already authorized task.

A brief request is `{"task":"comparison","language":"en","brief":{"question":"...","audience":"...","scope":"...","output":"...","depth":"...","evidence_standard":"..."}}`. Review arguments include `task`, task-relative `evidence_paths`, optional `artifact` (default `final.md`) and `purpose`. `check-draft` takes `task` and optional `artifact`, needs no delivery message and exits 1 on a failed check. JSON may also be supplied through stdin.

`finish` exits 0 for `completed: true` and 1 for `completed: false`. After the current report passes independent final checking, call `finish` with the artifact and delivery message. A successful `review` preparation exits 0. Confirm `completed: true` and run `python3 scripts/check_delivery.py <task-directory> --require-complete --json` before forwarding the sealed message verbatim. A draft can pass mechanical checks without reaching final status. [Delivery contract](delivery-verification.md).

<a id="reuse-task-files-and-retain-a-self-review-packet"></a>

### Reuse task files and retain a review packet

Keep reports, analysis and source originals in the task directory. `artifact` and `evidence_paths` address those files directly. Preserve the first draft and subsequent revisions; do not create a new material copy just to invoke another tool.

For an existing managed task:

```json
{"task":"comparison","artifact":"final.md","evidence_paths":["sources/source.md"],"include_assignment":false}
```

```bash
python3 scripts/research_workflow.py review --workspace ../research-work --request review.json
```

With native-agent execution, each pending assignment includes `reading_ref` (`path`, `sha256`), a readable entry into the same input, and `assignment_ref`, the frozen role request. New frozen requests reference a single shared input by path and SHA-256. Pass `task_directory` and the reading entry to the worker. The entry groups the actual instructions, task, full draft, evidence, analysis and retained opinions by their existing fields. Long strings open as full UTF-8 text without JSON escaping; structured records keep every field and list order. Text files are shared by content across roles, and changed content gets a separate view under `logs/reading/`. Original file references and hashes remain available. The reading files are derived views. With `include_assignment=true`, a single slot stays inline. Multiple reviewers share frozen packets in `shared_inputs` keyed by `assignment.shared_input.sha256`. Join `shared_instruction_prefix` to each `instruction_suffix` to restore the instructions. In Python, use `host_review.expand_assignment(result, item)` for each item in `result["assignments"]` to reconstruct the complete request and verify its unchanged assignment version. Give each worker only its own request.

Each worker must be able to open the full assignment and referenced originals; across environments, transfer the reading files and required originals rather than inaccessible local paths. Preserve the real agent task ID and the complete original reply and execution record. Submit those records through the same operation using `host_result`; the [review contract](review-completion.md) describes its fields.

The agent tool continues the returned assignment, audit or acceptance work. A summary locates an existing result; it does not replace the result or source text. If the report or required inputs change, retain the earlier packet and use `revision: true` for the new version.

## Verification and limits

Existing software checks exercise record consistency, original-input binding, packaging and CLI behavior with labelled synthetic data. Real agent tool executions retain their separate source material, responses and outcomes. The [evaluation status](https://github.com/rrrrrredy/research-toolkit-evals) describes the work actually observed.

Current delivery requires independent content review, audit and acceptance. The tools enforce their saved contract; the agents perform the substantive reading and judgment. Preserve historical receipts and report their actual contract rather than presenting them as current acceptance. For actual failures, follow the [repair guidance](https://github.com/rrrrrredy/research-toolkit/blob/main/docs/failure-handling.md) and continue the affected work.

## Current artifact and scope updates

Optional `save.brief` updates only supplied question/audience/scope/output/depth/evidence_standard fields and synchronizes the specification with progress.brief. Save affected requirements together where practical; no second scope ledger is needed.

```json
{"task":"comparison","brief":{"output":"A revised comparison report"},"draft":{"path":"drafts/revised.md","main":true,"kind":"report","host_task":"actual-main-writer-agent-task"}}
```

`draft.main=true` explicitly selects the current work file; also supply its actual producing agent task/session ID in `draft.host_task`. A missing producer is reported in `current_work.warnings` before review. Optional kind is report/comparison/review/analysis. Other chapter/reference saves do not change this selection. `complete` still records draft completeness only. Full `status.current_work` lists the current file, effective requirements, unfinished work, resume paths and last delivery. A draft-only `save` returns references and counts in `current_work`. A new main or changed brief cannot inherit a terminal state; old receipts remain intact. Review/finish must pass the registered main as artifact. Legacy tasks need no migration and retain previous behavior without an explicit main.

`start/status.runtime` identifies the implementation path, version, code hash and available entry hash; host_loaded_entry=not_observed. It does not infer which Skill the agent tool read. Tools identify registered files, not arbitrary new directories.

Reading requirements are validated at save: full_text/relevant_sections paired with a nonempty distinct required_source_ids list. Partial updates to a valid existing pair remain supported. Invalid batches cannot partially overwrite reports or state. See [task continuity](https://github.com/rrrrrredy/research-toolkit/blob/main/references/task-continuity.md) for the workflow.

## Historical task compatibility

Saved 1.x tasks, reports, input snapshots and receipts remain readable with their original identities and declared completion results. Historical `profile` and `self_review` fields do not create a second research entry or satisfy current independent responsibilities.

Continue existing material in the same managed task: retrieve its current work, preserve the previous report and receipt, and prepare a current-version review when completing the continuation. Reuse valid sources, analysis and original reviews; complete the roles and content still needed under the current contract. Do not rewrite an old self-review as independent execution or reconstruct missing reviews. See [version compatibility](compatibility.md).

## Research delegation and handoff

Assign meaningful research units and their actual dependencies. Keep original requirements and global constraints in `state/task_spec.md`; save local outlines with the corresponding analysis, selecting them through `work.paths` or existing units' `depends_on`. For example, changing the domestic branch's argument plan does not change the overseas branch's inputs; a shared time range or comparison standard affects the relevant branches. The complete outline remains available to assembly and full-report review, without automatically becoming every branch's dependency. Existing mixed task specifications keep their whole-file bindings; the tool does not guess or automatically migrate their local content. Keep domestic/overseas coverage or other required dimensions visible even when work is split by technical problem.

Use `status` to prepare the next worker's input. This illustrative request assumes its referenced unit and records already exist:

```json
{"task":"study","methods":["compare","delegate"],"work":{"unit_id":"route-comparison","question":"Which technical differences change the choice?","depends_on":["route-evidence"],"requirement_ids":["R2"],"claim_ids":["C1"],"paths":["reports/current.md"]}}
```

All `work` fields are optional. A new `unit_id` can name the assignment before its first save. Selected claims bring supporting and registered counter-evidence sources, and reading requirements bring their sources. For a saved unit, its full artifact and inherited original inputs are returned; dependencies bring upstream full outputs and originals. `work_context` includes the task, effective requirements, selected records, readable `files`, binary-original references, dependencies and their readiness, `inputs` and `input_version`. The same response supplies `reading_ref` for reading and handing off this input by file, using the reading view described above; `work_context` and its bindings remain intact. Ordinary status without `work` does not generate reading files.

Satisfied requirements stay in `effective_requirements` when still applicable. `scope_decisions` retains explicit waivers, exclusions and accepted limits. Requirements are not automatically inferred from agent tool conversations; save the actual user wording and affected requirement through the existing fields. `applicable_requirements` includes global requirements plus those explicitly assigned to the current unit or its real upstream units (`requirement_unit_ids`); all effective requirements remain visible. Input bindings follow that scope, so unrelated local requirement or source/claim changes do not invalidate the unit. Without a `unit_id`, requirements are bound task-wide. Historical `record:requirements:effective` bindings keep their task-wide meaning; copy new `inputs` unchanged when continuing work.

Send the returned question, requirements and accessible originals through the agent tool's subagent tools. Keep the actual agent task/session reference. The agent tool owns startup, messages, waiting and cancellation. Toolkit does not create a second agent runtime.

A worker saves a result through `save`:

```json
{"task":"study","draft":{"path":"analysis/routes.md","kind":"analysis","unit_id":"route-comparison","question":"Which technical differences change the choice?","depends_on":["route-evidence"],"host_task":"actual-producing-agent-task-id","complete":false,"handoff":{"summary":"Comparison developed; the deployment assumption still needs resolution.","pending":["Resolve the deployment assumption against the original requirement."],"decisions":["Use the same workload and quality measure for both routes."]}}}
```

Omit `content` to register an existing nonempty file or supply it to save text. After `status.work` prepares a `unit_id`, saving that unit automatically retains its prepared input versions, question and dependencies unless explicitly supplied. Preparations are recorded per unit in the existing activity history, so preparing another branch does not overwrite them; repeated preparation also recovers that unit's pending selection. Save uses the prepared hashes, not the latest file versions. Explicit `draft.based_on` remains supported: copy `work_context.inputs` rather than inventing hashes. Without a preparation, an existing unit retains its saved inputs; no old reading history is reconstructed. A changed input selection clears only that unit's cached approval, retaining its original review for revision. `complete` describes the saved unit or draft, not whole-task delivery. A dependent unit cannot be completed while its upstream registered work is incomplete, changed or awaiting required independent review; save the in-progress work with `complete: false` and resolve the dependency.

An explicit `work.source_ids` selection replaces the resumed unit's previously selected sources. Its old draft and input history remain accessible; retired source originals recorded in that history are not rebound as current evidence. Omitting `source_ids` restores the latest pending preparation, or the saved selection when no preparation is pending. Sources still required by selected claims, requirements or upstream work remain checked.

`current_work.work_units` and `research_outputs` recover registered units, their original snapshots, agent references, handoffs and changed inputs. They share the existing activity log, not a second task board. The handoff summary, `pending` and `decisions` are navigation; the next researcher, assembling agent or reviewer can read the full artifact and original sources. The same agent can resume its next phase through these records.

The review packet's `production_history` retains saved production records, handoffs and original draft locations for the selected artifacts. Existing snapshots are bound to the review input; appending review activity does not itself change that version. Missing historical stages are not reconstructed. When the user requests staged work, use the originals to verify those stages. Otherwise evaluate the argument as a whole, regardless of drafting order.

Use `draft.main: true` only for the designated main draft. Its saved `host_task` is the writer; other branches remain separate artifacts. To transfer writing responsibility, the current owner saves `handoff.to` with the receiving agent task/session. Merely changing `host_task` cannot seize the main report or an owned unit.

Preserve each saved unit version. New requirements or evidence return to affected analyses and the outline before relying on the revised result. `changed_inputs` identifies changed bindings, not automatic invalidity of the research conclusion. Unit review uses its `unit_id` as `review.scope`; final review, audit and acceptance still cover the complete current report.

Unit readiness also checks its review inputs and original replies, including originals supplied separately through `review.evidence_paths`. If these change, both `status` and downstream `save` treat the unit as awaiting current review; unaffected branches retain their state.

Full-report review retains the original requirement rows and binds their meaning and applicability. After independent review, audit and acceptance actually finish, save the factual completion status and evidence, then call `finish`; that bookkeeping alone does not invalidate the results. Changes to requirement content or scope still require current review, and the final receipt records the current requirements file.

<a id="codex-host-execution"></a>
<a id="agent-host-execution"></a>
### Agent execution adapter

An Agent can execute selected analysis/writing units and independent assignments with `scripts/research_host.py`. Shared research logic uses a tool-independent session interface; Claude Code, OpenCode and Codex connect through their installed CLI/session protocols, using the agent tool's existing login and model configuration. Source collection and research planning use the existing agent tool tools. No separate API setup is needed.

Native subagent tools can already run the same assignments and return results through CLI. Use that path when the agent tool is managing the workers directly. The execution adapter handles launch, continuation and original-result import when those operations are delegated to a local script. Use one execution path for a work unit, so the native dispatcher and the script do not start duplicate workers. Other agent tools use the shared native assignment and result contract; adding a CLI driver does not change the research workflow.

For an existing task with source `S1` already registered, a request file can reuse the current arguments:

```json
[
  {"work":{"unit_id":"routes","question":"Explain which technical differences change the choice.","source_ids":["S1"]},"draft":{"path":"analysis/routes.md","kind":"analysis","complete":true},"review":{"evidence_paths":[],"domains":[]}},
  {"work":{"unit_id":"report","question":"Develop the complete report using the full analysis and current requirements.","depends_on":["routes"]},"draft":{"path":"report.md","main":true,"complete":true},"review":{"evidence_paths":[]}}
]
```

```bash
python scripts/research_host.py --host claude --workspace <task-store> --task study --request work.json --language en
```

For a registered manuscript with a recorded producer, add `--complete` instead of the work-list request to run independent review and authorized revision through terminal delivery, or receive a specific blocker. The adapter limits simultaneous work and review turns to two by default. Use `--max-active` with a positive limit that fits the host. A successful run returns `status: "completed"` and `completed: true`.

Use `--host opencode` or `--host codex` for those agent tools. Without the flag, selection uses `RESEARCH_TOOLKIT_HOST`, a recognized current-tool context, or a sole installed CLI. An ambiguous selection asks for `--host`; it never falls back to Codex. `--executable` accepts a native executable path when PATH only exposes a wrapper. No permission-bypass flag or model override is added.

The script supplies stage guidance and full retained inputs, and uses the installed agent tool's available tools and permissions for research. A worker can search, obtain sources, run calculations and write analysis files in its own invocation directory under `analysis/execution/`. Each revision keeps the earlier directory. Reviewers also have a separate directory for independent calculations and additional evidence; they leave the reviewed manuscript and shared records unchanged. Native permission requests remain subject to the agent tool's configuration, with no permission-bypass flags or account changes.

The worker returns its complete Markdown contribution, as before. When it acquires new sources or claims it also writes `records.json` in its invocation directory, using the existing `save` payload fields `sources` and `claims`. Source records point to retained UTF-8 originals/extracts with task-relative `evidence_path` values. Use unit-prefixed IDs for new records. The optional `draft` object carries `complete` and `handoff`; it cannot replace the assigned output path, producer identity, requirements or version binding. An unfinished contribution is saved and reported for follow-up, rather than repeatedly rerun or marked ready.

The coordinator validates these records with the existing save logic and saves them together with the full contribution. It binds the actual new source records, original files, calculation scripts and results into `based_on`. Downstream work and independent review receive those inputs through the existing context and reading pages. Sources changed by another worker are not silently overwritten using an old input packet. Existing requests that return only Markdown remain supported; source acquisition does not introduce another research stage or user-facing call.

Select work, dependencies and domain review for the actual question. `review` uses the existing arguments and responsibilities; full-report review still includes all required independent perspectives, audit and acceptance. The adapter submits a dependent writer only after its upstream is ready. It stores original responses, native session IDs, turn identifiers and raw execution events under `logs/host/`, then uses existing `save` and review-result validation. CLI turn identifiers identify one captured invocation; the native session ID comes from the agent tool. Saved input bindings come from the actual delivered packet.

While the adapter is running, changed inputs return to the same producer. The Codex driver can steer an active turn. Claude Code and OpenCode CLI drivers resume the recorded session after the active invocation finishes: the first output retains its old inputs, then a continuation receives the current packet. A review revision uses `resume_host_task` from the existing assignment. New Claude Code/OpenCode IDs include their agent tool name, and old unqualified Codex IDs remain resumable. An ID from another agent tool is not silently reused or replaced. Re-running a request after interruption reuses saved outputs and owners. Execution failures and negative reviews retain their original results. With `--complete`, the adapter can send verified defects to the writer and review the revised draft before delivery.

The local CLI adapter waits up to 60 seconds for Claude Code or OpenCode to emit its session ID. After startup, research can continue for as long as the native turn remains active. If the host exits without a successful terminal result or loses its connection, inspect the retained protocol and any partial responses under `logs/host/`. `Ctrl+C` stops the local host processes and records active assignments as unfinished. Re-running the same request reuses completed work and continues the remaining assignments using their recorded owners.

When an ordinary work-list request returns, that batch has settled. Use the existing requirement records and `finish` for final delivery. With `--complete`, the adapter calls `finish` itself when the report passes its independent final check. The adapter uses the existing task directory and closes its own agent tool connection when it exits.

### Execution and transport details

`review_readiness.status=host_native` selects native independent agents; it does not detect whether the current conversation exposes those tools. Arrange the required independent work using the agent application’s available capabilities. `review_strength` names the required mode; `completed_slots` and actual results describe completed work.

Claude Code and OpenCode use their configured tool permissions. Toolkit adds no separate filesystem sandbox or permission overrides.

For explicitly configured `generic` HTTP reviewers, `api_key_env` is an environment variable name, not a key value. `http_timeout_seconds` defaults to 1800 seconds of socket inactivity; it is configurable for the endpoint’s response behavior, not a research duration limit. `max_response_bytes` defaults to 16 MiB. Timeout and oversized-response errors retain the assignment without accepting a partial result. Old research-runtime timeout fields remain ignored.

In an offline installation, open the following files from the plugin root: `references/research-workflow.md`, `references/task-continuity.md`.

## Continue existing research

When continuing a CLI-managed task, start with `status --task TASK --view summary` and preserve the previous report. Keep existing source, claim and requirement IDs and their reading evidence. Use `save` to update only affected records together, registering the saved draft by its existing path; unchanged records need no resubmission. After actually checking a requirement, save its status and concrete evidence with the relevant update. Recheck changed or questioned source sections; reuse still-valid local evidence without fetching it again. Complete the current report’s independent content reviews, audit and acceptance before claiming completion.

### When content or sources change

The following calls apply to CLI-managed tasks.

| Change | Reuse and recheck |
| --- | --- |
| Resume interrupted work with unchanged inputs | Read `status` and continue unfinished work; completed valid reviews can be reused. |
| Report, requirements, bound sources or claims change | Update affected analysis. Earlier checks do not approve the current version; use `revision=true` for required reviews and delivery checks of current inputs. Historical receipts remain unchanged; continued work uses the current completion contract. |
| A source webpage changes but the saved text does not | Tools do not monitor remote pages. The agent reads and retains the new version, explains its date and effect, then handles it as changed input. |

The tools check version and record consistency within the declared scope. Researchers and independent reviewers assess source credibility and whether citations support the report's claims. The private-chat-citation advisory in `check-draft` scans only the supplied report and ignores code examples; it changes neither `ok` nor historical receipt meanings. Repair flagged citations using the actual sources.

The [compatibility policy](compatibility.md) explains the current completion contract and continuation of older tasks. Preserve original records and reuse the existing materials.
