"""Bound individual requests for explicitly configured, versioned research routes."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import json
from math import ceil
import re
from threading import Condition, Event, Lock
from time import monotonic

from task_storage import nonempty, parse_json_object


@dataclass(frozen=True)
class Provider:
    endpoints: tuple[str, ...]
    output_field: str
    output_limit: int
    context_limit: int
    efforts: tuple[str, ...]
    thinking_modes: tuple[str, ...]
    tools: bool
    structured_outputs: bool = False

    def __post_init__(self):
        if not 0 < self.output_limit <= self.context_limit:
            raise ValueError("The output allowance must fit the model window.")


# Conservative deployment ceilings, tied to exact Chat Completions endpoints.
DEEPSEEK = ("https://api.deepseek.com/chat/completions", "https://api.deepseek.com/v1/chat/completions")
PROVIDERS = {
    "deepseek-flash": Provider(DEEPSEEK, "max_tokens", 393_216, 1_048_576,
                               ("none", "low", "high", "max"), ("enabled", "disabled"), True),
    "deepseek-v4-pro": Provider(DEEPSEEK, "max_tokens", 65_536, 131_072, (), ("enabled", "disabled"), True),
    "glm-5.4": Provider(("https://api.z.ai/api/paas/v4/chat/completions",
                         "https://open.bigmodel.cn/api/paas/v4/chat/completions"),
                        "max_tokens", 131_072, 200_000, ("low", "high", "max"), ("enabled",), True),
    "kimi-k3.1-pro": Provider(("https://api.moonshot.cn/v1/chat/completions",),
                             "max_completion_tokens", 131_072, 262_144, ("low", "high", "max"), (), True),
    "LongCat-2.5": Provider(("https://api.longcat.chat/openai/v1/chat/completions",),
                            "max_tokens", 262_144, 262_144, (), ("enabled", "disabled"), False),
    "gpt-6.2-astra": Provider(("https://api.openai.com/v1/chat/completions",),
                              "max_completion_tokens", 128_000, 272_000, ("low", "medium", "high"), (), True, structured_outputs=True),
    "gpt-6.3-astra": Provider(("https://api.openai.com/v1/chat/completions",),
                              "max_completion_tokens", 128_000, 272_000, ("low", "medium", "high"), (), True, structured_outputs=True),
}
MIN_OUTPUT = 512
EXIT_MIN_OUTPUT = {"deepseek-v4-pro": 19456, "kimi-k3.1-pro": 10240, "glm-5.4": 16384,
                   "LongCat-2.5": 22528, "gpt-6.2-astra": 4096, "gpt-6.3-astra": 4096}
MAX_READ_LINES = 160
MAX_READ_BYTES = 16_384
MAX_SINGLE_LINE_BYTES = 8_192
MAX_CUMULATIVE_TOOL_BYTES = 131_072
MAX_EXPANDED_TOOL_BYTES = 8 * 1024 * 1024
MAX_INLINE_SOURCE_BYTES = 32_768
FOCUS = (
    "\nRetry with concise derivations. Keep full manuscript coverage and the user's exact table and verdict format. "
    "Skip exposition of uncontested material. Give the decisive checks, conflict arithmetic, and final verdict directly. "
    "保留全稿覆盖和用户指定的表格、列名与逐项判词格式。省略无争议内容的展开，直接给出冲突核验算式与最终判定。"
)


def structured_output_enabled(config, endpoint):
    enabled = config.get("structured_outputs", False)
    profile = PROVIDERS.get(config["model"])
    if type(enabled) is not bool or enabled and (
            not profile or endpoint not in profile.endpoints or not profile.structured_outputs):
        raise ValueError("structured_outputs requires a boolean and a verified JSON Schema endpoint.")
    override = config.get("parameters", {}).get("response_format")
    if ((enabled and "response_format" in config.get("parameters", {}))
            or isinstance(override, dict) and override.get("type") == "json_schema"):
        raise ValueError("Use structured_outputs to request the role-specific JSON schema.")
    return enabled


def options(config, endpoint):
    structured_output_enabled(config, endpoint)
    model = config["model"]
    profile = PROVIDERS.get(model)
    if profile is None or endpoint not in profile.endpoints:
        raise ValueError("reasoning_guard requires a verified Chat Completions endpoint and exact model.")
    given = config["reasoning_guard"]
    defaults = {"prompt_reservation": "strict", "total_tokens": None, "read_max_tokens": 16384, "final_max_tokens": 32768,
                "max_steps": 12, "tools": False, "context_limit": profile.context_limit}
    if not isinstance(given, dict) or given.keys() - defaults.keys():
        raise ValueError("reasoning_guard accepts only " + ", ".join(defaults) + ".")
    limits = {**defaults, **given}
    if limits["prompt_reservation"] not in ("strict", "calibrated"):
        raise ValueError("prompt_reservation must be strict or calibrated.")
    for name in ("read_max_tokens", "final_max_tokens", "max_steps", "total_tokens", "context_limit"):
        value = limits[name]
        if name == "total_tokens" and value is None:
            continue
        if type(value) is not int or value < 1:
            raise ValueError(f"reasoning_guard.{name} must be a positive integer.")
    if limits["context_limit"] > profile.context_limit:
        raise ValueError("reasoning_guard.context_limit exceeds the model window.")
    if type(limits["tools"]) is not bool:
        raise ValueError(f"reasoning_guard.tools is unavailable on this endpoint for {model}.")
    limits["tools"] = limits["tools"] and profile.tools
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


def prompt_frame(body):
    # Output ceilings do not consume prompt tokens. The margin includes request framing.
    text = json.dumps({k: v for k, v in body.items() if k not in ("max_tokens", "max_completion_tokens")},
                      ensure_ascii=False, separators=(",", ":"))
    return text, 128 + 32 * len(body.get("messages", [])) + 128 * len(body.get("tools", []))


def estimate_prompt_tokens(body):
    """Bilingual planning estimate for the context window only."""
    text, framing = prompt_frame(body)
    ascii_chars = len(text.encode("ascii", errors="ignore"))
    return framing + ceil(ascii_chars / 3.5 + (len(text) - ascii_chars) * 1.1)


def reserve_prompt_tokens(body):
    """Keep the hard allowance conservative even for dense or adversarial text."""
    text, framing = prompt_frame(body)
    return framing + len(text.encode("utf-8"))


def calibrated_prompt_tokens(body):
    """Opt-in estimate for the measured request mix. Keep a full byte margin for astral text."""
    text, framing = prompt_frame(body)
    ascii_count = len(text.encode("ascii", errors="ignore"))
    astral = sum(ord(c) > 0xffff for c in text) if not text.isascii() else 0
    weight = ascii_count + 3 * (len(text) - ascii_count - astral) + 11 * astral
    return (3 * weight + 7) // 8 + max(512, framing)


def prompt_reservation_tokens(body, *, mode="strict"):
    if mode == "strict":
        return reserve_prompt_tokens(body)
    if mode == "calibrated":
        return calibrated_prompt_tokens(body)
    raise ValueError("prompt_reservation must be strict or calibrated.")


def cached_prompt_tokens(usage):
    prompt = counts(usage)[0]
    if prompt is None:
        return None
    details = usage.get("prompt_tokens_details")
    for n in (usage.get("prompt_cache_hit_tokens"), details.get("cached_tokens") if isinstance(details, dict) else None):
        if type(n) is int and 0 <= n <= prompt:
            return n
    return None


def counts(value):
    if not isinstance(value, dict):
        return None, None, None
    prompt, completion = value.get("prompt_tokens"), value.get("completion_tokens")
    details = value.get("completion_tokens_details")
    thinking = details.get("reasoning_tokens") if isinstance(details, dict) else None
    if (any(type(v) is not int or v < 0 for v in (prompt, completion))
            or details is not None and not isinstance(details, dict)
            or "total_tokens" in value and (type(value["total_tokens"]) is not int
                                            or value["total_tokens"] != prompt + completion)
            or thinking is not None and (type(thinking) is not int or not 0 <= thinking <= completion)):
        return None, None, None
    return prompt, completion, thinking


def revision_round_headroom(available, write_min_reserved, exit_floor_reserved):
    """Compare lower bounds only. Each actual request still needs its own reservation."""
    if any(type(n) is not int or n < 0 for n in (available, write_min_reserved, exit_floor_reserved)):
        raise ValueError("Token allowances and reservation floors must be nonnegative integers.")
    write_gap = max(0, write_min_reserved - available)
    round_gap = max(0, write_min_reserved + exit_floor_reserved - available)
    status = "write_shortfall" if write_gap else "exit_shortfall" if round_gap else "sufficient"
    return dict(can_write=not write_gap, can_finish_round=not round_gap,
                write_shortfall=write_gap, round_shortfall=round_gap, status=status)


def check_revision_budget(budget, model, write_body, exit_body, *, write_cap, exit_floor=None,
                          prompt_reservation="strict"):
    """Estimate a full revision without spending tokens. None omits an already settled prompt."""
    floor = EXIT_MIN_OUTPUT.get(model, MIN_OUTPUT) if exit_floor is None else exit_floor
    if any(type(value) is not int or value < 0 for value in (write_cap, floor)):
        raise ValueError("Output allowances must be nonnegative integers.")
    if prompt_reservation not in ("strict", "calibrated"):
        raise ValueError("prompt_reservation must be strict or calibrated.")

    def prompt(body):
        return 0 if body is None else prompt_reservation_tokens(body, mode=prompt_reservation)

    write = prompt(write_body) + write_cap
    review = prompt(exit_body) + floor
    available = budget.remaining
    result = revision_round_headroom(write + review if available is None else available, write, review)
    return dict(result, available=available, write_min_reserved=write, exit_floor_reserved=review,
                prompt_reservation=prompt_reservation)


class BudgetError(ValueError):
    """No new billable request may start."""


class BudgetCancellation(Event):
    """One signal interrupts both cooldown sleeps and allowance waits."""

    def __init__(self, condition):
        super().__init__()
        self.condition = condition

    def set(self):
        with self.condition:
            super().set()
            self.condition.notify_all()


@dataclass(frozen=True, eq=False)
class Reservation:
    reserved_prompt: int
    max_output: int
    state: str = "RESERVED"

    @property
    def tokens(self):
        return self.reserved_prompt + self.max_output


class TokenBudget:
    """One shared allowance. A handle is valid only in its owning ledger, exactly once."""

    def __init__(self, limit=None):
        if limit is not None and (type(limit) is not int or limit < 0):
            raise ValueError("The token allowance must be a nonnegative integer.")
        self.limit = limit
        self.prompt = self.completion = self.reasoning = self.unknown = 0
        self._reserved = self._uncertain = 0
        self._condition = Condition(Lock())
        self._active = set()
        self._states = dict.fromkeys(("RESERVED", "IN_FLIGHT", "SETTLED", "RELEASED", "UNKNOWN"), 0)

    def _available(self):
        if self.limit is not None:
            return self.limit - self.prompt - self.completion - self._reserved - self._uncertain

    @property
    def remaining(self):
        with self._condition:
            return self._available()

    def cancellation(self):
        return BudgetCancellation(self._condition)

    def recover_unknown(self, amounts):
        """Carry durable, unresolved attempts into a fresh hard allowance on resume."""
        with self._condition:
            if self.unknown or not amounts:
                return
            if any(type(n) is not int or n <= 0 for n in amounts):
                raise BudgetError("Invalid unresolved request reservation.")
            if self.limit is not None and sum(amounts) > self._available():
                raise BudgetError("Unresolved requests exceed the available allowance.")
            self._uncertain += sum(amounts)
            self.unknown = len(amounts)
            self._states["UNKNOWN"] += len(amounts)
            self._condition.notify_all()

    def reserve(self, reserved_prompt, max_output=0, *, min_output=None, timeout=1800, cancel=None):
        # Only shrink the output ceiling for permanent spend. Temporary contention
        # waits for settlement instead of prematurely truncating sibling requests.
        minimum = max_output if min_output is None else min_output
        if (any(type(n) is not int or n < 0 for n in (reserved_prompt, max_output, minimum))
                or minimum > max_output or not reserved_prompt + max_output):
            raise ValueError("Invalid token reservation.")
        deadline = monotonic() + timeout

        def ready():
            available = self._available()
            return (available is None or self.unknown or (cancel is not None and cancel.is_set())
                    or available + self._reserved < reserved_prompt + minimum
                    or available >= reserved_prompt + max_output or not self._reserved)

        with self._condition:
            while not ready():
                left = deadline - monotonic()
                if left <= 0:
                    raise BudgetError("Timed out waiting for the shared token allowance.")
                # The scheduler's event wakes the condition directly. Only an
                # unrelated caller-supplied threading.Event lacks that notification.
                if cancel is not None and not isinstance(cancel, BudgetCancellation):
                    left = min(left, 0.1)
                self._condition.wait_for(ready, timeout=left)
            if cancel is not None and cancel.is_set():
                raise BudgetError("Review cancelled before dispatch.")
            available = self._available()
            if available is not None:
                if self.unknown or available < reserved_prompt + minimum:
                    raise BudgetError("Insufficient verifiable input and output allowance for this request.")
                max_output = min(max_output, available - reserved_prompt)
            ticket = Reservation(reserved_prompt, max_output)
            self._active.add(ticket)
            self._reserved += ticket.tokens
            self._states["RESERVED"] += 1
            return ticket

    def _move(self, ticket, expected, state):
        if ticket not in self._active or ticket.state != expected:
            raise ValueError("Invalid token reservation or state transition.")
        self._states[expected] -= 1
        self._states[state] += 1
        object.__setattr__(ticket, "state", state)
        if state != "IN_FLIGHT":
            self._reserved -= ticket.tokens
            self._active.remove(ticket)
            self._condition.notify_all()

    def in_flight(self, ticket, *, cancel=None):
        with self._condition:
            if (self.limit is not None and self.unknown) or (cancel is not None and cancel.is_set()):
                self._move(ticket, "RESERVED", "RELEASED")
                raise BudgetError("Review stopped before dispatch.")
            self._move(ticket, "RESERVED", "IN_FLIGHT")

    def release(self, ticket, *, http_status=None):
        with self._condition:
            if http_status is None:
                self._move(ticket, "RESERVED", "RELEASED")
            elif type(http_status) is int and http_status in (400, 401, 403, 429):
                self._move(ticket, "IN_FLIGHT", "RELEASED")
            else:
                raise ValueError("Cannot refund an ambiguous request.")

    def _account(self, usage, ticket=None):
        prompt, completion, reasoning = counts(usage)
        amount = ticket.tokens if ticket else 0
        available = self._available()
        # An impossible receipt cannot create a negative allowance. Keep the
        # entire reservation quarantined and the raw usage in its receipt.
        known = prompt is not None and (available is None or prompt + completion <= amount + available)
        state = "SETTLED" if known else "UNKNOWN"
        if ticket is not None:
            self._move(ticket, "IN_FLIGHT", state)
        else:
            self._states[state] += 1
            self._condition.notify_all()
        if not known:
            self.unknown += 1
            self._uncertain += amount
            return None, None, None
        self.prompt += prompt
        self.completion += completion
        self.reasoning += reasoning or 0
        return prompt, completion, reasoning

    def settle(self, ticket, usage):
        with self._condition:
            return self._account(usage, ticket)

    def charge(self, usage):
        with self._condition:
            return self._account(usage)

    def report(self):
        with self._condition:
            return {"limit": self.limit, "prompt_tokens": self.prompt, "completion_tokens": self.completion,
                    "known_reasoning_tokens": self.reasoning, "total_tokens": self.prompt + self.completion,
                    "remaining_tokens": self._available(), "unknown_billing_attempts": self.unknown,
                    "reserved_in_flight": self._reserved, "unknown_reserved_tokens": self._uncertain,
                    "state_counts": self._states.copy()}


def tool(name, description, properties, required):
    return {"type": "function", "function": {"name": name, "description": description,
        "parameters": {"type": "object", "properties": properties, "required": required,
                       "additionalProperties": False}}}


TOOLS = [
    tool("read_material", "Read a line range, at most 160 lines, from a frozen packet path.",
         {"ref": {"type": "string"}, "start_line": {"type": "integer"}, "end_line": {"type": "integer"},
          "byte_offset": {"type": "integer", "minimum": 0},
          "max_bytes": {"type": "integer", "minimum": 1, "maximum": MAX_SINGLE_LINE_BYTES}},
         ["ref", "start_line", "end_line"]),
    tool("calculate", "Run a read-only SQL SELECT (default) or a decimal expr using named numeric variables. "
         "Only reference authorized material already read.",
         {"query": {"type": "string"}, "ref": {"type": "string"}, "row_path": {"type": "string"},
          "table_index": {"type": "integer"}, "mode": {"type": "string", "enum": ["sql", "expr"]},
          "variables": {"type": "object", "additionalProperties": {"type": "number"}}}, ["query"]),
]


def text_materials(packet):
    from standard_review import target_texts
    targets = target_texts(packet) if packet.get("report_path") else {}
    if any(packet["sources"][k] != targets[k] for k in targets.keys() & packet["sources"].keys()):
        raise ValueError("Conflicting frozen paths.")
    return {**packet["sources"], **targets}


def merge_ranges(ranges):
    merged = []
    for first, last in sorted(ranges):
        if not merged or first > merged[-1][1] + 1:
            merged.append([first, last])
        else:
            merged[-1][1] = max(merged[-1][1], last)
    return merged


def needs_pages(text):
    if len(text.encode("utf-8")) > MAX_READ_BYTES:
        return True
    lines = text.splitlines(keepends=True)
    return len(lines) > MAX_READ_LINES or any(len(line.encode("utf-8")) > MAX_SINGLE_LINE_BYTES for line in lines)


class Delivered(dict):
    """Only complete line ranges are serialized in the evidence receipt."""

    def __init__(self):
        super().__init__()
        self.partial = {}
        self.material_bytes = None

    def copy(self):
        other = Delivered()
        other.update(self)
        other.partial = self.partial.copy()
        other.material_bytes = self.material_bytes
        return other


def paginated_request(request):
    packet = request["assignment"]
    delivered = Delivered()
    limited = {**packet, "sources": dict(packet["sources"])}
    from section_graph import report_alias
    if "targets" in packet:
        limited["targets"] = dict(packet["targets"])
    for key in ("report", "revision_original"):
        path = packet.get(key + "_path")
        if not path:
            continue
        target = packet.get("targets", {}).get(path)
        if (target and not target["inline"]) or needs_pages(packet[key]):
            delivered[path] = []
            if target:
                limited["targets"][path] = {**target, "inline": False}
            limited[key] = "Use read_material on " + path + " for each required line range."
            if path == report_alias(packet):
                limited["analyses"] = {**packet["analyses"], path: limited[key]}
    candidates = []
    for name, text in packet["sources"].items():
        if name in delivered or len(text) > 8000 or needs_pages(text):
            limited["sources"][name] = {"lines": len(text.splitlines()), "read_with": "read_material"}
            delivered[name] = []
        else:
            candidates.append((len(text.encode("utf-8")), name))
    remaining = sum(size for size, _ in candidates)
    for size, name in sorted(candidates, key=lambda pair: (-pair[0], pair[1])):
        if remaining <= MAX_INLINE_SOURCE_BYTES:
            break
        limited["sources"][name] = dict(lines=len(packet["sources"][name].splitlines()),
                                        bytes=size, read_with="read_material")
        delivered[name] = []
        remaining -= size
    materials = text_materials(packet)
    # Persist the frozen size, never the manuscript itself, on the local pagination state.
    delivered.material_bytes = sum(len(text.encode("utf-8")) for text in {materials[name] for name in delivered})
    return {**request, "assignment": limited}, delivered


def review_route(request):
    if request.get("purpose") == "review_only":
        return "review_only"
    return request.get("route") or ("deep" if request.get("contract_version") in (2, 3, 4) else None)


def full_text_paths(packet):
    """Resolve explicit obligations against the frozen registry, never against live files."""
    from check_delivery import REQUIREMENT_DECISION_STATUSES, inspect_csv_text, reading_evidence_target
    paths = set()
    rows = None
    requirements = packet.get("applicable_requirements", packet.get("effective_requirements", ()))
    for row in requirements:
        if row.get("reading_requirement") != "full_text" or row.get("status") in REQUIREMENT_DECISION_STATUSES:
            continue
        key = row.get("requirement_id", row.get("id"))
        groups = packet.get("required_reading_paths", {}).get(key, [])
        paths.update(path for group in groups for path in group)
        if not groups and row.get("required_source_ids"):
            if rows is None:
                registry = "data/source_registry.csv"
                if "selected_source_records" in packet["sources"]:
                    rows = json.loads(packet["sources"]["selected_source_records"])
                else:
                    rows, errors = inspect_csv_text(packet["sources"].get(registry, ""), registry,
                                                    ("source_id",), "source_id")
                    if errors:
                        raise ValueError("Required reading needs an unambiguous frozen registry.")
            for source_id in row["required_source_ids"]:
                refs = {ref for source in rows if source["source_id"] == source_id
                        for ref in ((source.get("evidence_path") or "").strip(),
                                    reading_evidence_target(source.get("read_evidence")),
                                    reading_evidence_target(source.get("url"))) if ref in packet["sources"]}
                if not refs:
                    raise ValueError("Cannot locate a required full text in this review packet.")
                paths.update(refs)
    if paths - packet["sources"].keys():
        raise ValueError("A required full text is outside the frozen source packet.")
    return frozenset(paths)


def mandatory_paths(packet, blind_paths=None):
    targets = set(packet.get("targets", ()))
    targets.update(packet[key] for key in ("report_path", "revision_original_path") if key in packet)
    return targets | (full_text_paths(packet) if blind_paths is None else blind_paths)


def unread_citation(content, delivered):
    unread = {name for name, ranges in delivered.items() if not ranges}
    if not unread:
        return False
    try:
        value = parse_json_object(content)
    except ValueError:
        return False  # Format validation owns malformed replies and any correction.
    fields = {"checks", "findings", "critical_checks", "sample_checks", "evidence", "opinion", "coverage"}

    def citations(item, active=False):
        if isinstance(item, dict):
            for key, child in item.items():
                if active:
                    yield key
                yield from citations(child, active or key in fields)
        elif isinstance(item, list):
            for child in item:
                yield from citations(child, active)
        elif active and isinstance(item, str):
            yield item

    # Include paths embedded in free-text evidence, without matching S1 inside S10.
    pattern = r"(?<![A-Za-z0-9_./-])(?:" + "|".join(map(re.escape, sorted(unread))) + r")(?![A-Za-z0-9_/-]|\.[A-Za-z0-9])"
    match = re.compile(pattern).search
    return any(text in unread or match(text) for text in citations(value))


def tool_limit(sources, delivered):
    # Re-reading a file or providing identical aliases never raises the cap.
    size = getattr(delivered, "material_bytes", None)
    if size is None:
        size = sum(len(text.encode("utf-8")) for text in {sources[name] for name in delivered if name in sources})
    if size <= 96 * 1024:
        return MAX_CUMULATIVE_TOOL_BYTES
    return max(MAX_CUMULATIVE_TOOL_BYTES, min(MAX_EXPANDED_TOOL_BYTES, (135 * size + 99) // 100))


def _slice_line(args, line, delivered):
    ref, first = args["ref"], args["start_line"]
    start, width = args.get("byte_offset", 0), args.get("max_bytes", 4096)
    raw = line.encode("utf-8")
    if (first != args["end_line"] or type(start) is not int or type(width) is not int
            or not 0 <= start < len(raw) or not 1 <= width <= MAX_SINGLE_LINE_BYTES
            or raw[start] & 0xC0 == 0x80):
        raise ValueError("Request one line with a valid UTF-8 byte offset and bounded positive max_bytes.")
    end = min(start + width, len(raw))
    while end < len(raw) and raw[end] & 0xC0 == 0x80:
        end -= 1
    if end == start:
        raise ValueError("Increase max_bytes to fit at least one UTF-8 character.")
    if ref in delivered:
        if not isinstance(delivered, Delivered):
            raise ValueError("Slice tracking requires a paginated request.")
        key = (ref, first)
        ranges = merge_ranges([*delivered.partial.get(key, []), [start, end - 1]])
        if ranges == [[0, len(raw)-1]]:
            delivered[ref] = merge_ranges([*delivered[ref], [first, first]])
            delivered.partial.pop(key, None)
        else:
            delivered.partial[key] = ranges
    return dict(path=ref, start_line=first, end_line=first, text=raw[start:end].decode("utf-8"),
                byte_offset=start, next_byte_offset=end if end < len(raw) else None,
                line_bytes=len(raw), truncated=end < len(raw))


def call_tool(call, packet, delivered, *, task_root=None):
    from material_calculation import calculate_in_context
    function = call["function"]
    try:
        args = json.loads(function["arguments"])
        if not isinstance(args, dict):
            raise ValueError("Tool arguments must be a JSON object.")
        name = function["name"]
        if name == "calculate":
            allowed = {"query", "ref", "row_path", "table_index", "mode", "variables"}
            if set(args) - allowed or not nonempty(args.get("query")):
                raise ValueError("Use calculate(query, ref, row_path, table_index, mode, variables).")
            if args.get("ref") in delivered and not delivered[args["ref"]]:
                raise ValueError("Read the authorized material by line range before using it for this calculation.")
            return calculate_in_context({"files": text_materials(packet)}, root=task_root, **args)
        required = {"ref", "start_line", "end_line"}
        if name != "read_material" or not required <= args.keys() <= required | {"byte_offset", "max_bytes"}:
            raise ValueError("Use read_material(ref, start_line, end_line).")
        ref, first, last = (args[key] for key in ("ref", "start_line", "end_line"))
        materials = text_materials(packet)
        if not nonempty(ref) or ref not in materials:
            raise ValueError("Use a frozen text material reference: " + ", ".join(sorted(materials)))
        rows = materials[ref].splitlines(keepends=True)
        if (type(first) is not int or type(last) is not int
                or not 1 <= first <= last <= len(rows) or last - first >= MAX_READ_LINES):
            raise ValueError(f"Read a valid inclusive range of at most {MAX_READ_LINES} lines within 1 through {len(rows)}.")
        if args.keys() != required:
            return _slice_line(args, rows[first - 1], delivered)
        size, end = 0, first - 1
        notice = {}
        for number in range(first, last + 1):
            width = len(rows[number - 1].encode("utf-8"))
            if width > MAX_SINGLE_LINE_BYTES:
                notice = {"error": "line_too_long", "line": number, "bytes": width, "limit": MAX_SINGLE_LINE_BYTES,
                          "hint": "Pass byte_offset=0, max_bytes=4096 to read oversized line in slices"}
                if number == first:
                    return {"ok": False, **notice}
                break
            if size + width > MAX_READ_BYTES:
                break
            size += width
            end = number
        if ref in delivered:
            delivered[ref] = merge_ranges([*delivered[ref], [first, end]])
        return {"path": ref, "start_line": first, "end_line": end, "text": "".join(rows[first - 1:end]),
                **({"truncated": True, "actual_end_line": end, "next_start_line": end + 1} if end < last else {}),
                **({"blocked_line": notice} if notice else {})}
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


_VERDICT_ALIASES = {
    "通过": "pass",
    "发现问题": "issues_found", "存在问题": "issues_found", "未通过": "issues_found", "不通过": "issues_found",
    "无法判定": "inconclusive", "结论未定": "inconclusive",
}


def _verdict_repair(before, after, request):
    """A translation may fix the enum only, never a second defect at the same time."""
    old = before["verdict"]
    if not isinstance(old, str) or old not in _VERDICT_ALIASES or after.get("verdict") != _VERDICT_ALIASES[old]:
        return False
    if request is not None and request.get("route") != "standard":
        return False
    for key in ("input_version", "assignment_version", "basis", "checks", "coverage", "requirements"):
        if before.get(key) != after.get(key):
            return False
    checks = before.get("checks")
    if after["verdict"] == "pass":
        return (before.get("findings") == after.get("findings") == [] and isinstance(checks, list)
                and bool(checks) and nonempty(before.get("basis")))
    return after["verdict"] == "inconclusive" or bool(before.get("findings"))


def same_findings(original, corrected, *, request=None):
    try:
        before, after = parse_json_object(original), parse_json_object(corrected)
    except ValueError:
        return False
    # A separate header correction is valid only against the trusted request.
    for key in ("input_version", "assignment_version"):
        if request is not None:
            if after.get(key) != request.get(key):
                return False
        elif key in before or key in after:
            value = before.get(key)
            if value != after.get(key) or not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
                return False
    if "verdict" in before and before["verdict"] != after.get("verdict"):
        if not _verdict_repair(before, after, request):
            return False
    for key in ("basis", "report_verdict", "result"):
        if key in before and after.get(key) != before[key]:
            return False
    if "checks" in before and before["checks"] != after.get("checks"):
        # A standard repair can replace an invalid pseudo-path (e.g. calculate)
        # with an authorized source, without dropping or rewriting the check.
        old_checks, new_checks = before["checks"], after.get("checks")
        if (not request or request.get("route") != "standard" or not isinstance(old_checks, list)
                or not isinstance(new_checks, list) or len(old_checks) != len(new_checks)):
            return False
        from standard_review import evidence_paths
        allowed = evidence_paths(request["assignment"])
        for old_check, new_check in zip(old_checks, new_checks):
            if old_check == new_check:
                continue
            if (not isinstance(old_check, dict) or not isinstance(new_check, dict)
                    or not nonempty(old_check.get("path")) or old_check["path"] in allowed
                    or not nonempty(new_check.get("path")) or new_check["path"] not in allowed
                    or {**old_check, "path": new_check["path"]} != new_check):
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


def execute(config, request, base_body, exchange, endpoint, *, budget=None, journal=None, response_check=None,
            task_root=None, concurrency=None, instruction_version=None, blind_paths=None):
    from review_runner import RequestSeries, ReviewFailure, build_review_messages
    profile, limits, parameters = options(config, endpoint)
    budget = budget or (concurrency.budget if concurrency else TokenBudget(limits["total_tokens"]))
    series = RequestSeries(config, exchange, journal, budget, concurrency, endpoint)
    packet = request.get("assignment", {})
    route = review_route(request)
    use_tools = (limits["tools"] and "sources" in packet and
                 ("targets" in packet if route == "standard" else route in {"deep", "review_only"}))
    if packet.get("source_files"):
        raise ValueError("This API review accepts frozen text. Use the native host to read a bound binary original.")
    delivered = {}
    if use_tools:
        material, delivered = paginated_request(request)
        materials = text_materials(packet)
        output_limit = tool_limit(materials, delivered)
        required = mandatory_paths(packet, blind_paths if request.get("phase") == "blind" else None)
        required_lines = {key: len(materials[key].splitlines()) for key in required & delivered.keys()}
        for key in required_lines.keys() & packet["sources"].keys():
            material["assignment"]["sources"][key]["required_reading"] = "full_text"
        if "response_format" in base_body:
            from review_assignment import response_schema
            base_body = {**base_body, "response_format": response_schema(material)}
        messages = build_review_messages(request, tools=True, assignment_override=material["assignment"],
                                         instruction_version=instruction_version)
    elif request:
        messages = build_review_messages(request, instruction_version=instruction_version)
    else:
        # The smoke writer supplies its own author conversation, without a review assignment.
        messages = list(base_body["messages"])
    attempts, retried = [], False
    tool_bytes = 0
    format_original, format_retries = None, 0
    started = monotonic()

    def capture(status):
        return {"backend": "generic", "requested_model": config["model"], "status": status,
                "elapsed_seconds": round(monotonic() - started, 6), "attempts": attempts,
                "budget": budget.report(), "format_retries": format_retries,
                **({"tool_coverage": delivered, "tool_output_bytes": tool_bytes} if use_tools else {})}

    def failure(status, message):
        return ReviewFailure(message, capture(status))

    for step in range(limits["max_steps"]):
        body = {**base_body, **parameters, "messages": list(messages), **({"tools": TOOLS} if use_tools else {})}
        expected = estimate_prompt_tokens(body)
        reserved = prompt_reservation_tokens(body, mode=limits["prompt_reservation"])
        missing = use_tools and any(delivered[k] != [[1, n]] for k, n in required_lines.items() if n)
        read_step = use_tools and (step == 0 or missing)
        stage_cap = limits["read_max_tokens"] if read_step else limits["final_max_tokens"]
        bound = parameters.get(profile.output_field, profile.output_limit)
        cap = min(stage_cap, bound, limits["context_limit"] - ceil(expected * 1.15))
        if cap < MIN_OUTPUT:
            raise failure("budget", "Insufficient verifiable input and output allowance for this request.")
        body[profile.output_field] = cap
        if format_original is not None:
            format_retries = 1
        try:
            raw, request_id, envelope, usage = series.send(body, reserved, profile.output_field, minimum=MIN_OUTPUT)
        except ReviewFailure as exc:
            raise ReviewFailure(str(exc), {**capture(exc.capture.get("status", "transport_failure")),
                                           **exc.capture}) from exc
        cap = body[profile.output_field]
        prompt, completion, reasoning = usage
        estimate = {"max_output_tokens": cap, "estimated_prompt_tokens": expected,
                    "expected_prompt_tokens": expected, "reserved_prompt_tokens": reserved,
                    "cached_prompt_tokens": cached_prompt_tokens(envelope.get("usage"))}
        # RequestSeries has settled this receipt. Stop before any repair, retry or tool call.
        billed = counts(envelope.get("usage"))[0]
        if limits["prompt_reservation"] == "calibrated" and billed is not None and billed > reserved:
            series.control.stop()
            attempts.append({**estimate, "response": raw, "classification": "reservation_exceeded",
                             "prompt_tokens": billed, "completion_tokens": completion, "reasoning_tokens": reasoning,
                             "remaining_tokens": budget.remaining})
            raise failure("reservation_exceeded", "Reported prompt usage exceeded the calibrated reservation.")
        try:
            choice = envelope["choices"][0]
            message = choice["message"]
            reason = choice.get("finish_reason")
            if not isinstance(message, dict):
                raise TypeError("message must be an object")
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            attempts.append({**estimate, "response": raw, "classification": "invalid_response"})
            raise failure("invalid_response", "The endpoint returned an invalid Chat Completions response.") from exc
        status = classify(reason, message, cap, completion, reasoning)
        attempts.append({**estimate,
                         "finish_reason": reason, "classification": status, "model_returned": envelope.get("model"),
                         "prompt_tokens": prompt, "completion_tokens": completion, "reasoning_tokens": reasoning,
                         "has_text": nonempty(message.get("content")), "has_tool_calls": valid_calls(message.get("tool_calls")),
                         "remaining_tokens": budget.remaining, "response": raw})
        if prompt is None:
            raise failure("usage_unknown", "Usage was missing or inconsistent for this guarded request.")
        if status == "completed":
            if missing or use_tools and unread_citation(message["content"], delivered):
                raise failure("incomplete_coverage", "Required text or cited evidence was not delivered.")
            identity = envelope.get("id") or request_id
            if not nonempty(identity):
                raise failure("incomplete_response", "The completed response has no observable identity.")
            returned = {"execution_id": identity, "content": message["content"], "capture": capture(status)}
            problem = response_check(returned) if response_check else None
            if not problem and format_original is not None and not same_findings(
                    format_original, returned["content"], request=request):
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
            pending = delivered.copy()
            pending_bytes = tool_bytes
            for call in calls:
                value = call_tool(call, packet, pending, task_root=task_root)
                payload = json.dumps(value, ensure_ascii=False)
                frame = len(payload.encode("utf-8"))
                reading = call["function"]["name"] == "read_material" and "text" in value
                size = len(value["text"].encode("utf-8")) if reading else frame
                if frame > MAX_CUMULATIVE_TOOL_BYTES or pending_bytes + size > output_limit:
                    raise failure("tool_output_limit", "Cumulative tool output exceeds the UTF-8 byte limit.")
                pending_bytes += size
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": payload})
            delivered, tool_bytes = pending, pending_bytes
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
