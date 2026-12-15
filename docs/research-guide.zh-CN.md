# 研究指南

[English](research-guide.md) | [简体中文](research-guide.zh-CN.md)

[项目介绍](https://github.com/rrrrrredy/research-toolkit/blob/main/README.zh-CN.md) · [开始研究](conduct-research.zh-CN.md) · [安装与工具](usage-modes.zh-CN.md)

Agent 使用 Research Toolkit 开展中英文、多领域长研究与研究写作。任务决定读者、用途和深度，共同方法连接证据、分析、写作与独立审阅。

## 研究请求示例

以下是可用题目，不表示每题都已经执行：

- **行业或政策研究：** 解释行业发展或政策影响，比较不同时期、地区及竞争解释。
- **科学文献综述：** 围绕明确问题综合研究，比较方法、发现、分歧及研究空白。
- **技术路线：** 在给定文档、权限和部署条件下比较 RAG、长上下文与混合路线。
- **投资研究：** 分析行业时机、壁垒、商业模式和反证，区分已发生事实与投资假设。
- **报告更新：** 用新材料或新要求修改已有报告，保留仍成立的分析，并解释判断变化。

单个事实查询、普通翻译或措辞修改通常不需要完整研究任务。长研究需要明确证据、逐步论证、实质协作与独立审阅；较短交付也可能建立在深入研究之上。

## 一条接通的研究路径

[研究流程](conduct-research.zh-CN.md#从零研究的步骤)说明完整执行。四项职责组织已有能力，不对应四个固定 Agent 或四条独立流程。

| 职责 | 负责什么 | 交给下一项工作的内容 |
| --- | --- | --- |
| 任务与上下文 | 当前问题、读者、要求、提纲、主稿及依赖。 | 有效约束、具体问题、相关来源与分析引用。 |
| 证据与分析 | 原文阅读、主张依据、比较、计算、机制和竞争解释。 | 带来源、条件、反证及未决问题的完整推理。 |
| 成稿与修订 | 有意义的论证单元和明确负责人的一份主稿。 | 连贯当前正文、可定位引用及其背后的原始分析。 |
| 审阅与交付 | 独立内容视角、领域专审、审计及最终验收。 | 有定位的发现、独立核对过的修正，再交付完整报告。 |

主 Agent 保持整体问题并处理跨部分判断，研究子 Agent 承担真实生产工作，明确指定的统稿者整合主稿。每次交接保留完整成果和可访问原件；简短摘要说明下一位要读什么、接着做什么，不代替原始分析。

独立问题可以并行研究。后续论证依赖的关键计算或比较前提，先核查再使用。主笔可一次写成全文或分开写，随发现调整提纲。

## 方法各自放在哪里

按当前动作读取所需方法。本指南连接规范原件，不再复制一整套规则。

| 当前需要 | 规范原件 |
| --- | --- |
| 入口与职责 | [SKILL](https://github.com/rrrrrredy/research-toolkit/blob/main/SKILL.zh-CN.md) 与[研究标准](https://github.com/rrrrrredy/research-toolkit/blob/main/references/research-standard.zh-CN.md) |
| 理解需求、提纲与论证展开 | [研究流程](https://github.com/rrrrrredy/research-toolkit/blob/main/references/research-workflow.zh-CN.md) |
| 选择比较、解释、综合或建议方法 | [可选分析视角](https://github.com/rrrrrredy/research-toolkit/blob/main/references/optional-analysis-lenses.zh-CN.md) |
| 面向读者写作，修订时保留含义 | [写作规范](https://github.com/rrrrrredy/research-toolkit/blob/main/references/writing-style.zh-CN.md) |
| 生产委派、独立审阅、审计与验收 | [Agent 职责与交接](https://github.com/rrrrrredy/research-toolkit/blob/main/references/subagents-and-review-loop.zh-CN.md) |
| 保留要求、原始材料与接续研究 | [任务接续](https://github.com/rrrrrredy/research-toolkit/blob/main/references/task-continuity.zh-CN.md) |
| 完成当前成果 | [完成条件](https://github.com/rrrrrredy/research-toolkit/blob/main/references/quality-gates.zh-CN.md) |
| 定位实际失败 | [常见问题](https://github.com/rrrrrredy/research-toolkit/blob/main/references/gotchas.zh-CN.md)与[复盘经验](https://github.com/rrrrrredy/research-toolkit/blob/main/references/postmortem-lessons.zh-CN.md) |

主 Agent、研究者、统稿者和审阅者共用这些原件，各自读取当前任务所需部分，不在每一轮注入所有方法和维护说明。

## 审阅与验收

纯审任务独立核查用户原稿并原样交付意见。常规报告或修订通过一次与版本绑定的出口核查。以下完整评审与验收适用于深度档和已有完整流程。[工具管理档位](usage-modes.zh-CN.md#九个工具何时用何时可忽略)

<!-- current-review -->深度研究与已有完整流程由三个独立的非作者评审组覆盖七个内容视角。<!-- /current-review -->

按需加领域专审。具体分工见[审阅契约](review-completion.zh-CN.md#执行独立工作)。独立审计者核对实质审阅、重要发现及已通过内容的样本。首次最终复查时，另一位独立 Agent 先对当前全文作出判断，再核对审计和实际修订。通过后直接交付成稿。

审计者从实际全文与原始输入选择样本。关键要求、决定性主张、数字、引用、反证及重要处置全部核查；其他抽查有原因和位置。发现问题，沿同源、同指标、同支线或同种改写继续查清。抽查属于审计和验收，不另设一层角色。

作者可以自改或回应争议，但不能代替独立审阅、关闭自己的必改项。保留负评并落实到实际报告。完整内容方法在[角色规范](https://github.com/rrrrrredy/research-toolkit/blob/main/references/subagents-and-review-loop.zh-CN.md)，CLI 记录见[审阅完成](review-completion.zh-CN.md)。

## 任务记录与接续

纯 Skill 利用 Agent 工具已有文件或上下文保留原始要求、来源、分析、稿件和审阅结果，无需复刻固定 CLI 台账；实质独立职责仍然相同。

工具管理任务复用来源／主张记录、任务规格、要求台账、成果与审阅日志。`status` 提供共同输入，`save` 保存成果与依赖，`review` 连接 Agent 工具独立任务，`finish` 在当前验收完成后生成回执。具体字段和调用以[使用指南](usage-modes.zh-CN.md)为准。

已满足但仍适用的要求继续约束改稿。新指令更新受影响要求与工作，不抹去无冲突的原始目标。旧成果和回执保持原版本，接续研究形成新的当前成果。

## 成果应当回答什么

报告回应用户的研究问题与当前有效要求，提供依据、解释、有效比较和范围恰当的结论，保留必要条件、反证与不确定性。报告的组织与表达服务于其目标读者和预期用途；来源处理笔记和交接日志保留在后台材料中，除非用户需要，不挤入正文。

来源数量、完整提纲或记录通过都不能补上稿件缺失的解释。机械工具定位记录和版本问题，独立 Agent 阅读实际报告与证据；工具契约见[交付检查](delivery-verification.zh-CN.md)。

## 报告与已保留证据

- [APIs or browsers](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/docs/case-study/api-or-browser/report.md)及[初稿、来源、审阅处置](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/docs/case-study/api-or-browser/README.md)。
- [国内办公 Agent 报告](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/docs/case-study/report.zh-CN.md)及其[来源与修订档案](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/docs/case-study/office-agents/README.md)。
- [研究更新案例](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/docs/case-study/coding-benchmark-update/README.zh-CN.md)，保留旧稿和真实变化材料。
- [评测现状](https://github.com/rrrrrredy/research-toolkit-evals)区分实际研究、软件检查和尚未测得的效果。历史对照保留各自协议，不充当当前默认研究契约。

声称质量改善时，列明所比较的报告版本及经来源核对的发现；原稿、失败尝试和修订分别保留。

## 仓库与维护

从 [SKILL.md](../SKILL.md) 进入研究方法。[贡献指南](../CONTRIBUTING.zh-CN.md)说明源文件和检查，[证据索引](https://github.com/rrrrrredy/research-toolkit-evals)提供报告与历史实验入口。
