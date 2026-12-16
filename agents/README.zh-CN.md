# 在你的 Agent 中使用

[English](README.md) | [简体中文](README.zh-CN.md)

## 直接读取使用

把 [SKILL.md](../SKILL.md) 和需要的 `references/` 文件交给 Agent，或让它读取仓库。可按[快速开始](../README.zh-CN.md#使用)选择入口，也可以只请它审阅现稿。[从零研究与修订](../docs/conduct-research.md)

<a id="只能在聊天中使用时"></a>

## 原生协作与聊天使用

无法访问文件时，可粘贴材料或上传附件。宿主提供检索、文件和独立 Agent 能力。缺少独立核查能力时，说明哪些工作尚未完成，保留原稿及已有成果。

<!-- current-review -->深度研究与完整流程默认采用契约 3，由三个独立的非作者评审组覆盖七个内容视角。<!-- /current-review -->

## 安装后重复使用

每个宿主只启用一种安装方式。[Codex](codex.md) 和 [Claude Code](claude-code.md) 可从市场安装插件，两款 CLI 都用本地仓库完成了安装与卸载实测。[Antigravity](antigravity.md) 使用完整 ZIP，已验证目录结构与本地命令，未测试桌面端加载。其他客户端可选项目级 Skill、文件或 CLI。

使用[固定版本的精简包](../docs/installation-versioning.md#install-a-version-pinned-skill)或当前源码。支持本地 Skill 的工具共用以下安装方法，目录与激活方式见各工具指南。

1. 将解压出的 `research-toolkit` 放到指南指定的位置。源码用户可以直接克隆到该位置。已有副本请先[核对版本并保留本地修改](../docs/installation-versioning.md)。
2. 重新打开项目，选中技能。确认它能读取实际安装路径下的 `SKILL.md` 和一个 `references/` 文件。未发现时检查目录是否多嵌套了一层，并核对工具的技能设置与文件权限。
3. 按[快速开始](../README.zh-CN.md#使用)选择入口。研究文件另存到任务目录。

## 选择工具

下表中的客户端单页统一使用英文。

<!-- hosts:start -->
| 客户端 | 首次任务入口 | 指南 |
| --- | --- | --- |
| Cursor | 项目级原生 Skill | [安装与开始](cursor.md) |
| Codex CLI / IDE | 市场插件或项目级 Skill | [安装与开始](codex.md) |
| Claude Code | 市场插件或项目级 Skill | [安装与开始](claude-code.md) |
| OpenCode | 项目级原生 Skill，需允许技能调用 | [安装与开始](opencode.md) |
| Kimi Code CLI | 项目级原生 Skill | [安装与开始](kimi-code.md) |
| Antigravity | 插件 ZIP 或项目级 Skill | [安装与开始](antigravity.md) |
| VS Code 中的 GitHub Copilot | Agent 聊天中的项目级原生 Skill | [安装与开始](copilot.md) |
| Gemini CLI | 项目级原生 Skill | [安装与开始](gemini-cli.md) |
| ZCode | 用户级原生 Skill | [安装与开始](zcode.md) |
| 千问办公（QwenWork） | 仓库链接安装 | [安装与开始](qwenwork.md) |
| WorkBuddy | 读取本地仓库副本，原生导入另行选择 | [提供文件并开始](workbuddy.md) |
| Grok Bot | 提供指令，完成任务后可保存私人技能 | [提供指令](grok-bot.md) |
| 豆包工作 | 按会话支持的方式提供文件或粘贴指令 | [输入要求与边界](doubao-work.md) |
| OpenClaw | 技能目录或直接读取文件 | [现有接入指南](openclaw.md) |
| Hermes Agent | 技能目录与调用 | [现有接入指南](hermes.md) |
| ChatGPT / 其他聊天 Agent | 文件、附件或粘贴指令 | [通用输入指南](chatgpt.md) |
| DeepSeek Harness（可选） | 原生 Skill 及可选接入 | [现有接入指南](deepseek-harness.md) |

<a id="capabilities"></a>

### 宿主能力

这张表列出本项目有依据的接入方式。横线表示此项未在 Toolkit 登记。宿主可以自行派原生子 Agent。内置执行器还可以按空位排队，处理审计、改稿和最终复查。

| 客户端 | 指南状态 | 插件 | 宿主子 Agent | Toolkit 自动派工 | 依据 |
| --- | --- | --- | --- | --- | --- |
| Cursor | 已发布 | — | — | — | [记录](../agents/cursor.md) |
| Codex CLI / IDE | 已发布 | CLI 生命周期已验证 | 有运行记录 | codex | [记录](../agents/codex.md) |
| Claude Code | 已发布 | CLI 生命周期已验证 | 有接入说明 | claude | [记录](../agents/claude-code.md) |
| OpenCode | 已发布 | — | 有接入说明 | opencode | [记录](../scripts/cli_agent_session.py) |
| Kimi Code CLI | 已发布 | — | — | — | [记录](../agents/kimi-code.md) |
| Antigravity | 已发布 | ZIP 结构已验证 | — | — | [记录](../agents/antigravity.md) |
| VS Code 中的 GitHub Copilot | 已发布 | — | — | — | [记录](../agents/copilot.md) |
| Gemini CLI | 已发布 | — | 有接入说明 | — | [记录](../agents/gemini-cli.md) |
| ZCode | 已发布 | — | — | — | [记录](../agents/zcode.md) |
| 千问办公（QwenWork） | 已发布 | — | — | — | [记录](../agents/qwenwork.md) |
| WorkBuddy | 已发布 | — | — | — | [记录](../agents/workbuddy.md) |
| Grok Bot | 已发布 | — | — | — | [记录](../agents/grok-bot.md) |
| 豆包工作 | 已发布 | — | — | — | [记录](../agents/doubao-work.md) |
| OpenClaw | 已发布 | — | — | — | [记录](../agents/openclaw.md) |
| Hermes Agent | 已发布 | — | — | — | [记录](../agents/hermes.md) |
| ChatGPT / 其他聊天 Agent | 已发布 | — | — | — | [记录](../agents/chatgpt.md) |
| DeepSeek Harness（可选） | 已发布 | — | 有接入说明 | — | [记录](../agents/deepseek-harness.md) |
<!-- hosts:end -->

未列出的工具可按其官方 Skill 说明接入，或直接提供材料。[安装与更新](../docs/installation-versioning.md) · [本地工具与派工](../docs/usage-modes.zh-CN.md#agent-host-execution) · [评测依据](https://github.com/rrrrrredy/research-toolkit-evals)
