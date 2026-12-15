"""Kite browser login (docs/BROKER_Zerodha.md section 3).

Kite needs a person to log in on its own web page. Afterwards it sends the browser to
``http://127.0.0.1:<port>/callback`` with a short-lived request token, which is
exchanged once for the day's access token. Only the owner runs this.

Nothing here prints or logs a secret. The Kite login address contains the API key, so
the terminal shows the listener's own start page, which forwards to it.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import webbrowser
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Self
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
from pydantic import SecretStr, ValidationError

from alphaillusion.config.env import EnvSettings
from alphaillusion.config.models import KiteConfig
from alphaillusion.data.kite import LOGIN_HINT, KiteError, KiteSession, KiteSessionExpiredError
from alphaillusion.log import Redactor

LOGIN_PAGE = "https://kite.zerodha.com/connect/login"
SESSION_FILE = ".kite_session.json"
WAIT_SECONDS = 300.0
_HOST = "127.0.0.1"
_IST = timezone(timedelta(hours=5, minutes=30))  # India has no daylight saving time
_EXPIRY_HOUR = 6
_MESSAGE_LIMIT = 300


class KiteLoginError(KiteError):
    """The login did not produce an access token. The text never contains a secret."""


# ---------------------------------------------------------------------- listener


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows the default (reuse) would let two programs hold the port at once.
    allow_reuse_address = os.name == "posix"


class CallbackListener:
    """A web server on 127.0.0.1 that lives until it has the request token."""

    def __init__(self, port: int, login_url: str) -> None:
        self._requested_port = port
        self._login_url = login_url
        self._done = threading.Event()
        self._token: str | None = None
        self._server: _Server | None = None

    def __enter__(self) -> Self:
        outer = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 10  # seconds for an idle connection

            def do_GET(self) -> None:
                outer._answer(self)

            def log_message(self, format: str, *args: object) -> None:
                """Silent: the default prints the query string, token included."""

        try:
            self._server = _Server((_HOST, self._requested_port), Handler)
        except OSError as exc:
            raise KiteLoginError(
                f"cannot listen on {_HOST}:{self._requested_port} ({exc.strerror}); is another "
                "login running? The port is kite.redirect_port"
            ) from exc
        threading.Thread(target=self._server.serve_forever, args=(0.05,), daemon=True).start()
        return self

    def __exit__(self, *exc: object) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()

    @property
    def port(self) -> int:
        assert self._server is not None
        return int(self._server.server_address[1])

    @property
    def start_url(self) -> str:
        return f"http://{_HOST}:{self.port}/"

    def wait(self, timeout: float) -> str:
        """The request token. Raises `KiteLoginError` on refusal or after ``timeout``."""
        if not self._done.wait(timeout):
            raise KiteLoginError(f"no login within {timeout:g} seconds")
        if self._token is None:
            raise KiteLoginError("Kite reports that the login was not completed")
        return self._token

    def _answer(self, request: BaseHTTPRequestHandler) -> None:
        address = urlsplit(request.path)
        if address.path == "/":
            request.send_response(302)
            request.send_header("Location", self._login_url)
            request.send_header("Content-Length", "0")
            request.end_headers()
            return
        if address.path != "/callback":
            self._page(request, 404, "Nothing here.")
            return
        query = parse_qs(address.query)
        token = query.get("request_token", [""])[0]
        status = query.get("status", ["success"])[0]
        if status != "success":
            self._page(request, 200, "Login was not completed. See the terminal.")
        elif token:
            self._page(request, 200, "Login received. Close this window and see the terminal.")
            self._token = token
        else:
            self._page(request, 400, "No request token.")
            return
        self._done.set()

    @staticmethod
    def _page(request: BaseHTTPRequestHandler, status: int, text: str) -> None:
        body = f"<!doctype html><title>alpha data login</title><p>{text}</p>".encode()
        request.send_response(status)
        request.send_header("Content-Type", "text/html; charset=utf-8")
        request.send_header("Content-Length", str(len(body)))
        request.end_headers()
        request.wfile.write(body)


# ---------------------------------------------------------------------- exchange


def next_expiry(now: datetime) -> datetime:
    """The first 06:00 IST after ``now``, when Kite ends every session."""
    local = now.astimezone(_IST)
    expiry = local.replace(hour=_EXPIRY_HOUR, minute=0, second=0, microsecond=0)
    return expiry if expiry > local else expiry + timedelta(days=1)


def exchange_token(
    config: KiteConfig,
    *,
    api_key: SecretStr,
    api_secret: SecretStr,
    request_token: SecretStr,
    now: datetime,
    transport: httpx.BaseTransport | None = None,
) -> KiteSession:
    """Trade the request token for an access token. Tried once: a request token cannot
    be used twice, so after any failure the owner logs in again."""
    key, secret = api_key.get_secret_value(), api_secret.get_secret_value()
    token = request_token.get_secret_value()
    checksum = hashlib.sha256(f"{key}{token}{secret}".encode()).hexdigest()
    redact = Redactor([key, secret, token, checksum])
    try:
        with httpx.Client(transport=transport, timeout=30.0, follow_redirects=False) as http:
            response = http.post(
                f"{config.base_url}/session/token",
                data={"api_key": key, "request_token": token, "checksum": checksum},
                headers={"X-Kite-Version": "3"},
            )
    except httpx.TransportError as exc:
        problem = redact(f"{type(exc).__name__}: {exc}")
        raise KiteLoginError(f"could not reach Kite ({problem}); try again") from None
    if response.status_code != 200:
        # An error body holds no access token, so it is safe to quote once redacted.
        problem = redact(response.text)[:_MESSAGE_LIMIT]
        raise KiteLoginError(f"Kite refused the login: HTTP {response.status_code}, {problem}")
    try:
        body = json.loads(response.content)
        access_token = body["data"]["access_token"] if body["status"] == "success" else None
    except (ValueError, KeyError, TypeError):
        access_token = None
    if not isinstance(access_token, str) or not access_token:
        # Not quoted: a body of unknown shape may hold the token.
        raise KiteLoginError("Kite's answer to the login has no access token")
    return KiteSession(access_token=SecretStr(access_token), expires_at=next_expiry(now))


# ------------------------------------------------------------------ session file


def session_path(artifacts_dir: Path) -> Path:
    return artifacts_dir / SESSION_FILE


def save_session(session: KiteSession, artifacts_dir: Path) -> Path:
    """Write the session file, readable by its owner only where the system has file
    modes (on Windows it inherits the folder's permissions)."""
    path = session_path(artifacts_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(
        {
            "access_token": session.access_token.get_secret_value(),
            "expires_at": session.expires_at.isoformat(),
        }
    )
    temporary = path.with_name(path.name + ".tmp")
    temporary.unlink(missing_ok=True)  # so that the mode below always applies
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def load_session(artifacts_dir: Path) -> KiteSession:
    """The stored session. Expiry is checked by `KiteClient` before each request."""
    path = session_path(artifacts_dir)
    try:
        return KiteSession.model_validate_json(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise KiteSessionExpiredError(f"not logged in to Kite: {LOGIN_HINT}") from None
    except (ValidationError, UnicodeDecodeError):
        # `from None`: a validation error quotes its input, token included.
        raise KiteSessionExpiredError(f"{path} is damaged: {LOGIN_HINT}") from None


# ------------------------------------------------------------------------- login


def login(
    config: KiteConfig,
    env: EnvSettings,
    *,
    say: Callable[[str], None],
    open_browser: Callable[[str], bool] = webbrowser.open,
    timeout: float = WAIT_SECONDS,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    transport: httpx.BaseTransport | None = None,
) -> KiteSession:
    """Run the whole login and store the session. ``say`` receives lines for the user."""
    if env.kite_api_key is None:
        raise KiteLoginError("KITE_API_KEY is not set in .env")
    if env.kite_api_secret is None:
        raise KiteLoginError("KITE_API_SECRET is not set in .env")
    query = urlencode({"v": 3, "api_key": env.kite_api_key.get_secret_value()})
    with CallbackListener(config.redirect_port, f"{LOGIN_PAGE}?{query}") as listener:
        say(f"Log in to Kite in your browser. If it does not open, go to {listener.start_url}")
        try:
            open_browser(listener.start_url)
        except (OSError, webbrowser.Error):
            say("The browser could not be opened; use the address above.")
        token = listener.wait(timeout)
    session = exchange_token(
        config,
        api_key=env.kite_api_key,
        api_secret=env.kite_api_secret,
        request_token=SecretStr(token),
        now=now(),
        transport=transport,
    )
    save_session(session, env.artifacts_dir)
    return session
