"""Kite Connect HTTP client, historical data only (docs/BROKER_Zerodha.md).

The client can send two requests, both GET: the instrument master and historical
candles. It contains no order code and has no general "call any endpoint" method.

Every request, retries included, passes the rate limiter. HTTP 429, the 5xx codes and
network failures are retried with exponential backoff; 403 and an expired token stop
with the login message; a 400 saying the span is too long halves it. Everything else
is an error at once. Redirects are not followed, so the token goes to one host only.

The API key and access token are removed from every message the client logs or raises,
whether or not the logger knows them.
"""

from __future__ import annotations

import json
import random
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Self, get_args

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, SecretStr

from alphaillusion.config.models import Interval, KiteConfig
from alphaillusion.log import Redactor, get_logger

LOGIN_HINT = "run `alpha data login`"
_WINDOW_TOO_LONG = "exceeds max limit"
_TRANSIENT = frozenset({429, 500, 502, 503, 504})
_TIMEOUT_SECONDS = 30.0
_BACKOFF_SECONDS = 1.0
_BACKOFF_CAP_SECONDS = 30.0
_MESSAGE_LIMIT = 300

_log = get_logger("data.kite")


class KiteError(Exception):
    """Base class. The text never contains a secret."""


class KiteInputError(KiteError):
    """HTTP 400: the request itself is wrong."""


class KiteWindowTooLongError(KiteInputError):
    """HTTP 400 because the date span exceeds the per-request limit."""


class KiteSessionExpiredError(KiteError):
    """HTTP 403, or the stored token is past its expiry. Needs the owner to log in."""


class KiteUnavailableError(KiteError):
    """Still failing with 429, 5xx or a network error after the last attempt."""


class KiteResponseError(KiteError):
    """An answer outside the documented behaviour."""


