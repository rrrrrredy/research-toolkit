#!/usr/bin/env python3
"""Explicit one-unit DeepSeek smoke with separate author and exit-review windows."""

from __future__ import annotations
import sys

if __name__ == "__main__" and sys.version_info < (3, 10):
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from python_guard import version_error
    raise SystemExit(version_error())

if __name__ == "__main__":
    from service_policy import guard_cli
    guard_cli()

import argparse
import json
import os
from pathlib import Path

from review_runner import exchange_chat
from standard_review_test_driver import TOKEN_CAP, run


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
        result = run(args.workspace, args.max_tokens, exchange_chat=exchange_chat)
    except (OSError, ValueError) as exc:
        print(json.dumps({"completed": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["completed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
