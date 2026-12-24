"""The Tribunal web server using only the Python standard library.

Routes:
  GET  /            -> web/index.html
  GET  /api/config  -> case, participants, workflow, and both model maps
  POST /api/run     -> {"version": 1|2}; runs a session and returns protocol/budget

POST /api/run is capped at MAX_RUNS_PER_DAY (default 20) per local calendar
day, counted in memory. Reaching the cap returns HTTP 429.
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import asdict
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from tribunal import config
from tribunal.engine import run_session
from tribunal.llm import MockClient, OpenRouterClient

ROOT = Path(__file__).resolve().parent
WEB_INDEX = ROOT / "web" / "index.html"
DEFAULT_RUNS_DIR = ROOT / "runs"
DEFAULT_MAX_RUNS_PER_DAY = 20
MAX_BODY_BYTES = 8192

CSP_HEADER = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; "
    "script-src 'self' 'unsafe-inline'; connect-src 'self'; "
    "img-src 'self' data:; base-uri 'none'; form-action 'self'"
)


def _mock_enabled() -> bool:
    return os.environ.get("TRIBUNAL_MOCK", "").strip() == "1"


def default_client_factory():
    """Return the offline mock in mock mode, otherwise the real client."""
    if _mock_enabled():
        return MockClient()
    return OpenRouterClient()


def _safe_error(exc: BaseException) -> str:
    message = str(exc) or type(exc).__name__
    secret = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if secret:
        message = message.replace(secret, "[redacted]")
    return message[:1000]


def _max_runs_from_env() -> int:
    """Read MAX_RUNS_PER_DAY (default 20). Invalid or negative values use 20."""
    raw = os.environ.get("MAX_RUNS_PER_DAY", str(DEFAULT_MAX_RUNS_PER_DAY)).strip()
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_MAX_RUNS_PER_DAY
    if value < 0:
        return DEFAULT_MAX_RUNS_PER_DAY
    return value


class RunLimiter:
    """In-memory cap on accepted runs per local calendar day.

    A slot is reserved before a run starts, so every accepted attempt counts,
    including one that later fails. The count resets when the local date
    changes. One instance is shared by all request threads.
    """

    def __init__(
        self,
        max_runs: int | None = None,
        clock: Callable[[], date] | None = None,
    ) -> None:
        self.max_runs = _max_runs_from_env() if max_runs is None else max(0, int(max_runs))
        self._clock = clock or date.today
        self._lock = threading.Lock()
        self._day: date | None = None
        self._count = 0

    def try_reserve(self) -> bool:
        """Reserve one run for today; return False when the cap is reached."""
        with self._lock:
            today = self._clock()
            if self._day != today:
                self._day = today
                self._count = 0
            if self._count >= self.max_runs:
                return False
            self._count += 1
            return True

    def used_today(self) -> int:
        """Return how many runs have been reserved for the current local day."""
        with self._lock:
            if self._day != self._clock():
                return 0
            return self._count


def _port_from_env() -> int:
    raw = os.environ.get("PORT", "8000").strip()
    try:
        port = int(raw)
    except ValueError:
        return 8000
    if not 0 <= port <= 65535:
        return 8000
    return port


def build_config_payload() -> dict[str, Any]:
    """Public configuration for the page. Never includes environment secrets."""
    return {
        "case_id": config.CASE_ID,
        "case": config.CASE_TEXT,
        "participants": {
            "advocates": [
                {**asdict(advocate), "side_label": config.SIDE_LABELS[advocate.side]}
                for advocate in config.ADVOCATES
            ],
            "judges": [asdict(judge) for judge in config.JUDGES],
        },
        "models": {"1": config.models_for(1), "2": config.models_for(2)},
        "workflow": {
            "rounds": [dict(round_def) for round_def in config.ROUNDS],
            "closing_word_limit": config.CLOSING_WORD_LIMIT,
        },
        "mock": _mock_enabled(),
    }


class TribunalHandler(BaseHTTPRequestHandler):
    """HTTP handler for the page and JSON API."""

    server_version = "Tribunal/1.0"
    sys_version = ""

    # -- response helpers -------------------------------------------------
    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8")

    def _send_error_json(self, status: int, message: str) -> None:
        self._send_json(status, {"error": message})

    def _discard_body(self, limit: int = 65536) -> None:
        """Drain a request body so closing the connection does not reset the client."""
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            return
        try:
            length = int(raw_length)
        except ValueError:
            return
        remaining = min(length, limit)
        while remaining > 0:
            chunk = self.rfile.read(min(remaining, 8192))
            if not chunk:
                break
            remaining -= len(chunk)
        if length > limit:
            self.close_connection = True

    # -- routes -----------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802 (stdlib naming)
        path = urlsplit(self.path).path
        if path == "/":
            self._serve_index()
        elif path == "/api/config":
            try:
                payload = build_config_payload()
            except Exception as exc:
                self._send_error_json(500, f"Configuration error: {_safe_error(exc)}")
                return
            self._send_json(200, payload)
        else:
            self._send_error_json(404, "Not found.")

    def do_POST(self) -> None:  # noqa: N802 (stdlib naming)
        path = urlsplit(self.path).path
        if path != "/api/run":
            self._discard_body()
            self._send_error_json(404, "Not found.")
            return
        self._handle_run()

    def _serve_index(self) -> None:
        try:
            body = WEB_INDEX.read_bytes()
        except OSError:
            self._send_error_json(500, "The page could not be loaded.")
            return
        self._send_bytes(
            200,
            body,
            "text/html; charset=utf-8",
            {
                "Content-Security-Policy": CSP_HEADER,
                "X-Frame-Options": "DENY",
            },
        )

    def _read_json_body(self) -> tuple[Any, tuple[int, str] | None]:
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            return None, (400, "Request body is required.")
        try:
            length = int(raw_length)
        except ValueError:
            return None, (400, "Invalid Content-Length.")
        if length <= 0:
            return None, (400, "Request body is required.")
        if length > MAX_BODY_BYTES:
            self._discard_body()
            return None, (413, "Request body is too large.")
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None, (400, "Request body must be valid JSON.")
        if not isinstance(payload, dict):
            return None, (400, "Request body must be a JSON object.")
        return payload, None

    def _handle_run(self) -> None:
        payload, error = self._read_json_body()
        if error is not None:
            self._send_error_json(error[0], error[1])
            return

        version = payload.get("version")
        if isinstance(version, bool) or not isinstance(version, int) or version not in (1, 2):
            self._send_error_json(400, "Version must be 1 or 2.")
            return

        limiter = self.server.limiter  # type: ignore[attr-defined]
        if not limiter.try_reserve():
            self._send_error_json(
                429,
                f"Daily run limit reached ({limiter.max_runs} per day). "
                "The Tribunal has closed for today; try again tomorrow.",
            )
            return

        try:
            client = self.server.client_factory()  # type: ignore[attr-defined]
            result = run_session(version, client, self.server.runs_dir)  # type: ignore[attr-defined]
        except Exception as exc:
            self._send_error_json(502, f"Run failed: {_safe_error(exc)}")
            return

        self._send_json(
            200,
            {
                "run_id": result["run_id"],
                "protocol": result["protocol"],
                "budget": result["budget"],
            },
        )


class TribunalServer(ThreadingHTTPServer):
    """HTTP server carrying the runs directory, client factory and run cap."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        runs_dir: Path | str | None = None,
        client_factory: Callable[[], Any] | None = None,
        limiter: RunLimiter | None = None,
    ) -> None:
        self.runs_dir = Path(runs_dir) if runs_dir is not None else DEFAULT_RUNS_DIR
        self.client_factory = client_factory or default_client_factory
        self.limiter = limiter if limiter is not None else RunLimiter()
        super().__init__(server_address, TribunalHandler)


def make_server(
    host: str = "0.0.0.0",
    port: int | None = None,
    runs_dir: Path | str | None = None,
    client_factory: Callable[[], Any] | None = None,
    limiter: RunLimiter | None = None,
) -> TribunalServer:
    resolved_port = _port_from_env() if port is None else port
    return TribunalServer(
        (host, resolved_port),
        runs_dir=runs_dir,
        client_factory=client_factory,
        limiter=limiter,
    )


def main() -> None:
    server = make_server()
    host, port = server.server_address[:2]
    mode = "mock" if _mock_enabled() else "live"
    print(f"The Tribunal is listening on http://{host}:{port} ({mode} mode).", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
