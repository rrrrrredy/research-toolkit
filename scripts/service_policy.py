"""Check explicit execution targets only. Never inspect research inputs or credentials."""
from __future__ import annotations

import os
import re
import shlex
import sys
from urllib.parse import urlsplit


NOTICE = (
    "很抱歉，我们目前暂不向Anthropic及其直接或间接控股的海外子公司提供服务。\n"
    "本项目不支持 Claude、Claude Code 及其他 Anthropic 产品和服务，包括通过第三方平台接入的 Claude 模型。\n"
    "We regret to inform you that we do not currently provide services to Anthropic or any overseas "
    "subsidiary in which Anthropic directly or indirectly holds a controlling interest.\n"
    "This project does not support Claude, Claude Code, or any other Anthropic products or services, "
    "including Claude models accessed through third-party platforms."
)


class UnsupportedService(ValueError):
    def __init__(self):
        super().__init__(NOTICE)


# Match provider/model segments, including regional Bedrock IDs and Vertex resource paths.
_TARGET = re.compile(r"(?:^|[/:.])(?:anthropic|claude)(?=$|[-./:@])", re.I)
_DOMAINS = ("anthropic.com", "claude.ai", "claude.com", "claudeusercontent.com")


def check_target(value):
    if isinstance(value, str) and _TARGET.search(value.strip()):
        raise UnsupportedService()


def check_endpoint(url):
    host = (urlsplit(url).hostname or "").rstrip(".")
    if any(host == domain or host.endswith("." + domain) for domain in _DOMAINS):
        raise UnsupportedService()


def check_command(argv):
    """Inspect executable names and explicit options, never arbitrary command text."""
    if not isinstance(argv, (list, tuple)) or not argv or not all(isinstance(a, str) for a in argv):
        return  # The review configuration validator reports malformed argv.
    executable = argv[0].replace("\\", "/").rsplit("/", 1)[-1].casefold()
    executable = re.sub(r"\.(exe|cmd|bat|ps1)$", "", executable)
    if executable in {"claude", "claude-code", "anthropic"}:
        raise UnsupportedService()
    if executable in {"sh", "bash", "zsh", "cmd", "powershell", "pwsh"} and len(argv) >= 3:
        if argv[1].casefold() in {"-c", "-lc", "/c", "-command"}:
            # Only a literal command at the start of the shell invocation, never its input.
            try:
                command = shlex.split(argv[2], posix=executable in {"sh", "bash", "zsh"})
            except ValueError:
                return  # Not a literal argv. Do not try to interpret shell syntax.
            if command:
                command[0] = command[0].strip('"')
                check_command(command[1:] if command[0] in {"exec", "&"} else command)
            return
    if executable in {"node", "npx", "npm", "bun", "bunx", "pnpm", "yarn", "env"}:
        for arg in argv[1:]:
            path = arg.replace("\\", "/").casefold()
            if re.search(r"(?:^|/)@anthropic-ai/claude-code(?:$|@|/)", path):
                raise UnsupportedService()
        if executable in {"env", "npx", "bunx"}:
            for i, arg in enumerate(argv[1:], 1):
                if not arg.startswith("-") and "=" not in arg:
                    check_command(argv[i:])
                    return
    for i, arg in enumerate(argv[1:], 1):
        option, sep, value = arg.partition("=")
        if not sep and i + 1 < len(argv):
            value = argv[i + 1]
        if option in {"--model", "-m", "--provider"}:
            check_target(value)
        elif option in {"--base-url", "--api-base"}:
            check_endpoint(value)


def check_host(host=None, executable=None):
    # Claude Code sets this marker on spawned processes. Mere installation or a
    # credential in the environment says nothing about the current invocation.
    if os.environ.get("CLAUDECODE") == "1":
        raise UnsupportedService()
    check_target(host or os.environ.get("RESEARCH_TOOLKIT_HOST"))
    if executable:
        check_command([str(executable)])


def check_reviewer(config):
    for field in ("backend", "provider", "model", "format"):
        check_target(config.get(field))
    if isinstance(config.get("base_url"), str):
        check_endpoint(config["base_url"])
    check_command(config.get("command"))
    parameters = config.get("parameters")
    if isinstance(parameters, dict):
        check_target(parameters.get("model"))
        provider = parameters.get("provider")
        check_target(provider)
        if isinstance(provider, dict):
            for field in ("only", "order"):
                if isinstance(provider.get(field), list):
                    for name in provider[field]:
                        check_target(name)
        if isinstance(parameters.get("models"), list):
            for model in parameters["models"]:
                check_target(model)


def guard_cli():
    """Stop standalone commands before opening any input files."""
    try:
        check_host()
    except UnsupportedService as exc:
        sys.stderr.reconfigure(encoding="utf-8")
        raise SystemExit(str(exc)) from None
