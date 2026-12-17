"""Verify an offline tag build, a release candidate or the published release."""
import sys

if __name__ == "__main__" and sys.version_info < (3, 10):
    raise SystemExit(f"Python {sys.version.split()[0]} detected. Research Toolkit requires Python 3.10+. "
                     "Run with a newer interpreter such as /usr/local/bin/python3.")

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import tempfile
import zipfile

import build_plugin
import check_installation
import check_stdlib_runtime
import check_version

ROOT = Path(__file__).resolve().parents[1]
REPO = "rrrrrredy/research-toolkit"
SHA = re.compile(r"[0-9a-f]{40}")
PLATFORMS = ("validate", "minimum-python", "windows-runtime")
FIELDS = "databaseId,workflowDatabaseId,headSha,headBranch,event,displayTitle,status,conclusion,url"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def command(*args, cwd=ROOT, **env):
    result = subprocess.run(args, cwd=cwd, capture_output=True, encoding="utf-8", errors="replace",
                            env=dict(os.environ, **env))
    if result.returncode:
        # Do not echo private replay output or authentication details.
        label = Path(args[2]).name if args[0] == sys.executable else " ".join(args[:3])
        summary = [s for s in result.stdout.splitlines() if s.startswith(("FAIL ", "FAILED: "))]
        raise ValueError(f"{label} exited {result.returncode} " + ", ".join(summary[:8]))
    return result.stdout.strip()


def git_sha(ref, cwd=ROOT):
    value = command("git", "rev-parse", "--verify", "--end-of-options", ref, cwd=cwd)
    require(SHA.fullmatch(value), f"Expected a full SHA for {ref}")
    return value


def clean_head(directory):
    require(not command("git", "status", "--porcelain", cwd=directory),
            f"Uncommitted changes in {directory.name}")
    return git_sha("HEAD", directory)


