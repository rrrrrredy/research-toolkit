# Research Toolkit for Claude Code

<!-- hosts:start -->
**Entry**　Marketplace plugin or project Skill.  Bundled dispatch driver: `claude`.  [Host capabilities](README.md#capabilities)
<!-- hosts:end -->

## Install the plugin

```sh
claude plugin marketplace add rrrrrredy/research-toolkit
claude plugin install research-toolkit@research-toolkit
```

The first command uses the [GitHub marketplace form](https://code.claude.com/docs/en/plugins/install). For a local checkout, replace `rrrrrredy/research-toolkit` with the absolute repository path. We tested this local form with Claude Code 2.1.133. Run `claude plugin list --json` and look for one enabled entry. If the market is missing, check that you supplied the repository root containing `.claude-plugin/marketplace.json`.

## Update or remove

Run `claude plugin update research-toolkit@research-toolkit` to update. To uninstall and unregister the market, run both commands.

```sh
claude plugin uninstall research-toolkit@research-toolkit
claude plugin marketplace remove research-toolkit
```

In a fresh offline profile, both manifest validations passed. Initial installation, update and repeat installation left one enabled copy. Its 79 files matched the v4.4.0 ZIP. The single Skill under `skills/` resolved to the bundled instructions. The installation check and brief guide passed. After removal both lists were empty. Claude Code marked the inactive cache with `.orphaned_at` and retained 80 files including that marker. Let Claude Code manage those files.

## Standalone Skill

Alternatively, [verify the ZIP](../docs/installation-versioning.md#install-a-version-pinned-skill) and follow the [shared setup](README.md#install-for-repeated-use) for `.claude/skills/research-toolkit`. Invoke `/research-toolkit` in the project. Keep only one installation active. For Claude web chat and Cowork, use the [file route](README.md#use-without-installation). [Skill requirements](https://code.claude.com/docs/en/skills)

For script-managed work, use the [execution adapter](../docs/usage-modes.md#agent-host-execution) with `--host claude`. Native subagents and the adapter follow the same save and review contracts. The installation checks did not invoke a model.
