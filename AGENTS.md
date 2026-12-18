# Research Toolkit

## Running Research

- Read [SKILL.md](SKILL.md) first, or [SKILL.zh-CN.md](SKILL.zh-CN.md) for Chinese.
- Choose `deep` for a topic or new evidence, `standard` for fixed materials, or `review_only` for an opinion on an unchanged manuscript.
- Keep task folders, sources and reports outside this repository.
- Use independent non-author review even without a terminal. Disclose any checks you could not run.
- For local records and sealed delivery, follow the [CLI quick card](docs/usage-modes.md#cli-quick-card) or [中文速查卡](docs/usage-modes.zh-CN.md#cli-速查卡).

## Developing & Testing the Toolkit

Start with [CONTRIBUTING](CONTRIBUTING.md) and [REVIEW](REVIEW.md). For changes to research behavior, read [SKILL.md](SKILL.md) and the relevant method under `references/`.

- Edit the source. The CLI and plugin share `scripts/research_workflow.py`. Review assignments are bound to manuscripts in `scripts/host_review.py`.
- Pair the English and Chinese entry points, host overview, quickstart, reference methods and four bundled operating guides. Maintain individual host cards and release material in English. `integrations/capabilities.json` supplies the host matrix and `docs/claims.json` supplies the shared review statement. Keep client-specific setup in `agents/` and shared setup in its README.
- Treat `plugins/research-toolkit/` as generated. Rebuild with `python scripts/build_plugin.py` after changing its inputs.
- Software test inputs live under `tests/fixtures/`. Keep model comparisons, judge calibration and their records in the [independent evaluation suite](https://github.com/rrrrrredy/research-toolkit-evals). Release notes live under `docs/releases/`.
- Run `python scripts/check_project.py` or `make check` with the Python 3.10+ standard library. Use the version and host actually exercised when describing a result.