def check_metadata(expected_tag):
    errors = check_version.check(ROOT, release=True) + check_version.check_upgrade_support(ROOT)
    require(not errors, "\n".join(errors))
    different = build_plugin.build(check=True)
    require(not different, "Plugin differs from sources " + ", ".join(different))
    tag = "v" + (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    require(expected_tag is None or expected_tag == tag, f"Expected tag must match VERSION ({tag})")
    return tag


def check_sums(archive):
    data = archive.read_bytes()
    sums = archive.with_name("SHA256SUMS").read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    require(sums == f"{digest}  {archive.name}\n".encode("ascii"), "Invalid SHA256SUMS")
    return dict(filename=archive.name, bytes=len(data), sha256=digest,
                sums_bytes=len(sums), sums_sha256=hashlib.sha256(sums).hexdigest())


def unpack(archive, dest):
    names = {*build_plugin.payload(), build_plugin.MANIFEST, "plugin.json", ".codex-plugin/plugin.json", ".claude-plugin/plugin.json",
             "README.md", "README.zh-CN.md"}
    expected = {"research-toolkit/" + name for name in names}
    with zipfile.ZipFile(archive) as bundle:
        entries = bundle.infolist()
        for entry in entries:
            path = PurePosixPath(entry.filename)
            require(not path.is_absolute() and ".." not in path.parts and "\\" not in entry.filename
                    and entry.orig_filename == entry.filename, "Unsafe ZIP path")
            require(entry.external_attr >> 16 == (stat.S_IFREG | 0o644), "Unexpected ZIP file type or permissions")
            require(entry.date_time == (1980, 1, 1, 0, 0, 0), "Unexpected ZIP timestamp")
        require(len(entries) == len(expected) and set(bundle.namelist()) == expected,
                "Incorrect ZIP layout or duplicate entries")
        # Only write allowlisted names, into a new directory, after validating all entries.
        dest.mkdir()
        for entry in entries:
            target = dest / entry.filename
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(bundle.read(entry))
    plugin = dest / "research-toolkit"
    for file in ("SKILL.md", "SKILL.zh-CN.md", "VERSION", "LICENSE", "plugin.json",
                 ".codex-plugin/plugin.json", ".claude-plugin/plugin.json", "skills/research-toolkit/SKILL.md"):
        require((plugin / file).is_file(), f"Missing plugin file {file}")
    for folder in ("references", "docs", "scripts"):
        require((plugin / folder).is_dir(), f"Missing plugin directory {folder}")
    return plugin, len(entries)


def check_packages(archive, rebuilt, tag, ref):
    require(archive.name == rebuilt.name == f"research-toolkit-plugin-{tag}.zip", "Incorrect ZIP filename")
    info = check_sums(archive)
    require(info == check_sums(rebuilt) and archive.read_bytes() == rebuilt.read_bytes()
            and archive.with_name("SHA256SUMS").read_bytes() == rebuilt.with_name("SHA256SUMS").read_bytes(),
            "Package differs from deterministic rebuild")
    plugin, count = unpack(archive, archive.parent / "unpacked")
    if ref == "HEAD":
        commit, payload = check_installation.reference_payload(ROOT, ref)
        result = check_installation.compare_payload(plugin, payload)
    else:
        result = json.loads(command(sys.executable, "-B", "scripts/check_installation.py", str(plugin),
                                    "--reference", ref, "--json"))
        commit = result["reference_commit"]
    require(result["payload_matches"], "Installation differs from Git reference")
    guide = check_stdlib_runtime.isolated(plugin, str(plugin), "guide", "--stage", "brief")
    reviewer = check_stdlib_runtime.isolated(plugin, str(plugin), "check-reviewer")
    require(guide.get("stage") == "brief" and guide.get("guidance")
            and reviewer.get("status") == "host_native", "Unexpected isolated CLI response")
    return dict(info, files=count, reference_commit=commit, payload_matches=True,
                guide=guide["stage"], reviewer=reviewer["status"], identical=True)


def tag_ci(expected_tag=None):
    tag = check_metadata(expected_tag)
    with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
        package = check_packages(build_plugin.package(Path(first)), build_plugin.package(Path(second)), tag, "HEAD")
    return dict(tag=tag, package=package)


def remote_refs(args, sha, tag=None):
    wanted = {"refs/heads/" + branch: sha for branch in ["main", *args.sync_branch]}
    if tag:
        ref = "refs/tags/" + tag
        obj = git_sha(ref)
        require(obj != sha and git_sha(ref + "^{commit}") == sha, "Expected an annotated tag on HEAD")
        wanted.update({ref: obj, ref + "^{}": sha})
    lines = command("git", "ls-remote", "--", args.remote, *wanted).splitlines()
    actual = {key: value for value, key in (line.split() for line in lines)}
    for key, value in wanted.items():
        require(actual.get(key) == value, f"Remote ref mismatch {key} expected {value}, found {actual.get(key)}")
    return actual


def gh(repo, *args):
    return command("gh", *args, "--repo", repo)


def api(path):
    return json.loads(command("gh", "api", path))


def workflow(repo, filename, branch, head, jobs, *, candidate=None, run_id=None):
    event = "workflow_dispatch" if candidate else "push"
    if candidate or run_id is not None:
        workflow_id = api(f"repos/{repo}/actions/workflows/{filename}")["id"]
    if run_id is None:
        rows = json.loads(gh(repo, "run", "list", "--workflow", filename, "--commit", head,
                             "--branch", branch, "--event", event, "--json", FIELDS, "--limit", "50"))
        if candidate:
            # Choose by identity and recency only. A newer failed or pending
            # dispatch must never be hidden by an older successful one.
            rows = [r for r in rows if r["workflowDatabaseId"] == workflow_id
                    and (r["headBranch"], r["event"], r["headSha"]) == (branch, event, head)
                    and candidate in r["displayTitle"]]
            rows.sort(key=lambda r: r["databaseId"], reverse=True)
        require(rows, f"No matching {filename} run for {candidate or head}")
        run_id = rows[0]["databaseId"]
        workflow_id = rows[0]["workflowDatabaseId"]
    run = json.loads(gh(repo, "run", "view", str(run_id), "--json", FIELDS + ",jobs"))
    require((run["databaseId"], run["workflowDatabaseId"], run["headSha"], run["headBranch"], run["event"],
             run["status"], run["conclusion"]) == (run_id, workflow_id, head, branch, event, "completed", "success"),
            f"Wrong or unsuccessful {filename} run {run_id}: {run['status']} / {run['conclusion']}")
    if candidate:
        require(candidate in run["displayTitle"], f"Wrong candidate for {filename} run {run_id}")
    urls = {}
    for name in jobs:
        matching = [j for j in run["jobs"] if j["name"] == name]
        require(len(matching) == 1 and matching[0]["conclusion"] == "success",
                f"Missing or unsuccessful job {name} in run {run_id}")
        urls[name] = matching[0]["url"]
    return dict(id=run_id, url=run["url"], head=head, jobs=urls)


def eval_ci(args, sha, evals_sha, *, pinned=False):
    repo = args.evals_github_repo
    result = workflow(repo, "eval-checks.yml", "main", evals_sha, ("offline",),
                      candidate=None if pinned else sha, run_id=None if pinned else args.evals_run_id)
    log = gh(repo, "run", "view", str(result["id"]), "--log")
    # gh prefixes each log line with job, step and UTC timestamp.
    lines = [re.sub(r"^[^\t]*\t[^\t]*\t[0-9T:.-]+Z ", "", line) for line in log.splitlines()]
    for name, expected in (("VERIFIED_TOOLKIT_SHA", sha), ("VERIFIED_EVALS_SHA", evals_sha)):
        markers = [line for line in lines if line.startswith(name + "=")]
        require(markers == [f"{name}={expected}"], f"Missing or conflicting {name} in {result['url']}")
        result[name] = expected
    return result


def local_check(directory, script, *flags, **env):
    output = command(sys.executable, "-B", "scripts/" + script, *flags, cwd=directory,
                     PYTHONDONTWRITEBYTECODE="1", **env)
    return output.splitlines()[-1] if output else "exit 0"


def pre_tag(args):
    sha = clean_head(ROOT)
    report = tag_ci(args.expected_tag)
    require(report["package"]["reference_commit"] == sha, "HEAD changed while packaging")
    report["version"] = local_check(ROOT, "check_version.py", "--release", "--self-test")
    report["project"] = local_check(ROOT, "check_project.py", "--jobs", "4")
    suite = args.evals_repo.resolve()
    require(not suite.is_relative_to(ROOT) and (suite / "scripts/check_evals.py").is_file(),
            "Expected a separate evaluation suite checkout")
    evals_sha = clean_head(suite)
    flags = ["--require-local-replays"] if args.require_local_replays else []
    report["evals"] = local_check(suite, "check_evals.py", *flags, RESEARCH_TOOLKIT_ROOT=str(ROOT))
    report["strict_replays"] = args.require_local_replays
    if args.check_remote_ci:
        report["refs"] = remote_refs(args, sha)
        report["main_ci"] = workflow(args.repo, "framework-checks.yml", "main", sha, PLATFORMS)
        report["candidate_ci"] = eval_ci(args, sha, evals_sha)
    require(clean_head(suite) == evals_sha and clean_head(ROOT) == sha, "Checkout changed during verification")
    return report


def post_release(args):
    sha = clean_head(ROOT)
    tag = check_metadata(args.tag)
    report = dict(tag=tag, refs=remote_refs(args, sha, tag))
    report["main_ci"] = workflow(args.repo, "framework-checks.yml", "main", sha, PLATFORMS)
    report["tag_ci"] = workflow(args.repo, "framework-checks.yml", tag, sha, ("release-metadata",))
    release = json.loads(gh(args.repo, "release", "view", tag, "--json", "isDraft,isPrerelease,tagName,url,assets"))
    require(release["tagName"] == tag and release["isDraft"] is False and release["isPrerelease"] is False,
            "Expected a published stable release with the requested tag")
    if not args.no_require_latest:
        require(api(f"repos/{args.repo}/releases/latest")["tag_name"] == tag, "Release is not Latest")
    report["release"] = release["url"]
    report["latest_checked"] = not args.no_require_latest
    filename = f"research-toolkit-plugin-{tag}.zip"
    require(sorted(asset["name"] for asset in release["assets"]) == ["SHA256SUMS", filename],
            "Unexpected release asset list")
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as local:
        gh(args.repo, "release", "download", tag, "--dir", tmp, "--pattern", filename, "--pattern", "SHA256SUMS")
        report["package"] = check_packages(Path(tmp) / filename, build_plugin.package(Path(local)), tag, tag)
        require(report["package"]["reference_commit"] == sha, "Tag changed during verification")
    if args.check_evals_pinned:
        pinned = api(f"repos/{args.evals_github_repo}/git/ref/heads/main")["object"]["sha"]
        require(SHA.fullmatch(pinned), "Invalid evaluation repository HEAD")
        report["pinned_ci"] = eval_ci(args, sha, pinned, pinned=True)
    require(clean_head(ROOT) == sha, "HEAD changed during verification")
    return report


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--stage", choices=("tag-ci", "pre-tag", "post-release"), required=True)
    parser.add_argument("--expected-tag")
    parser.add_argument("--tag")
    parser.add_argument("--evals-repo", type=Path, default=ROOT.parent / "research-toolkit-evals")
    parser.add_argument("--require-local-replays", action="store_true")
    parser.add_argument("--check-remote-ci", action="store_true")
    parser.add_argument("--repo", default=REPO)
    parser.add_argument("--evals-github-repo", default=REPO + "-evals")
    parser.add_argument("--remote", default="origin")
    parser.add_argument("--sync-branch", action="append", default=[])
    parser.add_argument("--evals-run-id", type=int)
    parser.add_argument("--no-require-latest", action="store_true")
    parser.add_argument("--check-evals-pinned", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.stage == "post-release" and not args.tag:
        parser.error("--stage post-release requires --tag")
    if args.evals_run_id is not None and not args.check_remote_ci:
        parser.error("--evals-run-id requires --check-remote-ci")
    if (args.require_local_replays or args.check_remote_ci) and args.stage != "pre-tag":
        parser.error("Local replay and candidate CI flags require --stage pre-tag")
    if (args.tag or args.no_require_latest or args.check_evals_pinned) and args.stage != "post-release":
        parser.error("Release flags require --stage post-release")
    if args.expected_tag is not None and args.stage == "post-release":
        parser.error("Use --tag for post-release verification")
    return args


def main(argv=None):
    args = parse_args(argv)
    try:
        if args.stage == "tag-ci":
            result = tag_ci(args.expected_tag)
        elif args.stage == "pre-tag":
            result = pre_tag(args)
        else:
            result = post_release(args)
        report = dict(stage=args.stage, ok=True, **result)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError,
            zipfile.BadZipFile, RuntimeError) as exc:
        report = dict(stage=args.stage, ok=False, error=str(exc))
    if args.json:
        print(json.dumps(report, sort_keys=True))
    else:
        print("PASS" if report["ok"] else "FAIL", args.stage)
        for name, value in report.items():
            if name not in ("stage", "ok"):
                print(name, json.dumps(value, ensure_ascii=False) if isinstance(value, dict) else value)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
