"""Bound individual requests for explicitly configured, versioned research routes."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import json
from time import monotonic

from task_storage import nonempty, parse_json_object


@dataclass(frozen=True)
class Provider:
    endpoints: tuple[str, ...]
    output_field: str
    output_limit: int
    efforts: tuple[str, ...]
    thinking_modes: tuple[str, ...]
    tools: bool


# Profiles identify an exact API surface. Other gateways (including the
# domestic GLM endpoint and Kimi Code) keep their existing unguarded options.
PROVIDERS = {
    "deepseek-flash": Provider(("https://api.deepseek.com/chat/completions",
                               "https://api.deepseek.com/v1/chat/completions"),
                              "max_tokens", 393216, ("none", "low", "high", "max"), ("enabled", "disabled"), True),
    "glm-5.4": Provider(("https://api.z.ai/api/paas/v4/chat/completions",),
                        "max_tokens", 131072, ("low", "high", "max"), ("enabled",), True),
    "kimi-k3.1-pro": Provider(("https://api.moonshot.cn/v1/chat/completions",),
                             "max_completion_tokens", 1048576, ("low", "high", "max"), (), True),
    "LongCat-2.5": Provider(("https://api.longcat.chat/openai/v1/chat/completions",),
                           "max_tokens", 262144, (), ("enabled", "disabled"), False),
}
CONTEXT_LIMIT = 1_000_000
MIN_OUTPUT = 512
FOCUS = (
    "\nRetry with concise derivations. Keep full manuscript coverage and the user's exact table and verdict format. "
    "Skip exposition of uncontested material. Give the decisive checks, conflict arithmetic, and final verdict directly. "
    "保留全稿覆盖和用户指定的表格、列名与逐项判词格式。省略无争议内容的展开，直接给出冲突核验算式与最终判定。"
)


def options(config, endpoint):
    model = config["model"]
    profile = PROVIDERS.get(model)
    if profile is None or endpoint not in profile.endpoints:
        raise ValueError("reasoning_guard requires a verified Chat Completions endpoint and exact model.")
    given = config["reasoning_guard"]
    defaults = {"total_tokens": None, "read_max_tokens": 16384, "final_max_tokens": 32768,
                "max_steps": 12, "tools": False}
    if not isinstance(given, dict) or given.keys() - defaults.keys():
        raise ValueError("reasoning_guard uses total_tokens, read_max_tokens, final_max_tokens, max_steps and tools.")
    limits = {**defaults, **given}
    for name in ("read_max_tokens", "final_max_tokens", "max_steps", "total_tokens"):
        value = limits[name]
        if name == "total_tokens" and value is None:
            continue
        if type(value) is not int or value < 1:
            raise ValueError(f"reasoning_guard.{name} must be a positive integer.")
    if type(limits["tools"]) is not bool or limits["tools"] and not profile.tools:
        raise ValueError(f"reasoning_guard.tools is unavailable on this endpoint for {model}.")
    settings = config.get("parameters", {})
    allowed = {profile.output_field}
    if profile.efforts:
        allowed.add("reasoning_effort")
    if profile.thinking_modes:
        allowed.add("thinking")
    unknown = settings.keys() - allowed
    if unknown:
        raise ValueError(f"reasoning_guard parameters unsupported for {model}: {', '.join(sorted(unknown))}.")
    if "thinking" in settings:
        thinking = settings["thinking"]
        if (not isinstance(thinking, dict) or set(thinking) != {"type"}
                or thinking["type"] not in profile.thinking_modes):
            raise ValueError(f"Unsupported thinking.type for {model}.")
    if "reasoning_effort" in settings and settings["reasoning_effort"] not in profile.efforts:
        raise ValueError(f"Unsupported reasoning_effort for {model}.")
    if profile.output_field in settings:
        cap = settings[profile.output_field]
        if type(cap) is not int or not 1 <= cap <= profile.output_limit:
            raise ValueError(f"{profile.output_field} is outside the verified range for {model}.")
    return profile, limits, dict(settings)


def counts(value):
    if not isinstance(value, dict):
        return None, None, None
    prompt, completion = value.get("prompt_tokens"), value.get("completion_tokens")
    details = value.get("completion_tokens_details")
    thinking = details.get("reasoning_tokens") if isinstance(details, dict) else None
    if (any(type(v) is not int or v < 0 for v in (prompt, completion))
            or "total_tokens" in value and (type(value["total_tokens"]) is not int
                                            or value["total_tokens"] != prompt + completion)
            or thinking is not None and (type(thinking) is not int or not 0 <= thinking <= completion)):
        return None, None, None
    return prompt, completion, thinking


class TokenBudget:
    """One optional hard allowance shared by an author and all review attempts."""

    def __init__(self, limit=None):
        self.limit = limit
        self.prompt = self.completion = self.reasoning = self.unknown = 0

    @property
    def remaining(self):
        return None if self.limit is None else self.limit - self.prompt - self.completion

    def charge(self, usage):
        prompt, completion, reasoning = counts(usage)
        if prompt is None:
            self.unknown += 1
        else:
            self.prompt += prompt
            self.completion += completion
            if reasoning is not None:
                self.reasoning += reasoning
        return prompt, completion, reasoning

    def report(self):
        return {"limit": self.limit, "prompt_tokens": self.prompt, "completion_tokens": self.completion,
                "known_reasoning_tokens": self.reasoning, "total_tokens": self.prompt + self.completion,
                "remaining_tokens": self.remaining, "unknown_billing_attempts": self.unknown}


def tool(name, description, properties, required):
    return {"type": "function", "function": {"name": name, "description": description,
        "parameters": {"type": "object", "properties": properties, "required": required,
                       "additionalProperties": False}}}


TOOLS = [
    tool("read_material", "Read a line range, at most 160 lines, from a frozen packet path.",
         {"ref": {"type": "string"}, "start_line": {"type": "integer"}, "end_line": {"type": "integer"}},
         ["ref", "start_line", "end_line"]),
    tool("calculate", "Run the local read-only SQL calculator on a supplied text table, or calculate without a material.",
         {"query": {"type": "string"}, "ref": {"type": "string"}, "row_path": {"type": "string"},
          "table_index": {"type": "integer"}}, ["query"]),
]


def text_materials(packet):
    from standard_review import target_texts
    return {**packet["sources"], **target_texts(packet)}


def paginated_request(request):
    packet = request["assignment"]
    delivered = {name: [] for name in packet["targets"] if not packet["targets"][name]["inline"]}
    limited = dict(packet)
    for key, path in (("report", packet["report_path"]),
                      ("revision_original", packet.get("revision_original_path"))):
        if path in delivered:
            limited[key] = "Use read_material on " + path + " for each required line range."
    limited["sources"] = dict(packet["sources"])
    for name, text in packet["sources"].items():
        lines = len(text.splitlines())
        if len(text) > 8000 or lines > 160:
            limited["sources"][name] = {"lines": lines, "read_with": "read_material"}
            delivered[name] = []
    return {**request, "assignment": limited}, delivered


def call_tool(call, packet, delivered):
    from material_calculation import calculate_in_context
    function = call["function"]
    try:
        args = json.loads(function["arguments"])
        if not isinstance(args, dict):
            raise ValueError("Tool arguments must be a JSON object.")
        name = function["name"]
        if name == "calculate":
            if set(args) - {"query", "ref", "row_path", "table_index"} or not nonempty(args.get("query")):
                raise ValueError("Use calculate(query, ref, row_path, table_index).")
            if args.get("ref") in delivered and not delivered[args["ref"]]:
                raise ValueError("Read the authorized material by line range before using it for this calculation.")
            return calculate_in_context({"files": text_materials(packet)}, **args)
        if name != "read_material" or set(args) != {"ref", "start_line", "end_line"}:
            raise ValueError("Use read_material(ref, start_line, end_line).")
        ref, first, last = (args[key] for key in ("ref", "start_line", "end_line"))
        materials = text_materials(packet)
        if not nonempty(ref) or ref not in materials:
            raise ValueError("Use a frozen text material reference: " + ", ".join(sorted(materials)))
        rows = materials[ref].splitlines(keepends=True)
        if (type(first) is not int or type(last) is not int
                or not 1 <= first <= last <= len(rows) or last - first >= 160):
            raise ValueError(f"Read a valid inclusive range of at most 160 lines within 1 through {len(rows)}.")
        if ref in delivered:
            delivered[ref].append([first, last])
        return {"path": ref, "start_line": first, "end_line": last, "text": "".join(rows[first - 1:last])}
    except (ValueError, TypeError) as exc:
        return {"ok": False, "error": str(exc)}


def valid_calls(value):
    return (isinstance(value, list) and bool(value) and all(isinstance(item, dict)
            and nonempty(item.get("id")) and item.get("type") == "function"
            and isinstance(item.get("function"), dict) and nonempty(item["function"].get("name"))
            and isinstance(item["function"].get("arguments"), str) for item in value)
            and len({item["id"] for item in value}) == len(value))


def classify(reason, message, cap, completion, reasoning):
    text = nonempty(message.get("content"))
    calls = valid_calls(message.get("tool_calls"))
    if reason == "length":
        if text or calls:
            return "output_truncated"
        if completion is not None and reasoning is not None and completion >= cap and completion - reasoning <= 32:
            return "reasoning_truncated"
        return "length_without_output"
    if reason == "tool_calls" and calls:
        return "tools"
    if reason == "stop" and text and not message.get("tool_calls"):
        return "completed"
    return "empty_response" if reason == "stop" and not text else "incomplete_response"


def assistant_message(message):
    return {"role": "assistant", "content": message.get("content"),
            **{key: message[key] for key in ("reasoning_content", "tool_calls") if key in message}}


def same_findings(original, corrected):
    try:
        before, after = parse_json_object(original), parse_json_object(corrected)
    except ValueError:
        return False
    for key in ("verdict", "report_verdict", "result"):
        if key in before and after.get(key) != before[key]:
            return False
    old, new = before.get("review_checks", {}), after.get("review_checks", {})
    if not isinstance(old, dict) or not isinstance(new, dict):
        return False
    for slot, check in old.items():
        if isinstance(check, dict) and check.get("result") == "invalid":
            if not isinstance(new.get(slot), dict) or new[slot].get("result") != "invalid":
                return False

    # Preserve multiplicity even when the repair reorders checks or object keys.
    def entries(items):
        return Counter(json.dumps(item, sort_keys=True) for item in items)

    for key in ("findings", "open_issues", "critical_checks", "sample_checks"):
        old, new = before.get(key, []), after.get(key, [])
        if not isinstance(old, list) or not isinstance(new, list):
            return False
        if key in ("critical_checks", "sample_checks"):
            old = [item for item in old if isinstance(item, dict) and item.get("result") == "defect"]
        if entries(old) - entries(new):
            return False
    return True


def execute(config, request, base_body, exchange, endpoint, *, budget=None, journal=None, response_check=None):
    from review_runner import ReviewFailure, build_review_messages, recorded_exchange
    from standard_review import coverage_gaps
    profile, limits, parameters = options(config, endpoint)
    budget = TokenBudget(limits["total_tokens"]) if budget is None else budget
    use_tools = limits["tools"] and request.get("route") == "standard" and "targets" in request.get("assignment", {})
    packet = request.get("assignment", {})
    if packet.get("source_files"):
        raise ValueError("This API review accepts frozen text. Use the native host to read a bound binary original.")
    delivered = {}
    if use_tools:
        material, delivered = paginated_request(request)
        messages = build_review_messages(request, tools=True, assignment_override=material["assignment"])
    elif request:
        messages = build_review_messages(request)
    else:
        # The smoke writer supplies its own author conversation, without a review assignment.
        messages = list(base_body["messages"])
    attempts, retried = [], False
    format_original, format_retries = None, 0
    started = monotonic()

    def capture(status):
        return {"backend": "generic", "requested_model": config["model"], "status": status,
                "elapsed_seconds": round(monotonic() - started, 6), "attempts": attempts,
                "budget": budget.report(), "format_retries": format_retries,
                **({"tool_coverage": delivered} if use_tools else {})}

    def failure(status, message):
        return ReviewFailure(message, capture(status))

    for step in range(limits["max_steps"]):
        body = {**base_body, **parameters, "messages": list(messages), **({"tools": TOOLS} if use_tools else {})}
        # Estimate serialized UTF-8 bytes conservatively and leave framing room.
        prompt_estimate = (len(json.dumps(body, ensure_ascii=False).encode("utf-8"))
                           + 128 + 32 * len(messages) + 128 * len(body.get("tools", [])))
        read_step = use_tools and (step == 0 or coverage_gaps({"coverage": delivered}, packet))
        stage_cap = limits["read_max_tokens"] if read_step else limits["final_max_tokens"]
        bound = parameters.get(profile.output_field, profile.output_limit)
        cap = min(stage_cap, bound, CONTEXT_LIMIT - prompt_estimate)
        remaining = budget.remaining
        if remaining is not None:
            cap = min(cap, remaining - prompt_estimate)
        if cap < MIN_OUTPUT or budget.limit is not None and budget.unknown:
            raise failure("budget", "Insufficient verifiable input and output allowance for this request.")
        body[profile.output_field] = cap
        if format_original is not None:
            format_retries = 1
        try:
            raw, request_id, envelope = recorded_exchange(config, body, exchange, journal, step + 1)
        except ReviewFailure as exc:
            if exc.capture["unknown_billing"]:
                budget.charge(None)
            raise ReviewFailure(str(exc), {**capture(exc.capture.get("status", "transport_failure")),
                                           **exc.capture}) from exc
        prompt, completion, reasoning = budget.charge(envelope.get("usage"))
        try:
            choice = envelope["choices"][0]
            message = choice["message"]
            reason = choice.get("finish_reason")
            if not isinstance(message, dict):
                raise TypeError("message must be an object")
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            attempts.append({"max_output_tokens": cap, "response": raw, "classification": "invalid_response"})
            raise failure("invalid_response", "The endpoint returned an invalid Chat Completions response.") from exc
        status = classify(reason, message, cap, completion, reasoning)
        attempts.append({"max_output_tokens": cap, "estimated_prompt_tokens": prompt_estimate,
                         "finish_reason": reason, "classification": status, "model_returned": envelope.get("model"),
                         "prompt_tokens": prompt, "completion_tokens": completion, "reasoning_tokens": reasoning,
                         "has_text": nonempty(message.get("content")), "has_tool_calls": valid_calls(message.get("tool_calls")),
                         "remaining_tokens": budget.remaining, "response": raw})
        if budget.limit is not None and budget.unknown:
            raise failure("usage_unknown", "Usage was missing or inconsistent under a hard shared allowance.")
        if budget.remaining is not None and budget.remaining < 0:
            raise failure("budget", "Reported usage exceeded the shared allowance.")
        if status == "completed":
            identity = envelope.get("id") or request_id
            if not nonempty(identity):
                raise failure("incomplete_response", "The completed response has no observable identity.")
            returned = {"execution_id": identity, "content": message["content"], "capture": capture(status)}
            problem = response_check(returned) if response_check else None
            if not problem and format_original is not None and not same_findings(format_original, returned["content"]):
                problem = "The format correction changed the prior verdict or removed substantive findings."
            if not problem:
                return returned
            attempts[-1].update(classification="format_error", format_error=problem)
            if format_original is not None or step + 1 >= limits["max_steps"]:
                raise failure("format_error", problem)
            format_original = returned["content"]
            header = {key: request[key] for key in ("input_version", "assignment_version")}
            messages.extend([assistant_message(message), {"role": "user", "content":
                "The previous answer could not be filed. Validation error: " + problem +
                "\nCorrect the format and copy this JSON header exactly at the top level: " + json.dumps(header) +
                "\nResend the complete JSON object without fences. Keep the verdict and substantive findings unchanged. "
                "Retain the existing finding objects and evidence. Do not call tools or reassess the manuscript."}])
            continue
        if format_original is not None:
            raise failure("format_error", "The single format correction did not return a complete JSON opinion.")
        if status == "tools" and use_tools:
            calls = message["tool_calls"]
            messages.append(assistant_message(message))
            for call in calls:
                value = call_tool(call, packet, delivered)
                messages.append({"role": "tool", "tool_call_id": call["id"],
                                 "content": json.dumps(value, ensure_ascii=False)})
            continue
        if status in {"reasoning_truncated", "length_without_output"} and not retried and step + 1 < limits["max_steps"]:
            retried = True
            if request:
                messages[2] = {"role": "user", "content": messages[2]["content"] + FOCUS}
            else:
                messages.append({"role": "user", "content": FOCUS})
            if (profile.efforts and parameters.get("reasoning_effort") != "none"
                    and parameters.get("thinking", {}).get("type") != "disabled"):
                parameters["reasoning_effort"] = "low"
            continue
        raise failure(status, f"Independent request did not complete: {status}.")
    raise failure("step_limit", "The guarded request limit was reached before a final opinion.")
