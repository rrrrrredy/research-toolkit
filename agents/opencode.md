# OpenCode: use the complete research methods

[English](opencode.md) | [简体中文](opencode.zh-CN.md)

<!-- hosts:start -->
**Entry**　Native project Skill, with skill permission enabled.  Bundled dispatch driver: `opencode`.  [Host capabilities](README.md#capabilities)
<!-- hosts:end -->

Use the [shared setup and troubleshooting steps](README.md#install-for-repeated-use) with `.opencode/skills/research-toolkit`.

Start OpenCode in this project and ask it to load the `research-toolkit` skill. Skill discovery must be enabled and its permission must not be `deny`. This directory works with the documented [V2 skill layout](https://opencode.ai/v2/docs/skills) too. [Official skill requirements](https://opencode.ai/docs/skills).

For script-managed work, use the shared [Agent execution adapter](../docs/usage-modes.md#agent-host-execution) with `--host opencode`. Native subagent tools also use the same work/save/review contracts. Both paths use OpenCode's login and model configuration.
