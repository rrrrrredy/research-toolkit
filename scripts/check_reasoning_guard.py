"""Offline response replay for guarded independent requests and the one-unit smoke."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import review_runner
from review_runner import ReviewFailure, run_generic, validate_review_config


MODELS = {
    "deepseek-flash": ("https://api.deepseek.com/v1", "max_tokens"),
    "glm-5.4": ("https://api.z.ai/api/paas/v4", "max_tokens"),
    "kimi-k3.1-pro": ("https://api.moonshot.cn/v1", "max_completion_tokens"),
    "LongCat-2.5": ("https://api.longcat.chat/openai/v1", "max_tokens"),
}
REQUEST = {"route": "standard", "input_version": "fixture-version", "assignment_version": "utterly-fresh",
           "assignment": {"report_path": "final.md", "report": "Recompute the supplied balance.",
                          "targets": {"final.md": {"lines": 1, "inline": True}},
                          "sources": {"terms.csv": "cap,charge\n200000,198000\n"}, "source_files": {}}}


def config(model, *, parameters=None, **guard):
    return {"id": "guarded-reviewer", "backend": "generic", "model": model, "base_url": MODELS[model][0],
            "parameters": parameters or {}, "reasoning_guard": guard}


def answer(identity, reason="stop", content="{}", *, prompt=20, completion=30, thinking=None, calls=None):
    message = {"role": "assistant", "content": content}
    usage = {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": prompt + completion}
    if thinking is not None:
        usage["completion_tokens_details"] = {"reasoning_tokens": thinking}
        message["reasoning_content"] = "private-window-marker-" + identity
    if calls:
        message["tool_calls"] = calls
    return {"id": identity, "choices": [{"message": message, "finish_reason": reason}], "usage": usage}


class Replay:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.bodies = []

    def __call__(self, config, body):
        self.bodies.append(deepcopy(body))
        response = next(self.responses)
        if callable(response):
            response = response(body)
        return json.dumps(response), None


class GuardTests(unittest.TestCase):
    def test_four_provider_payloads_and_local_validation(self):
        samples = {"deepseek-flash": {"reasoning_effort": "high", "thinking": {"type": "enabled"}},
                   "glm-5.4": {"reasoning_effort": "high", "thinking": {"type": "enabled"}},
                   "kimi-k3.1-pro": {"reasoning_effort": "high"},
                   "LongCat-2.5": {"thinking": {"type": "enabled"}}}
        for model, (url, output_key) in MODELS.items():
            with self.subTest(model=model):
                params = samples[model]
                trusted = config(model, parameters=params, final_max_tokens=2048)
                validate_review_config({"reviewers": [trusted]})
                replay = Replay(answer("first", thinking=4), answer("independent", thinking=5))
                with patch.object(review_runner, "exchange_chat", replay):
                    for _ in range(2):
                        run_generic(trusted, REQUEST)
                for body in replay.bodies:
                    expected = {"model", "messages", "stream", output_key, *params}
                    self.assertEqual(set(body), expected)
                    self.assertEqual(body[output_key], 2048)
                    self.assertEqual([entry["role"] for entry in body["messages"]], ["system", "user"])
                    self.assertNotIn("private-window-marker", json.dumps(body["messages"]))
                for field in ("temperature", "thinking_budget", "unverified_extension"):
                    with self.assertRaisesRegex(ValueError, field):
                        validate_review_config({"reviewers": [{**trusted, "parameters": {field: 1}}]})
        for model, params in (("glm-5.4", {"thinking": {"type": "disabled"}}),
                              ("kimi-k3.1-pro", {"max_tokens": 1024}),
                              ("kimi-k3.1-pro", {"thinking": {"type": "enabled"}}),
                              ("LongCat-2.5", {"reasoning_effort": "low"})):
            with self.assertRaises(ValueError):
                validate_review_config({"reviewers": [config(model, parameters=params)]})
        with self.assertRaisesRegex(ValueError, "endpoint"):
            validate_review_config({"reviewers": [{**config("glm-5.4"), "base_url": "https://example.com/v1"}]})

    def test_r6_reasoning_only_and_focused_longcat_retry(self):
        replay = Replay(answer("r6", "length", None, prompt=3575, completion=65536, thinking=65535),
                        answer("hypothetical-recovery"))
        with patch.object(review_runner, "exchange_chat", replay):
            result = run_generic(config("LongCat-2.5", total_tokens=108032, final_max_tokens=65536,
                                        parameters={"thinking": {"type": "enabled"}}), REQUEST)
        first, second = result["capture"]["attempts"]
        self.assertEqual(first["classification"], "reasoning_truncated")
        self.assertEqual(first["remaining_tokens"], 38921)
        self.assertEqual(replay.bodies[0]["max_tokens"], 65536)
        body = replay.bodies[1]
        self.assertLess(body["max_tokens"], 38921)
        self.assertNotIn("reasoning_effort", body)
        self.assertEqual(body["messages"][1], replay.bodies[0]["messages"][1])
        self.assertIn("省略无争议", body["messages"][0]["content"])
        self.assertIn("判词", body["messages"][0]["content"])
        self.assertEqual(second["classification"], "completed")

    def test_r8_kimi_six_calls_use_one_budget_and_preserve_only_same_window_protocol(self):
        def tool(index, prompt, completion):
            call = {"id": f"t{index}", "type": "function", "function": {"name": "calculate",
                "arguments": json.dumps({"query": "SELECT 200000 - 198000 AS headroom"})}}
            return answer(f"r8-{index}", "tool_calls", None, prompt=prompt, completion=completion,
                          thinking=completion - 30, calls=[call])
        responses = [tool(i, prompt, output) for i, (prompt, output) in enumerate(zip(
            (6000, 7500, 8000, 8500, 10000), (800, 1000, 1014, 1400, 1800)))]
        responses.extend([answer("r8-final", prompt=10011, completion=3269, thinking=2000),
                          answer("next-window")])
        replay = Replay(*responses)
        trusted = config("kimi-k3.1-pro", tools=True, total_tokens=80000)
        with patch.object(review_runner, "exchange_chat", replay):
            result = run_generic(trusted, REQUEST)
            run_generic(trusted, {**REQUEST, "assignment_version": "next-window"})
        budget = result["capture"]["budget"]
        self.assertEqual((budget["prompt_tokens"], budget["completion_tokens"], budget["total_tokens"]),
                         (50011, 9283, 59294))
        self.assertEqual(budget["unknown_billing_attempts"], 0)
        self.assertLessEqual(replay.bodies[0]["max_completion_tokens"], 16384)
        for turn in range(1, 6):
            history = replay.bodies[turn]["messages"]
            self.assertEqual(history[-2]["reasoning_content"], f"private-window-marker-r8-{turn - 1}")
            self.assertEqual(history[-1]["tool_call_id"], f"t{turn - 1}")
            self.assertIn("2000", history[-1]["content"])
        self.assertNotIn("private-window-marker", json.dumps(replay.bodies[-1]))
        self.assertNotIn("role\": \"tool", json.dumps(replay.bodies[-1]))

    def test_length_content_empty_and_unknown_usage_take_distinct_paths(self):
        for response, status in ((answer("some", "length", "partial opinion"), "output_truncated"),
                                 (answer("none", "stop", "  "), "empty_response")):
            with self.subTest(status=status), patch.object(review_runner, "exchange_chat", Replay(response)):
                with self.assertRaises(ReviewFailure) as error:
                    run_generic(config("deepseek-flash", total_tokens=80000), REQUEST)
                self.assertEqual(error.exception.capture["status"], status)
        missing = answer("missing")
        del missing["usage"]
        with patch.object(review_runner, "exchange_chat", Replay(missing)):
            with self.assertRaises(ReviewFailure) as error:
                run_generic(config("deepseek-flash", total_tokens=80000), REQUEST)
        self.assertEqual(error.exception.capture["budget"]["unknown_billing_attempts"], 1)
        replay = Replay(answer("no-output", "length", None), answer("no-output-again", "length", None))
        with patch.object(review_runner, "exchange_chat", replay):
            with self.assertRaises(ReviewFailure) as error:
                run_generic(config("deepseek-flash", parameters={"reasoning_effort": "max"},
                                   total_tokens=80000), REQUEST)
        self.assertEqual(error.exception.capture["status"], "length_without_output")
        self.assertEqual(len(replay.bodies), 2)
        self.assertEqual(replay.bodies[1]["reasoning_effort"], "low")

    def test_smoke_routes_writer_then_reviewer_with_one_shared_cap(self):
        from check_research_workflow import standard_response
        from smoke_standard_review import run

        def reviewer(body):
            request = json.loads(body["messages"][1]["content"])
            self.assertEqual(request["route"], "standard")
            self.assertNotIn("private-window-marker-author", json.dumps(body))
            self.assertEqual(len(request["assignment"]["sources"]), 2)
            return answer("review", content=json.dumps(standard_response(request)), prompt=5400, completion=1200)

        replay = Replay(answer("author", content="# Revised decision\nThe verified remaining margin is 2,000.",
                               prompt=4100, completion=750, thinking=600), reviewer)
        with tempfile.TemporaryDirectory() as folder, patch.object(review_runner, "exchange_chat", replay):
            result = run(Path(folder), 80000)
            self.assertTrue(result["completed"], result)
            self.assertEqual(result["budget"]["total_tokens"], 11450)
            self.assertEqual(result["budget"]["limit"], 80000)
            self.assertEqual(len(replay.bodies), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
