"""Single-writer, no-retry transport for the frozen development benchmark."""
from contextlib import contextmanager
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import signal
import ssl
import tempfile
import time
from urllib.parse import urlsplit

from check_judge_calibration import read, unique_object, reject_constant

# Prefix, public endpoint host, Chat Completions output limit field.
PROVIDERS = {
    "deepseek-v4-pro": ("DEEPSEEK", "api.deepseek.com", "max_tokens"),
    "kimi-k3.1-pro": ("MOONSHOT", "api.moonshot.cn", "max_completion_tokens"),
    "glm-5.4": ("ZHIPU", "open.bigmodel.cn", "max_tokens"),
    "LongCat-2.5": ("LONGCAT", "api.longcat.chat", "max_tokens"),
    "gpt-6.2-astra": ("OPENAI", "api.openai.com", "max_completion_tokens"),
}
MODELS = tuple(PROVIDERS)
LIMITS = dict(unit_tokens=120000, unit_seconds=900, unit_steps=40, author=7500000, judge=1500000)
SECRET_PATTERN = re.compile(r"(?<![A-Za-z0-9_])(?:sk-|ak_)(?=[A-Za-z0-9_-]*[0-9])[A-Za-z0-9_-]{16,}")
GUARD_REASONS = {"secret_marker", "credential_detected"}
MAX_REPLY = 4 * 1024 * 1024


class Halt(Exception):
    """Only static, non-sensitive reason codes may cross the CLI boundary."""


class UnitLimit(Exception):
    pass


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def strict(text):
    return json.loads(text, object_pairs_hook=unique_object, parse_constant=reject_constant)


def guard(text):
    if SECRET_PATTERN.search(text):
        raise Halt("secret_marker")
    for prefix, _, _ in PROVIDERS.values():
        name = prefix + "_API_KEY"
        value = os.environ.get(name)
        if name in text or (value and (value in text or (len(value) >= 16 and (value[:10] in text or value[-10:] in text)))):
            raise Halt("credential_detected")
    return text


