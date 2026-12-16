# Research a new topic

[English](quickstart.md) · [简体中文](quickstart.zh-CN.md)

Give the agent a direction. Scout primary sources and counterevidence before dividing the work. Choose `deep` for a topic or new evidence, `standard` to write or revise from fixed materials, or `review_only` to obtain an independent opinion on a read-only manuscript.

## Choose one installation

[Codex CLI](../agents/codex.md) and [Claude Code](../agents/claude-code.md) can install a marketplace plugin. Both CLIs passed a local install, repeat install and removal test. For [Antigravity](../agents/antigravity.md), use the complete release ZIP. We checked its layout and local commands only. If you enable a plugin, skip the project Skill steps.

## Install the Skill

1. Download the plugin ZIP and `SHA256SUMS` from the [latest release](https://github.com/rrrrrredy/research-toolkit/releases/latest). [Verify the checksum and unpack the ZIP](installation-versioning.md#install-a-version-pinned-skill).
2. Place the unpacked `research-toolkit` folder in your agent's skill directory below. Open it and check that it directly contains `SKILL.md` and `references/`. For an existing installation, follow the [update instructions](installation-versioning.md) to preserve local changes.
3. Reopen the agent in the project and confirm it can load the Skill.

| Agent | Project installation path | How to confirm installation |
| --- | --- | --- |
| [Codex CLI / IDE](https://github.com/rrrrrredy/research-toolkit/blob/main/agents/codex.md) | `.agents/skills/research-toolkit/` | Search the skill picker for `research-toolkit`. Codex may display `research-toolkit:research-toolkit`; the project entry points to this folder’s `SKILL.md`. |
| [Claude Code](https://github.com/rrrrrredy/research-toolkit/blob/main/agents/claude-code.md) | `.claude/skills/research-toolkit/` | Invoke `/research-toolkit` in the project session to load the Skill. |
| [OpenCode](https://github.com/rrrrrredy/research-toolkit/blob/main/agents/opencode.md) | `.opencode/skills/research-toolkit/` | With skill access allowed, ask the agent to load `research-toolkit`. It can read the instructions in this directory. |
| [Other agents](https://github.com/rrrrrredy/research-toolkit/blob/main/agents/README.md#choose-your-tool) | Use the path or file entry specified for your client. | The host can load the native Skill. File-only clients can read the supplied `SKILL.md` and references. |

## Check the local CLI (optional)

From the unpacked directory run `python scripts/research_workflow.py --help`. Its help lists `start`, `status` and `finish`; on macOS or Linux the interpreter may be `python3`.

Local commands need only the Python 3.10+ standard library.

## Create the local task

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

[Nine actions](usage-modes.md#nine-cli-actions) · [Research workflow](conduct-research.md)
