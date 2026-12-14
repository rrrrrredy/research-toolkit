"""Offline local evidence. Requires the pinned Git object and the three private v4 runs."""
import json
from pathlib import Path
import sys


def require(condition, label):
    if not condition:
        raise AssertionError(label)


def sample(scripts, folder, *, heap=False):
    import gc
    import hashlib
    import resource
    import time
    sys.path.insert(0, scripts)
    from eval_controls import offline
    offline()
    from record_changes import latest_changes
    import task_context
    from task_lock import task_lock
    root = Path(folder)
    if heap:
        import tracemalloc

    def peak_rss():
        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return value if sys.platform == "darwin" else value * 1024

    def lookup():
        with task_lock(root, read_only=True):
            return latest_changes(root)

    gc.collect()
    if heap:
        tracemalloc.start()
        value = lookup()
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        metrics = dict(tm_peak=peak)
    else:
        rss0 = peak_rss()
        start, cpu = time.perf_counter(), time.process_time()
        value = lookup()
        wall_ms = 1000 * (time.perf_counter() - start)
        cpu_ms = 1000 * (time.process_time() - cpu)
        rss1 = peak_rss()
        metrics = dict(wall_ms=wall_ms, cpu_ms=cpu_ms, rss0=rss0, rss1=rss1, drss=rss1 - rss0)
    data = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    print(json.dumps(dict(**metrics,
                          digest=hashlib.sha256(data.encode()).hexdigest(), claims=len(value["affected_claims"]),
                          hits=sum(len(row["locations"]) for row in value["affected_claims"]))))


