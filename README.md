# Research Toolkit

[English](README.md) · [简体中文](README.zh-CN.md) · [MIT](LICENSE) · [Framework checks](https://github.com/rrrrrredy/research-toolkit/actions/workflows/framework-checks.yml) · [Latest release](https://github.com/rrrrrredy/research-toolkit/releases/latest)

**Give an agent a research question, a decision and the original evidence. Get a report whose claims, calculations and independent review you can trace.**

A prompt alone cannot verify which draft was approved. The [Skill](SKILL.md) guides the work and a local state machine controls delivery.
The [40 runtime modules](scripts/build_plugin.py) run on Python 3.10+ with the standard library alone.
The host supplies the writer and separate reviewers. The CLI freezes what they read, checks their replies and seals the approved version.

## What keeps a draft from passing on the writer’s word?

| Local check | What the managed workflow enforces |
| --- | --- |
| [Frozen evidence](scripts/review_assignment.py) | SHA-256 binds the originals and manuscript to the review input, then binds each assignment to its version. The raw reply has its own SHA-256 digest. Its execution record must match the assignment. Changed files invalidate approval. |
| [Arithmetic and preflight](scripts/verify_draft.py) | A restricted AST evaluates expressions with `Decimal` and records [calculation receipts](scripts/calc_ledger.py). Preflight checks table arithmetic, inequality boundaries, metric direction, private citation markers and repeated paragraphs. The [reference fixture](docs/releases/v4.0.0.md) ran in under 50 ms at p95. |
| [Independent review](scripts/reasoning_guard.py) | A separate reviewer checks the frozen draft. `same_findings()` rejects a verdict reversal or a dropped finding during format repair. Guarded calls track reservations, in-flight requests, settlement, release and unknown billing atomically. |
| [Delivery under lock](scripts/delivery_overlay.py) | `TaskSnapshot` and `OverlayView` validate candidate bytes in memory without copying the task tree. Publication replaces the terminal state last, atomically. [Crash tests](scripts/check_delivery_equivalence.py) recovered 20/20 interruptions with zero false completions. |

A chat without terminal access can use the Skill as text in Skill-only mode. That mode has no local checks or sealed receipt.
A clean preflight cannot establish that a claim is true. An independent reviewer still has to read the evidence.

## Two claims that changed the decision

| Stage | Did short-drama viewers switch channels? | Can the team stop checking missing attachments? |
| --- | --- | --- |
| Draft | App use grew while the national audience looked steady. Existing viewers must have switched. | “Completeness fell 3.6%. Cancel reinspection.” The dashboard mixes up a rate and its complement. |
| Check | The reviewer compared CNNIC’s December 2025 survey with QuestMobile’s September 2026 app figures. Neither aggregate follows the same people across channels. | Preflight flags the reversed direction. Recalculation gives 84/1,000 → 48/1,000 missing. The independent reviewer must check a second condition at both sites. |
| Decision | Switching is plausible. New viewers, heavier use and sampling changes could also explain the figures. | Keep reinspection. Completeness **rose 3.6 percentage points**. Missing rates rose at both sites, from 10% to 12% and from 2% to 3%. |

The first example is an [archived draft](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/microdrama_market_zh/analysis/draft-final.first-complete.md#L6), [independent review](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/microdrama_market_zh/reviews/native-full-reviews/adversarial_reasoning/response.json) and [revision](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/microdrama_market_zh/final.md#L6) in Chinese.
The second is a [synthetic decision case](https://github.com/rrrrrredy/research-toolkit-evals/blob/main/evals/cases/metric_polarity_audit_zh.json) with [three frozen records](https://github.com/rrrrrredy/research-toolkit-evals/blob/main/evals/source_packs/metric_polarity_audit_synthetic/sources.jsonl).
The lower-risk site took a larger share of orders. With the previous mix, the current missing rate would be **10.2%**, above the previous 8.4%.
The rule requires an overall rate at or below 5% **and** no increase at either site.

<a id="usage"></a>

## Quick start

### 1. Ask an agent to read the Skill

If the agent can open the repository, send this request without installing anything.

```text
Read SKILL.md at https://github.com/rrrrrredy/research-toolkit and load the relevant references.
Help [reader] decide [question] using [authorized files and date range].
Show the decisive calculations, cite the originals and state what remains uncertain.
Arrange an independent review before delivering the report.
```

For an opinion only, ask the reviewer to preserve your manuscript and return its findings.

### 2. Install the plugin or Skill

Download `research-toolkit-plugin-v<VERSION>.zip` and `SHA256SUMS` from the [same release](https://github.com/rrrrrredy/research-toolkit/releases/latest).
In a clean download folder, substitute your chosen version below.

```sh
shasum -a 256 -c SHA256SUMS &&
  unzip research-toolkit-plugin-v4.0.2.zip -d toolkit-release
```

Load the entire `toolkit-release/research-toolkit/` directory as a plugin, or install its root Skill with the bundled references and scripts.
See [installation and Windows checks](docs/installation-versioning.md) and [host setup](agents/README.md).

### 3. Run the local CLI

From a checkout or the unpacked plugin directory, inspect the available actions and the briefing guide.

```sh
python3 scripts/research_workflow.py --help
python3 scripts/research_workflow.py guide --stage brief --language en
```

Use `start` to open a task, `save` to register work and `status --view summary` to resume.
`check-draft` observes by default. Add `--enforce` to block on Tier A findings.
`review` prepares or records independent work. `finish` checks the current version before publishing its receipt.
The [CLI and host guide](docs/usage-modes.md) explains how the host supplies independent execution.

## Which should I use?

| Route | Choose it when | What comes back |
| --- | --- | --- |
| `review_only` | You already have a manuscript and want a second opinion. | The independent opinion with the original left untouched. |
| `standard` | You have a bounded set of originals for a report or revision. | A manuscript checked against those originals, with a fresh review after a material change. |
| `deep` | The question needs investigation across sources or competing explanations. | A report with separate research, review, audit and acceptance work. |

<!-- current-review -->For deep research and the existing full workflow, three independent non-author review groups cover seven content perspectives.<!-- /current-review -->

Full reports default to Contract 3. Contract 4 remains opt-in.
The [review contract](docs/review-completion.md) explains who can approve a draft and what happens after a rejection.

## Inspect a result

Start with `final.md` and the cited originals. For a managed report, compare the approved artifact with `state/final_delivery.json`.
The [delivery guide](docs/delivery-verification.md) explains how to verify the saved result.
The [evidence index](https://github.com/rrrrrredy/research-toolkit-evals) separates archived reports, synthetic controls and model evaluations.

[Research guide](docs/research-guide.md) · [Documentation](docs/README.md) · [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [Report a failure](https://github.com/rrrrrredy/research-toolkit/issues/new?template=failure-case.yml)
