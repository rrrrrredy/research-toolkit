"""Check local Markdown links and common GitHub heading anchors offline."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import unquote, urlsplit

SKIP = {".git", ".venv", "tests/fixtures"}
REPOSITORY = "https://github.com/rrrrrredy/research-toolkit/"
ARCHIVE = re.compile(
    r"https?://(?:github\.com/[^/\s]+/[^/\s]+/(?:blob|tree|raw|commit)/"
    r"|raw\.githubusercontent\.com/[^/\s]+/[^/\s]+/)"
    r"(?:(?:b88f5138|ce812f1b)[a-f0-9]{0,32}\b|[a-f0-9]{7,40}/evals/studies\b)", re.I)
MAIN = re.compile(r"^/rrrrrredy/research-toolkit/(blob|tree)/main/(.*)$")
BARE = re.compile(re.escape(REPOSITORY) + r"(?:blob|tree)/main/[^\s<>\"'()\]]+")
LINK = re.compile(
    r"(?<!\\)\[[^\]]*\]\(\s*"                 # Inline link or image
    r"(<[^>]+>|(?:[^\s()]|\([^\s()]*\))+)"   # Destination, including a parenthesized segment
    r"""(?:\s+(?:"[^"]*"|'[^']*'))?\s*\)"""    # Optional title
)
DEFINITION = re.compile(r" {0,3}\[(?!\^)[^]]+\]:\s*(<[^>]+>|\S+)")
CODE = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)")


def prose(path):
    fence = ""
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if fence:
            closing = line.strip()
            if closing.startswith(fence) and not closing.strip(fence[0]):
                fence = ""
        elif match := re.match(r" {0,3}(`{3,}|~{3,})", line):
            fence = match[1]
        else:
            yield number, line


def publication_files(root):
    for folder, dirs, files in os.walk(root):
        base = Path(folder)
        dirs[:] = [d for d in dirs if (base / d).relative_to(root).as_posix() not in SKIP]
        for name in files:
            path = base / name
            if path.suffix.lower() not in {".md", ".yaml", ".yml", ".json", ".jsonl", ".txt", ".py"} or path.is_symlink():
                continue
            yield path


def check(root):
    anchors, links = {}, []
    errors = absolute = 0
    for path in publication_files(root):
        relative = path.relative_to(root)
        history = relative == Path("CHANGELOG.md") or relative.is_relative_to("docs/releases")
        # Publication policy includes bare links in commands, manifests and code fences.
        if not history:
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                for match in ARCHIVE.finditer(unquote(line.replace("\\/", "/"))):
                    print(f"{relative}:{number}: archived study URL: {match[0]}")
                    errors += 1
        if path.suffix.lower() != ".md":
            continue
        ids = anchors[path] = set()
        for number, line in prose(path):
            text = CODE.sub("", line)
            ids.update(re.findall(r"""<a\s+(?:id|name)=["']([^"']+)["']""", text))
            if heading := re.match(r" {0,3}#{1,6}\s+(.+)", line):
                title = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", heading[1])
                title = re.sub(r"<[^>]*>|\s+#+\s*$", "", title).strip().lower()
                slug = re.sub(r"[^\w -]", "", title).replace(" ", "-")
                anchor, index = slug, 0
                while anchor in ids:
                    index += 1
                    anchor = f"{slug}-{index}"
                ids.add(anchor)
            destinations = [m[1].strip("<>") for m in LINK.finditer(text)]
            if definition := DEFINITION.match(text):
                destinations.append(definition[1].strip("<>"))
            if not history:
                destinations.extend(m[0].rstrip(".,;。") for m in BARE.finditer(LINK.sub("", text)))
            for href in dict.fromkeys(destinations):
                if not (history and href.startswith(REPOSITORY)):
                    links.append((path, number, href))

    if not anchors:
        raise ValueError(f"No Markdown files found under {root}")
    plugin = root / "plugins/research-toolkit"
    for path, number, href in links:
        url = urlsplit(href)
        local = MAIN.fullmatch(url.path) if url.scheme == "https" and url.hostname == "github.com" else None
        if local:
            absolute += 1
            target = (root / unquote(local[2])).resolve()
            boundary = root
        elif url.scheme or url.netloc or url.path.startswith("/"):
            continue
        else:
            target = (path.parent / unquote(url.path)).resolve() if url.path else path
            boundary = plugin if path.is_relative_to(plugin) else root
        if not target.is_relative_to(boundary) or not target.exists():
            reason = "missing path"
        elif local and (local[1] == "tree") != target.is_dir():
            reason = "wrong GitHub path type"
        elif url.fragment and target in anchors and unquote(url.fragment) not in anchors[target]:
            reason = "missing anchor"
        else:
            continue
        print(f"{path.relative_to(root)}:{number}: {reason}: {href}")
        errors += 1
    print(f"Checked {len(anchors)} Markdown files, {absolute} GitHub main links, {errors} broken links.")
    return int(errors > 0)


