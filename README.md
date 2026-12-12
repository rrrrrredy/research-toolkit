# Research Toolkit

[![MIT License](https://img.shields.io/badge/license-MIT-596259)](./LICENSE) [![Framework checks](https://github.com/rrrrrredy/research-toolkit/actions/workflows/framework-checks.yml/badge.svg)](https://github.com/rrrrrredy/research-toolkit/actions/workflows/framework-checks.yml)

[English](./README.md) · [简体中文](./README.zh-CN.md)

**Research Toolkit helps agents turn evidence into a report and get an independent check before delivery.** Research, revise or continue work in English and Chinese, or request an independent opinion on a draft.

## Does app growth prove that existing viewers switched channels?

| A study of short dramas | How the claim changed |
| --- | --- |
| [First draft](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/microdrama_market_zh/analysis/draft-final.first-complete.md#L6) | App use grew while the national viewer count looked relatively stable. The author concluded that existing viewers were switching channels. |
| [Independent review](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/microdrama_market_zh/reviews/native-full-reviews/adversarial_reasoning/response.json) | The CNNIC survey ended in December 2025. QuestMobile measured app usage in September 2026. Those aggregates cannot track the same viewers across channels. |
| [Revision](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/microdrama_market_zh/final.md#L6) | Migration remains plausible. The data cannot separate new viewers, heavier use and changes in sampling or classification. |

[See the edit](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/microdrama_market_zh/analysis/change-note-full-01.md#L13-L19) · [Read the full Chinese report](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/microdrama_market_zh/final.md) · [Explore the evidence](evals/README.md)

<a id="usage"></a>

## Quick start

**Send a request to your agent.** If it can read the repository, it can start without installation.

```text
Read SKILL.md at https://github.com/rrrrrredy/research-toolkit and consult references as needed.
Research [question] for [reader and purpose]. Use [files, scope, cutoff date or other constraints].
Deliver a complete report with checkable citations. For a review-only request, preserve my draft
and return the independent review.
```

**For repeated use**, download the compact package from the [latest release](https://github.com/rrrrrredy/research-toolkit/releases/latest) and follow [the installation guide](docs/quickstart.md). Release packages match their tags. For development or unreleased changes on `main`, clone the current source.

```sh
git clone --depth 1 https://github.com/rrrrrredy/research-toolkit.git
```

## Which should I use?

Use `review_only` for an opinion on a supplied draft. Use `standard` to write or revise from a bounded set of materials with an independent check of the result. Use `deep` for broad investigation. Researchers can work in parallel while one writer decides how to organize the argument.

<!-- current-review -->For deep research and the existing full workflow, three independent non-author review groups cover seven content perspectives.<!-- /current-review -->

[Research and writing](docs/research-guide.md) · [Host setup](agents/README.md) · [Skill / Plugin / CLI](docs/usage-modes.md) · [Documentation](docs/README.md)

The local CLI runs on the Python 3.10+ standard library alone.

[Contributing](CONTRIBUTING.md) · [Changes](CHANGELOG.md) · [Report a failure](https://github.com/rrrrrredy/research-toolkit/issues/new?template=failure-case.yml)
