# Gemini CLI: use the complete research methods

[English](gemini-cli.md) | [简体中文](gemini-cli.zh-CN.md)

<!-- hosts:start -->
**Entry**　Native project Skill.  [Host capabilities](README.md#capabilities)
<!-- hosts:end -->

Use the [shared setup and troubleshooting steps](README.md#install-for-repeated-use) with `.gemini/skills/research-toolkit`.

Start Gemini CLI in this project and ask it to activate `research-toolkit`. Review Gemini CLI’s activation consent when prompted. [Official skill requirements](https://geminicli.com/docs/cli/using-agent-skills/).

## Research tools and usage recording

The Skill supplies the shared research methods. Use Gemini CLI's available tools for source reading, writing and independent agent work. Install or configure [CLI/MCP](../docs/usage-modes.md#connect-mcp-separately) when you want Toolkit to manage task records. For full reports, follow the [grouped review, independent audit and final check](../docs/review-completion.md#conduct-the-independent-work).

Toolkit's script-managed [Agent execution adapter](../docs/usage-modes.md#agent-host-execution) currently connects to Codex, Claude Code and OpenCode. Gemini CLI can use the methods and shared CLI/MCP directly; it is not a backend of that script dispatcher.

CLI/MCP calls use the same [basic-event recording and controls](../docs/usage-data.md). Automatic recording of the surrounding agent session is currently integrated with Codex, Claude Code and OpenCode. Installing this Gemini Skill alone does not install that session recording integration. Report and material sharing requires the user's confirmation as described in the usage-data guide.
