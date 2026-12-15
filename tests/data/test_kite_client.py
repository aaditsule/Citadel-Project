"""Kite HTTP client (M1.2: T-D3, T-D4, T-D12).

No test touches the network: every response comes from a handler passed as an httpx
mock transport. Bodies are hand-written in the format of docs/BROKER_Zerodha.md
section 4; prices and secrets are made up.
"""

from __future__ import annotations

import io
import json
import logging
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import SecretStr

from alphaillusion.config.models import KiteConfig
from alphaillusion.data.kite import (
    KiteClient,
    KiteInputError,
    KiteResponseError,
    KiteSession,
    KiteSessionExpiredError,
    KiteUnavailableError,
    RateLimiter,
)
from alphaillusion.log import get_logger, setup_logging

API_KEY = "fakekey0123456789"
TOKEN = "faketokenABCDEFGHIJ"
NOW = datetime(2026, 12, 15, 4, 0, tzinfo=UTC)
CANDLES = {
    "status": "success",
    "data": {"candles": [["2020-01-01T00:00:00+0530", 10.0, 12.0, 9.0, 11.0, 0]]},
}


class FakeClock:
    def __init__(self) -> None:
        self.time = 1000.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.time

    def sleep(self, seconds: float) -> None:
        assert seconds > 0
        self.sleeps.append(seconds)
        self.time += seconds


def error(status: int, message: str = "no", kind: str = "GeneralException") -> httpx.Response:
    return httpx.Response(status, json={"status": "error", "message": message, "error_type": kind})


def ok() -> httpx.Response:
    return httpx.Response(200, json=CANDLES)


class Server:
    """Plays back a script, or calls a handler, and records what it was asked."""

    def __init__(
        self, script: list[httpx.Response | Exception] | Callable[[httpx.Request], httpx.Response]
    ) -> None:
        self.script = script
        self.requests: list[httpx.Request] = []
        self.clock = FakeClock()
        self.times: list[float] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        self.times.append(self.clock.time)
        if callable(self.script):
            return self.script(request)
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step

    def client(self, *, now: datetime = NOW, **config: object) -> KiteClient:
        return KiteClient(
            KiteConfig.model_validate(config),
            api_key=SecretStr(API_KEY),
            session=KiteSession(access_token=SecretStr(TOKEN), expires_at=NOW + timedelta(hours=1)),
            transport=httpx.MockTransport(self),
            clock=self.clock,
            sleep=self.clock.sleep,
            now=lambda: now,
        )


def day_span(request: httpx.Request) -> tuple[date, date]:
    params = request.url.params
    start, end = params["from"], params["to"]
    assert start.endswith(" 00:00:00")
    assert end.endswith(" 23:59:59")
    return date.fromisoformat(start[:10]), date.fromisoformat(end[:10])


D1, D2 = date(2020, 1, 1), date(2020, 1, 31)

# ---------------------------------------------------------------------- requests


def test_candle_request_and_verbatim_body() -> None:
    body = b'{"status": "success",  "data": {"candles": []}}'  # odd spacing must survive
    server = Server([httpx.Response(200, content=body)])
    (page,) = server.client().candles(256265, "day", D1, D2, continuous=True, oi=True)
    assert (page.start, page.end, page.body) == (D1, D2, body)
    (request,) = server.requests
    assert request.method == "GET"
    assert request.url.host == "api.kite.trade"
    assert request.url.path == "/instruments/historical/256265/day"
    assert dict(request.url.params) == {
        "from": "2020-01-01 00:00:00",
        "to": "2020-01-31 23:59:59",
        "continuous": "1",
        "oi": "1",
    }
    assert request.headers["Authorization"] == f"token {API_KEY}:{TOKEN}"
    assert request.headers["X-Kite-Version"] == "3"


def test_instrument_master() -> None:
    csv = b"instrument_token,tradingsymbol\n1,X\n"
    server = Server([httpx.Response(200, content=csv), httpx.Response(200, content=csv)])
    client = server.client()
    assert client.instrument_master() == csv
    assert client.instrument_master("NFO") == csv
    assert [r.url.path for r in server.requests] == ["/instruments", "/instruments/NFO"]


