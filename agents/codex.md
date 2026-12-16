# Research Toolkit for Codex CLI and IDE

<!-- hosts:start -->
**Entry**　Marketplace plugin or project Skill.  Bundled dispatch driver: `codex`.  [Host capabilities](README.md#capabilities)
<!-- hosts:end -->

## Install from a local checkout

Set `TOOLKIT_ROOT` to the absolute path of your Research Toolkit checkout. Use the repository root containing `.agents/plugins/marketplace.json`. A release ZIP contains just the plugin.

```sh
codex plugin marketplace add "$TOOLKIT_ROOT"
codex plugin marketplace list
codex plugin list --available --json
codex plugin add research-toolkit@research-toolkit --json
codex plugin list --json
```

Confirm one installed and enabled entry. If the plugin is missing, check that the listed marketplace root matches your checkout. To remove the plugin and its market, run both commands.

```sh
codex plugin remove research-toolkit@research-toolkit --json
codex plugin marketplace remove research-toolkit
```

In a fresh offline profile, Codex CLI 0.177.4 listed one available plugin. Installation and repeat installation left one enabled copy. Its 79 files matched the v4.4.0 ZIP. The single Skill under `skills/` resolved to the bundled instructions. The installation check and brief guide passed. Removal cleared the lists and the version cache. An empty marketplace folder remained. These checks covered the CLI only and made no model requests.

## Standalone Skill

Alternatively, use the [shared setup](README.md#install-for-repeated-use) with `.agents/skills/research-toolkit`. Run `/skills` or type `$` and select `research-toolkit`. Confirm the path ends in `.agents/skills/research-toolkit/SKILL.md`. Codex may display `research-toolkit:research-toolkit`. Keep only one installation active. [Skill requirements](https://learn.chatgpt.com/docs/build-skills#where-codex-loads-local-skills)

For script-managed work, use the [execution adapter](../docs/usage-modes.md#agent-host-execution) with `--host codex`. Native subagents and the adapter follow the same save and review contracts.
