"""Calls to OpenRouter: rate limits, retries, one log line for each call, and
a budget that covers every call the study has ever logged."""

import asyncio
import json
import time
from collections.abc import Awaitable, Callable, Iterable
from pathlib import Path
from typing import Any

import httpx

from jevfmt.config import CALLS_DIR, Runner
from jevfmt.secrets import api_key


class BudgetReached(RuntimeError):
    pass


def read_log(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open() as f:
        return [json.loads(line) for line in f if line.endswith("\n")]


def spent(folder: Path = CALLS_DIR) -> float:
    return sum(r.get("cost") or 0 for f in folder.glob("*.jsonl") for r in read_log(f))


class Client:
    def __init__(self, settings: Runner, already_spent: float | None = None):
        self.settings = settings
        self.spent = spent() if already_spent is None else already_spent
        self.slots = asyncio.Semaphore(settings.concurrency)
        self.next_start = 0.0
        self.http = httpx.AsyncClient(
            timeout=settings.timeout_seconds,
            limits=httpx.Limits(max_connections=settings.concurrency),
        )

    async def turn(self) -> None:
        """Waits so that calls start no faster than the rate limit."""
        now = time.monotonic()
        self.next_start = max(self.next_start, now) + 1 / self.settings.requests_per_second
        await asyncio.sleep(self.next_start - now)

    async def post(self, url: str, body: dict) -> tuple[dict, float]:
        """The response and how long it took, in seconds."""
        for attempt in range(1, self.settings.max_attempts + 1):
            async with self.slots:
                if self.spent >= self.settings.budget_usd:
                    raise BudgetReached(f"${self.spent:.2f} is spent")
                await self.turn()
                key = api_key("OPENROUTER_API_KEY").get_secret_value()
                start = time.monotonic()
                try:
                    r = await self.http.post(
                        url, json=body, headers={"Authorization": f"Bearer {key}"}
                    )
                    seconds = time.monotonic() - start
                    if r.status_code < 400:
                        out = r.json()
                        if "error" not in out:
                            self.spent += (out.get("usage") or {}).get("cost") or 0
                            return out, seconds
                        problem = json.dumps(out["error"])[:300]
                        retry = True
                    else:
                        problem = f"HTTP {r.status_code}: {r.text[:300]}"
                        retry = r.status_code in (408, 409, 425, 429) or r.status_code >= 500
                except (httpx.TransportError, ValueError) as error:
                    problem, retry = f"{type(error).__name__}: {error}", True
            if not retry or attempt == self.settings.max_attempts:
                raise RuntimeError(problem)
            await asyncio.sleep(2**attempt)
        raise AssertionError

    async def close(self) -> None:
        await self.http.aclose()


async def run_all[T](
    jobs: Iterable[T], work: Callable[[T], Awaitable[dict[str, Any]]], log: Path
) -> tuple[int, int]:
    """Runs work on every job and appends its record to log. A failed job is
    logged with its error and is tried again on the next run."""
    log.parent.mkdir(parents=True, exist_ok=True)
    done = failed = 0
    queue = list(jobs)
    total, begun = len(queue), time.monotonic()
    queue.reverse()
    stop: BaseException | None = None
    with log.open("a") as f:

        async def worker() -> None:
            nonlocal done, failed, stop
            while queue and stop is None:
                record = None
                try:
                    record = await work(queue.pop())
                except BudgetReached as error:
                    stop = error
                    return
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
                f.flush()
                done += 1
                failed += "error" in record
                if done % 2000 == 0:
                    print(
                        f"{done}/{total}, {failed} failed, {time.monotonic() - begun:.0f} s",
                        flush=True,
                    )

        await asyncio.gather(*(worker() for _ in range(64)))
    if stop:
        raise stop
    return done, failed
