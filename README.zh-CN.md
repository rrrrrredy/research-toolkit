# Research Toolkit

[English](README.md) · [简体中文](README.zh-CN.md) · [MIT](LICENSE)

> 很抱歉，我们目前暂不向Anthropic及其直接或间接控股的海外子公司提供服务。
>
> 本项目不支持 Claude、Claude Code 及其他 Anthropic 产品和服务，包括通过第三方平台接入的 Claude 模型。

**只有一个题目或方向，也可以从零开展研究。** AI Agent 查找一手来源、核对证据和数字，交给独立审阅者复核。读者能从报告中的关键判断追到原文，也能看清证据的边界。

<a id="使用"></a>

## 快速开始

把题目交给 Agent，请它先读 [SKILL.zh-CN.md](SKILL.zh-CN.md)。如果已知用途、读者或截止时间，可以一起说明。也可以[安装 Skill 或插件](docs/quickstart.zh-CN.md)，或[从终端新建研究](docs/usage-modes.zh-CN.md)。

| 你的需求 | 档位 | 如何完成 |
| --- | --- | --- |
| 从方向出发，或需要补查新证据 | `deep` | 先摸底定题，再查原件与反证，组织独立审阅、审计和验收。 |
| 仅凭指定材料撰稿或修订 | `standard` | 只使用授权材料，每个交付版本由非作者独立核查。 |
| 只要独立意见 | `review_only` | 原稿只读，原样返回独立审阅意见。 |

联网搜索与独立审阅上下文由宿主 Agent 或配置的模型后端提供。本地精算、预检和交付封存需要终端与 Python 3.10+，无需第三方依赖。

## 四道本地防线

- [锁定原件与稿件版本](scripts/review_assignment.py)。按路径和文件指纹记录送审内容，输入变了，原批准就不能直接沿用。
- [核对数字](scripts/verify_draft.py)。关键算式精算入账，检查正文和表格的数值、单位与方向，强制预检拦截硬错。
- [按改动复审](scripts/review_concurrency.py)。未改章节符合条件时可复用审阅结果，受影响部分重新核查，并发请求受预算约束。
- [验完再封存](scripts/delivery_overlay.py)。先整体核验拟交付内容，再逐个原子替换文件，最后写入完成状态。

<!-- current-review -->深度研究与完整流程默认采用契约 3，由三个独立的非作者评审组覆盖七个内容视角。<!-- /current-review -->

[契约 4](docs/compatibility.zh-CN.md) 须显式选择，保留全部七个视角和独立验收，按风险决定是否升级审计。

## 继续了解

[研究指南](docs/research-guide.md) · [宿主接入](agents/README.zh-CN.md) · [命令行](docs/usage-modes.zh-CN.md#九项-cli-操作) · [文档索引](docs/README.md)

运行 `python3 -B scripts/check_project.py --jobs 4` 检查软件。[独立评测仓](https://github.com/rrrrrredy/research-toolkit-evals) 保存模型对照、裁判校准和离线回放。
