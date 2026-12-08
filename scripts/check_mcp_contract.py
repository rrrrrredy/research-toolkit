#!/usr/bin/env python3
"""Packaged MCP stdio control with retained synthetic agent tool executions; no research-quality claim."""
from __future__ import annotations
import asyncio
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters
from check_research_workflow import BRIEF
from host_review import load_assignment

ROOT = Path(__file__).resolve().parents[1]


def unpack(result):
    value = result.model_dump(mode="json", by_alias=True)
    assert not value.get("isError"), value
    if value.get("structuredContent") is not None:
        return value["structuredContent"]
    return json.loads("\n".join(item["text"] for item in value["content"] if item["type"] == "text"))


def verify_readme_example(base):
    # Exercise the documented executable, including main-manuscript registration.
    # This synthetic identity is only a contract input; no agent review is run.
    with tempfile.TemporaryDirectory(prefix="research-mcp-example-") as folder:
        output = Path(folder) / "capture"
        command = [sys.executable, "-B", "-X", "utf8", str(ROOT / "examples/mcp/capture.py"),
                   "--output", str(output), "--host-task", "synthetic-example-author"]
        process = subprocess.run(command, text=True, encoding="utf-8", capture_output=True,
                                 env={**os.environ, "RESEARCH_TOOLKIT_TELEMETRY": "off"})
        (base / "readme-command.json").write_text(json.dumps({"command": command,
            "returncode": process.returncode, "stdout": process.stdout, "stderr": process.stderr},
            ensure_ascii=False, indent=2), encoding="utf-8")
        if output.exists():
            shutil.copytree(output, base / "readme-example")
        assert process.returncode == 0, process.stdout + process.stderr
        calls = json.loads((output / "transcript.json").read_text(encoding="utf-8"))
        assert [call["tool"] for call in calls] == ["research_start", "research_guide",
            "research_save", "research_status", "research_review"]
        draft = calls[2]["arguments"]["draft"]
        assert draft["main"] is True and draft["host_task"] == "synthetic-example-author"
        pending = json.loads((output / "review-request.json").read_text(encoding="utf-8"))
        assert not pending.get("delivery_ready") and pending["action_required"]
        assert {assignment["slot_id"] for assignment in pending["assignments"]} == {
            "requirements_and_usefulness", "evidence_and_reasoning", "process_and_expression",
        }
        progress = json.loads((output / "tasks/shipment-note/state/progress.json").read_text(encoding="utf-8"))
        assert progress["current_artifact"]["owner"] == "synthetic-example-author"
        assert progress["current_artifact"]["path"] == "final.md"
        assert not (output / "tasks/shipment-note/state/final_delivery.json").exists()
        paused = Path(folder) / "paused"
        pause_command = [sys.executable, "-B", "-X", "utf8", str(ROOT / "examples/mcp/capture.py"),
                         "--output", str(paused), "--host-task", "synthetic-example-author", "--pause-before-review"]
        pause_run = subprocess.run(pause_command, text=True, encoding="utf-8", capture_output=True,
                                   env={**os.environ, "RESEARCH_TOOLKIT_TELEMETRY": "off"})
        assert pause_run.returncode == 0, pause_run.stderr
        paused_calls = json.loads((paused / "transcript.json").read_text(encoding="utf-8"))
        assert [call["tool"] for call in paused_calls] == ["research_start", "research_guide", "research_save", "research_status"]
        assert not (paused / "review-request.json").exists()
        resume_command = [sys.executable, "-B", "-X", "utf8", str(ROOT / "examples/mcp/capture.py"),
                          "--output", str(paused), "--resume"]
        resume_run = subprocess.run(resume_command, text=True, encoding="utf-8", capture_output=True,
                                    env={**os.environ, "RESEARCH_TOOLKIT_TELEMETRY": "off"})
        assert resume_run.returncode == 0, resume_run.stderr
        assert json.loads((paused / "review-request.json").read_text(encoding="utf-8"))["action_required"]
        shutil.copytree(paused, base / "paused-readme-example")
        (base / "pause-resume-command.json").write_text(json.dumps([
            {"command": pause_command, "returncode": pause_run.returncode, "stdout": pause_run.stdout, "stderr": pause_run.stderr},
            {"command": resume_command, "returncode": resume_run.returncode, "stdout": resume_run.stdout, "stderr": resume_run.stderr}], indent=2), encoding="utf-8")


