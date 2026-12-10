# 写作风格

[English](writing-style.md) | [简体中文](writing-style.zh-CN.md)

起草、重写或定稿前阅读本页。

需要具体判断如何展开、删减或修订论证时，按需阅读[取舍示范](writing-style.zh-CN.md#研究段落的取舍示范)。

<!-- method:writing -->
## 叙述立场

按约定的读者和文体写作。说清发生了什么、谁提供了这个说法、它怎样影响判断。区分观察与推断，把限定条件写在受影响的判断旁。

## 文章结构

按读者理解问题的顺序组织全文。短短几段也能解决一个难题，长篇材料也可能只列了事实。两节之间需要读者自己推断的关系，可以在判断发生变化的地方写清楚。跨主题综合可参考[组稿](research-workflow.zh-CN.md#9-组稿)。

## 篇幅与决策用途

任务有篇幅要求或需要计数时，按约定口径核对终稿，注明结果和统计范围。未指定口径时说明采用的口径。压缩篇幅先删重复背景，保留必要推理。

需要支持决策时，按全部有效约束比较方案，说明什么变化会让建议改变。用户要行动计划时，结合人员、时间和资源把第一步写到可执行。拟议目标给出基线、风险或服务要求等依据，和实测结果分开表述。

## 删冗余，保留理解所需关系

同一对象和指标沿用同一名称。比如“62% 的人工修改缺少原因码”，分母是人工修改次数，无法据此推算全部任务中有多少经过人工修改。正文、表格和摘要里的统计对象、单位和方向都要一致。

修订时改准原判断，沿着推理找到随之变化的结论。保留未受影响的分析、归属和可用链接。具体写出什么条件会改变答案，反复提醒“仍有局限”通常可以删去。

不为字数或指标凑篇幅，有明确篇幅要求时在定向修订后重测实际字数。不得把增长预测写成已有需求或既成事实，缺失测量值标为未知。

<!-- /method:writing -->

<!-- method:writing-examples -->
## 研究段落的取舍示范

以下取材于[归档中文报告](https://github.com/rrrrrredy/research-toolkit/tree/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/)。调整段落位置的建议是编辑示范，原稿保持原样。

**保留值得单独推演的小节。** [前置仓算例](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/instant_retail_warehouses_zh/final.md#L289-L303)里，新仓一天接到 500 单，其中 300 单从旧仓转来。整个网络日单从 900 增至 1,100，分摊后月利润却从 25,340 元变为亏损 65,140 元。单说新仓卖得好，会把开仓是否划算这个问题答反。这里值得留下完整推导。

**把事实放回它能解释的问题里。** [微短剧报告](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/microdrama_market_zh/final.md#L123-L129)讨论红果取消金币，读者要知道省下的奖励能否抵过流失的广告收益。这一节可以收在同批用户的复访和净广告贡献上。紧接着的真人剧扶持预算，移到平台会采购哪些内容时再讲。

**在同一任务里比较。** 逐家介绍功能，读者还得自己拼出差异。[Personal Agent 修订稿](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/personal_agents_zh/final.md#L51-L58)把同一趟旅行交给千问、Manus 和 Gemini，比较谁能进入账户、能代办到哪一步、付款后拿什么核对。原有小节里就能把差异讲清楚。

**把限定写进判断。** [推理预算算例](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/test_time_compute_zh/final.md#L143)中，只说“费用可能波动”没有交代决策后果。生成 7 个候选、工具重试 2 次就要 0.10020 美元。若每题硬上限是 0.10 美元，重试前要先扣除在途费用预留，能完成的候选数和对应成功率都会受影响。
<!-- /method:writing-examples -->

<!-- method:language-style -->
## 中文长文

用自然、直接的中文。行业术语在能说得更准时保留。按问题决定详略。

## 英文长文

使用具体名词和动词，写清证据通向判断的理由。

## 去过程化表达

内部操作留在工作记录里，读者需要了解时再说明。保留来源归属、必要的不确定性，以及说明转折或因果的表达。重复使用准确的术语有助于读者跟住同一概念。

## 参考资料

按任务约定引用。导出报告时，把仅在聊天中可用的引用换成可核查的标题、网址与具体位置。用户没有要求时，本地路径和内部编号留在记录里。
<!-- /method:language-style -->
