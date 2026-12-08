# 研究证据与回归样本

[English](README.md) · [简体中文](README.zh-CN.md)

[清理前的完整版本](https://github.com/rrrrrredy/research-toolkit/tree/b88f513860b339c596ca1dafa0b3fe3917a6aa3e)对应标签 `archive/pre-cleanup-2026-12`。原稿、原始审阅与历史核验脚本可以按同一提交在线查看。需要复现旧检查时，在该版本使用当时的命令和输入。

## 值得先看的记录

- [微短剧的实际修订](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/microdrama_market_zh/analysis/change-note-full-01.md#L13-L19)把已发生的观众迁移改为待验证的解释。[完整案例目录](https://github.com/rrrrrredy/research-toolkit/tree/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/docs/case-study)还保留研究、修订和核查资料。
- [长研究原始记录](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/README.zh-CN.md)覆盖 13 个问题、15 份报告。八篇中文报告从首个完整稿到该批终稿，二、三级标题和顺序都没有变化。小节多寡无法单独说明论证是否完整，也无法据此判断多 Agent 的影响。详见[四个写作例子](../references/writing-style.zh-CN.md#研究段落的取舍示范)和[后续文字修订](https://github.com/rrrrrredy/research-toolkit/tree/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/repairs/2026-11-10-report-expression)。
- [四模型实盘](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/docs/markdown/case-study/workflow-evaluation-2026-12/index.zh-CN.md)的首批 96 个作者单元有 60 个完成交付。预算、截断和重复核查会使已有初稿的任务仍无法交付。后续定向复验与首批样本分开解读。
- [历史版本对照](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-10-13-before-after/README.zh-CN.md)记录具体修改，结果受当时输入、模型和执行条件限制。

## 当前仓库保留什么

[任务](cases/)和[来源包](source_packs/)供离线使用。[错误样本](regression_fixtures/)、[有效对照](conformance_fixtures/)与[接口样本](contract_fixtures/)用于现行检查。接口样本包括旧请求、交付回执、四组重复段落前后稿、私有引文对照、旧题定义和[篇幅样本](https://github.com/rrrrrredy/research-toolkit/tree/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/diagnostics/2026-10-13-feedback-probes)。运行 `python scripts/check_project.py` 可从仓库根目录完成现行检查，无需下载档案。

[提交失败案例](https://github.com/rrrrrredy/research-toolkit/issues/new?template=failure-case.yml)时附可公开的输入、实际结果与预期，去掉私人信息。新实验将可阅读的结论、关键表格及必要回归输入留在主分支。需要发布的批量原始输出、日志和草稿作为对应 Release 的附件，附 SHA-256 校验值并从结论链接。未公开的运行留在本地 `evals/runs/`。
