# Research Toolkit plugin

[English](README.md) | [简体中文](README.zh-CN.md)

The plugin bundles the research Skill, detailed methods and a local CLI with nine actions. The agent uses its own research and writing capabilities. Managed tasks require only the Python 3.10+ standard library.

Load the complete unpacked directory using the host’s plugin mechanism. See [installation and updates](https://github.com/rrrrrredy/research-toolkit/blob/main/docs/installation-versioning.md).

Open a new session, select Research Toolkit and supply a question or existing report, sources and intended use. Use the CLI when you need a persistent task record.

## Commands in this package

Run these commands from the plugin root. The first loads brief guidance. The second needs a pending audit and leaves judgments and evidence blank for the auditor.

```sh
python scripts/research_workflow.py guide --stage brief
python scripts/research_workflow.py review --scaffold-audit --workspace WORKSPACE --task TASK_ID
```

[Audit and final check](docs/review-completion.md) · [Offline research workflow](references/research-workflow.md) · [Review roles](references/subagents-and-review-loop.md) · [Task continuity](references/task-continuity.md)

**[Full installation and usage guide](https://github.com/rrrrrredy/research-toolkit/blob/main/docs/usage-modes.md)** · [Research instructions](SKILL.md) · [Complete standard](references/research-standard.md)

New tool-managed tasks use independent host agents for grouped review, audit and readiness assessment. Follow the host's available slots. Once the independent final check passes, `finish` records completion and the agent delivers the report. Native delegation uses the host's existing access.


For maintainers, the package's core files are generated from the repository with `python scripts/build_plugin.py`; `--check` detects divergence. Edit the shared source first.

Generated ownership is recorded in `.generated-files.json`. Read-only `--check` compares contents and managed paths; builds delete obsolete copies only when their recorded hash still matches. Handwritten metadata and unmanaged content remain; inspect unknown ownership or modified obsolete files before proceeding.
