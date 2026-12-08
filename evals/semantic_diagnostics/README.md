# Semantic diagnostic pairs

Current policy (2026-10-13): every case is a real independent task; constructed evidence describes its materials, not whether the task is real. Raw historical prompts and verdicts remain preserved. The September 8 protocol's assertion that Astra cannot independently judge labels it proposed is superseded: Astra in a separate context can perform that review. A task revision or repeated run keeps its original task identity. Changes in assignments, reviewer inputs or acceptance criteria require targeted revalidation.

[English](README.md) | [简体中文](README.zh-CN.md)

The [v1 defect-tag overlay](defect-tags.v1.json) indexes these 23 current examples without changing their original labels or evidence. See the bilingual [necessary-defect definitions](../../docs/necessary-defects.md); these proposed tags are not new independent review results.

The six original bad/control pairs in `cases.json` cover paraphrased filler, irrelevant evidence bindings, denominator swaps, process traces versus useful limitations, retrospective PASS claims, and contract-tier omissions. Fourteen additional pairs in `additional-cases.json` form the historical 20-pair catalog, adding time and unit mismatches, causal overclaims, copied evidence, missing costs, late corrections, justified positive judgments and severity aggregation. English cases include meaningful specificity controls; the original six and their historical model diagnostics are unchanged.

Three new pairs in [`reader-cases-2026-09-10.json`](./reader-cases-2026-09-10.json) bring the current development view to 23. They cover opening priorities, editorial narration in report prose, and timelines that list facts without explaining them. Each states the reader's actual requirement, keeps a close control and preserves useful uncertainty. No phrase blacklist, standard introduction or fixed insight count is implied. A subsequent internal diagnosis used four model reviewers in fresh contexts. It led to the explicit single-seat pricing scope in [the retained reader revision](./reader-revisions-2026-09-11.json). Historical reviews and materials are indexed in the public [data repository](https://github.com/rrrrrredy/agent-trajectory-data/blob/main/docs/PUBLIC-EVALUATIONS.md); the earlier eight calls did not assess these pairs.

These are independent real diagnostic tasks, and their executed model reviews are real tests. The supplied business scenarios are fictional; they do not describe observed company events. The excerpts are development/calibration inputs, not complete reports or a gold quality benchmark. Related cases may share a failure family, and repeated versions or order swaps do not add task families. Each task retains its identity across development and calibration runs.

The paired labels are author-proposed diagnostic hypotheses. Current semantic review uses LLM reviewers; human review or human calibration is not a prerequisite. Review findings require comparison with the supplied evidence. [Eight actual model-review calls](./reviews/2026-09-08/) retain the original twenty-pair review, order/context sensitivity and separate reviews of two corrected cases. Both models originally missed a defect in an author-proposed control: label-check success is not full usability. The deterministic evaluator must continue to report research quality as `not_evaluated`.

Use the current catalog through `python scripts/check_semantic_diagnostics.py --show-current`. It applies [`revisions.json`](revisions.json), the [pricing-scope correction](reader-revisions-2026-09-11.json), then the [October 13 wording revision](wording-revisions-2026-10-13.json). The latest revision changes only four evidence prefixes from “fictional task” to “task using constructed source material”; business facts, candidates and labels are unchanged. Historical case fields remain preserved; explanatory catalog notices are corrected. Each revision binds to its base-case hash. The current view still contains 23 independent tasks; versions and repeated runs do not add tasks. Original reviews and frozen inputs remain unchanged. The [four-task Astra blind recheck](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/repairs/2026-10-13-wording-recheck/README.md) records actual revalidation of these changed inputs. Do not reuse the known-bad old control as a current quality anchor.

中文：新增三组读者审阅样本分别检查开篇是否埋住主要发现、正文是否夹带持续的修稿口吻、时间线是否只有收录而没有解释。当前视图共23组；新增三组已经过内部四模型新上下文诊断，收费对照补清了一个席位、一个月的共同口径，当前视图通过保留修订应用该更正。历史评审与材料的当前公开入口见[数据仓库](https://github.com/rrrrrredy/agent-trajectory-data/blob/main/docs/PUBLIC-EVALUATIONS.zh-CN.md)，旧八次评审没有评过这三组；这次诊断不构成工具箱效果验证，也不新增人工校准前提。这些真实任务使用构造的商业情境；完整历史报告另见上述公开索引。有效限制说明、问句标题或“不是……而是……”等句式本身不判错；判断要回到具体任务和整段表达。

How to use:

Run `python scripts/check_semantic_diagnostics.py` for structural validation and positive/negative data-contract tests. Passing this script does not validate the proposed semantic labels. Actual model reviews, disagreements and any revised labels must be recorded separately.

1. Give a reviewer the evidence and both excerpts in randomized order, without the labels or explanations. Save the mapping privately.
2. Ask for the specific claim, missing condition or reasoning defect, and what the evidence actually permits. Preserve disagreements and review limitations.
3. Reveal the proposed explanation only after the initial review. A model review is a diagnostic opinion, not a measured product-effect conclusion.
4. Critical fact failures must be reported separately; polished structure and procedural points cannot cancel them.
5. Keep the controls: valid uncertainty, a reasoned negative decision, substantial prose, or an honestly labeled stage draft must not fail merely for being cautious or unfinished.

These cases illustrate recurring research failures: broad self-PASS, weak reader navigation, process phrases and a missing decision-reversing comparison. They do not include private raw logs or identify real companies. Structural parsing of the JSON is not evidence that a reviewer detects these failures.

中文：原六组加新增十四组，共二十组成对语义诊断材料，不是新增二十条写作硬规则。正常对照既包括适当保留不确定性，也包括证据允许时作出明确正向判断；不能训练成“越谨慎越正确”。日期化证据包公开了两名非作者模型的八次评审调用：首轮共同漏掉旧正例的可用性分母错误，另有顺序/上下文敏感和严重性分歧。两项保留修订由当前视图应用，旧样本和旧结果不覆盖，不把版本数当题目数。模型同意标签不是准确率；应结合原证据检验判断，不要求另行人工校准。
