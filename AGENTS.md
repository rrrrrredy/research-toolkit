# Working on Research Toolkit

Start with [CONTRIBUTING](CONTRIBUTING.md) and [REVIEW](REVIEW.md). For changes to research behavior, read [SKILL.md](SKILL.md) and the relevant method under `references/`.

- Edit the source. The CLI and MCP share `scripts/research_workflow.py`. Review assignments are bound to manuscripts in `scripts/host_review.py`.
- Keep English and Chinese entry points paired. `integrations/capabilities.toml` supplies the host matrix and `docs/claims.toml` supplies the shared review statement. Keep client-specific setup in `agents/` and shared setup in its README.
- Treat `plugins/research-toolkit/` as generated. Rebuild with `python scripts/build_plugin.py` after changing its inputs.
- For everyday work, search the relevant source directories first. Open `evals/` for cases, fixtures or evidence and `docs/releases/` for release work. [Evidence and archives](evals/README.md) links to original manuscripts, signed reviews and historical checks.
- Run `python scripts/check_project.py` or `make check` with Python 3.11+ and `requirements-mcp.txt`. Use the version and host actually exercised when describing a result.
