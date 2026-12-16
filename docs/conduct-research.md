# Start research with the complete methods

[Research Toolkit](https://github.com/rrrrrredy/research-toolkit/blob/main/README.md)

## Start from a topic

Give the agent a direction. Scout primary sources and counterevidence before dividing the work. Choose `deep` for a topic or new evidence, `standard` to write or revise from fixed materials, or `review_only` to obtain an independent opinion on a read-only manuscript.

From the toolkit directory, choose one shell. Replace the topic and choose a fresh task name. Keep the workspace outside the toolkit.

POSIX

```sh
printf '%s\n' '{"task":"study","language":"en","route":"deep","brief":{"question":"Replace with your topic"}}' | python3 scripts/research_workflow.py start --workspace ../research-work --request -
```

Windows PowerShell

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
'{"task":"study","language":"en","route":"deep","brief":{"question":"Replace with your topic"}}' | python -X utf8 scripts/research_workflow.py start --workspace ../research-work --request -
```

Check `ready_for_collection`. With only a topic, use context to fill in the audience, purpose, scope, output, depth and evidence standard before formal collection.

[Start request template](../examples/full/start.en.json) · [中文模板](../examples/full/start.zh.json). Adapt the fields to the question before use.

## Choose an entry

Choose the [entry](https://github.com/rrrrrredy/research-toolkit/blob/main/README.md#usage) your agent tool supports:

- **Skill:** supply the repository or install the Skill; use the agent tool's research and subagent capabilities. No fixed CSV/JSONL records are required.
- **Plugin:** install the [package](usage-modes.md#install-the-plugin), reopen the session and select Toolkit. The package includes the Skill and CLI.
- **CLI:** use Python 3.10+ and `scripts/research_workflow.py` with the standard library.

Codex, Claude Code and other capable agent tools run their own research and review agents. No separate API setup is needed for these native tasks. The same model can serve different independent contexts. [Agent tool setup](https://github.com/rrrrrredy/research-toolkit/blob/main/agents/README.md) explains installation; [review completion](review-completion.md) explains native assignments and retained responses.

### Research from scratch

This sequence describes the default Contract 3. With explicit [Contract 4](compatibility.md), two groups cover the same seven perspectives, audit depends on risk and independent acceptance remains mandatory.

Before `review`, run `check-draft --enforce` on the saved report. Fix hard mechanical errors and check again. A passing preflight cannot replace independent content review.

| Work | What the agents do | With CLI task management |
| --- | --- | --- |
| Understand and outline | Retain the user's original questions and constraints; establish an outline and meaningful research units with real dependencies. Assign researchers, a main-draft owner and independent review responsibilities. | `start` creates a task; `status` recovers existing work, effective requirements and the current outline. |
| Investigate and analyze | Research agents read originals, compare, calculate and explain their assigned questions. The lead continues synthesis and resolves cross-unit questions. | `status.work` supplies relevant records and original material; `save` retains sources, claims and substantial analysis. |
| Develop and hand off | Complete an analysis or argument unit, including its support, conditions and unresolved questions. Independent review examines important premises before dependent work relies on them. | Save the result and its actual agent reference, input bindings and handoff; read the original result when integrating it. |
| Compose the report | One writer reads the analyses and originals, resolves conflicts, and drafts in one pass or in parts. | Register the main artifact. `status` shows dependencies and changed inputs. |
| Review the whole report | Three independent groups cover the seven perspectives. Add specialist review where needed. Each group reads the complete current report and necessary originals. See the [review contract](review-completion.md#conduct-the-independent-work). | `review` prepares the agent tool assignments and retains each actual response and input version. |
| Audit and revise | A separate auditor checks review validity, decisive claims and consequential decisions, and samples passed content from the full report. Authors repair necessary defects; affected work is re-examined. | Use the same `review` operation for the auditor's original result; preserve earlier negative results and revisions. |
| Check and deliver | For the first final check, a separate Agent reads the current whole report, effective requirements and necessary originals before seeing earlier verdicts. It then checks the audit and actual corrections. Deliver the report once the final check passes. | `finish` verifies and records delivery of the current version. |

Skill-only work follows the middle column using the agent tool's files, conversation and source material; it has the same independent content responsibilities without reproducing the tools' record formats.

## Deliver the complete work

Return the requested report with usable citations and, for revisions, a short change note. Keep raw research, review and execution records available for continuation; they need not occupy the reader-facing article. The report should contain the analysis, comparisons and conditions the task requires.

Tool-managed work uses `finish` after independent acceptance of the current version. It writes the delivery receipt; agents do not prepare a duplicate receipt by hand.

### Revise or update a report

1. Supply the current report, relevant sources and change request. For an update, supply new material or authorize research and specify the cutoff.
2. Read the current requirements, report and affected sources. Preserve still-valid explanations and change the claims, conditions or recommendations affected by the new evidence.
3. Retain the original and hand revised analysis to the main-draft owner. Complete current-version content review, independent audit and final acceptance, then deliver the complete report and a short change note.

After interruption, run `status --view summary` on the same task. See [continuation](usage-modes.md#continue-existing-research) and [compatibility](compatibility.md).
