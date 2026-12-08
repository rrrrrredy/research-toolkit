# Use with your agent

[English](README.md) | [简体中文](README.zh-CN.md)

<a id="use-without-installation"></a>

## Read the methods directly

Give your agent [SKILL.md](../SKILL.md) and the relevant files in `references/`, or let it read the repository. Copy a [first request](../README.md#usage) or ask for an independent opinion on a draft. [Research and revision examples](../docs/conduct-research.md)

<a id="chat-only-use"></a>

## Native collaboration and chat-only use

Paste text or upload attachments if the tool cannot open files. Search, file access and independent contexts depend on the host. If an independent check is unavailable, identify the missing work and preserve the draft and findings.

<!-- current-review -->For deep research and the existing full workflow, three independent non-author review groups cover seven content perspectives.<!-- /current-review -->

## Install for repeated use

Use the [compact release](../docs/installation-versioning.md#install-a-version-pinned-skill) or current source. Local Skill clients share these steps. The client guides give the installation path and activation instructions.

1. Put the extracted `research-toolkit` directory at the location in the guide. Developers can clone directly to that location. For an existing installation, [check the version and preserve local changes](../docs/installation-versioning.md).
2. Reopen the project and select the Skill. Confirm the path the agent actually loaded and that it can read `SKILL.md` and a file in `references/`. If discovery fails, check for an extra directory level, disabled skills or missing permissions.
3. Try the [first request](../README.md#usage). Keep task files separate from the installation. [Basic usage recording](../docs/usage-data.md) is off by default.

## Choose your tool

<!-- hosts:start -->
| Client | First-task route | Guide |
| --- | --- | --- |
| Cursor | Native project Skill | [Install and start](cursor.md) |
| Codex CLI / IDE | Native project Skill | [Install and start](codex.md) |
| Claude Code | Native project Skill | [Install and start](claude.md) |
| OpenCode | Native project Skill, with skill permission enabled | [Install and start](opencode.md) |
| Kimi Code CLI | Native project Skill | [Install and start](kimi-code.md) |
| Antigravity | Native project Skill | [Install and start](antigravity.md) |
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

| Client | Guide status | Plugin | Local MCP | Host subagents | Toolkit driver | Usage hooks | Evidence |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Cursor | Released | — | [Documented](https://cursor.com/docs/mcp) | — | — | — | [Record](../agents/cursor.md) |
| Codex CLI / IDE | Released | Packaged | [Documented](https://learn.chatgpt.com/docs/extend/mcp?surface=cli) | Run recorded | codex | Opt-in | [Record](../agents/codex.md) |
| Claude Code | Released | — | [Documented](https://code.claude.com/docs/en/mcp) | Documented | claude | Opt-in | [Record](../scripts/cli_agent_session.py) |
| OpenCode | Released | — | [Documented](https://opencode.ai/docs/mcp-servers/) | Documented | opencode | Opt-in | [Record](../scripts/cli_agent_session.py) |
| Kimi Code CLI | Released | — | — | — | — | — | [Record](../agents/kimi-code.md) |
| Antigravity | Released | — | — | — | — | — | [Record](../agents/antigravity.md) |
| GitHub Copilot in VS Code | Released | — | [Documented](https://code.visualstudio.com/docs/agent-customization/mcp-servers) | — | — | — | [Record](../agents/copilot.md) |
| Gemini CLI | Released | — | [Documented](https://geminicli.com/docs/tools/mcp-server/) | Documented | — | — | [Record](../agents/gemini-cli.md) |
| ZCode | Released | — | — | — | — | — | [Record](../agents/zcode.md) |
| QwenWork (千问办公) | Released | — | — | — | — | — | [Record](../agents/qwenwork.md) |
| WorkBuddy | Released | — | — | — | — | — | [Record](../agents/workbuddy.md) |
| Grok Bot | Released | — | — | — | — | — | [Record](../agents/grok-bot.md) |
| Doubao Work (豆包工作) | Released | — | — | — | — | — | [Record](../agents/doubao-work.md) |
| OpenClaw | Released | — | — | — | — | — | [Record](../agents/openclaw.md) |
| Hermes Agent | Released | — | — | — | — | — | [Record](../agents/hermes.md) |
| ChatGPT / other chat agents | Released | — | — | — | — | — | [Record](../agents/chatgpt.md) |
| DeepSeek Harness (optional) | Released | — | [Documented](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/subsystems/mcp.md) | Documented | — | — | [Record](../docs/dsh-adapter-validation.md) |
<!-- hosts:end -->

For an unlisted tool, follow its documented Skill format or supply the files directly. [Install and update](../docs/installation-versioning.md) · [Local tools and dispatch](../docs/usage-modes.md#agent-host-execution) · [Evaluation evidence](../evals/README.md)
