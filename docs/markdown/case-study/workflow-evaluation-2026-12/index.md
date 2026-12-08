# How four-model trials changed the delivery workflow

In the December 2026 trials on `exp/v4-arch`, some authors drew sound conclusions or finished a first draft and still ran out of room to deliver it. The trials led to direct delivery of independent opinions, clearer tool receipts, and an independent exit check for bounded work. The full v4 workflow stayed experimental.

## 1. What the four batches tested

The four batches recorded **130 author units**. A unit is one author-model, method and task combination within a batch. R6 and R8 reran selected cases to check specific failures. Completion and scoring therefore stay with their own batch.

| Batch | Purpose and coverage | Author units | Delivered | Valid blind readings |
| --- | --- | --- | --- | --- |
| `probe_v4` | 4 models × 4 methods × 6 synthetic source-limited tasks | 96 | 60 | 104 across 52 pairs |
| R6 | Targeted retests of known workflow failures | 5 | 4 | 0 |
| R7 | Held-out author run with 3 models × 3 methods × 3 tasks | 27 | 23 | 0 |
| R8 | Targeted retests of 2 R7 failures | 2 | 2 | 0 |

The probe used `deepseek-flash`, `glm-5.4`, `kimi-k3.1-pro` and `LongCat-2.5`. Each unit shared **250,000 tokens, 1,800 seconds and 120 steps** across the main and child windows. All four methods could use general-purpose child windows. The Google method used a fixed method prompt with the same author model as the other arms.

The probe supplied 52 pairs of completed manuscripts. Each pair used the same author model, task and available sources. A model judge read each anonymous A/B pair in both orders. The GLM authors were judged by DeepSeek and the other authors by GLM. Of 144 possible pairs, 92 lacked a completed manuscript on one or both sides. Failed judging sessions are included in usage accounting and excluded from the 104 valid readings.

## 2. Why a first draft could still miss delivery

The adapter using the frozen v3.1.4 baseline (`2246781`) registered the sources and formal draft, then issued independent assignments, collected their responses and checked whether delivery could proceed. It retained a first draft in 10 units and completed the full delivery workflow in 0 of 24. Budget checks stopped 19 units and provider output was truncated in 5. The full path had to share the same allowance as drafting. These counts describe stops in this adapter and task set.

| Method | Delivered | Budget stops | Truncations | Observed tokens | Tokens per delivery |
| --- | --- | --- | --- | --- | --- |
| v3.1.4 | 0/24 | 19 | 5 | 5,778,679 | — |
| Native | 20/24 | 2 | 2 | 2,013,954 | 100,698 |
| Google method | 22/24 | 2 | 0 | 2,162,354 | 98,289 |
| v4 candidate | 18/24 | 4 | 2 | 3,502,678 | 194,593 |

Tokens per delivery divide all observed author usage, including failed runs and retries, by delivered units. Probe author accounting logged 6 unknown-billing events. The dash marks the arm with zero deliveries.

Among the 17 completed v4–Google pairs, both readings favored v4 in 5, tied in 5, and favored the Google method in 3. In the other 4 pairs, one reading returned a tie and the other picked a side. DeepSeek supplied 3 of the 5 consistent v4 wins and GLM supplied 2. All 6 Kimi units in each of the three delivering arms finished, with zero consistent v4 wins in its paired readings. LongCat delivered 3/6 in v4 and 6/6 in the Google arm. These quality comparisons apply to the manuscripts both arms delivered.

## 3. How the failures changed the released workflow

| Observed failure | What the retest or replay established | Released mechanism |
| --- | --- | --- |
| GLM tried to rewrite a complete independent opinion. | In R6, the GLM and LongCat opinions kept the required table and sealed the review bytes verbatim. | v3.2.0 bound the original and the opinion by raw-byte SHA-256 with `purpose="review_only"`. v3.3.0 gave this path the explicit `review_only` route. |
| DeepSeek repeatedly used SQL to count draft characters. | The count checks fell from 8 to 0 on the R6 retest and the report was delivered. On a separate LongCat test, SQL calls and errors fell from 20 and 16 to 4 and 2. The independent review then truncated. | v3.2.0 added counts and document structure to `draft_structure` and listed authorized tables, columns and material references in SQL error receipts. |
| DeepSeek's R7 revision had positive headroom in a table, while the prose ruled out any increase. | The strict score was 9/10 and the independent check passed. Manual recalculation found the decision error outside the anchors. R8's first formal draft was consistent and passed one independent check with 10/10 anchors. Usage rose from 86,463 to 161,173 tokens. Offline replay covers detection and rechecking of a defective draft. | v3.2.0 made independent review compare margins, thresholds and exclusions in the prose with the table values. |
| Kimi kept full drafts in scratch space during R7. | The unit stopped at 236,246 tokens before saving a formal draft. In R8, it saved the formal draft early while the soft reminder was inactive, checked two successive versions, and delivered at 207,292 tokens. | v3.2.0 documented saving the first complete formal draft and replacing it before delivery. v3.3.0 `standard` uses an independent exit check on the version being delivered. |
| LongCat's R6 check exhausted one output allowance. | The request emitted 65,536 output tokens, including 65,535 reasoning tokens, and produced no usable review. The shared allowance still had 108,032 tokens at dispatch. A completed Kimi review window in R8 used 59,294 tokens across multiple requests. | v3.3.0's optional `reasoning_guard` caps individual requests in configured API reviews. It can retry a reasoning-only truncation once with a narrower prompt within the remaining allowance. The LongCat case is covered by offline replay. |

v3.3.0 separates exploratory research from exit review. `review_only` seals an independent opinion, `standard` checks the current draft of a limited-source task, and `deep` retains the full review path. In the separate release smoke test, a live DeepSeek `standard` revision sealed after one format correction fixed both coverage ranges and passed the read-only delivery check. [v3.2.0 release notes](https://github.com/rrrrrredy/research-toolkit/releases/tag/v3.2.0) · [v3.3.0 release notes](https://github.com/rrrrrredy/research-toolkit/releases/tag/v3.3.0) · [Offline guard replays](https://github.com/rrrrrredy/research-toolkit/blob/26459e0c1d3653a5953b02b2a7f1d540638ab00e/scripts/check_reasoning_guard.py)

## 4. What the held-out sample supports

R7 used DeepSeek, GLM and Kimi. Each arm ran the three source-limited tasks on each model. Strict accuracy computes the frozen anchor score for a unit, assigns zero to undelivered work, then averages with equal task weight.

| Method | Delivered | Strict score, equal task weights | Tokens per delivery |
| --- | --- | --- | --- |
| v4 candidate | 8/9 | 62.59% | 157,748 |
| Google method | 8/9 | 62.59% | 141,909 |
| Native | 7/9 | 61.48% | 130,248 |

v4 passed 2 of the 4 gates for proceeding to blind judging. Completion met the gate and tokens per delivery were 1.11× those of the Google arm, within the cost gate. The 62.59% strict score fell short of the 85% accuracy threshold, and manual recalculation found a decision error. R7 ended before blind judging the 14 pairs with both manuscripts available.

The strict score preserves the specified location, labels, uniqueness, values and supporting evidence. Correct calculations can lose credit when the required presentation is missing. A high anchor score can also coexist with a prose error that changes the decision. The two R8 retests hit 20/20 anchors. Their results remain separate from the frozen R7 scores.

The evidence supports adopting the specific delivery and review mechanisms above. The results apply to the recorded tasks, model configurations and budgets. The full v4 workflow remained on the experimental branch.
