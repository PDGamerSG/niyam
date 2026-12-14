from __future__ import annotations

import json
import subprocess
import threading
from pathlib import Path

import pytest
from answer_fakes import FakeBackend

from niyam.answer import build_answerer, build_judge
from niyam.answer.cache import cache_key
from niyam.answer.llm import (
    ANTHROPIC,
    CLAUDE_CLI,
    ClaudeCLIBackend,
    LLMClient,
    LLMError,
    NoBackendError,
    RawResult,
    TransientLLMError,
    parse_cli_output,
    select_backend,
)
from niyam.answer.pricing import PRICES_ENV, cost_usd
from niyam.config import Settings


def make_settings(tmp_path: Path, **extra) -> Settings:
    return Settings(_env_file=None, NIYAM_CACHE_DIR=str(tmp_path / "cache"), **extra)


def make_client(tmp_path: Path, backend, **kwargs) -> LLMClient:
    sleeps: list[float] = []
    client = LLMClient(
        make_settings(tmp_path), backend=backend, sleep=sleeps.append, env={}, **kwargs
    )
    client.sleeps = sleeps
    return client


# ----------------------------------------------------------------------------- cost


def test_cost_arithmetic_from_price_table():
    assert cost_usd("claude-haiku-5-5", 100_000, 0, env={}) == pytest.approx(0.01)
    assert cost_usd("claude-haiku-5-5", 10_000, 1_000, env={}) == pytest.approx(0.0015)
    assert cost_usd("claude-sonnet-5-5", 2_000, 300, env={}) == pytest.approx(0.007)


def test_cost_uses_long_context_rate_above_threshold():
    # Above 100K input tokens Haiku 5.5 bills $0.50 / $2.50 per million.
    assert cost_usd("claude-haiku-5-5", 200_000, 1_000, env={}) == pytest.approx(0.1025)


def test_cost_override_from_env_and_unknown_model():
    env = {PRICES_ENV: json.dumps({"my-model": {"input": 1.0, "output": 2.0}, "x": [3, 4]})}
    assert cost_usd("my-model", 1_000_000, 1_000_000, env=env) == pytest.approx(3.0)
    assert cost_usd("x", 1_000_000, 0, env=env) == pytest.approx(3.0)
    assert cost_usd("nobody-knows", 1000, 1000, env={}) == 0.0
    with pytest.raises(ValueError):
        cost_usd("x", 1, 1, env={PRICES_ENV: "{bad"})


# ----------------------------------------------------------------------------- cache


def test_cache_hit_returns_original_usage_and_marks_cached(tmp_path):
    backend = FakeBackend([RawResult("hello", 1000, 200, reported_cost_usd=0.5)])
    client = make_client(tmp_path, backend)
    first = client.complete("sys", "user", model="claude-haiku-5-5", max_tokens=100)
    second = client.complete("sys", "user", model="claude-haiku-5-5", max_tokens=100)
    text, usage = second
    assert text == "hello"
    assert backend.calls == 1
    assert first.cached is False and second.cached is True
    assert usage == first.usage
    assert usage.cost_usd == pytest.approx((1000 * 0.10 + 200 * 0.50) / 1e6)
    assert second.reported_cost_usd == 0.5
    assert client.stats.live_calls == 1 and client.stats.cache_hits == 1


def test_cache_misses_when_inputs_change_and_survives_new_client(tmp_path):
    backend = FakeBackend()
    client = make_client(tmp_path, backend)
    client.complete("sys", "user", model="m", max_tokens=100)
    client.complete("sys", "user", model="m", max_tokens=200)
    client.complete("sys", "user2", model="m", max_tokens=100)
    client.complete("sys", "user", model="m2", max_tokens=100)
    assert backend.calls == 4
    again = make_client(tmp_path, FakeBackend())
    assert again.complete("sys", "user", model="m", max_tokens=100).cached


def test_cache_key_does_not_depend_on_backend():
    assert cache_key("m", "s", "u", 10) == cache_key("m", "s", "u", 10)
    assert cache_key("m", "s", "u", 10) != cache_key("m", "s", "u", 11)


