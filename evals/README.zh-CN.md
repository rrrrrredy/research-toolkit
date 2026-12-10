# 研究证据与回归样本

[English](README.md) · [简体中文](README.zh-CN.md)

[清理前的完整版本](https://github.com/rrrrrredy/research-toolkit/tree/b88f513860b339c596ca1dafa0b3fe3917a6aa3e)对应标签 `archive/pre-cleanup-2026-12`。原稿、原始审阅与历史核验脚本可以按同一提交在线查看。需要复现旧检查时，在该版本使用当时的命令和输入。

## 离线输入与冻结对照

原有 15 个长研究案例覆盖 13 个题族。另有两道 Tier 2B 合成题，分别考察[采购余量](cases/quant_headroom_decision_en.json)和[指标极性](cases/metric_polarity_audit_zh.json)。两题使用虚构的完整资料，只用于工作流测试。作者只接收题面及来源包，协调者保管案例中的 `required_table_headers` 和 `anchor_truth`。

291 条公开来源对应 287 个不同摘要。阅读记录提供定位信息，原件需通过冻结摘要校验。请在仓库根目录运行以下命令。本地导入目录可按原 `evidence_path`、`<包名>/<文件名>`、文件名或 `<source_id>.<扩展名>` 存放原件。指定案例时检查其引用的整个包。

```sh
python3 scripts/hydrate_source_packs.py --from-local-dir /path/to/originals --case test_time_compute_en
python3 scripts/hydrate_source_packs.py --verify-only --case test_time_compute_en
python3 scripts/check_eval_source_integrity.py --purpose factual --case test_time_compute_en --cache-dir evals/cache/source_originals
```

Git 忽略缓存目录。原件按摘要去重，`frozen_snapshot.json` 按来源 ID 和预期 SHA-256 联合索引。文本统一按 LF 校验，原始摘要绑定实际留存的字节。只有换行不同的等价对象保留首份原件。缺失或不匹配会阻断事实评测。完整性检查不传 `--cache-dir` 时沿用原件路径。仅显式传入 `--fetch` 才允许公网 HTTPS 获取，单文件上限 20 MiB，超时 20 秒，最多重定向三次。新下载内容仍须匹配冻结摘要。历史记录若绑定 PDF 文本，须本地导入当时的提取件。不要发布缓存。

### 双盲裁判校准

[v2 量表](rubrics/blinded-pairwise.v2.json)要求先定位两稿缺陷，再做五维相对比较，最后给出偏好。运行 `python3 scripts/check_judge_calibration_v4.py --self-test` 验证。[v4 清单](tasksets/judge-calibration-v4/coordinator-manifest.json)含 12 个独立题族的 36 个输入包。每次裁判仅接收一个匿名包，清单和答案留在协调者侧。公开开发对照不能证明模型效果。

`score_calibration(judgments, manifest, key)` 接收按完整规范包 SHA-256 索引的 v2 答复。命中需要在缺陷稿一侧指出 major 或 fatal 问题，逐字摘录问题片段，用 `S1: 原文` 格式引用证据，覆盖两处真值锚点，且不误指控正确稿。分母分别为 24 次有缺陷比较、12 次同稿平局和 36 次请求。SCR 统计 12 组换位后偏好相反或两次均判平的比例，不可判定不计为一致。

本轮采用开发期资格线。36 份回复齐全，至少 10 族正反两次均检出缺陷，至少 22 次偏好正确，至少 11 次正确平局且无误指控，平局误指控最多 1 次，至少 11 组换位一致，不可判定最多 2 次。恒定判平仍会因漏检而不合格。

## 值得先看的记录

- [微短剧的实际修订](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/microdrama_market_zh/analysis/change-note-full-01.md#L13-L19)把已发生的观众迁移改为待验证的解释。[完整案例目录](https://github.com/rrrrrredy/research-toolkit/tree/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/docs/case-study)还保留研究、修订和核查资料。
- [长研究原始记录](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/README.zh-CN.md)覆盖 13 个问题、15 份报告。八篇中文报告从首个完整稿到该批终稿，二、三级标题和顺序都没有变化。小节多寡无法单独说明论证是否完整，也无法据此判断多 Agent 的影响。详见[四个写作例子](../references/writing-style.zh-CN.md#研究段落的取舍示范)和[后续文字修订](https://github.com/rrrrrredy/research-toolkit/tree/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/repairs/2026-11-10-report-expression)。
- [四模型实盘](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/docs/markdown/case-study/workflow-evaluation-2026-12/index.zh-CN.md)的首批 96 个作者单元有 60 个完成交付。预算、截断和重复核查会使已有初稿的任务仍无法交付。后续定向复验与首批样本分开解读。
- [历史版本对照](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-10-13-before-after/README.zh-CN.md)记录具体修改，结果受当时输入、模型和执行条件限制。

## 当前仓库保留什么

[任务](cases/)和[来源包](source_packs/)供离线使用。[错误样本](regression_fixtures/)、[有效对照](conformance_fixtures/)与[接口样本](contract_fixtures/)用于现行检查。接口样本包括旧请求、交付回执、四组重复段落前后稿、私有引文对照、旧题定义和[篇幅样本](https://github.com/rrrrrredy/research-toolkit/tree/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/diagnostics/2026-10-13-feedback-probes)。运行 `python scripts/check_project.py` 可从仓库根目录完成现行检查，无需下载档案。

[提交失败案例](https://github.com/rrrrrredy/research-toolkit/issues/new?template=failure-case.yml)时附可公开的输入、实际结果与预期，去掉私人信息。新实验将可阅读的结论、关键表格及必要回归输入留在主分支。需要发布的批量原始输出、日志和草稿作为对应 Release 的附件，附 SHA-256 校验值并从结论链接。未公开的运行留在本地 `evals/runs/`。