def self_test():
    with tempfile.TemporaryDirectory() as folder:
        page = Path(folder) / "test.md"
        page.write_text("# 标题 A\n[ok](#标题-a)\n`[skip](bad)`\n~~~\n[skip](bad)\n~~~\n"
                        "```md\n[skip](bad)\n```\n[bad](gone.md)\n[bad](#absent)\n", encoding="utf-8")
        root = Path(folder)
        (root / "docs/releases").mkdir(parents=True)
        for archive in (root / "CHANGELOG.md", root / "docs/releases/v1.md"):
            archive.write_text(f"[history]({REPOSITORY}blob/main/gone.md)", encoding="utf-8")
        with page.open("a", encoding="utf-8") as out:
            out.write(f"[ok]({REPOSITORY}blob/main/test.md#%E6%A0%87%E9%A2%98-a)\n"
                      f"[folder]({REPOSITORY}tree/main/docs)\n"
                      f"[missing]({REPOSITORY}blob/main/deleted.md#x)\n"
                      f"[fragment]({REPOSITORY}blob/main/test.md#lost)\n"
                      f"[type]({REPOSITORY}tree/main/test.md)\n"
                      f"<{REPOSITORY}tree/main/absent>\n"
                      f"[tag]({REPOSITORY}blob/v1/gone.md)\n")
        result = subprocess.run([sys.executable, "-B", __file__, folder], capture_output=True)
        expected = (b"missing path: gone.md", b"missing anchor: #absent", b"blob/main/deleted.md#x",
                    b"blob/main/test.md#lost", b"wrong GitHub path type", b"tree/main/absent", b"6 broken links")
        if result.returncode != 1 or not all(item in result.stdout for item in expected):
            raise RuntimeError(result)
        archived = REPOSITORY + "blob/b88f5138/docs/case-study/a.md"
        for archive in (root / "CHANGELOG.md", root / "docs/releases/v1.md"):
            archive.write_text(archived, encoding="utf-8")
        page.write_text(f"{REPOSITORY}blob/v4.3.0/guide.md\n{REPOSITORY}tree/abc1234/scripts", encoding="utf-8")
        subprocess.run([sys.executable, "-B", __file__, folder], check=True, capture_output=True)
        plugin = root / "plugins/research-toolkit"
        plugin.mkdir(parents=True)
        (plugin / "plugin.json").write_text(f'{{"url":"{REPOSITORY}tree/ce812f1b/old"}}', encoding="utf-8")
        page.write_text(f"`{archived}`\n~~~\n{REPOSITORY}tree/1234567/evals/studies/item\n~~~", encoding="utf-8")
        result = subprocess.run([sys.executable, "-B", __file__, folder], capture_output=True)
        if result.returncode != 1 or result.stdout.count(b"archived study URL:") != 3:
            raise RuntimeError(result)
        print("Markdown link self-test passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=Path(__file__).resolve().parents[1])
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
    raise SystemExit(check(args.root.resolve()))
