# Research Toolkit

[English](README.md) · [简体中文](README.zh-CN.md) · [MIT 许可](LICENSE) · [自动检查](https://github.com/rrrrrredy/research-toolkit/actions/workflows/framework-checks.yml) · [最新版本](https://github.com/rrrrrredy/research-toolkit/releases/latest)

**给 Agent 一个研究问题、一项要做的决策和原始材料，拿到一份能追溯论据、计算过程和独立审阅记录的报告。**

单靠提示词无法核实哪一版稿件获批。[Skill](SKILL.zh-CN.md) 负责编排研究方法，本地状态机负责判断能否交付。
[运行内核的 40 个模块](scripts/build_plugin.py) 只用 Python 3.10+ 标准库，零第三方依赖。
宿主提供主笔和隔离的独立审阅者。CLI 冻结审阅材料、核验回执，把获批的版本封存下来。

## 主笔说“已经检查过”，代码还会核对什么？

| 本地防线 | 托管工作流怎样把关 |
| --- | --- |
| [冻结原件、防止篡改](scripts/review_assignment.py) | 用 SHA-256 把原件和稿件绑定到输入版本，再把每份审阅请求绑定到分配版本。原始响应另存 SHA-256 摘要，执行回执必须匹配该请求。材料改变后，原有批准即失效。 |
| [算术复核与毫秒级预检](scripts/verify_draft.py) | 受限 AST 用 `Decimal` 计算表达式并写入[计算账本](scripts/calc_ledger.py)。预检检查表格算术、不等式边界、指标方向、私有引用标记与重复段落。[标准夹具实测](docs/releases/v4.0.0.zh-CN.md)的 p95 低于 50 毫秒。 |
| [隔离审阅与判词保护](scripts/reasoning_guard.py) | 独立审阅者核对冻结稿。修复格式时，`same_findings()` 拦截翻判和删减缺陷。受控调用以原子操作管理预留、在途、结算、释放、计费未知五种状态。 |
| [锁内验证与原子交付](scripts/delivery_overlay.py) | `TaskSnapshot` 与 `OverlayView` 在内存中验证候选文件，免去整个任务目录的拷贝。发布时最后原子替换终态。[崩溃注入测试](scripts/check_delivery_equivalence.py)中 20/20 次均可恢复，零假完成。 |

没有终端权限的纯聊天框只能使用 Skill-only 文本模式，无法运行本地校验或生成封存回执。
预检无异常也不能证明结论正确。独立审阅者仍须回到原件检查判断依据。

## 两个会改变决策的错误

| 阶段 | 微短剧应用增长，能证明老观众换了入口吗？ | 工单合并指标变好，可以取消复检吗？ |
| --- | --- | --- |
| 初稿判断 | 应用端增长，全国观看人数相对平稳，所以老观众正在转向应用端。 | 看板称“完整率下降 3.6%，应立即撤销复检”，把缺失率和完整率的方向搞反了。 |
| 核查拦截 | 独立审阅者对照 CNNIC 的 2025 年 12 月调查与 QuestMobile 的 2026 年 9 月应用数据。跨期汇总数追踪不到同一批人。 | 预检拦下方向冲突。计算复核发现缺失数从 84/1,000 降到 48/1,000。独立核查还须回到规程，逐站检查第二个条件。 |
| 修正结论 | 渠道迁移只是可能解释。新增观众、使用强度和抽样口径变化都可能贡献增长。 | 保留复检。完整率实际**上升 3.6 个百分点**。东站缺失率从 10% 升到 12%，西站从 2% 升到 3%。 |

第一例取自归档研究，可对照[初稿](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/microdrama_market_zh/analysis/draft-final.first-complete.md#L6)、[独立审阅](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/microdrama_market_zh/reviews/native-full-reviews/adversarial_reasoning/response.json)和[修订稿](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/microdrama_market_zh/final.md#L6)。
第二例取自[合成决策题](https://github.com/rrrrrredy/research-toolkit-evals/blob/main/evals/cases/metric_polarity_audit_zh.json)及[三份冻结记录](https://github.com/rrrrrredy/research-toolkit-evals/blob/main/evals/source_packs/metric_polarity_audit_synthetic/sources.jsonl)。
低缺失率站点的工单占比增加，拉低了合并值。按上期权重重算，本期缺失率是 **10.2%**，高于上期的 8.4%。
规程要求合并缺失率不超过 5%，**且**两站缺失率均未上升。

<a id="使用"></a>

## 快速开始

### 1. 让 Agent 直接读取 Skill

能读取仓库的 Agent 无需安装，发送下面的请求即可开始。

```text
请读取 https://github.com/rrrrrredy/research-toolkit 根目录的 SKILL.md，按需查阅 references。
请为[读者]研究[待决问题]，限定使用[授权文件和时间范围]。
列出改变决策的关键算式，标明原件出处，说明哪些判断仍不确定。
交付报告前安排独立审阅。
```

如果只想审现稿，说明保留原稿并直接返回独立意见即可。

### 2. 安装插件或 Skill

从[同一个 Release](https://github.com/rrrrrredy/research-toolkit/releases/latest) 下载 `research-toolkit-plugin-v<VERSION>.zip` 和 `SHA256SUMS`。
将两份文件放进空目录，把下面的版本号替换为所选版本后运行。

```sh
shasum -a 256 -c SHA256SUMS &&
  unzip research-toolkit-plugin-v4.0.2.zip -d toolkit-release
```

安装插件时加载整个 `toolkit-release/research-toolkit/` 目录。单独安装 Skill 时一并保留根目录指令、方法文件和脚本。
参看[安装与 Windows 校验](docs/installation-versioning.zh-CN.md)和[各宿主设置](agents/README.zh-CN.md)。

### 3. 运行本地 CLI

在仓库根目录或解压后的插件目录中，查看可用操作和研究简报指引。

```sh
python3 scripts/research_workflow.py --help
python3 scripts/research_workflow.py guide --stage brief --language zh
```

用 `start` 新建任务，`save` 保存工作，`status --view summary` 查看进度并接续。
`check-draft` 默认只观察。添加 `--enforce` 后，Tier A 级发现会阻断预检。
`review` 准备独立审阅或登记回执。`finish` 核对当前版本，检查通过后封存交付记录。
[CLI 与宿主使用说明](docs/usage-modes.zh-CN.md)解释了如何提供独立执行环境。

## 选哪一种

| 路径 | 适用情形 | 交付内容 |
| --- | --- | --- |
| `review_only` | 手头已有稿件，只想听取第二意见。 | 保持原稿只读，直接返回独立意见。 |
| `standard` | 原件范围明确，需要撰写报告或修订现稿。 | 按原件核查全文，稿件实质变更后重新独立审阅。 |
| `deep` | 需要跨来源调查，或有多种相互竞争的解释。 | 研究、审阅、审计与验收分开执行，交付通过核查的报告。 |

<!-- current-review -->深度研究与已有完整流程由三个独立的非作者评审组覆盖七个内容视角。<!-- /current-review -->

全稿任务默认使用 Contract 3。Contract 4 需显式开启。
[审阅契约](docs/review-completion.zh-CN.md)说明谁能批准稿件，以及遭到拒收后怎样复审。

## 如何复核交付结果

先读 `final.md` 和引用的原件。对托管报告，还可以对照 `state/final_delivery.json` 核实获批版本。
[交付核验指南](docs/delivery-verification.zh-CN.md)介绍了如何检查保存的结果。
[证据索引](https://github.com/rrrrrredy/research-toolkit-evals)分别列出归档报告、合成对照与模型实测。

[研究指南](docs/research-guide.zh-CN.md) · [文档](docs/README.zh-CN.md) · [参与贡献](CONTRIBUTING.zh-CN.md) · [更新记录](CHANGELOG.zh-CN.md) · [反馈失败案例](https://github.com/rrrrrredy/research-toolkit/issues/new?template=failure-case.yml)
