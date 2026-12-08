# Contributing

[English](CONTRIBUTING.md) | [简体中文](CONTRIBUTING.zh-CN.md)

Contribute changes that improve research methods, make the workflow easier to follow, catch demonstrated failures, or strengthen the evidence behind the project's claims. Explain the problem and show how the change addresses it. Keep standalone orchestration products outside this repository.


The i18n sync workflow leaves a non-blocking PR reminder when only one of a README, SKILL, CHANGELOG, CONTRIBUTING or existing paired top-level method, usage or agent guide changes; include `[i18n-skip]` in the PR description to skip it (and remove an existing reminder).

Run `python scripts/check_project.py` or `make check` with Python 3.11+ and `requirements-mcp.txt`. [Repository guide](AGENTS.md) · [Review guidance](REVIEW.md) · [Design decisions](docs/en/rfcs/README.md).

## Start with a failure case

[**Submit a failure case**](https://github.com/rrrrrredy/research-toolkit/issues/new?template=failure-case.yml) without changing code. Include the research question, expected and observed result, an original report excerpt, available sources and review configuration; include the recorded version when reproducing an older task. Remove private or identifying material before posting. Reproducible cases with original material can become regressions after review; see the [case contribution process](evals/README.md).

## Good first issue ideas

These are small contribution ideas, not a list of already-open Issues. Pick a concrete problem and send a PR, or discuss the scope in a failure-case Issue.

| Idea | A useful first contribution |
| --- | --- |
| Clarify a confusing instruction | Improve the English and Chinese wording together in README, `agents/` or the usage guide; check the linked example. |
| Improve an agent setup card | Reproduce a loading problem, cite the agent tool's official requirements and add one focused troubleshooting step to both language versions. |
| Add a regression fixture | Turn an accepted failure case into a small new fixture with a valid control; preserve existing labels and frozen study inputs. |
| Improve an existing adapter's setup | Fix an installation example or configuration diagnostic for an existing adapter, with a reproducible command and bilingual guidance. |

## Authority And Scope

- `SKILL.md` is the agent entry point into one shared research standard. Keep its essential constraints consistent with the detailed rules in `references/research-standard.md` and the supporting references; maintain the Chinese versions alongside them.
- README files, agent adapters, plugins, and examples are distribution or explanation layers. They must not introduce competing protocol rules.
- Mechanical conformance, semantic research quality, loading checks, and general framework efficacy are separate claims and must be reported separately.

## Before Opening A Change

1. State the concrete failure, adoption problem, or evidence gap.
2. Prefer the smallest change that affects an observable result.
3. Prefer a clear, correct implementation. Identify the affected behavior and relevant failure modes, then reuse existing verification where it covers them.
4. Preserve a valid control so the checker cannot improve by rejecting everything. Documentation-only changes need checks of their claims, examples and links, without new test cases.
5. Use synthetic or rights-cleared data. Sanitized internal summaries are workflow seeds, not public factual authority.
6. Preserve frozen study inputs after runs begin; identify later changes as a separate version.

## Verification

Choose release numbers using the [current compatibility policy](docs/compatibility.md). Preserve documented interfaces and saved-work compatibility; document migration steps for a breaking major release.

Compile or build the affected code and complete mandatory repository checks. Choose any additional verification for the changed behavior or demonstrated failure, reusing existing coverage. Workflow changes may need an end-to-end scenario; deterministic parsing, path or state behavior may be better covered by a focused check. Preserve the inputs, commands and outputs needed to reproduce a result. Documentation changes do not by themselves require a new research run or test suite.

Do not repeat passing checks that add no information or automatically stack reviews, version comparisons or research-task reruns. Report the checks actually run and their results, including any execution errors.

Run `python scripts/build_plugin.py` to refresh affected package files, then `python scripts/check_project.py` at the repository root. See the [local checks](scripts/check_project.py) and [cross-platform CI](.github/workflows/framework-checks.yml). When changing the host inventory or public review facts, refresh the corresponding views with `python scripts/check_agent_matrix.py --write` or `python scripts/check_claim_consistency.py --write`.

Keep study findings and necessary regression inputs on main. Publish large public records as Release attachments with SHA-256 checksums. The [evidence index](evals/README.md) links to original reports, reviews and their historical verification scripts.

Changes to `scripts/run_evals.py` must preserve result schema semantics: `conformance_status`, `conformance_score`, and `conformance_flags` are mechanical; `research_quality_status` cannot become a quality verdict without a separately designed and calibrated evaluation.

The CLI and MCP require Python 3.10 or later. CI checks the minimum version on Linux and the main runtime suite on Linux/Windows with Python 3.12. Use the same interpreter to install `requirements-mcp.txt` and run `check_mcp_contract.py`. To check generated plugin files, run `python scripts/build_plugin.py --check`.

Report test methods, fixture cases, independent task families, model–task pairs and API attempts as different units. Inherited tests can appear in multiple suites; adding suite totals does not produce a count of independent controls. A bilingual file or heading count is not a semantic translation review: inspect the changed rules, examples and limitations in both languages.

## Pull Request Evidence

Include:

- the failure or use case addressed;
- files and contract fields changed;
- exact checks run and their outcomes;
- for changed checker behavior, the relevant failing example and valid control;
- limitations and any intentionally deferred work.

For a repair, show the failing case, actual change and relevant checks. Existing user and development tasks are usable; Astra can review in a separate context. Comparing with and without the Toolkit is optional and must describe its actual tasks, versions, resources and failures; it is not a prerequisite for a repair PR.

## Source Preparation Helper

[Stored HTML extraction](docs/source-extraction.md) documents an optional, offline source-preparation tool. It preserves raw publication/version metadata beside extracted text without adding review requirements or changing frozen inputs.

<a id="reader-entry-points-and-distribution"></a>

## User Entry Points And Distribution

Both READMEs show the same documented revision and link to the current guides.

This repository supplies the reusable Skill. If a particular environment needs a plugin or another installation package, package the same Skill and link back here instead of maintaining a second protocol. Environment-specific setup belongs in `agents/`; it must not imply that the framework is tailored to one vendor or that setup instructions establish research quality.

Release tags reuse successful main-branch Framework checks for the exact tagged commit. The tag job verifies this association and the package metadata; it does not repeat the full suite.
