# Research Toolkit documentation

## Start from a topic

Give the agent a direction. Scout primary sources and counterevidence before dividing the work. Choose `deep` for a topic or new evidence, `standard` to write or revise from fixed materials, or `review_only` to obtain an independent opinion on a read-only manuscript.

From the toolkit directory, choose one shell. Replace the topic and choose a fresh task name. Keep the workspace outside the toolkit.

POSIX

```sh
printf '%s\n' '{"task":"study","language":"en","route":"deep","brief":{"question":"Replace with your topic"}}' | python3 scripts/research_workflow.py start --workspace ../research-work --request -
```

Windows PowerShell

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
'{"task":"study","language":"en","route":"deep","brief":{"question":"Replace with your topic"}}' | python -X utf8 scripts/research_workflow.py start --workspace ../research-work --request -
```

Check `ready_for_collection`. With only a topic, use context to fill in the audience, purpose, scope, output, depth and evidence standard before formal collection.

## Guides

- [Install and start](quickstart.md)
- [First study or revision](conduct-research.md)
- [Research methods and collaboration](research-guide.md)
- [Agents and installation paths](../agents/README.md)
- [Skill, plugin, CLI and task records](usage-modes.md)
- [Independent review and acceptance](review-completion.md)
- [Delivery verification](delivery-verification.md)
- [Resume after a failure](failure-handling.md)
- [Versions and updates](installation-versioning.md)
- [Compatibility](compatibility.md)
- [Study results and archives](https://github.com/rrrrrredy/research-toolkit-evals)
- [Contributing](../CONTRIBUTING.md)