async def verify(base):
    # Exercise completion semantics on the same task through the public CLI and
    # packaged MCP, retaining requests/results alongside the existing E2E record.
    def cli(script, *arguments, request=None, expected_exit=0):
        command = [sys.executable, "-B", "-X", "utf8", str(ROOT/"scripts"/script), *map(str, arguments)]
        process = subprocess.run(command, input=json.dumps(request) if request is not None else None,
                                 text=True, encoding="utf-8", capture_output=True,
                                 env={**os.environ, "RESEARCH_TOOLKIT_TELEMETRY": "off"})
        with (base/"cli.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps({"command": command, "request": request, "returncode": process.returncode,
                                  "stdout": process.stdout, "stderr": process.stderr}, ensure_ascii=False)+"\n")
        assert process.returncode == expected_exit, process.stdout+process.stderr
        return json.loads(process.stdout)

    def check_completion(root, expected_exit=0):
        before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
        result = cli("check_delivery.py", root, "--require-complete", "--json", expected_exit=expected_exit)
        assert before == {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
        return result

    worker = base/"synthetic-worker.py"
    worker.write_text(
        "import json,sys\n"
        f"sys.path.insert(0,{str(ROOT/'scripts')!r})\n"
        "from check_research_workflow import SyntheticRunner\n"
        "request=json.load(sys.stdin)\n"
        "result=SyntheticRunner(negative='Revenue is twelve.' in request['assignment']['report'],bad_review=int('--malformed' in sys.argv))({},request,None)\n"
        "print(json.dumps(result))\n", encoding="utf-8")
    workspace = base/"tasks"
    env = {"RESEARCH_TOOLKIT_WORKSPACE": str(workspace), "RESEARCH_TOOLKIT_REVIEW_CONFIG": "",
           "RESEARCH_TOOLKIT_REVIEW_BACKEND": "", "PYTHONDONTWRITEBYTECODE": "1",
           "RESEARCH_TOOLKIT_TELEMETRY": "off"}
    plugin = ROOT / "plugins/research-toolkit"
    entry = json.loads((plugin / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["research-toolkit"]
    portable = json.loads((plugin / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]["research-toolkit"]
    assert (entry["command"], entry["args"]) == (portable["command"], portable["args"])
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]
    env["PYTHONUTF8"] = "1"
    server = StdioServerParameters(command=entry["command"],
        args=[arg.replace("${PLUGIN_ROOT}", str(plugin)) for arg in entry["args"]], env=env)
    async with Client(server, read_timeout_seconds=30) as client:
        async def call(name, arguments, *, error=False):
            result = await client.call_tool(name, arguments)
            with (base/"transport.jsonl").open("a", encoding="utf-8") as log:
                log.write(json.dumps({"tool": name, "arguments": arguments,
                    "return": result.model_dump(mode="json", by_alias=True)}, ensure_ascii=False)+"\n")
            if error:
                assert result.is_error, result
                return result
            return unpack(result)

        tools = await client.list_tools()
        assert {tool.name for tool in tools.tools} == {"research_start", "research_save", "research_status",
            "research_guide", "research_review", "research_finish", "research_check_reviewer", "research_check_draft", "research_check_updates"}
        for tool in tools.tools:
            assert "profile" not in tool.input_schema.get("properties", {})
            assert tool.input_schema["additionalProperties"] is False
        standard = await call("research_start", {"task": "limited-route", "route": "standard",
            "brief": {"question": "Recompute the supplied terms", "output": "Markdown memo"}})
        assert standard["ready_for_collection"] and standard["routing"]["source_paths"] == []
        saved_standard = await call("research_status", {"task": "limited-route", "stage": "draft"})
        assert saved_standard["progress"]["route"] == "standard"
        await call("research_start", {"task": "limited-route", "brief": {}, "route": "deep"}, error=True)
        topic = "opinion-only"
        review_start = await call("research_start", {"task": topic, "brief": BRIEF, "language": "zh",
            "route": "review_only"})
        review_root = Path(review_start["task_directory"])
        original = b"# Terms\r\nA positive addition necessarily exceeds the cap.\r\n"
        (review_root/"subject.md").write_bytes(original)
        (review_root/"cost.md").write_text("| Cap | Current | Headroom |\n| --- | --- | --- |\n| 200000 | 198000 | 2000 |\n",
                                           encoding="utf-8")
        pure = {"task": topic, "artifact": "subject.md", "evidence_paths": ["cost.md"], "purpose": "review_only",
                "include_assignment": True}
        await call("research_review", {**pure, "purpose": "report_delivery"}, error=True)
        prepared = await call("research_review", pure)
        assert prepared["completed"] is False and len(prepared["assignments"]) == 1
        job = prepared["assignments"][0]
        request = job["assignment"]
        assert "不等式" in request["instructions"] and "列名" in request["instructions"]
        assert request["assignment"]["report"].encode("utf-8") == original
        opinion = "| 位置 | 判词 | 依据 |\r\n| --- | --- | --- |\r\n| 签约建议 | 有误 | 200000 − 198000 = 2000 元。 |\r\n\r\n"
        response = {"input_version": request["input_version"], "assignment_version": request["assignment_version"],
                    "report_verdict": "needs_revision", "opinion": opinion}
        (review_root/"review.json").write_text(json.dumps(response), encoding="utf-8")
        execution = {"host_task": "independent-opinion", "status": "completed",
                     "assignment_version": request["assignment_version"]}
        (review_root/"execution.json").write_text(json.dumps(execution), encoding="utf-8")
        submitted = {**pure, "host_result": {"slot_id": job["slot_id"], "host_task": "independent-opinion",
                     "response_path": "review.json", "execution_path": "execution.json"}}
        (review_root/"subject.md").write_bytes(original.replace(b"\r\n", b"\n"))
        await call("research_review", submitted, error=True)
        (review_root/"subject.md").write_bytes(original)
        await call("research_review", {**submitted, "host_result": {**submitted["host_result"],
                   "host_task": "author:" + topic}}, error=True)
        result = await call("research_review", submitted)
        assert result["completed"] and result["verdict"] == "needs_revision" and not result["assignments"]
        sealed = Path(result["artifact"])
        assert sealed.read_bytes() == opinion.encode("utf-8") and (review_root/"subject.md").read_bytes() == original
        assert cli("check_delivery.py", review_root, "--require-complete", "--json")["ok"]
        resume = cli("research_workflow.py", "review", "--workspace", workspace, request=pure)
        assert resume["completed"] and resume["opinion_ref"] == result["opinion_ref"]
        blocked = await call("research_save", {"task": topic, "draft": {"path": "subject.md", "content": "replace original"}})
        assert blocked["ok"] is False and (review_root/"subject.md").read_bytes() == original
        sealed.write_bytes(opinion.replace("\r\n", "\n").encode("utf-8"))
        assert cli("check_delivery.py", review_root, "--require-complete", "--json", expected_exit=1)["ok"] is False
        sealed.write_bytes(opinion.encode("utf-8"))
        (review_root/"subject.md").write_bytes(original.replace(b"\r\n", b"\n"))
        assert (await call("research_status", {"task": topic}))["progress"]["status"] == "stale"
        assert cli("check_delivery.py", review_root, "--require-complete", "--json", expected_exit=1)["ok"] is False
        for action, arguments in (("start", {"task": "removed-mode", "brief": BRIEF}),
                                  ("guide", {"stage": "collect"})):
            request = {**arguments, "profile": "lite"}
            result = cli("research_workflow.py", action, "--workspace", workspace,
                         request=request, expected_exit=1)
            assert "unknown fields profile" in result["error"]
            await call("research_" + action, request, error=True)
        assert not (workspace / "removed-mode").exists()
        for language, suffix in (("en", ".md"), ("zh", ".zh-CN.md")):
            for stage in ("brief", "collect", "draft", "revise", "final"):
                guide = await call("research_guide", {"stage": stage, "language": language})
                assert all(item["path"].endswith(suffix) for item in guide["guidance"])
                assert all(item["content"].strip() for item in guide["guidance"])
                if stage in {"brief", "collect"}:
                    assert "artifact_sha256" not in guide["guidance"][0]["content"]
                if stage == "final":
                    assert [item["path"] for item in guide["guidance"]] == ["references/quality-gates"+suffix]
                if stage in {"draft", "revise"}:
                    assert "\n## Worked Choices in Research Prose" not in guide["guidance"][0]["content"]
                    assert "\n## 研究段落的取舍示范" not in guide["guidance"][0]["content"]
        await call("research_start", {"task": "../outside", "brief": BRIEF}, error=True)
        first = await call("research_start", {"task": "case", "brief": {"question": "What changed?"}})
        assert not first["ready_for_collection"] and "profile" not in first
        ready = await call("research_start", {"task": "case", "brief": BRIEF})
        assert ready["ready_for_collection"] and ready["review_readiness"]["status"] == "host_native"
        root = Path(ready["task_directory"])
        progress_path = root / "state/progress.json"
        progress = json.loads(progress_path.read_text(encoding="utf-8"))
        assert progress["review_contract"] == 3
        # Keep the existing eight-role transcript as a saved v2 continuation.
        # The native host scenario covers new v3 report delivery.
        progress["review_contract"] = 2
        progress_path.write_text(json.dumps(progress), encoding="utf-8")
        # A valid in-progress task passes consistency checking, not completion.
        ordinary = cli("check_delivery.py", root, "--json")
        assert ordinary["ok"] and not ordinary["terminal_state"]
        incomplete = check_completion(root, expected_exit=1)
        assert not incomplete["ok"] and "incomplete_task" in incomplete["flags"], incomplete
        unfinished_args = {"task": "case", "message": "Complete."}
        unfinished = await call("research_finish", unfinished_args)
        assert unfinished["completed"] is False and unfinished["action_required"] == "host_agents"
        assert cli("research_workflow.py", "finish", "--workspace", workspace,
                   request=unfinished_args, expected_exit=1) == unfinished
        (root/"source.md").write_text("Company A reports twelve shipments in 2026. No revenue figure is supplied.\n", encoding="utf-8")
        (root/"counter.md").write_text("The product catalog lists delivery options, not booked or recognized revenue.\n", encoding="utf-8")
        (root/"final.md").write_text("The source reports twelve shipments.\n\nRevenue is twelve.\n\nA revenue estimate requires prices and revenue recognition evidence.\n", encoding="utf-8")
        (root/"data/source_registry.csv").write_text("source_id,title,url,source_type,read_scope,read_evidence\nS1,,,,,\n", encoding="utf-8")
        await call("research_status", {"task": "case", "stage": "draft"}, error=True)
        await call("research_review", {"task": "case", "evidence_paths": []}, error=True)
        saved = await call("research_save", {"task": "case", "replace": ["sources"],
            "sources": [{"source_id": "S1", "title": "Shipments", "url": "https://example.org/source", "source_type": "primary",
                         "read_scope": "full_text", "read_evidence": "source.md"},
                        {"source_id": "S2", "title": "Catalog", "url": "https://example.org/catalog", "source_type": "primary",
                         "read_scope": "full_text", "read_evidence": "counter.md"}],
            "claims": [{"claim_id": "C1", "claim": "Twelve shipments", "claim_type": "verified_fact",
                        "supporting_sources": ["S1"], "counter_evidence": "S2"}],
            "requirements": [{"requirement_id": "R1", "summary": "Distinguish shipment counts from revenue and explain the missing evidence.",
                              "status": "satisfied", "evidence": "final.md paragraphs 1–3",
                              "length_constraint": {"unit": "whitespace_words", "scope": "whole_artifact", "min": 10, "max": 150}}],
            "draft": {"path": "final.md", "main": True, "host_task": "synthetic-author", "complete": True}})
        assert saved["ok"] and saved["saved_ids"]["sources"] == ["S1", "S2"]
        untouched = await call("research_save", {"task": "case", "sources": [{"source_id": "S1"}]})
        assert untouched["updated_files"] == [] and untouched["changes"]["records"]["sources"]["unchanged"] == ["S1"]
        bad = await call("research_save", {"task": "case", "sources": [{"source_id": "S1", "title": 42}]})
        assert not bad["ok"] and "sources[0].title" in bad["errors"][0]
        pending_req = {"requirement_id": "R1", "status": "pending", "evidence": ""}
        await call("research_save", {"task": "case", "requirements": [pending_req]})
        before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
        checked = await call("research_check_draft", {"task": "case"})
        assert not checked["ok"] and checked["length_checks"][0]["bounds_met"]
        assert before == {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
        await call("research_save", {"task": "case", "requirements": [{"requirement_id": "R1", "status": "satisfied", "evidence": "final.md paragraphs 1–3"}]})
        checked = await call("research_check_draft", {"task": "case"})
        assert checked["ok"] and checked["semantic_quality"] == checked["delivery_status"] == "not_assessed"
        # A separate unfinished branch must not block selected, already-read work.
        (root/'unread.md').write_text('The separate depot reports two test routes. This supplies no Company A revenue evidence.\n', encoding='utf-8')
        await call('research_save', {'task': 'case',
            'sources': [{'source_id': 'S3', 'title': 'Independent branch', 'url': 'https://example.org/other-depot',
                         'source_type': 'primary', 'read_scope': 'not_read', 'evidence_path': 'unread.md'}],
            'claims': [{'claim_id': 'C2', 'claim': 'The separate depot reports two test routes.',
                        'claim_type': 'verified_fact', 'supporting_sources': ['S3']}]})
        await call('research_status', {'task': 'case', 'stage': 'draft'}, error=True)
        selected = await call('research_status', {'task': 'case', 'stage': 'draft',
            'work': {'question': 'What can the already-read Company A records establish?', 'claim_ids': ['C1']}})
        assert selected['progress']['stage'] == 'draft'
        assert {row['source_id'] for row in selected['work_context']['sources']} == {'S1', 'S2'}
        assert 'unread.md' not in selected['work_context']['files']
        assert (root/selected['reading_ref']['path']).is_file()
        # Reading navigation is supplementary; actual selected input and originals remain.
        assert 'input_version' in (root/selected['reading_ref']['path']).read_text(encoding='utf-8')
        await call('research_save', {'task': 'case',
            'sources': [{'source_id': 'S3', 'read_scope': 'full_text', 'read_evidence': 'unread.md'}]})
        await call('research_status', {'task': 'case', 'stage': 'draft'})
        args = {"task": "case", "evidence_paths": [], "domains": ["shipment and financial metric interpretation"], "include_assignment": True}
        await call("research_review", {**args, "reviewer": "self"}, error=True)
        pending = await call("research_review", args)
        assert len(pending["assignments"]) == 8 and pending["action_required"] == "host_agents"
        prepared = cli("research_workflow.py", "review", "--workspace", workspace, request=args)
        assert prepared["action_required"] == "host_agents" and not prepared["reviews_complete"]
        assert [item["assignment_ref"] for item in prepared["assignments"]] == [
            item["assignment_ref"] for item in pending["assignments"]]
        assert "counter.md" in pending["assignments"][0]["assignment"]["assignment"]["sources"]
        stored = [json.loads((root / item["assignment_ref"]["path"]).read_text(encoding="utf-8"))
                  for item in pending["assignments"]]
        assert all("assignment" not in item for item in stored)
        assert all(item["shared_input"] == stored[0]["shared_input"] for item in stored)
        # The same task can resume assignments stored by the previous version.
        old_job = pending["assignments"][0]
        old_path = root / old_job["assignment_ref"]["path"]
        old_bytes = json.dumps(old_job["assignment"], ensure_ascii=False, indent=2).encode("utf-8")
        old_path.write_bytes(old_bytes)
        pending = await call("research_review", args)
        assert pending["assignments"][0]["assignment"] == old_job["assignment"]
        assert old_path.read_bytes() == old_bytes
        sequence = 0
        async def submit(item, *, malformed=False, producer=False, task_root=root, review_args=args):
            nonlocal sequence
            sequence += 1
            folder = task_root/"captures"/str(sequence)
            folder.mkdir(parents=True)
            request = item["assignment"]
            reading = task_root/item['reading_ref']['path']
            assert reading.is_file() and 'assignment_version' in reading.read_text(encoding='utf-8')
            from check_delivery import sha256_file
            assert sha256_file(reading) == item['reading_ref']['sha256']
            assert load_assignment(task_root, item['assignment_ref']['path']) == request
            (folder/"request.json").write_text(json.dumps(request, ensure_ascii=False, indent=2), encoding="utf-8")
            command = [sys.executable, "-B", "-X", "utf8", str(worker)] + (["--malformed"] if malformed else [])
            process = await asyncio.create_subprocess_exec(*command, stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            stdout, stderr = await process.communicate(json.dumps(request, ensure_ascii=False).encode("utf-8"))
            (folder/"stdout.json").write_bytes(stdout); (folder/"stderr.txt").write_bytes(stderr)
            (folder/"command.json").write_text(json.dumps(command), encoding="utf-8")
            assert process.returncode == 0, stderr
            result = json.loads(stdout)
            identity = "synthetic-author" if producer else item.get("resume_host_task", result["execution_id"])
            (folder/"response.json").write_text(result["content"], encoding="utf-8")
            (folder/"execution.json").write_text(json.dumps({"host_task": identity, "status": "completed",
                "assignment_version": request["assignment_version"], "synthetic": True, "returncode": process.returncode}), encoding="utf-8")
            return await call("research_review", {**review_args, "host_result": {"slot_id": item["slot_id"], "host_task": identity,
                "response_path": (folder/"response.json").relative_to(task_root).as_posix(),
                "execution_path": (folder/"execution.json").relative_to(task_root).as_posix()}}, error=malformed or producer)

        # One malformed first response and one producer impersonation are retained/rejected; then complete actual slots.
        await submit(pending["assignments"][0], producer=True)
        await submit(pending["assignments"][0], malformed=True)
        while pending["assignments"]:
            pending = await submit(pending["assignments"][0])
        assert pending["reviews_complete"] and not pending["delivery_ready"] and pending["open_issues"]
        rows = [json.loads(line) for line in (root/"logs/review.jsonl").read_text(encoding="utf-8").splitlines()]
        negatives = [row for row in rows if row.get("record_type") == "model_review" and row.get("status") == "completed"]
        assert len(negatives) == 8 and all(row["report_verdict"] == "needs_revision" for row in negatives)
        assert any(row.get("status") == "incomplete" for row in rows)
        for original in negatives:
            with (root/"logs/review.jsonl").open("a", encoding="utf-8") as log:
                log.write(json.dumps({"record_type": "finding_disposition", "attempt_id": original["attempt_id"],
                    "schema_version": 2, "decision_actor": {"id": "author:case", "role": "author"},
                    "artifact_sha256": original["artifact_sha256"], "response_sha256": original["response"]["sha256"],
                    "finding_id": "F1", "decision": "no_change", "reason": "Synthetic author tries to waive the defect.",
                    "evidence": "final.md paragraph 2"})+"\n")
        assert not (await call("research_finish", {"task": "case", "message": "Complete."}))["completed"]
        first_report = (root/"final.md").read_bytes()
        (root/"first-draft.md").write_bytes(first_report)
        first_log = (root/"logs/review.jsonl").read_bytes()
        (root/"first-review-log.jsonl").write_bytes(first_log)
        # An input-only revision must carry unresolved findings even when prose is identical.
        await call("research_save", {"task": "case", "sources": [{"source_id": "S2", "title": "Catalog and delivery terms"}],
            "requirements": [{"requirement_id": "R1", "summary": "Distinguish shipment counts from revenue, explain missing evidence, and preserve the source's reporting period."}]})
        input_revision = await call("research_review", {**args, "revision": True})
        assert (root/"final.md").read_bytes() == first_report
        carried = input_revision["assignments"][0]["assignment"]["assignment"]["prior_required_findings"]
        content_findings = [item for item in carried if item['slot_id'] != 'audit']
        assert len(content_findings) == 8 and all(item['finding']['finding_id'] == 'F1' for item in content_findings), carried
        assert {item['finding']['finding_id'] for item in carried if item['slot_id'] == 'audit'} == {
            'critical_checks/1', 'sample_checks/0', 'open_issues/0'}, carried
        for item in input_revision['assignments']:
            previous = item['assignment']['revision_context']['reviews'][item['slot_id']]
            assert item['resume_host_task'] == previous['execution_id']
        # Only one reviewer answers this intermediate version; the others must
        # still recover their own earlier work after another manuscript change.
        input_revision = await submit(input_revision['assignments'][0])
        corrected = "The source reports twelve shipments.\n\nRevenue is not reported. A shipment count cannot establish recognized revenue without prices and recognition terms.\n\nThe catalog adds product details but no financial evidence, so it does not resolve the gap.\n"
        changed = await call("research_save", {"task": "case", "draft": {"path": "final.md", "content": corrected,
            "host_task": "synthetic-author", "complete": True}})
        assert changed["ok"] and changed["backups"]
        pending = await call("research_review", {**args, "revision": True})
        for item in pending['assignments']:
            context = item['assignment']['revision_context']
            previous = context['reviews'][item['slot_id']]
            assert item['resume_host_task'] == previous['execution_id']
            old = load_assignment(root, previous['input']['path'])
            assert context['report_changes'] == [
                {'change': 'replace', 'previous_lines': [line, line], 'current_lines': [line, line],
                 'previous_text': old['assignment']['report'].splitlines()[line - 1],
                 'current_text': corrected.splitlines()[line - 1]} for line in (3, 5)]
            if item['slot_id'] == 'requirements':
                assert previous['input_version'] == input_revision['input_version']
                assert 'requirements' not in context['changed_context']
            else:
                assert previous['input_version'] != input_revision['input_version']
                assert 'requirements' in context['changed_context']
                assert {'section': 'sources', 'path': 'data/source_registry.csv'} in context['changed_materials']
        assert not (await call('research_finish', {'task': 'case', 'message': 'Not yet confirmed.'}))['completed']
        while pending["assignments"]:
            pending = await submit(pending["assignments"][0])
        assert pending["delivery_ready"] and pending["completion_check"]["completed_slots"] == 10, pending
        done = await call("research_finish", {"task": "case", "message": "The requested report is complete."})
        assert done["completed"], done
        current = await call("research_status", {"task": "case"})
        assert current["progress"]["status"] == "complete" and current["delivery_check"]["ok"]
        assert (root/"first-draft.md").read_bytes() == first_report
        assert (root/"first-review-log.jsonl").read_bytes() == first_log
        accepted = check_completion(root)
        assert accepted["ok"] and accepted["terminal_state"] and accepted["review_completion"]["ok"], accepted
        historical = cli("check_delivery.py", root, "--require-complete", "--contract-version", "2", "--json", expected_exit=1)
        assert "invalid_delivery_contract_version" in historical["flags"], historical
        # Both prose changes and source-only changes invalidate the retained delivery.
        report_bytes = (root/"final.md").read_bytes()
        (root/"final.md").write_text(corrected+"\nRevenue is twelve.\n", encoding="utf-8")
        changed_report = check_completion(root, expected_exit=1)
        assert "stale_delivery_receipt" in changed_report["flags"], changed_report
        assert any("final.md" in finding for finding in changed_report["findings"]), changed_report
        (root/"final.md").write_bytes(report_bytes)
        receipt = (root/"state/final_delivery.json").read_bytes()
        progress_bytes = (root/"state/progress.json").read_bytes()
        (root/"counter.md").write_text("Changed after delivery.\n", encoding="utf-8")
        changed_input = check_completion(root, expected_exit=1)
        assert "stale_delivery_receipt" in changed_input["flags"], changed_input
        assert any("counter.md" in finding for finding in changed_input["findings"]), changed_input
        stale = await call("research_status", {"task": "case"})
        assert stale["progress"]["status"] == "stale" and not stale["delivery_check"]["ok"]
        assert (root/"state/final_delivery.json").read_bytes() == receipt
        assert (root/"state/progress.json").read_bytes() == progress_bytes
        resources = await client.list_resources()
        assert any(str(item.uri) == "research-toolkit://instructions" for item in resources.resources)
        prompts = await client.list_prompts()
        assert any(item.name == "research" for item in prompts.prompts)
        # The same saved research task continues a selected unit review without
        # copying its perspective/domain configuration into every result call.
        await call('research_save', {'task': 'case', 'draft': {
            'path': 'analysis/outline.md', 'kind': 'analysis', 'unit_id': 'outline',
            'host_task': 'synthetic-outline-author', 'complete': True,
            'content': 'Explain shipments and their reporting period. Separate the missing revenue evidence from the observed shipment count.'}})
        unit_args = {'task': 'case', 'artifact': 'analysis/outline.md', 'scope': 'outline', 'evidence_paths': []}
        unit = await call('research_review', {**unit_args,
            'perspectives': ['requirements', 'structure_and_depth'], 'domains': ['reporting measures']})
        resumed = await call('research_review', unit_args)
        assert resumed['input_version'] == unit['input_version']
        assert [x['slot_id'] for x in resumed['assignments']] == ['requirements', 'structure_and_depth', 'domain-1']
        changed = await call('research_review', {**unit_args, 'perspectives': ['evidence'], 'revision': True})
        assert [x['slot_id'] for x in changed['assignments']] == ['evidence', 'domain-1']

        # Evaluation preserves a frozen negative sample, while delivery above
        # still requires revision and passing independent final acceptance.
        for label, manuscript, verdict in (
                ('evaluation-positive', corrected, 'pass'),
                ('evaluation-negative', first_report.decode('utf-8'), 'needs_revision')):
            task = await call('research_start', {'task': label, 'brief': BRIEF})
            evaluation_root = Path(task['task_directory'])
            (evaluation_root/'source.md').write_bytes((root/'source.md').read_bytes())
            saved = await call('research_save', {'task': label,
                'sources': [{'source_id': 'S1', 'title': 'Shipments', 'url': 'https://example.org/source',
                             'source_type': 'primary', 'read_scope': 'full_text', 'read_evidence': 'source.md'}],
                'claims': [{'claim_id': 'C1', 'claim': 'Twelve shipments', 'claim_type': 'verified_fact',
                            'supporting_sources': ['S1']}],
                'draft': {'path': 'final.md', 'main': True, 'host_task': 'synthetic-author',
                          'complete': True, 'content': manuscript}})
            assert saved['ok'], saved
            sample = (evaluation_root/'final.md').read_bytes()
            evaluation_args = {**args, 'task': label, 'purpose': 'evaluation'}
            evaluation = await call('research_review', evaluation_args)
            assert not evaluation['evaluation_complete']
            if label == 'evaluation-positive':
                summary = await submit(evaluation['assignments'][0], task_root=evaluation_root,
                                       review_args={**evaluation_args, 'summary': True})
                assert summary['submission_recorded'] and not summary['delivery_ready'], summary
                assert summary['action_required'] == 'host_agents', summary
                assert summary['pending_assignments'] == len(evaluation['assignments']) - 1, summary
                assert not {'assignments', 'open_issues', 'completion_check'}.intersection(summary), summary
                cli_summary = cli('research_workflow.py', 'review', '--summary', '--workspace', workspace,
                                  request=evaluation_args)
                assert summary == {**cli_summary, 'submission_recorded': True}, summary
                evaluation = await call('research_review', evaluation_args)
            while evaluation['assignments']:
                evaluation = await submit(evaluation['assignments'][0], task_root=evaluation_root,
                                          review_args=evaluation_args)
            assert evaluation['evaluation_complete'] and evaluation['evaluation_verdict'] == verdict, evaluation
            assert evaluation['action_required'] is None and not evaluation['delivery_ready'], evaluation
            assert evaluation['completion_check']['completed_slots'] == 6, evaluation
            cli_evaluation = cli('research_workflow.py', 'review', '--workspace', workspace, request=evaluation_args)
            assert evaluation.get('submission_recorded') is True
            assert cli_evaluation == {key: value for key, value in evaluation.items() if key != 'submission_recorded'}
            finish = cli('research_workflow.py', 'finish', '--workspace', workspace,
                         request={'task': label, 'message': 'Report is complete.'}, expected_exit=1)
            assert 'report_delivery' in finish['error'], finish
            assert cli('check_review_completion.py', evaluation_root)['ok']
            assert (evaluation_root/'final.md').read_bytes() == sample
            assert not (evaluation_root/'state/final_delivery.json').exists()
    (base/"RESULT.json").write_text(json.dumps({"result": "pass", "kind": "synthetic_stdio_contract_control",
        "research_quality_assessed": False, "completed_current_slots": 10, "retained_initial_negative_slots": 8,
        "completion_semantics": {"in_progress_default_passes": True, "in_progress_completion_fails": True,
            "unfinished_finish_cli_exit": 1, "pending_review_cli_exit": 0,
            "accepted_completion_passes": True, "changed_report_rejected": True,
            "changed_input_rejected": True, "completion_checks_leave_task_bytes_unchanged": True,
            "positive_and_negative_evaluations_complete_without_delivery": True,
            "previously_saved_inline_and_shared_role_inputs_resume": True},
        "command": "python scripts/check_mcp_contract.py", "artifacts": str(base)}, indent=2), encoding="utf-8")
    print("PASS: packaged MCP stdio, retained v2 plans, v3 review and evaluation, execution capture, source binding and stale delivery.")
    print("Retained control artifacts: " + str(base))


def main():
    destination = Path(os.environ.get("IRF_TEST_ARTIFACT_DIR", ROOT/"evals/runs"))
    destination.mkdir(parents=True, exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix="mcp-contract-", dir=destination))
    verify_readme_example(base)
    asyncio.run(verify(base))


if __name__ == "__main__":
    main()
