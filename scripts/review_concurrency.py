"""Bounded scheduling for one configured review. No task state lives here."""
from __future__ import annotations

from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from math import isfinite
from random import uniform
from threading import BoundedSemaphore, Lock
from time import monotonic
from urllib.parse import urlsplit

from reasoning_guard import BudgetError


def validate_concurrency(config):
    def valid(value):
        return type(value) is int and 1 <= value <= 4

    if not valid(config.get("max_concurrency", 1)):
        raise ValueError("max_concurrency must be an integer from 1 to 4.")
    if type(config.get("cold_start_warmup", True)) is not bool:
        raise ValueError("cold_start_warmup must be a boolean.")
    limits = config.get("provider_concurrency", {})
    if not isinstance(limits, dict) or any(
            not isinstance(key, str) or not key.strip() or key != key.strip() or not valid(value)
            for key, value in limits.items()):
        raise ValueError("provider_concurrency maps provider hosts or backends to integers from 1 to 4.")


def provider_key(entry):
    from review_runner import backend_kind
    backend = backend_kind(entry)
    host = urlsplit(entry["base_url"]).hostname if backend == "generic" else backend
    return host, entry["model"]


class ProviderGate:
    def __init__(self, limit):
        self.limit = limit
        self.permits = BoundedSemaphore(limit)
        self.lock = Lock()
        self.until = 0.0


class ReviewConcurrency:
    """A cooldown applies only to one (provider, model), never to the task lock."""

    def __init__(self, config, budget, *, clock=monotonic, sleep=None, retries=2):
        self.limit = config.get("max_concurrency", 1)
        self.warmup = config.get("cold_start_warmup", True)
        self.limits = config.get("provider_concurrency", {})
        self.budget = budget
        self.cancel = budget.cancellation()
        self.clock = clock
        self.sleep = sleep or self.cancel.wait
        self.retries = retries
        self._gates = {}
        self._lock = Lock()

    def stop(self):
        self.cancel.set()

    def gate(self, key):
        with self._lock:
            if key not in self._gates:
                limit = self.limits.get("/".join(key), self.limits.get(key[0], self.limit))
                self._gates[key] = ProviderGate(min(limit, self.limit))
            return self._gates[key]

    def cool(self, gate, attempt, retry_after):
        valid = type(retry_after) in (int, float) and 0 <= retry_after <= 999999999 and isfinite(retry_after)
        delay = retry_after if valid else uniform(0.5, 1.0) * 2 ** attempt
        with gate.lock:
            gate.until = max(gate.until, self.clock() + delay)

    @contextmanager
    def permit(self, gate):
        while True:
            if self.cancel.is_set():
                raise BudgetError("Review cancelled before dispatch.")
            gate.permits.acquire()
            with gate.lock:
                delay = gate.until - self.clock()
            if delay <= 0:
                break
            gate.permits.release()
            self.sleep(delay)
        try:
            if self.cancel.is_set():
                raise BudgetError("Review cancelled before dispatch.")
            yield
        finally:
            gate.permits.release()

    def wave(self, jobs, perform, commit):
        """Admit only ready siblings. Commit on the caller, never on a pool thread."""
        if self.limit == 1 or len(jobs) == 1:
            try:
                for job in jobs:
                    commit(job, perform(job))
            except BaseException:
                self.stop()
                raise
            return

        pending, running = list(jobs), {}
        active, warmed = Counter(), set()
        warming = set()
        with ThreadPoolExecutor(max_workers=self.limit, thread_name_prefix="review-io") as pool:
            try:
                while pending or running:
                    while pending and len(running) < self.limit and not self.cancel.is_set():
                        # Prefer an idle provider over queueing behind a sibling's cooldown.
                        ready = (j for j in pending if j.group not in warming
                                 and active[j.provider] < self.gate(j.provider).limit)
                        job = min(ready, key=lambda j: active[j.provider], default=None)
                        if job is None:
                            break
                        pending.remove(job)
                        if self.warmup and job.group not in warmed:
                            warming.add(job.group)
                        active[job.provider] += 1
                        running[pool.submit(perform, job)] = job
                    if not running:
                        raise BudgetError("Review cancelled before the wave completed.")
                    done, _ = wait(running, return_when=FIRST_COMPLETED)
                    for future in done:
                        job = running.pop(future)
                        active[job.provider] -= 1
                        commit(job, future.result())
                        warming.discard(job.group)
                        warmed.add(job.group)
            except BaseException:
                self.stop()
                for future in running:
                    future.cancel()
                raise