def fixture(home, n, count, links):
    import research_workflow as workflow
    from check_research_workflow import BRIEF
    task = f"case{n}_{int(links)}"
    workflow.start(home, task, BRIEF, route="deep")
    sources = [dict(source_id=f"S{i}", title=f"Depot {i}", url=f"https://example.org/{i}", source_type="primary",
                    read_scope="full_text", read_evidence=f"https://example.org/{i}") for i in range(1, 31)]
    claims = [dict(claim_id=f"C{j+1}", claim=f"Depot {j%30+1} confirms receipt no. {j+1}.",
                   claim_type="verified_fact", supporting_sources=[f"S{j%30+1}"]) for j in range(n)]
    require(workflow.save_records(home, task, sources=sources, claims=claims)["ok"], "registries")
    lines = []
    for j in range(count // 4):
        i = j % 30 + 1
        line = f"Depot {i} recorded {j+51} shipments for lot {j+1}. No evidence of realized income."
        lines.extend([f"## Lot {j+1}", "", line + (f" [S{i}]" if links and j % 10 == 0 else ""), ""])
    draft = dict(path="final.md", content="\n".join(lines) + "\n", main=True, complete=True, host_task="writer")
    require(workflow.save_records(home, task, draft=draft)["ok"], "manuscript")
    return home / task


def benchmark(home):
    import os
    from statistics import median
    import subprocess
    from check_audit_optimizations import export_baseline, hashes
    old = home / "v4"
    old.mkdir()
    export_baseline(old)
    entry = Path(__file__).resolve()
    variants = [("baseline", old), ("candidate", entry.parent)]

    def run(path, root, *, heap=False):
        mode = "--heap" if heap else "--sample"
        return json.loads(subprocess.check_output([sys.executable, "-B", "-S", str(entry), mode, str(path), str(root)],
                                                  env=dict(os.environ, PYTHONHASHSEED="0")))

    # Tracing changes both wall time and RSS. Use separate processes and a
    # separate fixture, with the same lock and JSON differential as below.
    root = fixture(home, 100, 1120, True)
    before = hashes(root)
    traced = {}
    for name, path in variants:
        traced[name] = run(path, root, heap=True)
        print(json.dumps(dict(variant=name, lines=1120, links=True, **traced[name])), flush=True)
        require(hashes(root) == before, "heap sample changed task bytes")
    a, b = traced.values()
    require(a["claims"] == b["claims"] == 100 and a["hits"] == b["hits"] == 94 and a["digest"] == b["digest"],
            "heap sample differential")
    require(b["tm_peak"] <= a["tm_peak"], "peak Python heap regression")

    for n, count, links in ((500, 2240, True), (500, 2240, False), (50, 560, True), (50, 560, False)):
        root = fixture(home, n, count, links)
        expected_hits = (934 if n == 500 else 24) if links else 0
        before = hashes(root)
        rows = {"baseline": [], "candidate": []}
        print(json.dumps(dict(claims=n, lines=count, links=links, size=(root / "final.md").stat().st_size)), flush=True)
        for trial in range(5):
            for name, path in (variants if trial % 2 == 0 else variants[::-1]):
                obs = run(path, root)
                print(json.dumps(dict(trial=trial + 1, variant=name, **obs)), flush=True)
                rows[name].append(obs)
                require(obs["claims"] == n and obs["digest"] == rows["baseline"][0]["digest"], "JSON differential")
                require(obs["hits"] == expected_hits, "hit count")
                require(before == hashes(root), "task bytes changed")
        result = {name: dict(ms=median(v["wall_ms"] for v in items), drss=median(v["drss"] for v in items),
                             rss=median(v["rss1"] for v in items), peak=max(v["rss1"] for v in items))
                  for name, items in rows.items()}
        a, b = result.values()
        ratio = a["ms"] / b["ms"]
        print(json.dumps(dict(claims=n, lines=count, links=links, **result, speedup=ratio, files_unchanged=True)),
              flush=True)
        require(ratio >= (100 if n == 500 else 1), "wall time regression or missed 100x target")
        if n == 500:
            require(b["drss"] <= a["drss"], "median execution RSS increment regression")


def historical():
    from collections import Counter
    import re
    from statistics import mean
    import benchmark_metrics
    from benchmark_shadow import assess_shadow, SHADOW_SCORER_VERSION
    from benchmark_transport import canonical, read, sha
    from check_audit_optimizations import ROOT, CASE, packet
    from reasoning_guard import PROVIDERS
    from review_runner import build_review_messages
    from run_phase_gate import checked
    from section_graph import expand_report_alias
    from task_storage import digest

    folders = [ROOT / "evals/runs" / ("v4-release-slice" + suffix) for suffix in ("", "-v2", "-v3")]
    deep = folders[-1]
    before = after = blind = mirrors = 0
    for path in sorted((deep / "calls").glob("ab_*.json")):
        call, _ = checked(path)
        messages = call["messages"]
        original = packet(messages)
        tail = json.loads(messages[2]["content"])
        request = dict(tail, assignment=original)
        saved = canonical(request)
        plan = read(deep / "deep" / call["unit"] / "sample/state/progress.json")["review_plan"]
        require(plan["input_version"] == request["input_version"] and
                digest({k: v for k, v in request.items() if k != "assignment_version"}) == request["assignment_version"],
                "assignment binding")
        legacy = build_review_messages(request)
        wire = build_review_messages(request, instruction_version=plan["instruction_version"])
        require(sha(legacy[0]["content"]) == messages[0]["sha256"] and legacy[1:] == messages[1:3], "wire replay")
        require(canonical(request) == saved and wire[0] == legacy[0] and wire[2] == legacy[2], "modified original")
        if request.get("phase") == "blind":
            require(wire == legacy, "blind changed")
            blind += 1
        else:
            require(packet(wire) != original and expand_report_alias(packet(wire)) == original, "mirror restoration")
            mirrors += 1

        def body(prefix):
            field = PROVIDERS[call["model"]].output_field
            return canonical({"model": call["model"], "messages": prefix + messages[3:], field: call["output_limit"]})

        old = body(legacy)
        require(sha(old) == call["request_sha256"] and len(old.encode()) + 512 + call["output_limit"] == call["reserved"],
                "historical request digest")
        before += len(old.encode())
        after += len(body(wire).encode())
    print(json.dumps(dict(blind_unchanged=blind, restored=mirrors, bytes_before=before, bytes_after=after,
                          saved=before-after)), flush=True)
    require((mirrors, blind, before, after) == (25, 11, 1128497, 974131), "historical wire totals")

    units = [checked(p)[0] for folder in folders for p in (folder / "records").glob("unit_*.json")]
    core = [row for row in units if row["core"]]
    require(len(core) == len({(r["case"], r["method"], r["model"]) for r in core}) == 60, "core denominator")
    counts = Counter()
    for row in core:
        row["shadow"] = row["APS"]
        if row["case"] != CASE["case_id"] or not row["delivered"]:
            continue
        original = benchmark_metrics.assess(CASE, row["report"], True)
        require(all(row[k] == original[k] for k in original), "primary scoring changed")
        result = assess_shadow(CASE, row["report"], True)
        stripped = re.sub(r"(变化)\((?:百分点|pp|%)\)", r"\1", benchmark_metrics.clean(row["report"]), flags=re.I)
        controls = assess_shadow(CASE, stripped, True)
        sites = CASE["anchor_truth"]["missing_pp"]
        require(all(result["anchors"][s] for s in sites), "signed delta or unit mismatch")
        require(all(controls["anchors"][s] == original["anchors"][s] for s in sites), "header-unit ablation")
        require(all(result["anchors"][k] == v for k, v in original["anchors"].items() if k not in sites)
                and result["fatal"] == original["fatal"], "unrelated anchor drift")
        row["shadow"] = result["APS"]
        counts[row["method"]] += sum(not original["anchors"][s] for s in sites)
        counts["triples"] += len(sites)
    print(json.dumps(dict(version=SHADOW_SCORER_VERSION, checks=dict(counts))), flush=True)
    require(counts == {"V4": 12, "Native": 15, "Google Method": 9, "triples": 42}, "shadow differential")
    for method in ("V4", "Native", "Google Method"):
        rows = [r for r in core if r["method"] == method]
        require(len(rows) == 20, "method denominator")
        print(json.dumps(dict(method=method, n=len(rows), APS=mean(r["APS"] for r in rows),
                              shadow_APS=mean(r["shadow"] for r in rows))), flush=True)


if __name__ == "__main__":
    if sys.argv[1:2] in (["--sample"], ["--heap"]):
        sample(*sys.argv[2:], heap=sys.argv[1] == "--heap")
    else:
        from eval_controls import offline
        offline()
        if sys.argv[1:] == ["--historical"]:
            historical()
        elif sys.argv[1:] == ["--benchmark"]:
            import tempfile
            with tempfile.TemporaryDirectory(prefix="rt-audit-") as tmp:
                benchmark(Path(tmp).resolve())
        else:
            raise SystemExit("Choose --historical or --benchmark.")
