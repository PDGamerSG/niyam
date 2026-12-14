"""Which words of a question occur in no passage of the corpus.

A word is in the corpus vocabulary or it is not, so there is no threshold and
nothing fitted. Words come from the BM25 tokenizer, so rule numbers such as
19.17.2 stay in one piece. Common words are dropped with the stopword list of the
answer check. For a translated question, pass the English text.

SelfGraph's `check_answerable` does a richer check, but it reads every entity and
relation in the namespace and did not finish in 120 seconds on the HydraDB graph,
so it is not run per request.
"""

from __future__ import annotations

import threading
from collections.abc import Iterable, Mapping

from niyam.retrieve.bm25 import _TOKEN, tokenize
from niyam.trust.citation_check import _STOP as STOPWORDS
from niyam.types import Passage

CORPUS_NAME = "the ADGM corpus"

_lock = threading.Lock()
# (the passages object the vocabulary was built from, the vocabulary)
_cache: tuple[object, frozenset[str]] | None = None


def build_vocabulary(texts: Iterable[str]) -> frozenset[str]:
    words: set[str] = set()
    for text in texts:
        words.update(tokenize(text))
    return frozenset(words)


def vocabulary(passages: Mapping[str, Passage] | Iterable[Passage]) -> frozenset[str]:
    """The corpus vocabulary, built once per passages object."""
    global _cache
    cached = _cache
    if cached is not None and cached[0] is passages:
        return cached[1]
    with _lock:
        if _cache is not None and _cache[0] is passages:
            return _cache[1]
        items = passages.values() if isinstance(passages, Mapping) else passages
        words = build_vocabulary(p.text for p in items)
        _cache = (passages, words)
        return words


def _surface(question: str) -> dict[str, str]:
    """Each token mapped to how it was first written in the question."""
    lowered = question.lower()
    if len(lowered) != len(question):  # lower() changed the length; keep lowercase
        return {}
    forms: dict[str, str] = {}
    for match in _TOKEN.finditer(lowered):
        forms.setdefault(match.group(), question[match.start() : match.end()])
    return forms


def missing_terms(question: str, words: frozenset[str]) -> list[str]:
    """Content words of the question that are not in `words`, in question order."""
    forms = _surface(question)
    missing = []
    for token in dict.fromkeys(tokenize(question)):
        if token in STOPWORDS or token in words:
            continue
        missing.append(forms.get(token, token))
    return missing


def note(missing: list[str], corpus: str = CORPUS_NAME) -> str:
    if not missing:
        return ""
    return (
        f"Not found anywhere in {corpus}: {', '.join(missing)}. "
        "The answer cannot rely on the corpus for these."
    )


def coverage(question: str, passages: Mapping[str, Passage] | Iterable[Passage]) -> dict:
    """`{"missing_terms": [...], "note": "..."}` for the `/ask` response."""
    missing = missing_terms(question, vocabulary(passages))
    return {"missing_terms": missing, "note": note(missing)}
