"""One LLM client for the answer step and the judge.

Two backends:

- "anthropic": the official Anthropic Python SDK. Needs ANTHROPIC_API_KEY
  (optionally ANTHROPIC_BASE_URL).
- "claude-cli": the local Claude Code CLI in print mode, for machines without an
  API key. It runs `claude -p --output-format json` with no tools and our own
  system prompt, and reads the text, token usage and reported cost from its JSON.

The backend is chosen with the env var NIYAM_LLM_BACKEND ("anthropic" or
"claude-cli"). When it is not set, "anthropic" is used if an API key is set,
else "claude-cli" if `claude` is on PATH, else the client raises NoBackendError.

Every call goes through a disk cache, retries with backoff on rate limits and
transient errors, and returns its token usage and its cost from the price table
in `pricing.py`.
"""

from __future__ import annotations

import json
import logging
import os
import random
import re
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from niyam.answer.cache import DiskCache, cache_key
from niyam.answer.pricing import cost_usd
from niyam.config import Settings, get_settings
from niyam.types import Usage

log = logging.getLogger(__name__)

BACKEND_ENV = "NIYAM_LLM_BACKEND"
CLAUDE_BIN_ENV = "NIYAM_CLAUDE_BIN"
CLI_OUTPUT_HEADROOM = 4
ANTHROPIC = "anthropic"
CLAUDE_CLI = "claude-cli"
BACKENDS = (ANTHROPIC, CLAUDE_CLI)

# Request settings per model for the API backend. These models do not accept a
# temperature, so the most deterministic setting left is to turn thinking off.
THINKING_OFF: dict[str, dict[str, str]] = {
    "claude-haiku-5-5": {"type": "disabled"},
    "claude-sonnet-5-5": {"type": "between_tools"},
}


class LLMError(RuntimeError):
    """A call failed and retrying will not help."""


class NoBackendError(LLMError):
    """No API key and no Claude Code CLI: nothing can answer."""


class TransientLLMError(LLMError):
    """A call failed in a way that may succeed on retry (rate limit, overload, network)."""

    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


@dataclass
class RawResult:
    """What a backend returns for one call, before caching and pricing."""

    text: str
    input_tokens: int
    output_tokens: int
    reported_cost_usd: float | None = None
    stop_reason: str = ""
    served_model: str = ""


class Backend(Protocol):
    name: str

    def call(
        self, *, system: str, user: str, model: str, max_tokens: int, effort: str | None
    ) -> RawResult: ...


class Completion(tuple):
    """The result of `LLMClient.complete`.

    It unpacks as `(text, usage)`. Extra facts are attributes:
    `cached` (True when served from the disk cache, with the original usage),
    `backend`, `model`, `reported_cost_usd` (the cost the CLI reported, or None)
    and `stop_reason`.
    """

    def __new__(
        cls,
        text: str,
        usage: Usage,
        *,
        cached: bool = False,
        backend: str = "",
        model: str = "",
        reported_cost_usd: float | None = None,
        stop_reason: str = "",
    ) -> Completion:
        obj = super().__new__(cls, (text, usage))
        obj.cached = cached
        obj.backend = backend
        obj.model = model
        obj.reported_cost_usd = reported_cost_usd
        obj.stop_reason = stop_reason
        return obj

    @property
    def text(self) -> str:
        return self[0]

    @property
    def usage(self) -> Usage:
        return self[1]


# --------------------------------------------------------------------------- backends


def select_backend(
    settings: Settings,
    env: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
) -> str:
    """Pick the backend name. See the module docstring for the rules."""
    env = os.environ if env is None else env
    explicit = env.get(BACKEND_ENV, "").strip().lower()
    claude_bin = env.get(CLAUDE_BIN_ENV) or "claude"
    if explicit:
        if explicit in ("api", ANTHROPIC):
            if not settings.anthropic_api_key:
                raise NoBackendError(f"{BACKEND_ENV}=anthropic but ANTHROPIC_API_KEY is not set.")
            return ANTHROPIC
        if explicit in ("cli", "claude", CLAUDE_CLI):
            if not which(claude_bin):
                raise NoBackendError(
                    f"{BACKEND_ENV}=claude-cli but the `{claude_bin}` command is not on PATH."
                )
            return CLAUDE_CLI
        raise NoBackendError(
            f"{BACKEND_ENV}={explicit!r} is not a known backend. Use one of {BACKENDS}."
        )
    if settings.anthropic_api_key:
        return ANTHROPIC
    if which(claude_bin):
        return CLAUDE_CLI
    raise NoBackendError(
        "No LLM backend is available. Set ANTHROPIC_API_KEY to use the Anthropic API, "
        "or install the Claude Code CLI (`claude`) and set NIYAM_LLM_BACKEND=claude-cli."
    )


