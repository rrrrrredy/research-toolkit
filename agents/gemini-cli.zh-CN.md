# Gemini CLI：使用完整研究方法

[English](gemini-cli.md) | [简体中文](gemini-cli.zh-CN.md)

<!-- hosts:start -->
**接入**　项目级原生 Skill。 [宿主能力](README.zh-CN.md#capabilities)
<!-- hosts:end -->

按[通用安装与排查](README.zh-CN.md#安装后重复使用)把 Skill 放在 `.gemini/skills/research-toolkit`。

从此项目启动 Gemini CLI，要求启用 `research-toolkit`，出现 Gemini CLI 授权提示时按提示确认。[官方技能要求](https://geminicli.com/docs/cli/using-agent-skills/)。

## 研究工具与使用记录

Skill 提供统一研究方法。读取来源、写作和独立 Agent 工作使用当前 Gemini CLI 会话可用的工具。需要 Toolkit 管理任务记录时，按说明接入 [CLI／MCP](../docs/usage-modes.zh-CN.md#单独接入-mcp)。全稿按[分组审阅、独立审计和最终复查](../docs/review-completion.zh-CN.md#执行独立工作)的契约执行。

Toolkit 的脚本式 [Agent 执行适配器](../docs/usage-modes.zh-CN.md#agent-host-execution)目前连接 Codex、Claude Code 和 OpenCode。Gemini CLI 可以直接使用研究方法与共用 CLI／MCP，不是该脚本调度器的执行后端。

CLI／MCP 调用沿用同一套[基础事件记录与关闭方式](../docs/usage-data.zh-CN.md)。围绕 Agent 整个会话的自动记录目前接入了 Codex、Claude Code 和 OpenCode；仅安装 Gemini Skill 不会安装这项会话记录接入。报告与材料分享按使用记录说明取得用户确认。
