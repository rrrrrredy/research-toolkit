# Evaluation rubrics

[English](README.md) | [简体中文](README.zh-CN.md)

[Blinded pairwise v2](blinded-pairwise.v2.json) uses located defects and five relative comparisons for the [v4 calibration controls](../README.md#pairwise-calibration). Keep [v1](blinded-pairwise.v1.json) for historical runs. The two earlier seven-dimension rubrics retain their weights, wording and examples.

For new report evaluations, use the [current report-evaluation standard](../../docs/report-evaluation-standard.md): five dimensions, 0–4 or `not_assessed`, with critical errors recorded separately. Semantic review uses LLM reviewers. The older `research_quality.json` references to human review are historical instructions, not current acceptance requirements. Do not pool its weighted results with the current scale.

Dated development bundles retain their original reviewer counts, budgets, failures and repair history. Confirmed defects under an authorized improvement task are repaired in separate versions and rechecked; the historical result is preserved. Astra in a separate context is sufficient unless the task requires otherwise.

Original rubric bytes and study evidence remain unchanged. Reference examples are development material, not reference answers or proof of product effectiveness.

中文：本目录两个七维量表均为历史材料。新评测使用现行五维0–4分标准，由 LLM 评审，不要求人工评审或人工校准。旧文件中的人工、预算、修稿及评审人数表述仅适用于当时研究；保留原文用于解释旧结果，不作为当前流程要求。
