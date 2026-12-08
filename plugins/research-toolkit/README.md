# Research Toolkit plugin

[English](README.md) | [简体中文](README.zh-CN.md)

One installation bundles the research Skill, detailed methods and nine local MCP tools. The agent clarifies the brief, researches and writes with its own capabilities. When task management is needed, the bundled MCP exposes the same local operations as the CLI.

Install the complete unpacked [version-pinned release package](https://github.com/rrrrrredy/research-toolkit/blob/main/docs/installation-versioning.md#install-a-version-pinned-skill) using the host's plugin mechanism. The manifests use `mcp run`. Install `requirements-mcp.txt` with Python 3.10+ and make sure the host can find that environment’s `mcp` command. If the host cannot select that interpreter, connect MCP separately using the absolute virtual-environment interpreter path.

Open a new session, select Research Toolkit, and confirm the nine `research_*` tools appear. Supply a question or existing report, sources and intended use; the agent uses the complete research methods. Installing the plugin makes tools available; it does not require creating a managed task for every report.

## Commands in this package

Run these from the unpacked plugin root. The audit command uses a task with a pending audit. It prints the original findings, locations and requirements, leaving judgments and evidence to the auditor. Setup previews the target path and hooks. New installations start with usage recording off. For a task saved at `work/tasks/gpai`, pass `--workspace work/tasks --task gpai`.

```sh
python scripts/research_workflow.py review --scaffold-audit --workspace WORKSPACE --task TASK_ID
python scripts/research_workflow.py setup --host codex --project . --dry-run
```

[Audit and final check](docs/review-completion.md) · [Usage setup](docs/usage-data.md) · [Offline research workflow](references/research-workflow.md) · [Review roles](references/subagents-and-review-loop.md) · [Task continuity](references/task-continuity.md)

**[Full installation and usage guide](https://github.com/rrrrrredy/research-toolkit/blob/main/docs/usage-modes.md)** · [Research instructions](SKILL.md) · [Complete standard](references/research-standard.md)

New tool-managed tasks use independent host agents for grouped review, audit and readiness assessment. Follow the host's available slots. Once the independent final check passes, `finish` records completion and the agent delivers the report. Native delegation uses the host's existing access.

Basic usage recording is off on new installations. The package's host hooks record operations only when recording is enabled. Sharing a report requires separate consent. [Usage data and controls](docs/usage-data.md).

The portable `plugin.json` / `mcp.json` and Codex-compatible `.codex-plugin/plugin.json` / `.mcp.json` start the same implementation. MCP is local stdio, not a hosted HTTPS endpoint. The package includes no credentials. Mechanical checks do not certify research quality.

For maintainers, the package's core files are generated from the repository with `python scripts/build_plugin.py`; `--check` detects divergence. Edit the shared source first.

Generated ownership is recorded in `.generated-files.json`. Read-only `--check` compares contents and managed paths; builds delete obsolete copies only when their recorded hash still matches. Handwritten metadata and unmanaged content remain; inspect unknown ownership or modified obsolete files before proceeding.
