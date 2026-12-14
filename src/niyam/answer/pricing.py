"""Model prices, kept as data in one place.

Prices are US dollars per million tokens, first-party API rates. Every
per-question cost in the benchmark is computed from this table, whichever
backend made the call, so the two backends report comparable numbers.

Override or extend the table with the env var NIYAM_LLM_PRICES, a JSON object:

    NIYAM_LLM_PRICES='{"claude-haiku-5-5": {"input": 0.1, "output": 0.5}}'
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass

log = logging.getLogger(__name__)

PRICES_ENV = "NIYAM_LLM_PRICES"


@dataclass(frozen=True)
class ModelPrice:
    input: float  # USD per million input tokens
    output: float  # USD per million output tokens
    # Some models charge more once a prompt passes a size. Above `long_threshold`
    # input tokens, the long rates apply to the whole request.
    long_threshold: int | None = None
    long_input: float | None = None
    long_output: float | None = None


# Source: Anthropic price list as of November 2026.
PRICES: dict[str, ModelPrice] = {
    "claude-haiku-5-5": ModelPrice(0.10, 0.50, 100_000, 0.50, 2.50),
    "claude-sonnet-5-5": ModelPrice(2.00, 10.00),
    "claude-opus-5-5": ModelPrice(4.00, 20.00),
    "claude-sonnet-5": ModelPrice(2.00, 10.00),
    "claude-opus-5": ModelPrice(5.00, 25.00),
    "claude-fable-5-2": ModelPrice(8.00, 40.00),
    "claude-sonnet-4-6": ModelPrice(3.00, 15.00),
    "claude-haiku-4-5": ModelPrice(1.00, 5.00),
}


def _overrides(env: Mapping[str, str]) -> dict[str, ModelPrice]:
    raw = env.get(PRICES_ENV, "").strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{PRICES_ENV} is not valid JSON: {exc}") from exc
    out: dict[str, ModelPrice] = {}
    for model, value in data.items():
        if isinstance(value, list | tuple):
            out[model] = ModelPrice(float(value[0]), float(value[1]))
        else:
            out[model] = ModelPrice(
                float(value["input"]),
                float(value["output"]),
                value.get("long_threshold"),
                value.get("long_input"),
                value.get("long_output"),
            )
    return out


def price_table(env: Mapping[str, str] | None = None) -> dict[str, ModelPrice]:
    """The built-in table with any overrides from the environment applied."""
    env = os.environ if env is None else env
    return {**PRICES, **_overrides(env)}


def price_for(model: str, env: Mapping[str, str] | None = None) -> ModelPrice | None:
    return price_table(env).get(model)


def cost_usd(
    model: str,
    input_tokens: int,
    output_tokens: int,
    env: Mapping[str, str] | None = None,
) -> float:
    """Cost of one call from the price table. Unknown models cost 0.0 with a warning."""
    price = price_for(model, env)
    if price is None:
        log.warning("no price for model %r; cost counted as 0. Set %s.", model, PRICES_ENV)
        return 0.0
    rate_in, rate_out = price.input, price.output
    if price.long_threshold is not None and input_tokens > price.long_threshold:
        rate_in = price.long_input if price.long_input is not None else rate_in
        rate_out = price.long_output if price.long_output is not None else rate_out
    return (input_tokens * rate_in + output_tokens * rate_out) / 1_000_000
