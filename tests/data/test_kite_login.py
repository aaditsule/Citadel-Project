"""`alpha data login` (M1.3). The browser and Zerodha are played by the tests: the only
real connection is to a listener this process opens on 127.0.0.1. Secrets are fake."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import shutil
import socket
import stat
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from pydantic import SecretStr
from typer.testing import CliRunner

from alphaillusion.cli import app
from alphaillusion.config.env import EnvSettings
from alphaillusion.config.models import KiteConfig
from alphaillusion.data.kite import KiteSession, KiteSessionExpiredError
from alphaillusion.data.kite_login import (
    CallbackListener,
    KiteLoginError,
    exchange_token,
    load_session,
    login,
    next_expiry,
    save_session,
    session_path,
)

KEY, SECRET = "fakekey0123456789", "fakesecret9876543210"
REQUEST_TOKEN, ACCESS_TOKEN = "fakerequestTOKEN01", "fakeaccessTOKEN02"
ALL_SECRETS = (KEY, SECRET, REQUEST_TOKEN, ACCESS_TOKEN)
IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime(2026, 12, 15, 10, 0, tzinfo=IST)
REPO = Path(__file__).resolve().parents[2]


def get(listener: CallbackListener, target: str) -> tuple[int, str, str]:
    """Status, Location header and body."""
    connection = http.client.HTTPConnection("127.0.0.1", listener.port, timeout=5)
    try:
        connection.request("GET", target)
        response = connection.getresponse()
        return response.status, response.getheader("Location", ""), response.read().decode()
    finally:
        connection.close()


@pytest.fixture
def listener() -> Iterator[CallbackListener]:
    with CallbackListener(0, "https://kite.example/login?api_key=k") as running:
        yield running


# ---------------------------------------------------------------------- listener


def test_callback_delivers_the_request_token(
    listener: CallbackListener, capfd: pytest.CaptureFixture[str]
) -> None:
    status, _, page = get(
        listener, f"/callback?action=login&status=success&request_token={REQUEST_TOKEN}"
    )
    assert status == 200
    assert REQUEST_TOKEN not in page
    assert listener.wait(1) == REQUEST_TOKEN
    # The standard server prints each request line, query included, unless silenced.
    assert "".join(capfd.readouterr()) == ""


def test_start_page_forwards_to_kite(listener: CallbackListener) -> None:
    status, location, _ = get(listener, "/")
    assert (status, location) == (302, "https://kite.example/login?api_key=k")


def test_stray_requests_are_ignored(listener: CallbackListener) -> None:
    for target in (
        "/favicon.ico",
        "/other?request_token=x",
        "/callback",
        "/callback?request_token=",
    ):
        assert get(listener, target)[0] in (400, 404)
    with pytest.raises(KiteLoginError, match="no login"):
        listener.wait(0.05)
    get(listener, f"/callback?status=success&request_token={REQUEST_TOKEN}")
    assert listener.wait(1) == REQUEST_TOKEN


def test_refused_login_stops_the_wait(listener: CallbackListener) -> None:
    get(listener, "/callback?status=error")
    with pytest.raises(KiteLoginError, match="not completed"):
        listener.wait(1)


def test_an_idle_connection_does_not_block_the_callback(listener: CallbackListener) -> None:
    # Browsers open spare connections and send nothing on them.
    with socket.create_connection(("127.0.0.1", listener.port)):
        get(listener, f"/callback?status=success&request_token={REQUEST_TOKEN}")
        assert listener.wait(1) == REQUEST_TOKEN


def test_busy_port_is_reported(listener: CallbackListener) -> None:
    with pytest.raises(KiteLoginError, match=str(listener.port)):
        CallbackListener(listener.port, "https://kite.example/").__enter__()


def test_listener_closes_its_port() -> None:
    with CallbackListener(0, "https://kite.example/") as running:
        port = running.port
    with pytest.raises(OSError):  # noqa: PT011 - refused or timed out, by platform
        socket.create_connection(("127.0.0.1", port), timeout=1)


# ------------------------------------------------------------------------ expiry


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        (datetime(2026, 12, 15, 10, 0, tzinfo=IST), datetime(2026, 12, 16, 6, 0, tzinfo=IST)),
        (datetime(2026, 12, 15, 5, 59, tzinfo=IST), datetime(2026, 12, 15, 6, 0, tzinfo=IST)),
        (datetime(2026, 12, 15, 6, 0, tzinfo=IST), datetime(2026, 12, 16, 6, 0, tzinfo=IST)),
        # 01:00 UTC on the 15th is 06:30 IST, so the next 06:00 IST is on the 16th.
        (datetime(2026, 12, 15, 1, 0, tzinfo=UTC), datetime(2026, 12, 16, 6, 0, tzinfo=IST)),
        (datetime(2026, 12, 31, 23, 0, tzinfo=IST), datetime(2027, 1, 1, 6, 0, tzinfo=IST)),
    ],
)
def test_next_expiry_is_the_next_six_in_the_morning_ist(
    moment: datetime, expected: datetime
) -> None:
    assert next_expiry(moment) == expected


# ---------------------------------------------------------------------- exchange


def exchange(response: httpx.Response | Exception) -> tuple[KiteSession, httpx.Request]:
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert len(seen) == 1, "a request token works once, so there must be no retry"
        if isinstance(response, Exception):
            raise response
        return response

    session = exchange_token(
        KiteConfig(),
        api_key=SecretStr(KEY),
        api_secret=SecretStr(SECRET),
        request_token=SecretStr(REQUEST_TOKEN),
        now=NOW,
        transport=httpx.MockTransport(handler),
    )
    return session, seen[0]


SUCCESS = {"status": "success", "data": {"access_token": ACCESS_TOKEN, "user_name": "Someone"}}


def test_exchange_sends_the_documented_request() -> None:
    session, request = exchange(httpx.Response(200, json=SUCCESS))
    assert session.access_token.get_secret_value() == ACCESS_TOKEN
    assert session.expires_at == datetime(2026, 12, 16, 6, 0, tzinfo=IST)
    assert request.method == "POST"
    assert str(request.url) == "https://api.kite.trade/session/token"
    assert request.headers["X-Kite-Version"] == "3"
    form = {k: v for k, (v,) in parse_qs(request.content.decode()).items()}
    assert form == {
        "api_key": KEY,
        "request_token": REQUEST_TOKEN,
        "checksum": hashlib.sha256((KEY + REQUEST_TOKEN + SECRET).encode()).hexdigest(),
    }


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(403, json={"error_type": "TokenException", "message": str(ALL_SECRETS)}),
        httpx.Response(500, text=str(ALL_SECRETS)),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json={"status": "success", "data": {"access_token": ""}}),
        httpx.Response(200, json={"status": "error", "data": {"access_token": ACCESS_TOKEN}}),
        httpx.ConnectError(f"down {KEY}"),
    ],
)
def test_failed_exchange_is_one_clear_error_without_secrets(
    response: httpx.Response | Exception,
) -> None:
    with pytest.raises(KiteLoginError) as caught:
        exchange(response)
    # The server does not know the access token yet when it refuses; the 403 and 500
    # bodies above hold it only to keep the list short.
    for secret in (KEY, SECRET, REQUEST_TOKEN):
        assert secret not in str(caught.value)


# ------------------------------------------------------------------ session file


def test_session_round_trip(tmp_path: Path) -> None:
    session = KiteSession(access_token=SecretStr(ACCESS_TOKEN), expires_at=next_expiry(NOW))
    path = save_session(session, tmp_path / "artifacts")
    assert path == tmp_path / "artifacts" / ".kite_session.json" == session_path(path.parent)
    assert load_session(path.parent) == session
    # Nothing but the two documented fields is kept: no name, no user id.
    assert set(json.loads(path.read_text(encoding="utf-8"))) == {"access_token", "expires_at"}
    save_session(session, path.parent)  # a second login replaces the first
    assert [p.name for p in path.parent.iterdir()] == [".kite_session.json"]
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.parametrize("content", [None, "", "{}", f'{{"access_token": "{ACCESS_TOKEN}"}}'])
def test_missing_or_damaged_session_asks_for_login(tmp_path: Path, content: str | None) -> None:
    if content is not None:
        session_path(tmp_path).write_text(content)
    with pytest.raises(KiteSessionExpiredError, match="run `alpha data login`") as caught:
        load_session(tmp_path)
    assert ACCESS_TOKEN not in str(caught.value)


# ------------------------------------------------------------------------- login


def env(tmp_path: Path, **changes: object) -> EnvSettings:
    fields = {
        "kite_api_key": SecretStr(KEY),
        "kite_api_secret": SecretStr(SECRET),
        "artifacts_dir": tmp_path,
    }
    return EnvSettings.model_validate(fields | changes)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def test_whole_login(tmp_path: Path) -> None:
    said: list[str] = []
    visited: list[str] = []

    def browser(url: str) -> bool:
        """Follow the start page to Kite, "log in", and come back."""

        def browse() -> None:
            port = urlsplit(url).port
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            connection.request("GET", "/")
            visited.append(connection.getresponse().getheader("Location", ""))
            connection.close()
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            connection.request("GET", f"/callback?status=success&request_token={REQUEST_TOKEN}")
            connection.getresponse().read()
            connection.close()

        threading.Thread(target=browse, daemon=True).start()
        return True

    port = free_port()
    session = login(
        KiteConfig(redirect_port=port),
        env(tmp_path),
        say=said.append,
        open_browser=browser,
        timeout=10,
        now=lambda: NOW,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=SUCCESS)),
    )
    assert visited == [f"https://kite.zerodha.com/connect/login?v=3&api_key={KEY}"]
    assert load_session(tmp_path) == session
    assert f"http://127.0.0.1:{port}/" in "\n".join(said)
    for secret in ALL_SECRETS:
        assert secret not in "\n".join(said)


@pytest.mark.parametrize("failure", [False, OSError("no browser")])
def test_login_waits_even_if_no_browser_opens(tmp_path: Path, failure: bool | OSError) -> None:
    def browser(url: str) -> bool:
        if isinstance(failure, OSError):
            raise failure
        return failure

    said: list[str] = []
    began = time.monotonic()
    with pytest.raises(KiteLoginError, match="no login"):
        login(
            KiteConfig(redirect_port=free_port()),
            env(tmp_path),
            say=said.append,
            open_browser=browser,
            timeout=0.2,
        )
    assert time.monotonic() - began < 5
    assert "http://127.0.0.1:" in "\n".join(said)
    assert not session_path(tmp_path).exists()


def test_login_names_the_missing_variable(tmp_path: Path) -> None:
    with pytest.raises(KiteLoginError, match="KITE_API_SECRET"):
        login(KiteConfig(), env(tmp_path, kite_api_secret=None), say=lambda text: None)


def test_command_reports_a_missing_key_and_exits_non_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "configs").mkdir()
    shutil.copy(REPO / "configs" / "base.yaml", tmp_path / "configs")
    monkeypatch.chdir(tmp_path)  # no .env here
    monkeypatch.delenv("KITE_API_KEY", raising=False)
    monkeypatch.delenv("KITE_API_SECRET", raising=False)
    result = CliRunner().invoke(app, ["data", "login"])
    assert result.exit_code == 1
    assert "KITE_API_KEY" in result.output
    assert "Traceback" not in result.output
