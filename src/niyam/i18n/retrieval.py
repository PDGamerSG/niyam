"""Which retriever serves a question that was translated to English.

`/ask` calls `translated_retriever` only for questions asked in another language.
English questions never reach this module, so their retrieval is unchanged.

A translated question keeps its meaning but often not the rulebook's exact words,
so keyword seeds miss more often. On 60 ObliQA-XRef dev questions translated to
Hindi and back (docs/MULTILINGUAL.md), the adaptive walk lost 5 questions on
Both@10 with keyword seeds and none with hybrid (keyword plus dense) seeds. So a
translated question asked with `graph_adaptive` is served by
`graph_hybrid_adaptive`. The other retrievers lost nothing on that set and are
not changed.

Set NIYAM_TRANSLATED_HYBRID_SEEDS=0 to turn this off. If the hybrid retriever
cannot be built (for example the dense model is missing), the requested one is
used and a note says so.
"""

from __future__ import annotations

from typing import Any

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Requested retriever -> the one used for a translated question.
HYBRID_SEEDS = {"graph_adaptive": "graph_hybrid_adaptive"}


class TranslatedSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    hybrid_seeds: bool = Field(default=True, alias="NIYAM_TRANSLATED_HYBRID_SEEDS")


def translated_retriever(services: Any, name: str) -> tuple[str, list[str]]:
    """(retriever name to use, notes) for a question translated to English."""
    target = HYBRID_SEEDS.get(name)
    if target is None or not TranslatedSettings().hybrid_seeds:
        return name, []
    try:
        services.retriever(target)
    except Exception as error:  # noqa: BLE001 - the requested retriever still works
        reason = getattr(error, "reason", "") or str(error) or type(error).__name__
        return name, [f"retriever {target!r} unavailable ({reason}); used {name!r}"]
    return target, []
