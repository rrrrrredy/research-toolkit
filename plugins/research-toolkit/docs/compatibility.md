# Version and compatibility policy

[English](compatibility.md) | [简体中文](compatibility.zh-CN.md)

> We regret to inform you that we do not currently provide services to Anthropic or any overseas subsidiary in which Anthropic directly or indirectly holds a controlling interest.
>
> This project does not support Claude, Claude Code, or any other Anthropic products or services, including Claude models accessed through third-party platforms.

## Install or upgrade a release

Choose Skill, Plugin or CLI. Keep the task workspace separate. Remove host registrations for the old local server and recording scripts, then install the complete package in a fresh directory. Call the corresponding CLI action, for example `python scripts/research_workflow.py status --workspace WORKSPACE --task TASK`. Saved review contracts 1, 2, 3 and 4 can continue. Version 5 uses review contract 3 by default for new full reports and retains delivery receipt `schema_version: 1`.

## Upgrading to v5

Install the new package in a fresh directory to avoid retaining obsolete plugin files. Only Codex and OpenCode have bundled dispatch drivers. Remove unsupported host and review settings before starting work. Check the new configuration with `python scripts/research_workflow.py check-reviewer`.

Use `status` from a supported environment to inspect older tasks. Preserve the recorded owners, manuscripts and approvals. Sessions tied to a retired driver cannot resume. Use an explicit handoff where the workflow permits one, or start a new task with the original materials. The service policy does not change the [MIT license](../LICENSE).

## Current review contract

Choose `deep` for a topic or fresh evidence. The full workflow defaults to Contract 3 with three non-author review groups, independent audit and acceptance. For bounded open research or a cost-constrained full report, select `"review_contract": 4` explicitly at creation. Two groups cover all seven perspectives, risk triggers an audit, and independent acceptance and evidence standards stay intact. Fixed-input `standard` and read-only `review_only` keep separate independent checks. Saved tasks retain their assignments and completion rules. Start a separate task to switch routes.

## The v2 completion contract

v2 kept one research entry and the existing Skill, CLI and plugin forms. Its completion contract required separate independent content perspectives, independent audit and final acceptance. Author self-review or a merged-perspective result cannot satisfy a saved v2 plan. That change to the earlier completion rules warranted a major version.

The public operation names and saved source, claim, requirement and artifact formats are reused. Native-agent assignments and handoffs extend those operations. Python 3.10+, the `research-toolkit` Skill name and package entry points remain supported.

## Continue saved work

Preserve the task directory, original reports, review replies, input snapshots and receipts before continuing. Read current work through `status`; reuse sources, analysis, stable IDs and still-effective requirements. Keep earlier completed artifacts intact and save the continued report separately.

An unchanged historical completion remains inspectable under its recorded contract. When continuing research toward a new delivery, use the applicable review plan and complete the independent roles and substantive work still missing. Do not create a new research task merely to copy all records, relabel author checks as independent, or fabricate missing executions.

Research uses one shared entry across the supported interfaces. Start tasks and request guidance without the old CLI `--profile` or JSON `profile` argument. Saved source, claim, requirement and artifact records remain readable. Old author checklists remain original files, not an executable completion route or approval of a new delivery. Use the original release to inspect its historical completion behavior; continue current work through independent review, audit and final checking.

## Public compatibility

Documented CLI operation names, arguments, response fields and exit meanings are the public interface. New optional fields may be added; clients should tolerate unfamiliar optional response fields. Removing a supported entry, changing a field's type/meaning or tightening a promised completion contract is a breaking change.

Internal helpers and diagnostic wording may change. Engineering fixes may reject input already forbidden by the documented contract. Input changes retain their source/version consequences; updating the installed version alone does not rewrite completed research or rerun historical studies.

## Version numbers and updates

Following [Semantic Versioning](https://semver.org/):

| Release type | Use |
| --- | --- |
| Patch, for example `2.0.1` | Compatible fixes, clarifications and packaging corrections. |
| Minor, for example `2.1.0` | Compatible additional functionality. |
| Major, for example `2.0.0` | A changed public compatibility promise, with affected behavior and continuation instructions documented. |

Update the complete installed package and retain task data. Root `VERSION`, plugin manifests, packaged version and release notes and changelog agree when a version is published. Tags and historical evaluation records retain their original identities. Dataset repositories keep their own version sequence.

The original 1.x compatibility baseline began at 1.0.0 and preserved v0.2.7 task behavior. Existing 1.x releases remain available under their original tags; this page does not alter what their recorded runs did.
