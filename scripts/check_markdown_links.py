"""Check local Markdown links and common GitHub heading anchors offline."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import unquote, urlsplit

SKIP = {".git", ".venv", "evals/runs", "evals/contract_fixtures", "evals/regression_fixtures",
        "evals/conformance_fixtures", "evals/taste_anchors", "evals/semantic_diagnostics"}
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


def markdown_files(root):
    for folder, dirs, files in os.walk(root):
        base = Path(folder)
        dirs[:] = [d for d in dirs if (base / d).relative_to(root).as_posix() not in SKIP]
        for name in files:
            path = base / name
            if not name.endswith(".md") or path.is_symlink():
                continue
            yield path


def check(root):
    anchors, links = {}, []
    for path in markdown_files(root):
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
            for link in LINK.finditer(text):
                links.append((path, number, link[1].strip("<>")))
            if definition := DEFINITION.match(text):
                links.append((path, number, definition[1].strip("<>")))

    if not anchors:
        raise ValueError(f"No Markdown files found under {root}")
    plugin = root / "plugins/research-toolkit"
    errors = 0
    for path, number, href in links:
        url = urlsplit(href)
        if url.scheme or url.netloc or url.path.startswith("/"):
            continue
        target = (path.parent / unquote(url.path)).resolve() if url.path else path
        boundary = plugin if path.is_relative_to(plugin) else root
        if not target.is_relative_to(boundary) or not target.exists():
            reason = "missing path"
        elif url.fragment and target in anchors and unquote(url.fragment) not in anchors[target]:
            reason = "missing anchor"
        else:
            continue
        print(f"{path.relative_to(root)}:{number}: {reason}: {href}")
        errors += 1
    print(f"Checked {len(anchors)} Markdown files, {errors} broken links.")
    return int(errors > 0)


def self_test():
    with tempfile.TemporaryDirectory() as folder:
        page = Path(folder) / "test.md"
        page.write_text("# 标题 A\n[ok](#标题-a)\n`[skip](bad)`\n~~~\n[skip](bad)\n~~~\n"
                        "```md\n[skip](bad)\n```\n[bad](gone.md)\n[bad](#absent)\n", encoding="utf-8")
        result = subprocess.run([sys.executable, __file__, folder], capture_output=True)
        expected = (b"missing path: gone.md", b"missing anchor: #absent", b"2 broken links")
        if result.returncode != 1 or not all(item in result.stdout for item in expected):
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
