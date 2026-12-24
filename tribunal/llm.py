"""The single OpenRouter client and its offline mock.

Only ``OpenRouterClient`` in this module may call a language model. The API
key is read only from ``OPENROUTER_API_KEY`` and is never printed or logged.
Every call, successful or failed, appends one record to ``call_log``.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any


MAX_ATTEMPTS = 2
DEFAULT_RETRY_DELAY_SECONDS = 3.0
MAX_RETRY_DELAY_SECONDS = 10.0


class LLMError(RuntimeError):
    """A model call could not be completed."""


def _redact(text: str, secret: str | None) -> str:
    if secret:
        text = text.replace(secret, "[redacted]")
    return text[:500]


def _header_value(headers: Any, name: str) -> Any:
    if headers is None:
        return None
    items = getattr(headers, "items", None)
    if callable(items):
        try:
            for key, value in items():
                if str(key).lower() == name.lower():
                    return value
        except Exception:
            pass
    get = getattr(headers, "get", None)
    if callable(get):
        try:
            return get(name)
        except Exception:
            return None
    return None


def _retry_delay_seconds(headers: Any) -> float:
    value = _header_value(headers, "Retry-After")
    if value is not None:
        try:
            seconds = float(str(value).strip())
        except (TypeError, ValueError):
            seconds = None
        if seconds is not None and seconds >= 0:
            return min(seconds, MAX_RETRY_DELAY_SECONDS)
    return DEFAULT_RETRY_DELAY_SECONDS


def _close_quietly(exc: BaseException) -> None:
    close = getattr(exc, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass


class OpenRouterClient:
    """Call OpenRouter chat completions and keep the run's call log."""

    API_URL = "https://openrouter.ai/api/v1/chat/completions"
    MAX_TOKENS = 400
    TIMEOUT_SECONDS = 90.0

    def __init__(self, api_url: str | None = None, timeout: float | None = None) -> None:
        self.api_url = api_url or self.API_URL
        self.timeout = timeout or self.TIMEOUT_SECONDS
        self.call_log: list[dict[str, Any]] = []

    def chat(
        self,
        model: str,
        messages: Sequence[Mapping[str, Any]],
        role: str,
    ) -> str:
        """Return the assistant's reply text and log every attempt.

        Failed calls are logged with the error type in ``outcome`` and then
        raised as ``LLMError``. HTTP 429 and 5xx responses are retried once;
        other errors are never retried.
        """
        secret = os.environ.get("OPENROUTER_API_KEY", "").strip()

        for attempt in range(1, MAX_ATTEMPTS + 1):
            started = time.perf_counter()
            record: dict[str, Any] = {
                "role": role,
                "model": model,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "cost": 0.0,
                "latency_seconds": 0.0,
                "outcome": "ok",
            }

            try:
                if not secret:
                    raise LLMError("OPENROUTER_API_KEY is not set.")
                if not isinstance(model, str) or not model.strip():
                    raise LLMError("A model id is required.")

                payload: dict[str, Any] = {
                    "model": model,
                    "messages": list(messages),
                    "max_tokens": self.MAX_TOKENS,
                    "usage": {"include": True},
                }
                if model.startswith("openai/gpt-5"):
                    # GPT-5 models spend hidden reasoning tokens out of max_tokens;
                    # minimal effort leaves the 400-token cap for the visible reply.
                    payload["reasoning"] = {"effort": "minimal"}
                elif model.startswith(("deepseek/", "qwen/")):
                    # These reasoning models otherwise spend the whole 400-token
                    # cap on hidden reasoning and return no visible reply.
                    payload["reasoning"] = {"enabled": False}
                request = urllib.request.Request(
                    self.api_url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={
                        "Authorization": f"Bearer {secret}",
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                        "X-Title": "Tribunal",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    raw = response.read().decode("utf-8")

                try:
                    body = json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise LLMError("OpenRouter returned invalid JSON.") from exc
                if not isinstance(body, dict):
                    raise LLMError("OpenRouter returned an unexpected response.")

                usage = body.get("usage")
                if isinstance(usage, dict):
                    record["prompt_tokens"] = int(usage.get("prompt_tokens") or 0)
                    record["completion_tokens"] = int(usage.get("completion_tokens") or 0)
                    record["cost"] = float(usage.get("cost") or 0.0)

                choices = body.get("choices")
                if not isinstance(choices, list) or not choices:
                    raise LLMError("OpenRouter response contained no choices.")
                first = choices[0] if isinstance(choices[0], dict) else {}
                message = first.get("message") if isinstance(first, dict) else None
                content = message.get("content") if isinstance(message, dict) else None
                if not isinstance(content, str) or not content.strip():
                    finish_reason = first.get("finish_reason") if isinstance(first, dict) else None
                    suffix = f" (finish_reason={finish_reason!r})." if finish_reason else "."
                    raise LLMError("OpenRouter response contained no text content" + suffix)

                reply = content
            except urllib.error.HTTPError as exc:
                record["outcome"] = type(exc).__name__
                record["latency_seconds"] = round(time.perf_counter() - started, 4)
                self.call_log.append(record)
                code = getattr(exc, "code", None)
                retryable = code == 429 or (
                    isinstance(code, int) and 500 <= code <= 599
                )
                if retryable and attempt < MAX_ATTEMPTS:
                    delay = _retry_delay_seconds(exc.headers)
                    _close_quietly(exc)
                    time.sleep(delay)
                    continue
                _close_quietly(exc)
                detail = _redact(str(exc) or type(exc).__name__, secret)
                raise LLMError(
                    f"OpenRouter call failed for role {role!r}: {detail}"
                ) from exc
            except Exception as exc:
                record["outcome"] = type(exc).__name__
                record["latency_seconds"] = round(time.perf_counter() - started, 4)
                self.call_log.append(record)
                if isinstance(exc, LLMError):
                    raise
                detail = _redact(str(exc) or type(exc).__name__, secret)
                raise LLMError(f"OpenRouter call failed for role {role!r}: {detail}") from exc
            else:
                record["latency_seconds"] = round(time.perf_counter() - started, 4)
                self.call_log.append(record)
                return reply

        raise LLMError("OpenRouter call failed after retry.")  # pragma: no cover


def _is_judge_role(role: str) -> bool:
    return role.startswith("judge")


class MockClient:
    """Offline stand-in with the same ``chat`` interface as OpenRouterClient.

    Default replies are deterministic, structured, and valid so the engine and
    page can be exercised without spending money. Optional ``responses`` maps
    a role id to fixed text (or a callable taking messages), and ``fail_roles``
    simulates a failed model call that is logged and raised.
    """

    def __init__(
        self,
        *,
        prompt_tokens: int = 120,
        completion_tokens: int = 80,
        cost: float = 0.00012,
        latency_seconds: float = 0.01,
        responses: Mapping[str, str | Callable[[Sequence[Mapping[str, Any]]], str]] | None = None,
        fail_roles: Iterable[str] = (),
    ) -> None:
        self.prompt_tokens = int(prompt_tokens)
        self.completion_tokens = int(completion_tokens)
        self.cost = float(cost)
        self.latency_seconds = float(latency_seconds)
        self.responses = dict(responses or {})
        self.fail_roles = set(fail_roles)
        self.call_log: list[dict[str, Any]] = []
        self._judge_calls = 0

    def chat(
        self,
        model: str,
        messages: Sequence[Mapping[str, Any]],
        role: str,
    ) -> str:
        record: dict[str, Any] = {
            "role": role,
            "model": model,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "cost": self.cost,
            "latency_seconds": self.latency_seconds,
            "outcome": "ok",
        }

        if role in self.fail_roles:
            record["prompt_tokens"] = 0
            record["completion_tokens"] = 0
            record["cost"] = 0.0
            record["outcome"] = "LLMError"
            self.call_log.append(record)
            raise LLMError(f"Mock failure for role {role!r}.")

        if role in self.responses:
            custom = self.responses[role]
            reply = custom(messages) if callable(custom) else str(custom)
        elif _is_judge_role(role):
            verdict = "justified" if self._judge_calls % 2 == 0 else "not_justified"
            self._judge_calls += 1
            reply = json.dumps(
                {
                    "verdict": verdict,
                    "main_principle": f"Mock principle from {role}.",
                    "reasons": f"1. Mock reason one from {role}.\n2. Mock reason two from {role}.",
                    "strongest_objection": f"Mock strongest objection, answered by {role}.",
                    "doubt": f"Mock doubt that could flip the ruling of {role}.",
                }
            )
        else:
            reply = json.dumps(
                {
                    "position": f"Mock position from {role}: this is a deterministic placeholder.",
                    "argument": (
                        f"1. Mock argument point one for {role}.\n"
                        f"2. Mock argument point two for {role}.\n"
                        f"3. Mock argument point three for {role}."
                    ),
                    "strongest_point_against": f"Mock strongest point against {role}, answered.",
                    "doubt": f"Mock doubt that could change the outcome for {role}.",
                    "closing": f"Mock closing for {role}: leave the verdict to the judges.",
                }
            )

        self.call_log.append(record)
        return reply
