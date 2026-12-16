# 从题目开始研究

[English](quickstart.md) · [简体中文](quickstart.zh-CN.md)

只给 Agent 一个方向就能开始。先摸底，找一手来源和反证，再拟定问题与分工。需要补查新证据选 `deep`，只用指定材料写稿或改稿选 `standard`，原稿只读、只收独立意见选 `review_only`。

## 选择一种安装方式

[Codex CLI](../agents/codex.md) 和 [Claude Code](../agents/claude-code.md) 支持市场插件，已实测本地安装、重复安装与卸载。[Antigravity](../agents/antigravity.md) 可用完整发布 ZIP，已验证结构与本地命令，未测试桌面端 UI 加载。启用插件后跳过下方项目级 Skill 安装步骤。

## 安装 Skill

1. 在[正式发布页](https://github.com/rrrrrredy/research-toolkit/releases/latest)下载插件 ZIP 和 `SHA256SUMS`。[核对校验和并解压](installation-versioning.md#install-a-version-pinned-skill)。
2. 选择你使用的 Agent，把解压得到的 `research-toolkit` 文件夹放在下表的位置。打开这个文件夹应能直接看到 `SKILL.md` 和 `references/`。已有安装可按[更新说明](installation-versioning.md)保留自己的修改。
3. 在该项目里重新打开 Agent，按最后一列确认它能加载技能。

| Agent | 项目中的安装位置 | 安装成功时能看到什么 |
| --- | --- | --- |
| [Codex CLI / IDE](https://github.com/rrrrrredy/research-toolkit/blob/main/agents/codex.md) | `.agents/skills/research-toolkit/` | 在技能选择器搜索 `research-toolkit`。Codex 有时显示为 `research-toolkit:research-toolkit`。选中路径指向该目录根部 `SKILL.md` 的条目。 |
| [Claude Code](https://github.com/rrrrrredy/research-toolkit/blob/main/agents/claude-code.md) | `.claude/skills/research-toolkit/` | 在项目会话里调用 `/research-toolkit` 可以加载技能。 |
| [OpenCode](https://github.com/rrrrrredy/research-toolkit/blob/main/agents/opencode.md) | `.opencode/skills/research-toolkit/` | 允许技能调用后，让 Agent 加载 `research-toolkit`，它能读到该目录中的指令。 |
| [其他 Agent](https://github.com/rrrrrredy/research-toolkit/blob/main/agents/README.zh-CN.md#选择工具) | 按对应指南选择安装位置或文件入口 | 原生 Skill 在宿主中可加载。仅支持文件的客户端能读到你提供的 `SKILL.md` 和参考文件。 |

## 检查本地 CLI（可选）

从解压目录运行 `python scripts/research_workflow.py --help`。看到列有 `start`、`status` 和 `finish` 的帮助即表示 CLI 可调用。在 macOS 或 Linux 上可以使用 `python3`。

本地命令仅使用 Python 3.10+ 标准库，无需安装依赖。

## 新建本地任务

在工具目录中任选一种终端，替换题目和唯一任务名。工作区放在工具目录外。

POSIX

```sh
printf '%s\n' '{"task":"study","language":"zh","route":"deep","brief":{"question":"替换为研究题目"}}' | python3 scripts/research_workflow.py start --workspace ../research-work --request -
```

Windows PowerShell

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
'{"task":"study","language":"zh","route":"deep","brief":{"question":"替换为研究题目"}}' | python -X utf8 scripts/research_workflow.py start --workspace ../research-work --request -
```

检查返回的 `ready_for_collection`。仅给题目时，先根据上下文补齐用途、读者、范围、交付形式、深度与证据标准，再开始正式取证。

[九项操作](usage-modes.zh-CN.md#九项-cli-操作) · [研究流程](conduct-research.md)
