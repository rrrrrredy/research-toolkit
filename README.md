# Research Toolkit

[English](README.md) · [简体中文](README.zh-CN.md) · [MIT](LICENSE)

Research Toolkit helps AI agents turn original evidence into traceable reports. It goes beyond a prompt. A Skill coordinates the work, 40 deterministic Python 3.10+ modules run locally with zero external dependencies, and the engine seals the version that passed independent review.

## Four local checks

| Stage | What the code enforces |
| --- | --- |
| [Freeze originals](scripts/review_assignment.py) | SHA-256 binds the evidence, manuscript and review assignment. Changed inputs invalidate prior approval. |
| [Calculate and preflight](scripts/verify_draft.py) | A restricted AST evaluates `Decimal` expressions with [receipts](scripts/calc_ledger.py). Millisecond-scale preflight catches conflicting values, directions and units in tables and prose. |
| [Isolate reviewers](scripts/reasoning_guard.py) | A non-author context checks the frozen draft. `same_findings()` rejects verdict reversals and dropped findings during format repair. |
| [Seal under lock](scripts/delivery_overlay.py) | `TaskSnapshot` and `OverlayView` validate a zero-copy view of the task tree. Each file replacement is atomic. The completion state goes last. |

<a id="usage"></a>

## Quick start

1. **No installation.** Ask your agent to read [SKILL.md](SKILL.md) at the repository root. Chat alone cannot run local checks or seal a receipt.
2. **Plugin or Skill.** Download `research-toolkit-plugin-v<VERSION>.zip` and `SHA256SUMS` from the [same release](https://github.com/rrrrrredy/research-toolkit/releases/latest). Run `shasum -a 256 -c SHA256SUMS` before [installing the entire folder](docs/quickstart.md).
3. **Local CLI.** Run `python3 scripts/research_workflow.py --help` in the checkout or unpacked folder and follow the [action guide](docs/usage-modes.md#nine-cli-actions).

| Route | When to use it |
| --- | --- |
| `review_only` | Keep a supplied manuscript read-only and return the independent opinion verbatim. |
| `standard` | Write or revise from fixed materials. Require one independent exit review per delivery version. |
| `deep` | Research across sources with separate review groups, independent audit and final acceptance. |

<!-- current-review -->For deep research and the existing full workflow, three independent non-author review groups cover seven content perspectives.<!-- /current-review -->

## Repository and verification

| Path | Contents |
| --- | --- |
| `SKILL*.md`, `references/` | Bilingual entry points and research methods |
| `scripts/` | Production engine, CLI and software checks |
| `plugins/research-toolkit/` | Generated self-contained plugin mirror |
| `agents/`, `integrations/` | Host guides and capabilities |
| `docs/`, `release/` | Operating guides and compatibility policy |
| `tests/fixtures/` | Software controls and saved contract snapshots |

Run `python3 -B scripts/check_project.py --jobs 4` for software checks. The [independent evaluation suite](https://github.com/rrrrrredy/research-toolkit-evals) contains model comparisons, judge calibration and sanitized results. Run `python3 -B scripts/check_evals.py` there for offline validation.