class KiteSession(BaseModel):
    """What ``alpha data login`` obtains."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    access_token: SecretStr
    expires_at: AwareDatetime


@dataclass(frozen=True)
class CandlePage:
    """One successful candle response and the days it was asked for, both inclusive."""

    start: date
    end: date
    body: bytes = field(repr=False)
    """The response body exactly as received, for the raw archive."""


class RateLimiter:
    """Spaces calls at least ``1 / rate`` seconds apart: a token bucket that holds one
    token, so an idle spell never earns a burst. For use from one thread."""

    def __init__(
        self, rate: float, clock: Callable[[], float], sleep: Callable[[float], None]
    ) -> None:
        self._gap = 1.0 / rate
        self._clock = clock
        self._sleep = sleep
        self._next: float | None = None

    def wait(self) -> None:
        if self._next is not None:
            # A loop, because a real sleep may return slightly early.
            while (left := self._next - self._clock()) > 1e-6:
                self._sleep(left)
        self._next = self._clock() + self._gap


def _now() -> datetime:
    return datetime.now(UTC)


class KiteClient:
    def __init__(
        self,
        config: KiteConfig,
        *,
        api_key: SecretStr,
        session: KiteSession,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = _now,
    ) -> None:
        """``transport``, ``clock``, ``sleep`` and ``now`` exist for tests."""
        if not config.base_url.startswith("https://"):
            raise ValueError("kite.base_url must start with https://")
        self._config = config
        self._api_key = api_key
        self._session = session
        self._redact = Redactor(
            [api_key.get_secret_value(), session.access_token.get_secret_value()]
        )
        self._limiter = RateLimiter(config.requests_per_second, clock, sleep)
        self._sleep = sleep
        self._now = now
        # Jitter only spreads out retries and never reaches a result.
        self._jitter = random.Random(0)
        self._http = httpx.Client(
            base_url=config.base_url,
            timeout=_TIMEOUT_SECONDS,
            follow_redirects=False,
            transport=transport,
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    # ------------------------------------------------------------------ endpoints

    def instrument_master(self, exchange: str | None = None) -> bytes:
        """The instrument list as CSV, exactly as received; all exchanges by default."""
        if exchange is not None and not re.fullmatch(r"[A-Z]{2,10}", exchange):
            raise ValueError(f"invalid exchange {exchange!r}")
        return self._get("/instruments" if exchange is None else f"/instruments/{exchange}", {})

    def candles(
        self,
        instrument_token: int,
        interval: Interval,
        start: date,
        end: date,
        *,
        continuous: bool = False,
        oi: bool = False,
    ) -> list[CandlePage]:
        """Candles from ``start`` to ``end``, both inclusive.

        Returns one page, or several consecutive ones when Kite says the span is too
        long and it had to be halved. Pages cover every day exactly once, in order.
        """
        if interval not in get_args(Interval):
            raise ValueError(f"unknown interval {interval!r}")
        if start > end:
            raise ValueError(f"start ({start}) is after end ({end})")
        if continuous and interval != "day":
            raise ValueError("continuous futures data exists for daily candles only")
        path = f"/instruments/historical/{int(instrument_token)}/{interval}"
        flags = {"continuous": str(int(continuous)), "oi": str(int(oi))}

        pages: list[CandlePage] = []
        pending = [(start, end)]
        while pending:
            first, last = pending.pop()
            span = {"from": f"{first} 00:00:00", "to": f"{last} 23:59:59"}
            try:
                body = self._get(path, span | flags)
            except KiteWindowTooLongError:
                if first == last:
                    raise
                middle = first + (last - first) / 2
                _log.info("span %s to %s is too long for Kite; halving it", first, last)
                pending += [(middle + timedelta(days=1), last), (first, middle)]
                continue
            self._check_candles(body)
            pages.append(CandlePage(first, last, body))
        return pages

    # ------------------------------------------------------------------- transport

    def _get(self, path: str, params: Mapping[str, str]) -> bytes:
        attempts = self._config.max_attempts
        for attempt in range(1, attempts + 1):
            if self._now() >= self._session.expires_at:
                raise KiteSessionExpiredError(f"the Kite access token has expired: {LOGIN_HINT}")
            self._limiter.wait()
            try:
                response = self._http.get(path, params=params, headers=self._headers())
            except httpx.TransportError as exc:
                # Raised outside this block, so the unredacted original is not chained.
                problem = self._redact(f"{type(exc).__name__}: {exc}")
            else:
                if response.status_code == 200:
                    return response.content
                problem = self._describe(response)
                self._raise_if_final(response.status_code, problem)
            if attempt == attempts:
                break
            ceiling = min(_BACKOFF_SECONDS * 2 ** (attempt - 1), _BACKOFF_CAP_SECONDS)
            delay = ceiling * self._jitter.uniform(0.5, 1.0)
            _log.warning(
                "attempt %d of %d failed (%s); retry in %.1f s", attempt, attempts, problem, delay
            )
            self._sleep(delay)
        raise KiteUnavailableError(f"Kite failed after {attempts} attempts; last: {problem}")

    def _headers(self) -> dict[str, str]:
        key = self._api_key.get_secret_value()
        token = self._session.access_token.get_secret_value()
        return {"Authorization": f"token {key}:{token}", "X-Kite-Version": "3"}

    @staticmethod
    def _raise_if_final(status: int, problem: str) -> None:
        if status in _TRANSIENT:
            return
        if status == 403:
            raise KiteSessionExpiredError(f"Kite refused the session: {LOGIN_HINT} ({problem})")
        if status == 400:
            if _WINDOW_TOO_LONG in problem.lower():
                raise KiteWindowTooLongError(problem)
            raise KiteInputError(problem)
        raise KiteResponseError(f"unexpected response: {problem}")

    def _describe(self, response: httpx.Response) -> str:
        """Status and Kite's own message. Error bodies carry ``message`` and
        ``error_type``; anything else is quoted."""
        text = response.text
        try:
            body = json.loads(text)
            text = f"{body['error_type']}: {body['message']}"
        except (ValueError, KeyError, TypeError):
            pass
        # Redact before cutting, so that half a secret cannot survive the cut.
        return f"HTTP {response.status_code}, {self._redact(text)[:_MESSAGE_LIMIT]}"

    def _check_candles(self, body: bytes) -> None:
        try:
            parsed = json.loads(body)
            good = parsed["status"] == "success" and isinstance(parsed["data"]["candles"], list)
        except (ValueError, KeyError, TypeError):
            good = False
        if not good:
            quoted = self._redact(body.decode("utf-8", "replace"))[:_MESSAGE_LIMIT]
            raise KiteResponseError(f"not a candle response: {quoted}")
