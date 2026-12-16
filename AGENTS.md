# Working on Research Toolkit

**Running research?** Start with [SKILL.md](SKILL.md) or [中文版](SKILL.zh-CN.md). **Developing or testing the toolkit?** Follow the contribution and verification rules below.

Start with [CONTRIBUTING](CONTRIBUTING.md) and [REVIEW](REVIEW.md). For changes to research behavior, read [SKILL.md](SKILL.md) and the relevant method under `references/`.

- Edit the source. The CLI and plugin share `scripts/research_workflow.py`. Review assignments are bound to manuscripts in `scripts/host_review.py`.
- Pair the English and Chinese entry points, host overview, quickstart, reference methods and four bundled operating guides. Maintain individual host cards and release material in English. `integrations/capabilities.json` supplies the host matrix and `docs/claims.json` supplies the shared review statement. Keep client-specific setup in `agents/` and shared setup in its README.
- Treat `plugins/research-toolkit/` as generated. Rebuild with `python scripts/build_plugin.py` after changing its inputs.
- Software test inputs live under `tests/fixtures/`. Keep model comparisons, judge calibration and their records in the [independent evaluation suite](https://github.com/rrrrrredy/research-toolkit-evals). Release notes live under `docs/releases/`.
- Run `python scripts/check_project.py` or `make check` with the Python 3.10+ standard library. Use the version and host actually exercised when describing a result.
