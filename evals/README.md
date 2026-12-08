# Research evidence and regression inputs

[English](README.md) · [简体中文](README.zh-CN.md)

The [pre-cleanup snapshot](https://github.com/rrrrrredy/research-toolkit/tree/b88f513860b339c596ca1dafa0b3fe3917a6aa3e) is tagged `archive/pre-cleanup-2026-12`. Read manuscripts, original reviews and historical verifiers together at that commit. To reproduce an older check, use its recorded inputs and commands from that snapshot.

## Where to start

- The [short drama revision](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/microdrama_market_zh/analysis/change-note-full-01.md#L13-L19) recasts viewer migration as a hypothesis. Browse [full case records](https://github.com/rrrrrredy/research-toolkit/tree/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/docs/case-study) for the drafts and checks.
- The [long research study](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/README.md) covers 13 questions and 15 reports. In all eight Chinese reports, the second- and third-level headings stayed in the same order from the first full draft through the study’s final version. Heading counts alone cannot establish argument quality or the effect of parallel research. See [four writing examples](../references/writing-style.md#worked-choices-in-research-prose) and the [later editorial revisions](https://github.com/rrrrrredy/research-toolkit/tree/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/repairs/2026-11-10-report-expression).
- In the [four-model trials](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/docs/markdown/case-study/workflow-evaluation-2026-12/index.md), 60 of 96 author runs in the initial probe reached delivery. Budget exhaustion, truncation and repeated checking could stop a task after a draft existed. Targeted reruns used different samples.
- The [historical comparison](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-10-13-before-after/README.md) documents specific changes under the recorded inputs, models and conditions.

## What stays on main

[Tasks](cases/) and [source packs](source_packs/) support offline work. Current checks use [failure fixtures](regression_fixtures/), [valid controls](conformance_fixtures/) and [contract inputs](contract_fixtures/). The last group retains a saved request, receipt, four pairs of drafts with repetition repairs, a private-citation pair, older task definitions and [length samples](https://github.com/rrrrrredy/research-toolkit/tree/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/diagnostics/2026-10-13-feedback-probes). Run `python scripts/check_project.py` at the repository root without fetching any archive.

[Contribute a failure case](https://github.com/rrrrrredy/research-toolkit/issues/new?template=failure-case.yml) with shareable inputs, observed behaviour and the expected result. Remove private information. Keep new study findings, key tables and necessary regression inputs on the main branch. Link large public outputs, logs and drafts as versioned release assets with SHA-256 checksums. Keep local runs under `evals/runs/`.
