# Research Toolkit for Antigravity

<!-- hosts:start -->
**Entry**　Plugin ZIP or project Skill.  [Host capabilities](README.md#capabilities)
<!-- hosts:end -->

## Install the plugin ZIP

[Verify and extract the release ZIP](../docs/installation-versioning.md#install-a-version-pinned-skill). Place the entire extracted `research-toolkit` directory, including hidden files, at one of these [plugin locations](https://antigravity.google/docs/plugins/).

- For this workspace, use `.agents/plugins/research-toolkit/`.
- For all workspaces, use `~/.gemini/config/plugins/research-toolkit/`.

The same directory is available at `plugins/research-toolkit/` in a checkout. Look for `plugin.json` directly inside the installation directory. The [plugin layout](https://antigravity.google/docs/build-plugins/) includes one `skills/research-toolkit/SKILL.md` entry. Its `../../SKILL.md` link stays inside the plugin. If the entry is missing, check for an extra `research-toolkit/` directory.

We verified the v4.4.0 structure and all 79 files in a temporary copy of the global layout. The installation check and `python3 scripts/research_workflow.py guide --stage brief` passed. We did not test desktop UI loading or run the Antigravity CLI.

## Standalone Skill

Alternatively, follow the [shared setup](README.md#install-for-repeated-use) for `.agents/skills/research-toolkit`. Open the workspace and ask Antigravity to use `research-toolkit`. Enable only one copy. [Skill requirements](https://antigravity.google/docs/skills)
