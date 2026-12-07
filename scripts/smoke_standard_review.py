#!/usr/bin/env python3
"""Explicit one-unit DeepSeek smoke with separate author and exit-review windows."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import research_workflow as workflow
import review_runner
from reasoning_guard import TokenBudget, execute
from review_runner import ReviewFailure
from task_storage import save


TASK = "deepseek-standard-smoke"
MODEL = "deepseek-flash"
TOKEN_CAP = 80_000
QUESTION = ("Revise the supplied procurement memo for 76 boxes. Read the two supplied originals, "
            "recalculate headroom and preserve the delivery conditions. Report the result in Markdown "
            "with the columns Metric, Value and Basis. Use only the supplied material.")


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
    try:
        author = execute(reviewer, {}, author_body, review_runner.exchange_chat, review_runner.endpoint_url(reviewer),
                         budget=budget)
        save(root, "logs/smoke-author.json", author["capture"])
        saved = workflow.save_records(workspace, TASK, draft={"path": "final.md", "host_task": author["execution_id"],
                                      "content": author["content"], "complete": True})
        if not saved["ok"]:
            return {"completed": False, "task_directory": str(root), "save": saved, "budget": budget.report()}
        review = workflow.review(workspace, TASK, [], config={"reviewers": [reviewer]},
            runner=lambda config, request, cwd: review_runner.run_generic(config, request, budget=budget))
        if not review["delivery_ready"]:
            return {"completed": False, "task_directory": str(root), "review": workflow.review_summary(review),
                    "budget": budget.report()}
        delivered = workflow.finish(workspace, TASK, "The current decision memo is ready.")
        return {**delivered, "task_directory": str(root), "budget": budget.report()}
    except ReviewFailure as exc:
        save(root, "logs/smoke-failure.json", exc.capture)
        return {"completed": False, "task_directory": str(root), "error": str(exc), "budget": budget.report()}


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