class AnthropicBackend:
    name = ANTHROPIC

    def __init__(self, settings: Settings, timeout: float = 300.0):
        import anthropic

        self._anthropic = anthropic
        kwargs: dict[str, Any] = {
            "api_key": settings.anthropic_api_key,
            "max_retries": 0,  # LLMClient retries, with the same policy for both backends
            "timeout": timeout,
        }
        if settings.anthropic_base_url:
            kwargs["base_url"] = settings.anthropic_base_url
        self._client = anthropic.Anthropic(**kwargs)

    def call(
        self, *, system: str, user: str, model: str, max_tokens: int, effort: str | None
    ) -> RawResult:
        anthropic = self._anthropic
        params: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
        if model in THINKING_OFF:
            params["thinking"] = THINKING_OFF[model]
        if effort:
            params["output_config"] = {"effort": effort}
        try:
            response = self._client.messages.create(**params)
        except (anthropic.RateLimitError, anthropic.InternalServerError) as exc:
            raise TransientLLMError(str(exc), _retry_after(exc)) from exc
        except anthropic.APIConnectionError as exc:  # includes timeouts
            raise TransientLLMError(str(exc)) from exc
        except anthropic.APIStatusError as exc:
            if exc.status_code in (408, 409, 429) or exc.status_code >= 500:
                raise TransientLLMError(str(exc), _retry_after(exc)) from exc
            raise LLMError(f"Anthropic API error {exc.status_code}: {exc.message}") from exc
        text = "".join(block.text for block in response.content if block.type == "text")
        usage = response.usage
        input_tokens = (
            (usage.input_tokens or 0)
            + (getattr(usage, "cache_creation_input_tokens", 0) or 0)
            + (getattr(usage, "cache_read_input_tokens", 0) or 0)
        )
        return RawResult(
            text=text,
            input_tokens=input_tokens,
            output_tokens=usage.output_tokens or 0,
            stop_reason=response.stop_reason or "",
            served_model=response.model,
        )


def _retry_after(exc: Any) -> float | None:
    try:
        value = exc.response.headers.get("retry-after")
        return float(value) if value is not None else None
    except (AttributeError, TypeError, ValueError):
        return None


_AUTH_RE = re.compile(r"authenticat|log ?in|oauth|api key|unauthori[sz]ed|forbidden", re.I)
_TRANSIENT_RE = re.compile(
    r"rate.?limit|overloaded|too many requests|timed? ?out|temporar|try again|"
    r"\b(408|429|500|502|503|504|529)\b|connection|network|ECONNRESET",
    re.I,
)
# Env vars a parent Claude Code session sets for its own children. Passing them
# on would make the child CLI run in a nested or minimal mode.
_PARENT_SESSION_PREFIXES = ("CLAUDECODE", "CLAUDE_CODE_", "CLAUDE_AGENT_SDK", "CLAUDE_PID")
_PARENT_SESSION_VARS = ("CLAUDE_EFFORT", "CLAUDE_PLUGIN_DATA", "CLAUDE_PREVIEW_CLASSIFIER_FLOOR")
# Provider choices are the user's own setup, so they pass through.
_KEEP_VARS = ("CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")


