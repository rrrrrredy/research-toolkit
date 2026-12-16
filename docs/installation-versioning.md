# Installation identity and safe updates

The repository and Skill are both named [research-toolkit](../README.md).

An installation pinned to an older commit keeps that commit's content and Skill name. To use the renamed version, update to the chosen new commit, place it in a `research-toolkit` Skill directory, and check the files with the command below. Keep only the intended version enabled for a task. Recorded experiments retain their original names and hashes.

Use one repository and one normative SKILL. A release, an installed copy, a locally edited variant and the version used by an experiment can legitimately differ; identify each separately.

## Choose one installation per host

[Codex](../agents/codex.md) and [Claude Code](../agents/claude-code.md) can install from a marketplace. Register the repository root, which contains both market listings. Each points to `./plugins/research-toolkit`. The CLI checks used a local checkout. To reproduce a specific release, use a checkout of that tag.

[Antigravity](../agents/antigravity.md) takes the entire directory from the verified ZIP, including hidden files. Its desktop UI was not tested. The ZIP contains no marketplace. Its `skills/research-toolkit/SKILL.md` loads `../../SKILL.md` inside the plugin. Keep the directory intact for plugin use. Skip the standalone Skill installation below if you already enabled a plugin.

<a id="install-a-version-pinned-skill"></a>

## Install a version-pinned Skill

