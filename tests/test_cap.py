"""Offline tests for the in-memory daily run cap."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

import app as app_module
from tribunal.llm import MockClient

FAKE_KEY = "unit-test-secret-value-123"


class FakeClock:
    def __init__(self, day: date) -> None:
        self.day = day

    def __call__(self) -> date:
        return self.day


@contextmanager
def running_server(
    tmp_path: Path,
    monkeypatch,
    *,
    env_limit: int | str | None = None,
    limiter=None,
    client_factory=None,
):
    monkeypatch.setenv("TRIBUNAL_MOCK", "1")
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_KEY)
    if env_limit is None:
        monkeypatch.delenv("MAX_RUNS_PER_DAY", raising=False)
    else:
        monkeypatch.setenv("MAX_RUNS_PER_DAY", str(env_limit))
    server = app_module.make_server(
        host="127.0.0.1",
        port=0,
        runs_dir=tmp_path / "runs",
        client_factory=client_factory,
        limiter=limiter,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def post_run(base_url: str, version=1) -> tuple[int, str]:
    request = urllib.request.Request(
        base_url + "/api/run",
        data=json.dumps({"version": version}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8")


def get(base_url: str, path: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(base_url + path, timeout=10) as response:
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8")


def test_max_runs_per_day_defaults_to_20_and_parses_env(monkeypatch):
    cases = [
        (None, 20),
        ("5", 5),
        (" 7 ", 7),
        ("0", 0),
        ("", 20),
        ("abc", 20),
        ("-1", 20),
        ("2.5", 20),
    ]
    for raw, expected in cases:
        if raw is None:
            monkeypatch.delenv("MAX_RUNS_PER_DAY", raising=False)
        else:
            monkeypatch.setenv("MAX_RUNS_PER_DAY", raw)
        assert app_module._max_runs_from_env() == expected
        assert app_module.RunLimiter().max_runs == expected


def test_limiter_reserves_exactly_limit_then_blocks():
    clock = FakeClock(date(2026, 12, 24))
    limiter = app_module.RunLimiter(2, clock=clock)

    assert limiter.used_today() == 0
    assert limiter.try_reserve() is True
    assert limiter.try_reserve() is True
    assert limiter.used_today() == 2
    assert limiter.try_reserve() is False
    assert limiter.try_reserve() is False
    assert limiter.used_today() == 2


def test_limiter_resets_on_next_local_calendar_day():
    clock = FakeClock(date(2026, 12, 24))
    limiter = app_module.RunLimiter(1, clock=clock)

    assert limiter.try_reserve() is True
    assert limiter.try_reserve() is False
    assert limiter.used_today() == 1

    clock.day = date(2026, 12, 25)
    assert limiter.used_today() == 0
    assert limiter.try_reserve() is True
    assert limiter.try_reserve() is False

    clock.day += timedelta(days=1)
    assert limiter.try_reserve() is True


def test_limiter_reservations_are_thread_safe():
    clock = FakeClock(date(2026, 12, 24))
    limiter = app_module.RunLimiter(5, clock=clock)
    start = threading.Barrier(20)

    def attempt():
        start.wait(timeout=5)
        return limiter.try_reserve()

    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(lambda _i: attempt(), range(40)))

    assert results.count(True) == 5
    assert results.count(False) == 35
    assert limiter.used_today() == 5


def test_http_cap_returns_429_after_limit_and_keeps_one_run(tmp_path, monkeypatch):
    with running_server(tmp_path, monkeypatch, env_limit=1) as (_server, base_url):
        status1, body1 = post_run(base_url, 1)
        status2, body2 = post_run(base_url, 2)
        status3, body3 = post_run(base_url, 1)
        config_status, _config_body = get(base_url, "/api/config")

    assert status1 == 200
    assert json.loads(body1)["protocol"]["version"] == 1
    for status, body in ((status2, body2), (status3, body3)):
        assert status == 429
        error = json.loads(body)
        assert "Daily run limit reached" in error["error"]
        assert "1 per day" in error["error"]
        assert "tomorrow" in error["error"]
        assert FAKE_KEY not in body
    assert config_status == 200
    runs_dir = tmp_path / "runs"
    assert len(list(runs_dir.iterdir())) == 1


def test_http_cap_uses_injected_limiter_and_resets_next_day(tmp_path, monkeypatch):
    clock = FakeClock(date(2026, 12, 24))
    limiter = app_module.RunLimiter(1, clock=clock)
    # The explicit limiter overrides the environment value.
    with running_server(
        tmp_path, monkeypatch, env_limit=99, limiter=limiter
    ) as (server, base_url):
        assert server.limiter is limiter
        first, _ = post_run(base_url, 1)
        blocked, blocked_body = post_run(base_url, 2)
        clock.day = date(2026, 12, 25)
        next_day, _ = post_run(base_url, 2)

    assert first == 200
    assert blocked == 429
    assert "99" not in json.loads(blocked_body)["error"]
    assert next_day == 200
    assert len(list((tmp_path / "runs").iterdir())) == 2


def test_invalid_requests_do_not_consume_cap(tmp_path, monkeypatch):
    with running_server(tmp_path, monkeypatch, env_limit=1) as (_server, base_url):
        bad_status, _bad_body = post_run(base_url, 3)
        status1, _body1 = post_run(base_url, 1)
        status2, body2 = post_run(base_url, 2)

    assert bad_status == 400
    assert status1 == 200
    assert status2 == 429
    assert "error" in json.loads(body2)
    assert len(list((tmp_path / "runs").iterdir())) == 1


def test_failed_run_counts_toward_daily_cap(tmp_path, monkeypatch):
    factory = lambda: MockClient(fail_roles={"jon-snow"})  # noqa: E731
    with running_server(
        tmp_path, monkeypatch, env_limit=1, client_factory=factory
    ) as (_server, base_url):
        failed_status, failed_body = post_run(base_url, 1)
        blocked_status, blocked_body = post_run(base_url, 1)

    assert failed_status == 502
    assert "Run failed" in json.loads(failed_body)["error"]
    assert blocked_status == 429
    assert "Daily run limit reached" in json.loads(blocked_body)["error"]
    assert not (tmp_path / "runs").exists()


def test_zero_cap_blocks_every_run(tmp_path, monkeypatch):
    with running_server(tmp_path, monkeypatch, env_limit=0) as (_server, base_url):
        status, body = post_run(base_url, 1)

    assert status == 429
    error = json.loads(body)
    assert "Daily run limit reached" in error["error"]
    assert "0 per day" in error["error"]
    assert FAKE_KEY not in body
    assert not (tmp_path / "runs").exists()
