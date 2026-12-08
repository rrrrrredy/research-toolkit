# Codex CLI / IDE：使用完整研究方法

[English](codex.md) | [简体中文](codex.zh-CN.md)

<!-- hosts:start -->
**接入**　项目级原生 Skill。 自动派工支持 `codex`。 [宿主能力](README.zh-CN.md#capabilities)
<!-- hosts:end -->

按[通用安装与排查](README.zh-CN.md#安装后重复使用)把 Skill 放在 `.agents/skills/research-toolkit`。

输入 `/skills` 或 `$`，选择 `research-toolkit`，确认路径以 `.agents/skills/research-toolkit/SKILL.md` 结尾。[官方技能要求](https://learn.chatgpt.com/docs/build-skills#where-codex-loads-local-skills)。 Codex 也可能显示带插件名称的 `research-toolkit:research-toolkit`。

需要脚本管理执行时，使用共同的 [Agent 执行适配器](../docs/usage-modes.zh-CN.md#agent-host-execution)，指定 `--host codex`。原生子 Agent 工具也可通过同一套 work／save／review 契约工作，均沿用 Codex 的登录与模型配置。

[查看一次 Codex 原生评审的原始记录](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/docs/case-study/v3-review/README.md)
