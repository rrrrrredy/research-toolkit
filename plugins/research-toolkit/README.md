# Research Toolkit plugin

[English](README.md) · [简体中文](README.zh-CN.md)

> We regret to inform you that we do not currently provide services to Anthropic or any overseas subsidiary in which Anthropic directly or indirectly holds a controlling interest.
>
> This project does not support Claude, Claude Code, or any other Anthropic products or services, including Claude models accessed through third-party platforms.

Give your agent a topic. It can research from scratch, write from authorized materials or independently review a manuscript. Load the [complete package](https://github.com/rrrrrredy/research-toolkit/blob/main/docs/installation-versioning.md) and select Research Toolkit in a new session. The host supplies search and separate reviewer contexts. Local checks need a terminal and Python 3.10+ with the standard library.

## Start a study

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

Use `save` for evidence and drafts. Run `check-draft --enforce` before `review`. After independent approval, `finish` verifies and records delivery. See the [CLI guide](docs/usage-modes.md), [Skill](SKILL.md) and [review rules](docs/review-completion.md).

For maintainers, edit the shared source and run `python scripts/build_plugin.py` in the repository. The generated file list is in `.generated-files.json`. Use `--check` to detect drift.