def save(path, data):
    text = guard(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def endpoint(model):
    prefix, host, _ = PROVIDERS[model]
    base = os.getenv(prefix + "_BASE_URL", "").rstrip("/")
    key = os.getenv(prefix + "_API_KEY", "")
    if not key or not base:
        raise Halt("missing_configuration")
    parts = urlsplit(base)
    if (parts.scheme != "https" or parts.hostname != host or parts.port not in (None, 443)
            or parts.username is not None or parts.query or parts.fragment
            or not re.fullmatch(r"[/a-zA-Z0-9._-]*", parts.path)):
        raise Halt("unapproved_endpoint")
    path = parts.path
    if not path.endswith("/chat/completions"):
        path += "/chat/completions"
    guard(path)
    return host, path, key


@contextmanager
def deadline(seconds):
    # Also bound DNS, TLS and trickling responses on the live macOS host.
    if seconds <= 0:
        raise TimeoutError
    if not hasattr(signal, "setitimer"):
        yield
        return

    def expired(*_):
        raise TimeoutError

    old = signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def tls_context():
    context = ssl.create_default_context()
    system_ca = Path("/etc/ssl/cert.pem")
    if not context.cert_store_stats()["x509_ca"] and system_ca.is_file():
        context.load_verify_locations(cafile=str(system_ca))
    return context


def model_matches(model, actual):
    return actual == model or (model == MODELS[-1] and isinstance(actual, str)
                               and actual.startswith(model + "-") and len(actual) > len(model) + 1)


def diagnostic(value, *, message=False):
    if not isinstance(value, (str, int)) or isinstance(value, bool):
        return None
    text = str(value)
    # Never retain a header dump, authorization value, URL credential or key fragment.
    if re.search(r"(?i)\b(?:bearer|basic|authorization|cookie|api[-_ ]?key|(?:http|request)[-_ ]?headers?)\b"
                 r"|\btoken\s+(?:sk-|ak_)"
                 r"|(?im:^[ \t]*[\w-]+:[ \t]+)|://[^/\s]+@|[?&](?:key|token)=", text):
        return "[redacted]"
    try:
        guard(text)
    except Halt:
        return "[redacted]"
    if message:
        return guard(text[:240])
    return text if re.fullmatch(r"[a-zA-Z0-9_.\[\]-]{1,100}", text) else None


def post(model, body, timeout):
    host, path, key = endpoint(model)
    # Direct TLS. Never follow a redirect, consult ambient proxies or log headers.
    conn = http.client.HTTPSConnection(host, timeout=timeout, context=tls_context())
    try:
        conn.request("POST", path, body, {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        with conn.getresponse() as response:
            return response.status, response.read(MAX_REPLY + 1)
    finally:
        conn.close()


def parse_reply(status, raw, model, probe):
    if len(raw) > MAX_REPLY:
        raise ValueError
    reply = strict(raw.decode())
    if not isinstance(reply, dict):
        raise ValueError
    raw_usage = reply.get("usage")
    raw_usage = raw_usage if isinstance(raw_usage, dict) else {}
    usage = {}
    for key in ("prompt_tokens", "input_tokens", "completion_tokens", "output_tokens", "total_tokens",
                "prompt_cache_hit_tokens", "prompt_cache_miss_tokens"):
        n = raw_usage.get(key)
        if type(n) is int and n >= 0:
            usage[key] = n
    for key in ("prompt_tokens_details", "input_tokens_details", "completion_tokens_details", "output_tokens_details"):
        details = raw_usage.get(key)
        if isinstance(details, dict):
            usage[key] = {k: n for k, n in details.items() if k in (
                "cached_tokens", "reasoning_tokens", "audio_tokens", "accepted_prediction_tokens",
                "rejected_prediction_tokens") and type(n) is int and n >= 0}
    inp = usage.get("prompt_tokens", usage.get("input_tokens"))
    out = usage.get("completion_tokens", usage.get("output_tokens"))
    total = usage.get("total_tokens")
    valid = all(type(n) is int and n >= 0 for n in (inp, out, total)) and inp > 0 and total == inp + out
    details = usage.get("prompt_tokens_details") or usage.get("input_tokens_details") or {}
    actual = reply.get("model")
    if not isinstance(actual, str) or not re.fullmatch(r"[A-Za-z0-9._:/+-]{1,100}", actual):
        actual = None
    row = dict(http=status, actual_model=None, usage=usage,
               cached_tokens=usage.get("prompt_cache_hit_tokens", details.get("cached_tokens")
                                       if isinstance(details, dict) else None),
               tokens=total if valid else None, billing="known" if valid else "unknown_billing")
    choices = reply.get("choices")
    choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
    finish = choice.get("finish_reason")
    if status == 200:
        row["finish"] = finish if finish in ("stop", "end_turn", "length", "content_filter", "tool_calls",
                                             "function_call") else None
    try:
        if actual is not None:
            row["actual_model"] = guard(actual)
        guard(canonical(raw_usage))
        if status == 200:
            guard(canonical(reply))
    except Halt as exc:
        if str(exc) not in GUARD_REASONS:
            raise
        return dict(row, error="unsafe_response", guard_reason=str(exc))
    if status != 200:
        error = reply.get("error")
        error = error if isinstance(error, dict) else reply
        for key in ("type", "param", "code", "message"):
            row["provider_" + key] = diagnostic(error.get(key), message=key == "message")
        guard(canonical(row))
        return row
    message = choice.get("message") or {}
    content = message.get("content") if isinstance(message, dict) else None
    row["response"] = reply
    if not model_matches(model, actual):
        row["error"] = "model_mismatch"
    elif not valid:
        row["error"] = "invalid_usage"
    elif not choice or (not probe and (not isinstance(content, str) or not content.strip()
                                       or row["finish"] not in ("stop", "end_turn"))):
        row["error"] = "truncated" if row["finish"] == "length" else "empty_or_incomplete"
    return row


def charge(row):
    return row["tokens"] if row["billing"] == "known" else row["reserved"]


def totals(rows):
    rows = list(rows)
    return dict(attempts=len(rows), known_tokens=sum(r["tokens"] for r in rows if r["billing"] == "known"),
                unknown_billing=sum(r["billing"] == "unknown_billing" for r in rows),
                reserved_or_used=sum(map(charge, rows)), missing_usage=sum(not r.get("usage") for r in rows),
                failures=sum(bool(r.get("error")) for r in rows), timeouts=sum(r.get("error") == "timeout" for r in rows))


HTTP_ERRORS = {400: "bad_request", 401: "authentication", 403: "forbidden", 404: "not_found",
               408: "timeout", 429: "rate_limit", 503: "service_unavailable"}


class Ledger:
    """A durable reservation precedes every transmission. A crash never authorizes a replay."""
    def __init__(self, root, fingerprint, *, previous=None):
        self.previous = previous
        self.root = root
        self.rows = {}
        self.fingerprint = fingerprint
        for p in sorted((root / "calls").glob("*.json")):
            row = read(p)
            guard(canonical(row))
            if (row["protocol"] != fingerprint or p.stem != row["id"]
                    or row.get("record_sha256") != sha(canonical({k: v for k, v in row.items() if k != "record_sha256"}))):
                raise Halt("ledger_identity")
            self.rows[p.stem] = row

    @staticmethod
    def persist(dest, row):
        row.pop("record_sha256", None)
        row["record_sha256"] = sha(canonical(row))
        save(dest, row)

    def pool(self, pool):
        prior = self.previous.pool(pool) if self.previous else []
        return prior + [r for r in self.rows.values() if r["pool"] == pool]

    def unit(self, unit):
        return [r for r in self.rows.values() if r["unit"] == unit]

    def summary(self):
        return {p: totals(self.pool(p)) for p in ("author", "judge")}

    def call(self, name, model, messages, cap, *, unit=None, until=None, probe=False):
        pool = "author" if unit else "judge"
        payload = {"model": model, "messages": messages, PROVIDERS[model][2]: cap}
        body = canonical(payload).encode()
        digest = hashlib.sha256(body).hexdigest()
        if name in self.rows:
            row = self.rows[name]
            if (row["request_sha256"], row["unit"], row["pool"]) != (digest, unit, pool):
                raise Halt("request_drift")
            self.check(row)
            return row
        for prior in self.rows.values():
            self.check(prior)
        # Upper envelope, not a token count. Include wire bytes, framing margin and hidden completion.
        reserved = len(body) + 512 + cap
        if sum(map(charge, self.pool(pool))) + reserved > LIMITS[pool]:
            raise Halt(pool + "_budget")
        if unit:
            used = self.unit(unit)
            if len(used) >= LIMITS["unit_steps"] or sum(map(charge, used)) + reserved > LIMITS["unit_tokens"]:
                raise UnitLimit("unit_budget")
            if until <= time.time():
                raise UnitLimit("timeout")
        if pool == "judge" and name.startswith("pair_") and sum(i.startswith("pair_") for i in self.rows) >= 80:
            raise Halt("pair_limit")
        host, path, _ = endpoint(model)
        row = dict(id=name, protocol=self.fingerprint, unit=unit, pool=pool, model=model, endpoint=host + path,
                   request_sha256=digest, output_limit=cap, reserved=reserved, tokens=None,
                   billing="unknown_billing", error="interrupted", started=time.time())
        dest = self.root / "calls" / (name + ".json")
        # Refer to immutable method prompts by digest. Retain the exact dynamic user input.
        row["messages"] = [m if m["role"] != "system" else dict(role="system", sha256=sha(m["content"]))
                           for m in messages]
        self.rows[name] = row
        self.persist(dest, row)
        start = time.monotonic()
        status = None
        try:
            timeout = (until - time.time()) if unit else (45 if probe else 360)
            with deadline(timeout):
                status, raw = post(model, body, timeout)
            row.update(error=HTTP_ERRORS.get(status, "http_error") if status != 200 else None, http=status)
            row.update(parse_reply(status, raw, model, probe))
            if status in (408, 503) or status >= 500:
                row["billing"] = "unknown_billing"
        except Halt as exc:
            row.pop("response", None)
            row["error"] = "unsafe_response"
            if str(exc) in GUARD_REASONS:
                row["guard_reason"] = str(exc)
        except TimeoutError:
            row["error"] = "timeout"
        except (OSError, http.client.HTTPException):
            row["error"] = "disconnected"
        except (ValueError, TypeError, OverflowError, RecursionError):
            row["error"] = HTTP_ERRORS.get(status, "invalid_response")
        if status is not None:
            row["http"] = status
            if status != 200:
                for field in ("provider_type", "provider_param", "provider_code", "provider_message"):
                    row.setdefault(field, None)
        if row.get("error") == "disconnected":
            row["billing"] = "unknown_billing"
        row["seconds"] = round(time.monotonic() - start, 6)
        if row["error"] != "unsafe_response" and row["tokens"] is not None and row["tokens"] > reserved:
            row["error"] = "reservation_exceeded"
        self.persist(dest, row)
        self.check(row)
        return row

    @staticmethod
    def check(row):
        if row.get("http") == 400 and (row["unit"] or row["id"].startswith("pair_")):
            raise Halt("bad_request")
        if row["error"] in ("interrupted", "unsafe_response", "reservation_exceeded", "model_mismatch",
                            "authentication", "forbidden", "not_found"):
            raise Halt(row["error"])


def content(row):
    if row.get("error"):
        return ""
    return row["response"]["choices"][0]["message"].get("content") or ""