def test_empty_text_is_not_cached(tmp_path):
    backend = FakeBackend([RawResult("", 10, 0), RawResult("ok", 10, 2)])
    client = make_client(tmp_path, backend)
    client.complete("s", "u", model="m")
    assert client.complete("s", "u", model="m").text == "ok"
    assert backend.calls == 2


def test_cache_is_thread_safe_and_pays_once(tmp_path):
    backend = FakeBackend(delay=0.05)
    client = make_client(tmp_path, backend)
    results = []

    def worker():
        results.append(client.complete("s", "same", model="m"))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert backend.calls == 1
    assert sum(1 for r in results if r.cached) == 7


# ----------------------------------------------------------------------------- retries


def test_retries_transient_errors_then_succeeds(tmp_path):
    backend = FakeBackend(
        [TransientLLMError("429"), TransientLLMError("overloaded", 7.0), RawResult("ok", 1, 1)]
    )
    client = make_client(tmp_path, backend, base_delay=1.0)
    assert client.complete("s", "u", model="m").text == "ok"
    assert backend.calls == 3
    assert len(client.sleeps) == 2
    assert client.sleeps[1] >= 7.0  # server retry-after is honoured
    assert client.stats.retries == 2


def test_gives_up_after_max_attempts(tmp_path):
    backend = FakeBackend([TransientLLMError("503")])
    client = make_client(tmp_path, backend, max_attempts=3)
    with pytest.raises(LLMError, match="giving up after 3 attempts"):
        client.complete("s", "u", model="m")
    assert backend.calls == 3


def test_permanent_errors_are_not_retried(tmp_path):
    backend = FakeBackend([LLMError("bad request")])
    client = make_client(tmp_path, backend)
    with pytest.raises(LLMError, match="bad request"):
        client.complete("s", "u", model="m")
    assert backend.calls == 1


def test_backoff_grows_and_is_capped(tmp_path):
    client = make_client(tmp_path, FakeBackend(), base_delay=2.0, max_delay=10.0)
    assert 1.5 <= client.backoff(1) <= 2.5
    assert 6.0 <= client.backoff(3) <= 10.0
    assert client.backoff(10) <= 12.5


# ----------------------------------------------------------------------------- backends


def test_backend_selection(tmp_path):
    no_key = make_settings(tmp_path)
    with_key = make_settings(tmp_path, ANTHROPIC_API_KEY="sk-test")
    has_claude = lambda name: f"/usr/bin/{name}"  # noqa: E731
    no_claude = lambda name: None  # noqa: E731

    assert select_backend(with_key, env={}, which=has_claude) == ANTHROPIC
    assert select_backend(no_key, env={}, which=has_claude) == CLAUDE_CLI
    assert select_backend(with_key, {"NIYAM_LLM_BACKEND": "claude-cli"}, has_claude) == CLAUDE_CLI
    assert select_backend(with_key, {"NIYAM_LLM_BACKEND": "anthropic"}, no_claude) == ANTHROPIC
    with pytest.raises(NoBackendError, match="ANTHROPIC_API_KEY"):
        select_backend(no_key, env={}, which=no_claude)
    with pytest.raises(NoBackendError, match="not on PATH"):
        select_backend(no_key, {"NIYAM_LLM_BACKEND": "claude-cli"}, no_claude)
    with pytest.raises(NoBackendError, match="ANTHROPIC_API_KEY is not set"):
        select_backend(no_key, {"NIYAM_LLM_BACKEND": "anthropic"}, has_claude)
    with pytest.raises(NoBackendError, match="not a known backend"):
        select_backend(no_key, {"NIYAM_LLM_BACKEND": "openai"}, has_claude)


def test_build_answerer_and_judge_fail_clearly_without_backend(tmp_path, monkeypatch):
    monkeypatch.setenv("NIYAM_LLM_BACKEND", "claude-cli")
    monkeypatch.setenv("NIYAM_CLAUDE_BIN", "definitely-not-a-real-binary-xyz")
    with pytest.raises(NoBackendError):
        build_answerer(make_settings(tmp_path))
    with pytest.raises(NoBackendError):
        build_judge(make_settings(tmp_path))


