# OpenCode：使用完整研究方法

[English](opencode.md) | [简体中文](opencode.zh-CN.md)

<!-- hosts:start -->
**接入**　项目级原生 Skill，需允许技能调用。 自动派工支持 `opencode`。 [宿主能力](README.zh-CN.md#capabilities)
<!-- hosts:end -->

按[通用安装与排查](README.zh-CN.md#安装后重复使用)把 Skill 放在 `.opencode/skills/research-toolkit`。

从此项目启动 OpenCode，要求加载 `research-toolkit` 技能。技能发现需开启，权限不能为 `deny`；此目录也符合官方 [V2 技能布局](https://opencode.ai/v2/docs/skills)。[官方技能要求](https://opencode.ai/docs/skills)。

需要脚本管理执行时，使用共同的 [Agent 执行适配器](../docs/usage-modes.zh-CN.md#agent-host-execution)，指定 `--host opencode`。原生子 Agent 工具也可通过同一套 work／save／review 契约工作，均沿用 OpenCode 的登录与模型配置。
