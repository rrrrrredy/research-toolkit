"""Offline policy checks through the real CLI, packaged Skill and review transports."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from check_cli_workflow_contract import BRIEF, ENV, PACKAGED, SCRIPTS, call, files
from unittest.mock import patch


NOTICE = (
    "很抱歉，我们目前暂不向Anthropic及其直接或间接控股的海外子公司提供服务。",
    "本项目不支持 Claude、Claude Code 及其他 Anthropic 产品和服务，包括通过第三方平台接入的 Claude 模型。",
    "We regret to inform you that we do not currently provide services to Anthropic or any overseas subsidiary in which Anthropic directly or indirectly holds a controlling interest.",
    "This project does not support Claude, Claude Code, or any other Anthropic products or services, including Claude models accessed through third-party platforms.",
)


def blocked(scripts, env, entry, *args):
    # Invalid input must never win over the policy, even in stream or file mode.
    result = subprocess.run([sys.executable, "-B", "-X", "utf8", str(scripts / entry), *args],
                            env=env, input="not JSON", capture_output=True, text=True,
                            encoding="utf-8", timeout=20)
    output = result.stdout + result.stderr
    if entry == "research_workflow.py":
        output = json.loads(result.stdout)
        assert output.get("status") == "blocked" or output.get("ok") is False, output
        output = json.dumps(output, ensure_ascii=False)
    assert result.returncode and "Traceback" not in output and all(s in output for s in NOTICE), (args, output)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        env = {k: v for k, v in ENV.items() if not k.startswith(("RESEARCH_TOOLKIT_", "CLAUDE_CODE_"))
               and k not in ("CLAUDECODE", "CODEX_THREAD_ID")}
        env.update(ANTHROPIC_API_KEY="test", PATH=tmp, HOME=tmp, USERPROFILE=tmp)
        command = root / ("claude.exe" if os.name == "nt" else "claude")
        command.touch(mode=0o755)
        workflow = "research_workflow.py"
        host_args = ("--workspace", tmp, "--task", "case", "--request", str(root / "missing.json"))
        for host in ("claude", "claude-code"):
            blocked(SCRIPTS, env, "research_host.py", "--host", host, *host_args)
        blocked(PACKAGED, env, "research_host.py", "--host", "opencode", "--executable", str(command), *host_args)
        blocked(PACKAGED, dict(env, RESEARCH_TOOLKIT_HOST="claude"), "research_host.py", *host_args)
        active = dict(env, CLAUDECODE="1")
        blocked(SCRIPTS, active, workflow, "start", "--workspace", tmp)
        blocked(PACKAGED, active, "research_host.py", "--host", "codex", *host_args)
        blocked(PACKAGED, active, "material_calculation.py", "--task-root", tmp)
        old = dict(env, RESEARCH_TOOLKIT_REVIEW_BACKEND="claude")
        blocked(SCRIPTS, old, workflow, "check-reviewer")
        blocked(SCRIPTS, old, workflow, "review", "--stream", "--workspace", tmp)
        blocked(PACKAGED, old, workflow, "start", "--request", str(root / "missing.json"))
        generic = dict(env, RESEARCH_TOOLKIT_REVIEW_BACKEND="generic",
                       RESEARCH_TOOLKIT_REVIEW_BASE_URL="https://openrouter.ai/api/v1")
        for model in ("claude-sonnet-4", "anthropic/claude-3", "anthropic.claude-v2",
                      "us.anthropic.claude-3-5-sonnet-v2:0", "publishers/anthropic/models/claude-opus-4@latest"):
            blocked(SCRIPTS, dict(generic, RESEARCH_TOOLKIT_REVIEW_MODEL=model), workflow, "check-reviewer")
        path = root / "config.json"
        configured = dict(env, RESEARCH_TOOLKIT_REVIEW_CONFIG=str(path))
        entry = dict(backend="generic", model="other", base_url="https://review.example/v1")
        for extra in (dict(provider="anthropic"), dict(base_url="https://API.Anthropic.com.:443/v1"),
                      dict(base_url="https://platform.claude.com/v1"), dict(base_url="https://claude.ai"),
                      dict(backend="claude"), dict(format="claude-json"),
                      dict(backend="command", command=[str(command), "-p"]),
                      dict(backend="command", command=["bash", "-lc", "exec claude -p"]),
                      dict(backend="command", command=["npx", "@anthropic-ai/claude-code", "-p"])):
            path.write_text(json.dumps({"reviewers": [dict(entry, id="valid")],
                                        "auditor": dict(entry, id="audit", **extra)}), encoding="utf-8")
            blocked(PACKAGED, configured, workflow, "review", "--workspace", tmp,
                    "--request", str(root / "missing.json"))
        assert not (root / "case").exists()

        # A stale credential, an installed binary, source prose, a hostname lookalike
        # and a recorded producer are not requests to execute a service.
        topic = "Anthropic / Claude"
        task = root / "case"
        with patch.dict(ENV, dict(generic, RESEARCH_TOOLKIT_REVIEW_MODEL="other",
                                  RESEARCH_TOOLKIT_REVIEW_BASE_URL="https://api.anthropic.com.example/v1"),
                        clear=True):
            started = call(root, "start", dict(task="case", brief=dict(BRIEF, question=topic), route="deep"))
            assert started["review_readiness"]["status"] == "unverified"
            (task / "source.md").write_text(topic, encoding="utf-8")
            call(root, "save", dict(task="case", sources=[dict(source_id="S1", title=topic,
                 url="https://www.anthropic.com/research", source_type="primary", read_scope="full_text",
                 read_evidence="source.md")]))
            call(root, "save", dict(task="case", draft=dict(path="report.md", content=topic,
                 host_task="claude:archived", main=True, complete=True)))
        before = files(task)
        with patch.dict(ENV, old, clear=True):
            status = call(root, "status", {"task": "case"}, packaged=True)
            assert status["progress"]["brief"]["question"] == topic
        blocked(PACKAGED, env, "research_host.py", "--host", "claude", "--workspace", tmp,
                "--task", "case", "--complete")
        assert files(task) == before
        print("PASS: blocked hosts, models, endpoints and old reviewers before input. "
              "Allowed research on the provider and read-only history in the packaged CLI.")


if __name__ == "__main__":
    main()