def test_build_answerer_uses_settings_models(tmp_path):
    settings = make_settings(tmp_path)
    client = make_client(tmp_path, FakeBackend())
    assert build_answerer(settings, client=client).model == "claude-haiku-5-5"
    assert build_answerer(settings, show_paths=True, client=client).show_paths is True
    assert build_judge(settings, client=client).model == "claude-sonnet-5-5"


CLI_OK = {
    "type": "result",
    "subtype": "success",
    "is_error": False,
    "result": "ANSWER: yes [P1]\nCITED: P1",
    "stop_reason": "end_turn",
    "total_cost_usd": 0.0123,
    "usage": {
        "input_tokens": 50,
        "cache_creation_input_tokens": 900,
        "cache_read_input_tokens": 50,
        "output_tokens": 120,
    },
    "modelUsage": {"claude-haiku-5-5": {"inputTokens": 1000, "outputTokens": 120}},
}


def test_parse_cli_output_success():
    raw = parse_cli_output(json.dumps(CLI_OK))
    assert raw.text.startswith("ANSWER: yes")
    assert raw.input_tokens == 1000
    assert raw.output_tokens == 120
    assert raw.reported_cost_usd == pytest.approx(0.0123)
    assert raw.served_model == "claude-haiku-5-5"


def test_parse_cli_output_errors():
    auth = {**CLI_OK, "is_error": True, "result": "Failed to authenticate: OAuth session expired"}
    with pytest.raises(LLMError, match="not signed in") as info:
        parse_cli_output(json.dumps(auth))
    assert not isinstance(info.value, TransientLLMError)
    limited = {**CLI_OK, "is_error": True, "result": "API Error: 429 rate limit"}
    with pytest.raises(TransientLLMError):
        parse_cli_output(json.dumps(limited))
    with pytest.raises(TransientLLMError):
        parse_cli_output("", "segfault", 1)


def test_cli_backend_command_stdin_and_env(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SIMPLE", "1")
    monkeypatch.setenv("CLAUDE_CODE_USE_BEDROCK", "1")
    seen = {}

    def runner(cmd, **kwargs):
        seen["cmd"], seen["kwargs"] = cmd, kwargs
        return subprocess.CompletedProcess(cmd, 0, json.dumps(CLI_OK), "")

    backend = ClaudeCLIBackend(binary="claude", runner=runner)
    client = LLMClient(make_settings(tmp_path), backend=backend, env={}, use_cache=False)
    text, usage = client.complete(
        "SYSTEM TEXT", "USER TEXT", model="claude-haiku-5-5", max_tokens=321, effort="low"
    )
    cmd = seen["cmd"]
    assert cmd[:4] == ["claude", "-p", "--output-format", "json"]
    assert cmd[cmd.index("--model") + 1] == "claude-haiku-5-5"
    assert cmd[cmd.index("--system-prompt") + 1] == "SYSTEM TEXT"
    assert cmd[cmd.index("--tools") + 1] == ""
    assert cmd[cmd.index("--effort") + 1] == "low"
    assert "USER TEXT" not in cmd
    assert seen["kwargs"]["input"] == "USER TEXT"
    env = seen["kwargs"]["env"]
    assert "CLAUDECODE" not in env and "CLAUDE_CODE_SIMPLE" not in env
    assert env["CLAUDE_CODE_USE_BEDROCK"] == "1"
    assert env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] == "8000"
    assert env["MAX_THINKING_TOKENS"] == "0"
    # Per-question cost comes from the price table, not from the CLI report.
    assert usage.cost_usd == pytest.approx(cost_usd("claude-haiku-5-5", 1000, 120, env={}))
    assert client.stats.reported_cost_usd == pytest.approx(0.0123)
    assert usage.input_tokens == 1000 and usage.calls == 1


@pytest.mark.live
def test_live_cli_round_trip(tmp_path):
    settings = make_settings(tmp_path)
    client = LLMClient(settings, backend=CLAUDE_CLI, use_cache=False)
    text, usage = client.complete(
        "Reply with one word.", "Say pong.", model="claude-haiku-5-5", max_tokens=50
    )
    assert text.strip()
    assert usage.output_tokens > 0