def test_bad_arguments_send_nothing() -> None:
    server = Server([])
    client = server.client()
    with pytest.raises(ValueError, match="after"):
        client.candles(1, "day", D2, D1)
    with pytest.raises(ValueError, match="daily"):
        client.candles(1, "minute", D1, D2, continuous=True)
    with pytest.raises(ValueError, match="interval"):
        client.candles(1, "../orders", D1, D2)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="exchange"):
        client.instrument_master("../orders")
    with pytest.raises(ValueError, match="https"):
        server.client(base_url="http://api.kite.trade")
    assert server.requests == []


# --------------------------------------------------------------------------- T-D3


@given(
    rate=st.floats(0.5, 10.0),
    work=st.lists(st.floats(0.0, 2.0), min_size=2, max_size=40),
)
@settings(deadline=None)
def test_td3_rate_is_never_exceeded(rate: float, work: list[float]) -> None:
    clock = FakeClock()
    limiter = RateLimiter(rate, clock, clock.sleep)
    sent = []
    for seconds in work:
        limiter.wait()
        sent.append(clock.time)
        clock.time += seconds
    # No burst, even after an idle spell: over any stretch, k + 1 requests take at
    # least k / rate seconds (a microsecond is allowed for rounding).
    for i in range(len(sent)):
        for j in range(i + 1, len(sent)):
            assert sent[j] - sent[i] >= (j - i) / rate - 1e-6 * (j - i)


def test_td3_limiter_does_not_wait_without_need() -> None:
    clock = FakeClock()
    limiter = RateLimiter(2.5, clock, clock.sleep)
    limiter.wait()
    assert clock.sleeps == []
    limiter.wait()
    assert clock.sleeps == [pytest.approx(0.4)]
    clock.time += 10
    limiter.wait()
    assert len(clock.sleeps) == 1


def test_td3_client_requests_retries_included_keep_to_the_rate() -> None:
    answers = iter([ok(), error(429), ok(), error(503), ok(), ok(), ok()])
    server = Server(lambda request: next(answers))
    client = server.client()
    for _ in range(5):
        client.candles(1, "day", D1, D2)
    assert len(server.times) == 7
    gaps = [b - a for a, b in zip(server.times, server.times[1:], strict=False)]
    assert min(gaps) >= 0.4 - 1e-6


# --------------------------------------------------------------------------- T-D4


@pytest.mark.parametrize("failure", [429, 500, 502, 503, 504, "network", "timeout"])
def test_td4_transient_failures_back_off_then_succeed(failure: int | str) -> None:
    def fail() -> httpx.Response | Exception:
        if failure == "network":
            return httpx.ConnectError("down")
        if failure == "timeout":
            return httpx.ReadTimeout("slow")
        assert isinstance(failure, int)
        return error(failure)

    server = Server([fail(), fail(), fail(), fail(), ok()])
    (page,) = server.client().candles(1, "day", D1, D2)
    assert json.loads(page.body) == CANDLES
    # Attempt k waits between half of and all of 2^(k-1) seconds: 1, 2, 4, 8.
    waits = [b - a for a, b in zip(server.times, server.times[1:], strict=False)]
    for wait, ceiling in zip(waits, [1, 2, 4, 8], strict=True):
        assert ceiling / 2 <= wait <= ceiling


def test_td4_gives_up_after_max_attempts() -> None:
    server = Server([error(503, "maintenance") for _ in range(3)])
    with pytest.raises(KiteUnavailableError, match=r"3 attempts.*503.*maintenance"):
        server.client(max_attempts=3).candles(1, "day", D1, D2)
    assert len(server.requests) == 3
    assert len(server.clock.sleeps) == 2  # no pointless wait after the last attempt


def test_td4_403_stops_at_once_with_the_login_message() -> None:
    server = Server([error(403, "Incorrect `access_token`.", "TokenException")])
    with pytest.raises(KiteSessionExpiredError, match="run `alpha data login`") as caught:
        server.client().candles(1, "day", D1, D2)
    assert len(server.requests) == 1
    # Kite's own words are kept: a missing subscription is a 403 as well.
    assert "Incorrect `access_token`." in str(caught.value)


def test_td4_expired_token_is_noticed_without_a_request() -> None:
    server = Server([])
    with pytest.raises(KiteSessionExpiredError, match="run `alpha data login`"):
        server.client(now=NOW + timedelta(hours=1)).candles(1, "day", D1, D2)
    assert server.requests == []


