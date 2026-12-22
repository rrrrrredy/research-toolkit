# Use with your agent

[English](README.md) | [简体中文](README.zh-CN.md)

> We regret to inform you that we do not currently provide services to Anthropic or any overseas subsidiary in which Anthropic directly or indirectly holds a controlling interest.
>
> This project does not support Claude, Claude Code, or any other Anthropic products or services, including Claude models accessed through third-party platforms.

<a id="use-without-installation"></a>

## Read the methods directly

Give your agent [SKILL.md](../SKILL.md) and the relevant files in `references/`, or let it read the repository. Follow the [quick start](../README.md#usage) or ask for an independent opinion on a draft. [Research and revision examples](../docs/conduct-research.md)

<a id="chat-only-use"></a>

## Native collaboration and chat-only use

Paste text or upload attachments if the tool cannot open files. Search, file access and independent contexts depend on the host. If an independent check is unavailable, identify the missing work and preserve the draft and findings.

<!-- current-review -->By default, Contract 3 assigns three independent non-author groups to review seven content perspectives in deep research and the full workflow.<!-- /current-review -->

## Install for repeated use

Choose one installation per host. Install the [Codex](codex.md) plugin from its marketplace. We tested the Codex CLI with a local checkout. [Antigravity](antigravity.md) uses the complete ZIP. We verified its layout and local commands only. Other clients can use the project Skill, files or CLI below.

Use the [compact release](../docs/installation-versioning.md#install-a-version-pinned-skill) or current source. Local Skill clients share these steps. The client guides give the installation path and activation instructions.

1. Put the extracted `research-toolkit` directory at the location in the guide. Developers can clone directly to that location. For an existing installation, [check the version and preserve local changes](../docs/installation-versioning.md).
2. Reopen the project and select the Skill. Confirm the path the agent actually loaded and that it can read `SKILL.md` and a file in `references/`. If discovery fails, check for an extra directory level, disabled skills or missing permissions.
3. Follow the [quick start](../README.md#usage). Keep task files separate from the installation.

## Choose your tool

<!-- hosts:start -->
| Client | First-task route | Guide |
| --- | --- | --- |
| Cursor | Native project Skill | [Install and start](cursor.md) |
| Codex CLI / IDE | Marketplace plugin or project Skill | [Install and start](codex.md) |
| OpenCode | Native project Skill, with skill permission enabled | [Install and start](opencode.md) |
| Kimi Code CLI | Native project Skill | [Install and start](kimi-code.md) |
| Antigravity | Plugin ZIP or project Skill | [Install and start](antigravity.md) |
| GitHub Copilot in VS Code | Native project Skill in Agent chat | [Install and start](copilot.md) |
| Gemini CLI | Native project Skill | [Install and start](gemini-cli.md) |
| ZCode | Native user Skill | [Install and start](zcode.md) |
| QwenWork (千问办公) | Repository-link installation | [Install and start](qwenwork.md) |
| WorkBuddy | Read a local checkout; native import is a separate option | [Provide files and start](workbuddy.md) |
| Grok Bot | Provide instructions; save a private skill after the task | [Provide instructions](grok-bot.md) |
| Doubao Work (豆包工作) | Files or pasted instructions, where supported by the session | [Input requirements and limits](doubao-work.md) |
| OpenClaw | Skill directory or direct file reading | [Existing setup guide](openclaw.md) |
| Hermes Agent | Skill directory and invocation | [Existing setup guide](hermes.md) |
| ChatGPT / other chat agents | Files, attachments or pasted instructions | [General input guide](chatgpt.md) |
| DeepSeek Harness (optional) | Native Skill and optional adapter | [Existing setup guide](deepseek-harness.md) |

<a id="capabilities"></a>

### Host capabilities

The table lists routes with evidence for this project. A dash means this combination has no Toolkit evidence recorded. Hosts can dispatch their own subagents. A bundled driver can also queue work, revise and complete final checks.

| Client | Guide status | Plugin | Host subagents | Toolkit driver | Evidence |
| --- | --- | --- | --- | --- | --- |
| Cursor | Released | — | — | — | [Record](../agents/cursor.md) |
| Codex CLI / IDE | Released | CLI lifecycle tested | Run recorded | codex | [Record](../agents/codex.md) |
| OpenCode | Released | — | Documented | opencode | [Record](../scripts/cli_agent_session.py) |
| Kimi Code CLI | Released | — | — | — | [Record](../agents/kimi-code.md) |
| Antigravity | Released | ZIP layout checked | — | — | [Record](../agents/antigravity.md) |
| GitHub Copilot in VS Code | Released | — | — | — | [Record](../agents/copilot.md) |
| Gemini CLI | Released | — | Documented | — | [Record](../agents/gemini-cli.md) |
| ZCode | Released | — | — | — | [Record](../agents/zcode.md) |
| QwenWork (千问办公) | Released | — | — | — | [Record](../agents/qwenwork.md) |
| WorkBuddy | Released | — | — | — | [Record](../agents/workbuddy.md) |
| Grok Bot | Released | — | — | — | [Record](../agents/grok-bot.md) |
| Doubao Work (豆包工作) | Released | — | — | — | [Record](../agents/doubao-work.md) |
| OpenClaw | Released | — | — | — | [Record](../agents/openclaw.md) |
| Hermes Agent | Released | — | — | — | [Record](../agents/hermes.md) |
| ChatGPT / other chat agents | Released | — | — | — | [Record](../agents/chatgpt.md) |
| DeepSeek Harness (optional) | Released | — | Documented | — | [Record](../agents/deepseek-harness.md) |
<!-- hosts:end -->

For an unlisted tool within the supported scope, follow its documented Skill format or supply the files directly. [Install and update](../docs/installation-versioning.md) · [Local tools and dispatch](../docs/usage-modes.md#agent-host-execution) · [Evaluation evidence](https://github.com/rrrrrredy/research-toolkit-evals)
