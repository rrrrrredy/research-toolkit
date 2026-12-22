# Research Toolkit 插件

[English](README.md) · [简体中文](README.zh-CN.md)

> 很抱歉，我们目前暂不向Anthropic及其直接或间接控股的海外子公司提供服务。
>
> 本项目不支持 Claude、Claude Code 及其他 Anthropic 产品和服务，包括通过第三方平台接入的 Claude 模型。

给 Agent 一个方向即可从零研究，也可以指定固定材料让它撰稿，或只要求独立意见。加载[完整软件包](https://github.com/rrrrrredy/research-toolkit/blob/main/docs/installation-versioning.md)，在新会话选择 Research Toolkit。宿主提供搜索和独立审阅上下文，本地校验需要终端和 Python 3.10+ 标准库。

## 新建研究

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

用 `save` 保存证据和稿件。先运行 `check-draft --enforce`，修正硬错后再发起 `review`。独立通过后用 `finish` 核验并封存交付。详见[操作指南](docs/usage-modes.zh-CN.md)、[Skill](SKILL.zh-CN.md)和[审阅规则](docs/review-completion.zh-CN.md)。

维护者应在主仓修改共享源文件，再执行 `python scripts/build_plugin.py`。生成清单为 `.generated-files.json`，用 `--check` 检查差异。
