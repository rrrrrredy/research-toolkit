# Grok Bot: use the complete research methods

[English](grok-bot.md) | [简体中文](grok-bot.zh-CN.md)

<!-- hosts:start -->
**Entry**　Provide instructions; save a private skill after the task.  [Host capabilities](README.md#capabilities)
<!-- hosts:end -->

Use a private Grok Bot conversation for the [research request](../docs/conduct-research.md). The request contains the repository URL, `SKILL.md` entry, a complete research request. If the Bot cannot open repository files, provide their text and the required references through the [general input guide](README.md#use-without-installation).

Provide the research question, audience, scope and existing material. Deliver the complete report at the requested depth with usable citations; save working records separately.

## Use the toolkit

Send:

```text
Read the supplied research-toolkit/SKILL.md and load complete methods as needed.
Research question: [Question, audience and purpose.]
Scope and depth: [Coverage, information cutoff and length requirements.]
Existing material: [Sources or an existing report.]
Develop evidence, comparisons, explanations and synthesis. Deliver the complete
report with usable citations. Identify inaccessible required material without
inventing its contents.
```

## Reuse the method

After a successful task, ask the Bot to save the research method as a private skill called `research-toolkit`, preserving the complete reference methods. After upgrading Toolkit, refresh the private skill from that version’s `SKILL.md` and references, replacing the cached instructions and examples as a whole; current research has one entry. Use the current [evals entry](https://github.com/rrrrrredy/research-toolkit-evals) for testing, rather than selecting a mode from archived pilots. Recheck file access when reusing it.

The [official Grok Bot guide](https://docs.x.ai/grok-bot/skills-routines-and-automations) documents saved skills and the desktop `/` selector. If a saved skill is missing, check **Marketplace → Your plugins → Manage plugins and skills → Private skills**.
