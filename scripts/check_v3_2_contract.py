"""Offline contracts for structured write receipts and scoped calculations."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile

from anchor_diagnostics import anchor_checks
from check_research_workflow import BRIEF
from research_guidance import guidance


SCRIPTS = Path(__file__).resolve().parent


def cli(script, request, *arguments, expected=0):
    result = subprocess.run([sys.executable, "-B", str(SCRIPTS/script), *map(str, arguments)],
                            input=json.dumps(request), text=True, encoding="utf-8", capture_output=True,
                            env={**os.environ, "PYTHONUTF8": "1", "RESEARCH_TOOLKIT_TELEMETRY": "off"})
    assert result.returncode == expected, result.stdout + result.stderr
    return json.loads(result.stdout)


def check_writer(workspace):
    def workflow(action, **request):
        return cli("research_workflow.py", {"task": "write", **request}, action, "--workspace", workspace)

    source = "# 成稿 🧪\n\n| 项目 | 数值 |\n| --- | --- |\n| 可用 | 12 |\n\n"
    fenced = "`" * 3
    text = source + f"{fenced}md\n# 例子\n| 假表 |\n| --- |\n{fenced}\n"
    workflow("start", brief=BRIEF)
    for path, main in [("drafts/notes.md", False), ("reports/main.md", True)]:
        result = workflow("save", draft={"path": path, "content": text, "main": main, "host_task": "author-window"})
        receipt = result["draft_structure"]
        assert result["ok"] and receipt["nonspace_chars"] == sum(not c.isspace() for c in text)
        assert "Unicode" in receipt["count_basis"] and receipt["headings"] == ["成稿 🧪"]
        assert receipt["tables"] == [{"headers": ["项目", "数值"], "data_rows": 1}]
    revised = workflow("save", draft={"path": "reports/main.md", "content": "# Revised\n", "host_task": "author-window"})
    assert revised["ok"] and revised["draft_structure"]["headings"] == ["Revised"] and revised["backups"]
    assert (workspace/"write/reports/main.md").read_bytes() == b"# Revised\n"


def check_calculation():
    context = {"assignment": {"sources": {"cost.csv": "option,cost\nB,198000\n"},
                              "source_files": {"unopened.txt": "retained binary reference"}}}
    request = {"context": context, "ref": "cost.csv"}
    failed = cli("material_calculation.py", {**request, "query": "SELECT cost FROM cost"}, expected=1)
    assert failed["ok"] is False and "no such table" in failed["error"]
    assert failed["tables"] == {"document": ["text"], "data": ["option", "cost"]}
    assert failed["allowed_refs"] == ["cost.csv"]
    result = cli("material_calculation.py", {**request, "query": "SELECT 200000 - cost AS headroom FROM data"})
    assert result["ok"] and result["columns"] == ["headroom"] and result["rows"] == [[2000]]
    denied = cli("material_calculation.py", {**request, "ref": "unopened.txt", "query": "SELECT text FROM document"}, expected=1)
    assert not denied["ok"] and denied["tables"] == {} and denied["allowed_refs"] == ["cost.csv"]
    assert not cli("material_calculation.py", {**request, "query": "DELETE FROM data"}, expected=1)["ok"]


def check_diagnostics():
    keys = [{"key": "decision", "section": "^Budget$", "label": "Headroom", "accept": "2000",
             "basis": ["signed offer"], "group": "quantitative"}]
    good = "## Budget\n| Headroom | 2,000 | signed offer |\n"
    for text, diagnosis in [(good, None),
                            (good.replace("## Budget", "## Appendix"), "missing_row_or_section"),
                            (good + "| Headroom | 2000 | signed offer |\n", "multiple_matches"),
                            (good.replace("2,000", "0"), "value_mismatch"),
                            (good.replace("signed offer", "unverified"), "insufficient_basis")]:
        row = anchor_checks(text, keys)[0]
        assert row["diagnostic"] == diagnosis and row["correct"] == (diagnosis is None)
    for lang, required in (("en", ("inequalit", "headroom")), ("zh", ("不等式", "余量"))):
        review = guidance("review", lang, ["review"])
        assert all(term in "\n".join(item["content"] for item in review["guidance"]).lower() for term in required)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="rt-v32-contract-") as folder:
        check_writer(Path(folder))
    check_calculation()
    check_diagnostics()
    print("PASS: structured draft and scratch receipts, authorized SQL recovery and offline anchor diagnostics.")