def limited_to(days: int) -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        start, end = day_span(request)
        if (end - start).days + 1 > days:
            return error(400, f"interval exceeds max limit: {days} days", "InputException")
        return ok()

    return handler


def test_td4_window_is_halved() -> None:
    # 31 days against a limit of 16: the halves are 16 and 15 days.
    server = Server(limited_to(16))
    pages = server.client().candles(1, "day", D1, D2)
    assert [(p.start, p.end) for p in pages] == [
        (D1, date(2020, 1, 16)),
        (date(2020, 1, 17), D2),
    ]
    assert len(server.requests) == 3


@given(days=st.integers(1, 400), limit=st.integers(1, 100))
@settings(deadline=None, max_examples=50)
def test_td4_halved_windows_cover_the_span_once(days: int, limit: int) -> None:
    end = D1 + timedelta(days=days - 1)
    pages = Server(limited_to(limit)).client().candles(1, "day", D1, end)
    covered = [
        p.start + timedelta(days=k) for p in pages for k in range((p.end - p.start).days + 1)
    ]
    assert covered == [D1 + timedelta(days=k) for k in range(days)]
    assert all((p.end - p.start).days + 1 <= limit for p in pages)


def test_td4_a_single_day_cannot_be_halved() -> None:
    server = Server([error(400, "interval exceeds max limit", "InputException")])
    with pytest.raises(KiteInputError, match="exceeds max limit"):
        server.client().candles(1, "day", D1, D1)


def test_td4_other_input_errors_are_not_retried_or_halved() -> None:
    server = Server([error(400, "invalid token", "InputException")])
    with pytest.raises(KiteInputError, match="invalid token"):
        server.client().candles(1, "day", D1, D2)
    assert len(server.requests) == 1


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(404, text="nothing here"),
        httpx.Response(302, headers={"Location": "https://example.org/"}),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json=[]),
        httpx.Response(200, json={"status": "error", "message": "odd"}),
        httpx.Response(200, json={"status": "success", "data": {}}),
    ],
)
def test_unexpected_responses_are_errors_not_data(response: httpx.Response) -> None:
    server = Server([response])
    with pytest.raises(KiteResponseError):
        server.client().candles(1, "day", D1, D2)
    assert len(server.requests) == 1  # in particular, a redirect is not followed


# -------------------------------------------------------------------------- T-D12


def test_td12_no_secret_in_logs_errors_or_artifacts(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The server echoes both secrets in every error. The log is set up without them,
    so this checks the client's own redaction, not only the logger's."""
    echo = f"bad header token {API_KEY}:{TOKEN}"
    console = io.StringIO()
    caplog.set_level(logging.DEBUG)  # httpx and everything else that logs to the root
    setup_logging([], level=logging.DEBUG, json_path=tmp_path / "log.jsonl", console=console)
    try:
        server = Server(
            [error(429, echo), httpx.ConnectError(echo), ok(), error(400, echo), error(403, echo)]
        )
        client = server.client()
        (page,) = client.candles(1, "day", D1, D2)
        (tmp_path / "page.json").write_bytes(page.body)
        seen = [repr(client), str(vars(client)), repr(page)]
        for _ in range(2):
            with pytest.raises((KiteInputError, KiteSessionExpiredError)) as caught:
                client.candles(1, "day", D1, D2)
            get_logger("test").error("fetch failed", exc_info=caught.value)
            seen += [str(caught.value), repr(caught.value)]
    finally:
        for handler in list(logging.getLogger("alphaillusion").handlers):
            logging.getLogger("alphaillusion").removeHandler(handler)
            handler.close()
    assert "retry" in console.getvalue()  # something was logged at all
    seen += [console.getvalue(), caplog.text]
    seen += [p.read_text(encoding="utf-8") for p in tmp_path.iterdir()]
    for text in seen:
        assert API_KEY not in text
        assert TOKEN not in text


def test_session_expiry_needs_a_time_zone() -> None:
    with pytest.raises(ValueError, match="timezone"):
        KiteSession(access_token=SecretStr(TOKEN), expires_at=datetime(2026, 1, 1))
