# Research Toolkit

[English](README.md) · [简体中文](README.zh-CN.md) · [MIT](LICENSE)

Research Toolkit 帮助 AI Agent 把原始材料写成可追溯的研究报告。它不只是一份提示词。Skill 编排工作，40 个纯 Python 3.10+ 模块组成零外部依赖的本地确定性内核，独立审阅通过后封存交付版本。

## 四道本地防线

| 环节 | 代码检查 |
| --- | --- |
| [冻结原件](scripts/review_assignment.py) | SHA-256 绑定原件、稿件和审阅任务。输入变化后，旧审阅不能为新稿放行。 |
| [计算与预检](scripts/verify_draft.py) | 受限 AST 用 `Decimal` 计算并[记录凭证](scripts/calc_ledger.py)。毫秒级预检识别表格与正文中的数值、方向和单位冲突。 |
| [隔离审阅](scripts/reasoning_guard.py) | 非作者上下文核对冻结稿。`same_findings()` 阻止格式修复时翻判或漏掉问题。 |
| [锁内交付](scripts/delivery_overlay.py) | `TaskSnapshot` 与 `OverlayView` 在锁内零拷贝核对任务树，逐文件原子替换，最后写入完成状态。 |

<a id="使用"></a>

## 快速开始

1. **零安装**　让 Agent 读根目录 [SKILL.md](SKILL.md) 或[中文版](SKILL.zh-CN.md)。纯聊天环境无法执行本地校验或封存。
2. **插件或 Skill**　在[同一发行版](https://github.com/rrrrrredy/research-toolkit/releases/latest)下载 `research-toolkit-plugin-v<VERSION>.zip` 和 `SHA256SUMS`。运行 `shasum -a 256 -c SHA256SUMS`，通过后[安装完整目录](docs/quickstart.zh-CN.md)。
3. **本地 CLI**　在仓库或解压目录运行 `python3 scripts/research_workflow.py --help`，按[操作指南](docs/usage-modes.zh-CN.md#九项-cli-操作)建档。

| 档位 | 适用任务与交付条件 |
| --- | --- |
| `review_only` | 仅读取已有稿件，原样交付独立意见。 |
| `standard` | 材料固定的报告或修订，每个交付版本须通过独立核查。 |
| `deep` | 广泛取证与综合，分组审阅、独立审计、单独验收。 |

<!-- current-review -->深度研究与已有完整流程由三个独立的非作者评审组覆盖七个内容视角。<!-- /current-review -->

## 目录与验证

| 位置 | 职责 |
| --- | --- |
| `SKILL*.md`、`references/` | 双语入口与研究方法 |
| `scripts/` | 生产内核、CLI 与检查脚本 |
| `plugins/research-toolkit/` | 自动生成的自包含插件镜像 |
| `agents/`、`integrations/` | 客户端接入与能力清单 |
| `docs/`、`release/` | 操作指南与版本兼容策略 |
| `tests/fixtures/` | 软件质检夹具与历史契约快照 |

运行 `python3 -B scripts/check_project.py --jobs 4` 检查软件。模型表现、裁判校准和脱敏记录见[独立评测仓](https://github.com/rrrrrredy/research-toolkit-evals)，在该仓运行 `python3 -B scripts/check_evals.py` 做离线验证。