class ClaudeCLIBackend:
    """Calls `claude -p` once per request. The user prompt goes on stdin."""

    name = CLAUDE_CLI

    def __init__(
        self,
        binary: str = "claude",
        timeout: float = 600.0,
        runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    ):
        self.binary = binary
        self.timeout = timeout
        self._run = runner
        self._cwd = tempfile.gettempdir()  # no project CLAUDE.md is picked up here

    def command(self, *, system: str, model: str, effort: str | None) -> list[str]:
        cmd = [
            self.binary,
            "-p",
            "--output-format",
            "json",
            "--model",
            model,
            "--system-prompt",
            system,
            "--tools",
            "",
            "--safe-mode",
            "--strict-mcp-config",
            "--disable-slash-commands",
            "--no-session-persistence",
        ]
        if effort:
            cmd += ["--effort", effort]
        return cmd

    def child_env(self, max_tokens: int) -> dict[str, str]:
        env = {
            key: value
            for key, value in os.environ.items()
            if key in _KEEP_VARS
            or (not key.startswith(_PARENT_SESSION_PREFIXES) and key not in _PARENT_SESSION_VARS)
        }
        # The CLI counts thinking tokens against the output cap and cannot turn
        # thinking off by flag. Ask for no thinking, and leave headroom so a reply
        # of `max_tokens` visible tokens is never cut off by thinking overhead.
        env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] = str(max(max_tokens * CLI_OUTPUT_HEADROOM, 8000))
        env.setdefault("MAX_THINKING_TOKENS", "0")
        return env

    def call(
        self, *, system: str, user: str, model: str, max_tokens: int, effort: str | None
    ) -> RawResult:
        cmd = self.command(system=system, model=model, effort=effort)
        try:
            proc = self._run(
                cmd,
                input=user,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                env=self.child_env(max_tokens),
                cwd=self._cwd,
            )
        except subprocess.TimeoutExpired as exc:
            raise TransientLLMError(f"claude CLI timed out after {self.timeout:.0f}s") from exc
        except FileNotFoundError as exc:
            raise NoBackendError(f"`{self.binary}` was not found on PATH.") from exc
        return parse_cli_output(proc.stdout, proc.stderr, proc.returncode)


def parse_cli_output(stdout: str, stderr: str = "", returncode: int = 0) -> RawResult:
    """Read the `--output-format json` result of `claude -p`."""
    data = _last_json_object(stdout)
    if data is None:
        detail = (stderr or stdout or "").strip()[-500:]
        message = f"claude CLI gave no JSON result (exit {returncode}): {detail}"
        if _AUTH_RE.search(detail):
            raise LLMError(message)
        raise TransientLLMError(message)
    result = data.get("result")
    text = result if isinstance(result, str) else ""
    if data.get("is_error") or data.get("subtype", "success") != "success":
        status = data.get("api_error_status")
        message = f"claude CLI error: {text or data.get('subtype')}"
        if _AUTH_RE.search(text):
            raise LLMError(
                message + ". The Claude Code CLI is not signed in; sign in with `claude` "
                "or set ANTHROPIC_API_KEY to use the API backend."
            )
        if (isinstance(status, int) and (status in (408, 429) or status >= 500)) or (
            _TRANSIENT_RE.search(text)
        ):
            raise TransientLLMError(message)
        raise LLMError(message)
    usage = data.get("usage") or {}
    input_tokens = sum(
        int(usage.get(key) or 0)
        for key in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    )
    output_tokens = int(usage.get("output_tokens") or 0)
    served = ",".join(sorted((data.get("modelUsage") or {}).keys()))
    reported = data.get("total_cost_usd")
    return RawResult(
        text=text,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        reported_cost_usd=float(reported) if reported is not None else None,
        stop_reason=str(data.get("stop_reason") or ""),
        served_model=served,
    )


