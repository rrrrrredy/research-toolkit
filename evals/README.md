# Research evidence and regression inputs

[English](README.md) · [简体中文](README.zh-CN.md)

The [pre-cleanup snapshot](https://github.com/rrrrrredy/research-toolkit/tree/b88f513860b339c596ca1dafa0b3fe3917a6aa3e) is tagged `archive/pre-cleanup-2026-12`. Read manuscripts, original reviews and historical verifiers together at that commit. To reproduce an older check, use its recorded inputs and commands from that snapshot.

## Offline inputs and frozen controls

The 15 long-research cases cover 13 question families. Two additional Tier 2B exercises use fictional, self-contained records for [procurement headroom](cases/quant_headroom_decision_en.json) and [metric polarity](cases/metric_polarity_audit_zh.json). They are workflow-only. Stage the prompt and source pack for the author. Keep the case's `required_table_headers` and `anchor_truth` with the coordinator.

The 291 public-source records refer to 287 distinct digests. Reading notes contain locators. Restoring an original requires matching the frozen digest. From the repository root, use a trusted local directory with the recorded `evidence_path`, `<pack>/<basename>`, basename or `<source_id>.<extension>`. A case selects its whole pack.

```sh
python3 scripts/hydrate_source_packs.py --from-local-dir /path/to/originals --case test_time_compute_en
python3 scripts/hydrate_source_packs.py --verify-only --case test_time_compute_en
python3 scripts/check_eval_source_integrity.py --purpose factual --case test_time_compute_en --cache-dir evals/cache/source_originals
```

The ignored cache holds immutable objects and a local `frozen_snapshot.json` keyed by source ID and expected SHA-256. Text hashes use LF normalization. Raw hashes cover retained bytes. The first object is kept across equivalent newline variants. A mismatch or unavailable item blocks factual use. Without `--cache-dir`, the integrity checker still uses the recorded paths. Only explicit `--fetch` permits public HTTPS retrieval (20 MiB per file, 20-second timeout, three redirects). A current response must match the frozen hash. For a PDF originally captured as text, import the historical extraction locally. Never publish the cache.

### Pairwise calibration

The [v2 rubric](rubrics/blinded-pairwise.v2.json) requires located defects, five relative comparisons and a final preference. Run `python3 scripts/check_judge_calibration_v4.py --self-test`. The [v4 manifest](tasksets/judge-calibration-v4/coordinator-manifest.json) lists 36 packets for 12 independent families. Send only the single anonymous packet for each judgment. Keep the manifest and answer key out of the judge context. These public development controls cannot establish model efficacy.

`score_calibration(judgments, manifest, key)` takes a mapping from full canonical packet SHA-256 to v2 responses. A hit needs a major or fatal defect on the correct side, an exact report excerpt and an exact `S1: quotation`-style source citation covering both anchors, with no accusation against the clean alternative. Counts cover 24 ordered comparisons, 12 identical-report ties and 36 requests. SCR counts reversed preferences or two ties across the 12 swaps. Unresolved pairs earn no consistency credit.

The offline qualification rule requires all 36 responses, both orders detected in at least 10 families, 22 correct preferences, 11 clean ties, at most one falsely accused tie, 11 consistent swaps and at most two unresolved responses. These thresholds are development choices. A position-consistent judge can still miss every defect.

## Where to start

- The [short drama revision](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/reports/microdrama_market_zh/analysis/change-note-full-01.md#L13-L19) recasts viewer migration as a hypothesis. Browse [full case records](https://github.com/rrrrrredy/research-toolkit/tree/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/docs/case-study) for the drafts and checks.
- The [long research study](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-11-09-long-research/README.md) covers 13 questions and 15 reports. In all eight Chinese reports, the second- and third-level headings stayed in the same order from the first full draft through the study’s final version. Heading counts alone cannot establish argument quality or the effect of parallel research. See [four writing examples](../references/writing-style.md#worked-choices-in-research-prose) and the [later editorial revisions](https://github.com/rrrrrredy/research-toolkit/tree/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/repairs/2026-11-10-report-expression).
- In the [four-model trials](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/docs/markdown/case-study/workflow-evaluation-2026-12/index.md), 60 of 96 author runs in the initial probe reached delivery. Budget exhaustion, truncation and repeated checking could stop a task after a draft existed. Targeted reruns used different samples.
- The [historical comparison](https://github.com/rrrrrredy/research-toolkit/blob/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/studies/2026-10-13-before-after/README.md) documents specific changes under the recorded inputs, models and conditions.

## What stays on main

[Tasks](cases/) and [source packs](source_packs/) support offline work. Current checks use [failure fixtures](regression_fixtures/), [valid controls](conformance_fixtures/) and [contract inputs](contract_fixtures/). The last group retains a saved request, receipt, four pairs of drafts with repetition repairs, a private-citation pair, older task definitions and [length samples](https://github.com/rrrrrredy/research-toolkit/tree/b88f513860b339c596ca1dafa0b3fe3917a6aa3e/evals/diagnostics/2026-10-13-feedback-probes). Run `python scripts/check_project.py` at the repository root without fetching any archive.

[Contribute a failure case](https://github.com/rrrrrredy/research-toolkit/issues/new?template=failure-case.yml) with shareable inputs, observed behaviour and the expected result. Remove private information. Keep new study findings, key tables and necessary regression inputs on the main branch. Link large public outputs, logs and drafts as versioned release assets with SHA-256 checksums. Keep local runs under `evals/runs/`.