Prefer the compact package from a [tagged release](https://github.com/rrrrrredy/research-toolkit/releases). Download that release's `research-toolkit-plugin-v<VERSION>.zip` and `SHA256SUMS`. It includes the complete Skill, references and runtime helpers. Use the root `research-toolkit/SKILL.md` for standalone use or the complete unpacked directory for plugin installation.

In the folder containing both downloads, replace `CHOSEN_VERSION` with the version you downloaded, then verify the checksum and unpack into a new staging directory.

```bash
shasum -a 256 -c SHA256SUMS &&
  unzip research-toolkit-plugin-vCHOSEN_VERSION.zip -d toolkit-release
```

```powershell
$archive = 'research-toolkit-plugin-vCHOSEN_VERSION.zip'
$record = Get-Content -LiteralPath SHA256SUMS |
    Where-Object { ($_ -split '\s+', 2)[1] -eq $archive }
if (-not $record -or (Get-FileHash -LiteralPath $archive).Hash -ne ($record -split '\s+', 2)[0]) {
    throw 'Research Toolkit package checksum did not match.'
}
Expand-Archive -LiteralPath $archive -DestinationPath toolkit-release
```

Create a `research-toolkit` directory in the Skill root listed for [your agent tool](https://github.com/rrrrrredy/research-toolkit/blob/main/agents/README.md). From `toolkit-release/research-toolkit`, copy `SKILL.md`, `SKILL.zh-CN.md`, `VERSION`, `LICENSE` and the `docs/`, `references/` and `scripts/` directories into it. The expected layout is `<skill-root>/research-toolkit/SKILL.md`. For an existing installation, compare and back it up using the [update steps](#update-without-losing-local-work) first. A tagged package contains the files published for that version. For a fix available only on `main`, use its public commit instead.

To obtain the same packaged files at a specific public commit before a new Release, use a sparse shallow checkout in a staging directory. Replace `FULL_COMMIT_SHA` with the intended commit.

```bash
git clone --depth 1 --filter=blob:none --no-checkout -c core.longpaths=true https://github.com/rrrrrredy/research-toolkit.git toolkit-source
git -C toolkit-source sparse-checkout set --no-cone "/plugins/research-toolkit/"
git -C toolkit-source fetch --depth 1 origin FULL_COMMIT_SHA
git -C toolkit-source checkout --detach FETCH_HEAD
```

Copy the same Skill files and directories from `toolkit-source/plugins/research-toolkit`. Use the [installation comparison](#verify-content-not-just-a-label) from a trusted clone containing the reference commit when comparing an existing installation against that revision.

## Verify content, not just a label

From a trusted clone containing the intended release commit:

```bash
python scripts/check_installation.py /path/to/installed/research-toolkit --reference <full-commit-sha>
```

The command is read-only. It compares SKILL.md, all reference Markdown, the delivery and review-completion checkers, and their record guides against actual Git object contents, normalizing only text newlines. It does not trust an installed Git HEAD, README version or INSTALLATION.json as proof of content identity. It does not fetch, install, write a manifest or overwrite files.

The delivery checker imports `scripts/check_review_completion.py`; keep both scripts when copying a partial installation. The record guides are `docs/review-completion.md` and `docs/delivery-verification.md`. Historical references are compared with the files actually present in those commits.

Exit 0 means the selected payload matches; 1 means a modified/missing/unreadable file; 2 means the reference could not be read. A difference is not itself a diagnosis that the variant is broken. Read the differing files before choosing what to retain. The command intentionally does not inspect other local files or prove which copy the runtime actually loaded.

Record the resolved full commit in experiments. If a local variant is intentional, record its own content hashes and label; do not call it the untouched release. A compact local Skill cannot establish that the full public Skill caused a failure, or vice versa. Fresh model runs must record the actual loaded files.

## Update without losing local work

1. Choose the release and resolve its full commit; verify its published status separately.
2. Compare the installed payload with that commit and back up the exact current installation before changing it.
3. Keep local modifications unless explicitly choosing to replace them. For a modified Git checkout, do not force-reset or overwrite the whole directory. Compare with a separate clean export and apply only the agreed files.
4. Re-run the comparison and the relevant checks. Restart/reload the agent as required by its own documented Skill discovery behavior, then verify the selected Skill was actually loaded.
5. Keep the old variant and its experiment results distinct. Updating an installation does not retroactively change which version a prior report used.

Installing only this checker does not make an old or compact Skill equal to the full release. Conversely, an unchanged protocol with an updated checker is a mixed installation until it is deliberately versioned and verified. Local manifests may document this, but their claims should be checked against content.

## Distribution scope

Keep bilingual entry documents in this repository, `SKILL.md` as the agent entry point into one shared research standard, and environment-specific setup notes under `agents/`. The entry point retains essential constraints and reading triggers; `references/research-standard.md` preserves the detailed rules. Package the references together with the entry point. Integrations may package the same Skill as a plugin, extension, or other supported bundle when that environment needs one. Packaging is optional and must not create a competing research protocol. This policy is platform-neutral; no one agent product determines the framework's distribution format.

Do not create a second maintained Skill repository merely for another language or installer. Reuse the versioned source and record the packaged commit. Keep installation and capability claims separate from demonstrated runtime conformance and research quality.


## Package version and release

Choose the release number using the [compatibility policy](compatibility.md). The root `VERSION` supplies the package, all three plugin manifests and both Claude marketplace version fields. The Codex marketplace references the plugin by local path and has no version field. Add the current entry to `CHANGELOG.md` and write `docs/releases/v<version>.md`. Keep historical entries intact.

### Prepare the candidate

Use Python 3.10+, Git with full history and an authenticated GitHub CLI. Keep a separate [evaluation suite](https://github.com/rrrrrredy/research-toolkit-evals) checkout at `../research-toolkit-evals` or pass `--evals-repo PATH`. Keep private replay receipts outside Git in that checkout. The examples use the repository root and a POSIX shell.

```bash
python3 -B scripts/check_version.py --write
python3 -B scripts/build_plugin.py
```

Commit the candidate locally. Keep both checkouts clean. First run the offline gate, including historical calibration. Strict mode fails on missing replay samples or skipped tests.

```bash
python3 -B scripts/verify_release.py --stage pre-tag --require-local-replays
```

### Verify before tagging

Push the tested commit to `main` and fast-forward any branches that must stay synchronized. Wait for `validate`, `minimum-python` and `windows-runtime` to pass on that exact commit. Dispatch the evaluation workflow from its `main` branch with the full candidate SHA.

```bash
candidate=$(git rev-parse HEAD)
gh workflow run eval-checks.yml --repo rrrrrredy/research-toolkit-evals --ref main -f toolkit_ref="$candidate"
```

Wait for the dispatch to succeed. Run the following gate on the same clean candidate. It checks both local suites, the remote branch tips, the three platform jobs and the verified checkout markers in the evaluation log. Use `--evals-run-id ID` to select a specific dispatch. Repeat `--sync-branch` for each additional branch to verify.

```bash
python3 -B scripts/verify_release.py --stage pre-tag --require-local-replays --check-remote-ci --sync-branch dev/v4.0
```

Stop on failure. Only after success, create an annotated tag on the verified commit and push it. The tag job reuses the successful main workflow and runs `verify_release.py --stage tag-ci --expected-tag "$GITHUB_REF_NAME"`. It checks metadata, builds two identical packages, validates the archive and checksum, compares the installed payload with Git and runs the isolated CLI.

### Publish and verify the downloads

Wait for `release-metadata` to succeed. From the clean tagged checkout, build into a new directory outside the repository and attach both files to the [GitHub release](https://cli.github.com/manual/gh_release_create).

```bash
tag="v$(cat VERSION)"
out=$(mktemp -d)
python3 -B scripts/build_plugin.py --package "$out"
gh release create "$tag" --verify-tag --title "Research Toolkit $tag" --notes-file "docs/releases/$tag.md" --latest "$out/research-toolkit-plugin-$tag.zip" "$out/SHA256SUMS"
```

Update `PINNED_REF` in the evaluation suite to the published commit. Update its workflow comment and both READMEs, run `python3 -B scripts/check_evals.py --require-local-replays` there, and push the pin to its `main` branch. Wait for the pinned run to succeed. Back in this repository, run the final check.

```bash
python3 -B scripts/verify_release.py --stage post-release --tag "$tag" --sync-branch dev/v4.0 --check-evals-pinned
```

The verifier checks the annotated tag, branch tips, CI jobs and Latest release. It downloads both assets, compares them byte for byte with a fresh local build, inspects the extracted installation and verifies which commit the pinned evaluation run tested. Use `--json` for a machine-readable result. The verifier never creates refs or publishes artifacts.