def _last_json_object(stdout: str) -> dict | None:
    stdout = (stdout or "").strip()
    if not stdout:
        return None
    try:
        data = json.loads(stdout)
        if isinstance(data, dict):
            return data
        if isinstance(data, list):  # stream-style list of events
            results = [d for d in data if isinstance(d, dict) and d.get("type") == "result"]
            return results[-1] if results else None
    except json.JSONDecodeError:
        pass
    for line in reversed(stdout.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(data, dict):
                return data
    return None


# --------------------------------------------------------------------------- client


@dataclass
class ClientStats:
    live_calls: int = 0
    cache_hits: int = 0
    retries: int = 0
    table_cost_usd: float = 0.0  # cost of live calls only, from the price table
    reported_cost_usd: float = 0.0  # cost the CLI reported for live calls


class LLMClient:
    """Thread-safe LLM client with disk cache, retries and cost accounting."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        backend: Backend | str | None = None,
        use_cache: bool = True,
        cache_dir: os.PathLike | str | None = None,
        max_attempts: int = 6,
        base_delay: float = 2.0,
        max_delay: float = 60.0,
        sleep: Callable[[float], None] = time.sleep,
        env: Mapping[str, str] | None = None,
    ):
        self.settings = settings or get_settings()
        env = os.environ if env is None else env
        if backend is None or isinstance(backend, str):
            name = backend or select_backend(self.settings, env)
            backend = self._make_backend(name, env)
        self.backend: Backend = backend
        self.cache = (
            DiskCache(cache_dir or (self.settings.cache_dir / "llm")) if use_cache else None
        )
        self.max_attempts = max(1, max_attempts)
        self.base_delay = base_delay
        self.max_delay = max_delay
        self._sleep = sleep
        self._env = env
        self._slots = threading.BoundedSemaphore(max(1, self.settings.llm_concurrency))
        self._lock = threading.Lock()
        self._key_locks: dict[str, threading.Lock] = {}
        self.stats = ClientStats()

    def _make_backend(self, name: str, env: Mapping[str, str]) -> Backend:
        if name == ANTHROPIC:
            return AnthropicBackend(self.settings)
        if name == CLAUDE_CLI:
            return ClaudeCLIBackend(binary=env.get(CLAUDE_BIN_ENV) or "claude")
        raise NoBackendError(f"unknown backend {name!r}; use one of {BACKENDS}")

    @property
    def backend_name(self) -> str:
        return getattr(self.backend, "name", type(self.backend).__name__)

    def complete(
        self,
        system: str,
        user: str,
        model: str,
        max_tokens: int = 1024,
        effort: str | None = None,
        use_cache: bool = True,
    ) -> Completion:
        """Run one prompt. Returns a `Completion` that unpacks as `(text, usage)`."""
        key = cache_key(model, system, user, max_tokens, effort)
        if self.cache is None or not use_cache:
            return self._live(system, user, model, max_tokens, effort, key=None)
        with self._key_lock(key):  # two threads asking the same thing pay once
            hit = self.cache.get(key)
            if hit is not None:
                with self._lock:
                    self.stats.cache_hits += 1
                return Completion(
                    hit["text"],
                    Usage(**hit["usage"]),
                    cached=True,
                    backend=hit.get("backend", ""),
                    model=hit.get("model", model),
                    reported_cost_usd=hit.get("reported_cost_usd"),
                    stop_reason=hit.get("stop_reason", ""),
                )
            return self._live(system, user, model, max_tokens, effort, key=key)

    def _key_lock(self, key: str) -> threading.Lock:
        with self._lock:
            return self._key_locks.setdefault(key, threading.Lock())

    def _live(
        self,
        system: str,
        user: str,
        model: str,
        max_tokens: int,
        effort: str | None,
        key: str | None,
    ) -> Completion:
        start = time.perf_counter()
        raw = self._call_with_retries(system, user, model, max_tokens, effort)
        latency_ms = (time.perf_counter() - start) * 1000
        usage = Usage(
            input_tokens=raw.input_tokens,
            output_tokens=raw.output_tokens,
            cost_usd=cost_usd(model, raw.input_tokens, raw.output_tokens, self._env),
            latency_ms=latency_ms,
            calls=1,
        )
        with self._lock:
            self.stats.live_calls += 1
            self.stats.table_cost_usd += usage.cost_usd
            self.stats.reported_cost_usd += raw.reported_cost_usd or 0.0
        if key is not None and self.cache is not None and raw.text.strip():
            self.cache.put(
                key,
                {
                    "text": raw.text,
                    "usage": usage.model_dump(),
                    "backend": self.backend_name,
                    "model": model,
                    "served_model": raw.served_model,
                    "reported_cost_usd": raw.reported_cost_usd,
                    "stop_reason": raw.stop_reason,
                    "created_at": time.time(),
                },
            )
        return Completion(
            raw.text,
            usage,
            cached=False,
            backend=self.backend_name,
            model=model,
            reported_cost_usd=raw.reported_cost_usd,
            stop_reason=raw.stop_reason,
        )

    def _call_with_retries(
        self, system: str, user: str, model: str, max_tokens: int, effort: str | None
    ) -> RawResult:
        attempt = 0
        while True:
            attempt += 1
            try:
                with self._slots:
                    return self.backend.call(
                        system=system, user=user, model=model, max_tokens=max_tokens, effort=effort
                    )
            except TransientLLMError as exc:
                if attempt >= self.max_attempts:
                    raise LLMError(f"giving up after {attempt} attempts: {exc}") from exc
                delay = self.backoff(attempt, exc.retry_after)
                log.warning("LLM call failed (%s); retry %d in %.1fs", exc, attempt, delay)
                with self._lock:
                    self.stats.retries += 1
                self._sleep(delay)

    def backoff(self, attempt: int, retry_after: float | None = None) -> float:
        """Exponential backoff with jitter; a server's retry-after wins when longer."""
        delay = min(self.max_delay, self.base_delay * (2 ** (attempt - 1)))
        delay *= 0.75 + random.random() * 0.5
        if retry_after is not None:
            delay = max(delay, retry_after)
        return delay
