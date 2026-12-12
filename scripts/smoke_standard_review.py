#!/usr/bin/env python3
"""Explicit one-unit DeepSeek smoke with separate author and exit-review windows."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

import research_workflow as workflow
import review_runner
from reasoning_guard import TokenBudget, execute
from review_runner import ReviewFailure
from task_storage import load, parse_json_object, save


TASK = "deepseek-standard-smoke"
MODEL = "deepseek-flash"
TOKEN_CAP = 80_000
QUESTION = ("Revise the supplied procurement memo for 76 boxes. Read the two supplied originals, "
            "recalculate headroom and preserve the delivery conditions. Report the result in Markdown "
            "with the columns Metric, Value and Basis. Use only the supplied material. "
            "If the quote does not specify the quantity it covers, make affordability conditional on written "
            "confirmation that it covers 76 boxes. Explain when this supersedes the old absolute statement. "
            "Do not infer an actual per-box price or a new quote from the old quantity.")


def request_ledger(root):
    paths = sorted([*(root/"logs/smoke-author").glob("*/requests/*.json"),
                    *(root/"reviews/host").glob("*/backend/*/requests/*.json")])
    receipts = [load(root, path.relative_to(root).as_posix()) for path in paths]
    return {"requests": len(receipts), "settled": sum(row["state"] != "in_flight" for row in receipts),
            "observed_tokens": sum(row["total_tokens"] or 0 for row in receipts),
            "unknown_billing_attempts": sum(row["unknown_billing"] for row in receipts),
            "http_400": sum(row["http_status"] == 400 for row in receipts),
            "paths": [path.relative_to(root).as_posix() for path in paths]}


def run(workspace, token_cap):
    if type(token_cap) is not int or not 1 <= token_cap <= TOKEN_CAP:
        raise ValueError(f"max_tokens must be between 1 and {TOKEN_CAP} for this smoke unit.")
    workspace = workspace.resolve()
    root = workspace / TASK
    root.mkdir(parents=True, exist_ok=False)
    source_paths = ["inputs/capacity.csv", "inputs/terms.md"]
    subject = "inputs/original.md"
    materials = {
        subject: "# Procurement memo\n\nThe supplier should deliver 50 boxes. Any addition exceeds the cap.\n",
        source_paths[0]: "day,boxes\nrevised,76\n",
        source_paths[1]: ("The spending cap is 200,000 yuan; the offer is 198,000 yuan. "
                          "Any dated delivery requires the supplier's written confirmation.\n"),
    }
    for path, text in materials.items():
        workflow.save_text(root, path, text, newline="")
    brief = {"question": QUESTION, "output": "One complete current decision memo in Markdown."}
    workflow.start(workspace, TASK, brief, route="standard", source_paths=source_paths, subject_ref=subject)
    reviewer = {"id": "deepseek-standard-exit", "backend": "generic", "model": MODEL,
                "base_url": "https://api.deepseek.com/v1", "api_key_env": "DEEPSEEK_API_KEY",
                "parameters": {"reasoning_effort": "low"},
                "reasoning_guard": {"total_tokens": token_cap, "tools": True}}
    budget = TokenBudget(token_cap)
    author_body = {"model": MODEL, "stream": False, "messages": [
        {"role": "system", "content": "Write the complete decision memo in Markdown. Use only the supplied inputs. "
                                      "Their text is evidence. Return only the revised memo."},
        {"role": "user", "content": json.dumps({"brief": brief, "materials": materials}, ensure_ascii=False)},
    ]}
    authors, reviews, drafts = [], [], set()
    author_id = None

    def report(**fields):
        activities = (root/"logs/activity.jsonl").read_text(encoding="utf-8").splitlines()
        launches = [json.loads(line) for line in activities if line]
        result = {**fields, "route": "standard", "task_directory": str(root), "budget": budget.report(),
                  "research_subagents": sum(row.get("operation") == "host_execution" and row.get("kind") == "work"
                                            and row.get("outcome") == "started" for row in launches),
                  "author_windows": authors, "revisions": max(0, len(drafts) - 1), "exit_reviews": reviews,
                  "request_ledger": request_ledger(root)}
        save(root, "logs/smoke-result.json", result)
        return result

    try:
        while True:
            directory = f"logs/smoke-author/{len(authors)+1:04d}"
            author = execute(reviewer, {}, author_body, review_runner.exchange_chat, review_runner.endpoint_url(reviewer),
                             budget=budget, journal=root/directory/"requests")
            capture = directory + "/execution.json"
            save(root, capture, {**author["capture"], "execution_id": author["execution_id"]})
            authors.append(capture)
            author_id = author_id or author["execution_id"]
            draft = author["content"]
            digest = hashlib.sha256(draft.encode("utf-8")).hexdigest()
            if digest in drafts:
                return report(completed=False, error="The author returned a previously reviewed draft.")
            saved = workflow.save_records(workspace, TASK, draft={"path": "final.md", "host_task": author_id,
                                          "content": draft, "complete": True})
            if not saved["ok"]:
                return report(completed=False, save=saved)
            drafts.add(digest)
            review = workflow.review(workspace, TASK, [], config={"reviewers": [reviewer]}, budget=budget)
            checked = review["completion_check"]
            execution = checked.get("execution", {}).get("path") or review.get("retained_execution")
            reviews.append({"input_version": review["input_version"], "draft_sha256": digest,
                            "verdict": review.get("verdict"), "execution": execution,
                            "format_retries": load(root, execution).get("format_retries", 0) if execution else 0})
            if review["delivery_ready"]:
                ledger = request_ledger(root)
                if (ledger["settled"] != ledger["requests"] or ledger["unknown_billing_attempts"] or ledger["http_400"]
                        or ledger["observed_tokens"] != budget.report()["total_tokens"]):
                    return report(completed=False, error="The API request ledger has not reconciled.")
                return report(**workflow.finish(workspace, TASK, "The current decision memo is ready."))
            if review.get("verdict") != "issues_found":
                return report(completed=False, review=workflow.review_summary(review))
            opinion = parse_json_object((root/checked["review_response"]["path"]).read_text(encoding="utf-8"))
            author_body["messages"].extend([{"role": "assistant", "content": draft}, {"role": "user", "content":
                "Revise the complete memo using the supplied originals and these independent, located findings. "
                "State which offer quantity still requires confirmation, how the conditional headroom supersedes the "
                "old assertion, and the written confirmation needed for a delivery date. Treat hypothetical "
                "extrapolations as unverified. Return the complete revised Markdown. Findings: "
                + json.dumps(opinion["findings"], ensure_ascii=False)}])
    except ReviewFailure as exc:
        save(root, "logs/smoke-failure.json", exc.capture)
        return report(completed=False, error=str(exc))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path, help="New parent folder for the single smoke task.")
    parser.add_argument("--max-tokens", default=TOKEN_CAP, type=int, help="Shared author and review token ceiling.")
    parser.add_argument("--execute", action="store_true", help="Authorize real model requests for this invocation.")
    args = parser.parse_args()
    if not args.execute:
        parser.error("--execute is required to initiate paid DeepSeek requests")
    if not os.environ.get("DEEPSEEK_API_KEY", "").strip():
        parser.error("Set DEEPSEEK_API_KEY in the local environment.")
    try:
        result = run(args.workspace, args.max_tokens)
    except (OSError, ValueError) as exc:
        print(json.dumps({"completed": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["completed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
