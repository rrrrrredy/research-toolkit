# Claude Code：使用完整研究方法

[English](claude.md) | [简体中文](claude.zh-CN.md)

<!-- hosts:start -->
**接入**　项目级原生 Skill。 自动派工支持 `claude`。 [宿主能力](README.zh-CN.md#capabilities)
<!-- hosts:end -->

按[通用安装与排查](README.zh-CN.md#安装后重复使用)把 Skill 放在 `.claude/skills/research-toolkit`。

从此项目启动 Claude Code，调用 `/research-toolkit`。Claude 网页聊天和 Cowork 的加载规则不同，可使用[文件或文本入口](README.zh-CN.md#直接读取使用)。[官方技能要求](https://code.claude.com/docs/en/skills)。

需要脚本管理执行时，使用共同的 [Agent 执行适配器](../docs/usage-modes.zh-CN.md#agent-host-execution)，指定 `--host claude`。原生子 Agent 工具也可通过同一套 work／save／review 契约工作，均沿用 Claude Code 的登录与模型配置。
