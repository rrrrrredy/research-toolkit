"""Regenerate historical controls offline with pinned, unmodified Git release trees."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TAGS = {
    "v1.5.0": "34d997ff7fd10ef5278ba494ccd8665654c71381",
    "v2.5.8": "85ac48492541b382038563eb7b1f964745233a0c",
    "v3.3.0": "26459e0c1d3653a5953b02b2a7f1d540638ab00e",
    "v3.4.0": "c1b668fccb09436e604d9ff4fd8b983510fb3bea",
}


def capture(engine, output, tag, route):
    # The archived tree wins all imports, including its own synthetic host controls.
    sys.path.insert(0, str(ROOT / "scripts"))
    from eval_controls import fixed_inputs, submit
    sys.path[0] = str(engine / "scripts")
    fixed_inputs()
    if tag == "v1.5.0":
        # The old release persisted wall durations in both activity and signed captures.
        import time
        from itertools import count
        ticks = count()
        time.monotonic = lambda: next(ticks) / 1000
    import research_workflow as w
    from check_research_workflow import BRIEF, SyntheticRunner
    assert Path(w.__file__).resolve().parents[1] == engine.resolve()
    workspace = engine / "workspace"
    root = workspace / "case"

    def snapshot(phase):
        target = output / tag / route / phase
        for path in root.rglob("*"):
            name = path.relative_to(root)
            if (not path.is_file() or path.suffix == ".html" or path.is_relative_to(root / "logs/reading") or
                    str(name) in {".research-toolkit.lock", "execution.json", "response.json"}):
                continue
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            (target / name).write_bytes(path.read_bytes())

    w.start(workspace, "case", BRIEF, **({"route": route} if route != "full" else {}))
    if route == "review_only":
        (root / "final.md").write_bytes(b"Revenue was twelve.\r\n")
    else:
        kwargs = {}
        if route != "standard":
            (root / "source.md").write_bytes(b"The depot sent twelve shipments.\n")
            kwargs = dict(sources=[dict(title="Depot", url="https://example.org/depot", source_type="primary",
                                        read_scope="full_text", read_evidence="source.md")],
                          claims=[dict(claim="Twelve shipments", claim_type="verified_fact", supporting_sources=["S1"])])
        result = w.save_records(workspace, "case", **kwargs, draft={
            "path": "final.md", "content": "Twelve shipments.\n\nRevenue is unknown.\n", "main": True,
            "complete": True, "host_task": "synthetic-author"})
        assert result["ok"], result
    if tag.startswith("v1."):
        request = w.review(workspace, "case", ["source.md"], reviewer="self")
        response = json.loads(SyntheticRunner()({}, {"role": "reviewer"}, root)["content"])
        response["input_version"] = request["input_version"]
        w.review(workspace, "case", ["source.md"], reviewer="self", self_review=response)
    else:
        options = {"purpose": "review_only"} if route == "review_only" else {}
        result = w.review(workspace, "case", [], include_assignment=True, **options)
        seen = set()
        for _ in range(12):
            if not result["assignments"]:
                break
            job = result["assignments"][0]
            phase = job.get("phase", job["role"])
            if phase not in seen:
                snapshot(phase)
                seen.add(phase)
            result = submit(root, job, **options)
        assert result.get("delivery_ready") or result.get("completed"), result.get("open_issues")
    delivered = w.finish(workspace, "case", "Delivered.")
    assert delivered["completed"], delivered
    snapshot("complete")


def collect(base):
    for tag, sha in TAGS.items():
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=ROOT, env=dict(os.environ, GIT_NO_LAZY_FETCH="1"))
        if git("rev-parse", tag + "^{commit}").decode().strip() != sha:
            raise ValueError("Unexpected tag target: " + tag)
        source = git("archive", "--format=zip", sha, "scripts", "references", "VERSION", "SKILL.md")
        routes = ["deep", "standard", "review_only"] if tag.startswith("v3.") else ["full"]
        for route in routes:
            print("Capturing", tag, sha, route, flush=True)
            with tempfile.TemporaryDirectory() as tmp:
                with zipfile.ZipFile(io.BytesIO(source)) as archive:
                    archive.extractall(tmp)
                subprocess.run([sys.executable, "-I", "-B", __file__, "--capture", tmp,
                                str(base), tag, route], check=True, cwd=tmp)

def pack(base, output):
    """Intern repeated UTF-8 spans across versions, leaving all literals readable."""
    files, spans, texts, positions, cases = {}, [], [], {}, []
    width = 24

    def intern(text):
        # References are [earlier file index, Unicode offset, length]. No binary blobs.
        parts = []
        pos = start = 0
        while pos + width <= len(text):
            ref = positions.get(text[pos:pos + width])
            if ref is None:
                pos += 1
                continue
            index, offset = ref
            previous = texts[index]
            length = width
            while (offset + length < len(previous) and pos + length < len(text)
                   and previous[offset + length] == text[pos + length]):
                length += 1
            if start < pos:
                parts.append(text[start:pos])
            parts.append([index, offset, length])
            pos += length
            start = pos
        if start < len(text):
            parts.append(text[start:])
        for offset in range(len(text) - width + 1):
            positions[text[offset:offset + width]] = len(texts), offset
        spans.append(parts)
        texts.append(text)

    for folder in sorted(base.glob("*/*/*")):
        tag, route, phase = folder.relative_to(base).parts
        paths = {}
        for path in sorted(folder.rglob("*")):
            if not path.is_file():
                continue
            data = path.read_bytes()
            sha = hashlib.sha256(data).hexdigest()
            if sha not in files:
                files[sha] = len(files)
                intern(data.decode("utf-8"))
            paths[path.relative_to(folder).as_posix()] = files[sha]
        cases.append(dict(tag=tag, commit=TAGS[tag], route=route, phase=phase, files=paths))

    def dump(value):
        return (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode()

    payload = b"".join(map(dump, spans))
    manifest = json.dumps({
        "schema": 1,
        "generation": "scripts/generate_saved_contracts.py: git archive of each pinned release; isolated start/save/review/finish with synthetic offline replies, fixed clocks and UUIDs. No rewritten versions. Omit generated reading views, lock and transient host submission copies.",
        "storage": "files maps task paths to zero-based entries in sha256 and objects.jsonl. Each line concatenates literal strings and [previous entry, Unicode offset, length] references.",
        "objects_sha256": hashlib.sha256(payload).hexdigest(), "sha256": list(files), "cases": cases},
        indent=0).encode() + b"\n"
    print(len(cases), "snapshots,", len(files), "unique files,", len(payload), "+", len(manifest), "bytes")
    if len(payload) + len(manifest) >= 150000:
        raise ValueError("Historical controls exceed 150,000 bytes")
    output.mkdir(parents=True, exist_ok=False)
    (output / "objects.jsonl").write_bytes(payload)
    (output / "manifest.json").write_bytes(manifest)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--capture"]:
        capture(Path(sys.argv[2]), Path(sys.argv[3]), *sys.argv[4:])
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("output", type=Path, help="New directory for comparison with checked-in controls")
        args = parser.parse_args()
        with tempfile.TemporaryDirectory() as temp:
            collect(Path(temp))
            pack(Path(temp), args.output)
