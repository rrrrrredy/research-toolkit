# Research Toolkit

[![MIT License](https://img.shields.io/badge/license-MIT-596259)](./LICENSE) [![Framework checks](https://github.com/rrrrrredy/research-toolkit/actions/workflows/framework-checks.yml/badge.svg)](https://github.com/rrrrrredy/research-toolkit/actions/workflows/framework-checks.yml)

[English](./README.md) · [简体中文](./README.zh-CN.md)

**让 Agent 把研究问题写成有依据的判断，并在交付前让独立审阅者核查。** 支持中英文研究、修订和接续，也可以只审一份现稿。

## 应用增长，能证明老观众换了观看入口吗？

| 微短剧研究 | 一句话怎样改得更准确 |
| --- | --- |
| [初稿](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/microdrama_market_zh/analysis/draft-final.first-complete.md#L6) | 看到应用端增长和全国观看人口相对平稳，作者判断已有观众正在改变观看入口。 |
| [独立审阅](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/microdrama_market_zh/reviews/native-full-reviews/adversarial_reasoning/response.json) | CNNIC 调查截至 2025 年末，QuestMobile 统计的是 2026 年 9 月的应用使用情况。两组汇总数据无法跟踪同一批观众。 |
| [修订稿](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/microdrama_market_zh/final.md#L6) | 渠道迁移是可能的解释。新增观众、使用强度和样本口径变化各自贡献多少，现有材料无法分清。 |

[查看这次修订](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/microdrama_market_zh/analysis/change-note-full-01.md#L13-L19) · [完整报告](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/microdrama_market_zh/final.md) · [更多研究与评测记录](evals/README.zh-CN.md)

<a id="使用"></a>

## 快速开始

**直接发给 Agent**，把方括号换成你的研究需求。能读取仓库时无需安装。

```text
请读 https://github.com/rrrrrredy/research-toolkit 的 SKILL.md，按需读取 references。
为[读者]研究[问题]，用于[用途]。现有材料和限制是[文件、范围、截止时间等]。
请给出引用可查的完整报告。若只审阅随附稿件，请保留原稿，直接交付独立意见。
```

**长期使用**可从[正式发布页](https://github.com/rrrrrredy/research-toolkit/releases/latest)下载精简包，按[安装指南](docs/quickstart.zh-CN.md)校验并放到对应目录。发布包对应版本标签，`main` 还包含未发布改动。开发或直接使用当前源码可以浅克隆。

```sh
git clone --depth 1 https://github.com/rrrrrredy/research-toolkit.git
```

## 选哪一种

只审现稿用 `review_only`。材料已给定的报告或修订用 `standard`，主笔可直接成稿，再做独立核查。需要广泛取证时用 `deep`，研究可以并行，主笔按论证决定分节和篇幅。

<!-- current-review -->深度研究与已有完整流程由三个独立的非作者评审组覆盖七个内容视角。<!-- /current-review -->

[研究与写作](docs/research-guide.zh-CN.md) · [按 Agent 安装](agents/README.zh-CN.md) · [CLI 与 MCP](docs/usage-modes.zh-CN.md) · [使用记录与分享选择](docs/usage-data.zh-CN.md) · [全部文档](docs/README.zh-CN.md)

[贡献指南](CONTRIBUTING.zh-CN.md) · [更新记录](CHANGELOG.zh-CN.md) · [提交失败案例](https://github.com/rrrrrredy/research-toolkit/issues/new?template=failure-case.yml)
