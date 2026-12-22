# Research Toolkit

[English](README.md) · [简体中文](README.zh-CN.md) · [MIT](LICENSE)

> We regret to inform you that we do not currently provide services to Anthropic or any overseas subsidiary in which Anthropic directly or indirectly holds a controlling interest.
>
> This project does not support Claude, Claude Code, or any other Anthropic products or services, including Claude models accessed through third-party platforms.

**Start with just a topic.** Your AI agent finds primary sources, checks claims and figures, and obtains independent review. The report shows where each key finding came from and where the evidence runs out.

<a id="usage"></a>

## Quick start

Give your agent the topic and ask it to read [SKILL.md](SKILL.md). Add the decision, audience or deadline if you know them. You can also [install the Skill or plugin](docs/quickstart.md) or [start a local task](docs/usage-modes.md).

| What you need | Route | What happens |
| --- | --- | --- |
| Start from a direction or gather new evidence | `deep` | The agent scopes the question, checks originals and counterevidence, then arranges independent review, audit and acceptance. |
| Write or revise from fixed materials | `standard` | The writer uses only authorized inputs. A non-author checks each delivery version. |
| Get an independent opinion | `review_only` | Reviewers leave the manuscript untouched. You receive their opinion verbatim. |

Your host agent or configured model backend supplies web search and separate reviewer contexts. Local calculations, draft checks and delivery records require a terminal and Python 3.10+ with no third-party packages.

## Four local checks

- [Lock the reviewed version](scripts/review_assignment.py). The toolkit records file paths and fingerprints for originals and drafts. A changed input invalidates its approval.
- [Check the numbers](scripts/verify_draft.py). The toolkit records precise calculations and flags conflicting figures, units and directions. Enforced checks block hard errors.
- [Focus the next review](scripts/review_concurrency.py). Reuse eligible reviews of unchanged sections, check affected work again and limit concurrent requests to the available budget.
- [Verify before sealing](scripts/delivery_overlay.py). Validate the proposed delivery together, replace files individually and mark completion last.

<!-- current-review -->By default, Contract 3 assigns three independent non-author groups to review seven content perspectives in deep research and the full workflow.<!-- /current-review -->

[Contract 4](docs/compatibility.md) requires explicit selection. It keeps all seven perspectives and independent acceptance, with a risk-based audit.

## Explore

[Research guide](docs/research-guide.md) · [Hosts](agents/README.md) · [CLI](docs/usage-modes.md#nine-cli-actions) · [Documentation](docs/README.md)

Run `python3 -B scripts/check_project.py --jobs 4` for software checks. The [independent evaluation suite](https://github.com/rrrrrredy/research-toolkit-evals) holds model comparisons, calibration and offline replays.
