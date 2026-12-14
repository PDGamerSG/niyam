"""Two query rewrites for translated questions, kept for measurement only.

A question asked in Hindi and translated to English by Sarvam keeps the meaning
but can lose the rulebook's exact wording: "Authorised Person" comes back as
"authorized person", and "Accepted Spot Commodities" as "approved spot
commodities". Keyword search then misses passages that use the exact words.

- `Spelling` swaps a word for the British spelling the corpus uses.
- `TermRewriter` appends the Glossary (GLO) terms whose definitions are closest
  to the question, by dense similarity. `defined_terms` reads the Glossary table
  and the quoted definitions in other passages (`"eligible depositor" means`).

`scripts/measure_translated.py` scores both on 60 dev questions. Neither helped
(docs/MULTILINGUAL.md), so `/ask` does not use them; it uses hybrid seeds instead
(`niyam.i18n.retrieval`).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Protocol

import numpy as np

from niyam.types import Passage

TABLE_HEADER = "Defined Terms\tDefinitions"
_LIST_MARKER = re.compile(r"^\(?(?:[a-z]{1,2}|[ivx]{1,5}|\d{1,2})\)\.?$", re.I)
_QUOTED_DEFINITION = re.compile(
    r"[\"“]([A-Za-z][A-Za-z0-9 ,'’\-]{2,60})[\"”]\s+(?:means|has the meaning|includes)\b"
)
_WORD = re.compile(r"[a-z0-9]+")
DEFINITION_CHARS = 400


@dataclass(frozen=True)
class Term:
    term: str
    definition: str
    pid: str = ""


def _split_aliases(term: str) -> list[str]:
    """'Abu Dhabi Global Market Financial System or ADGM Financial System' gives both names."""
    parts = [part.strip() for part in term.split(" or ")]
    if len(parts) > 1 and all(part[:1].isupper() for part in parts):
        return parts
    return [term.strip()]


def glossary_terms(passage: Passage) -> list[Term]:
    """Terms of the Glossary table inside one passage, or [] if it has no table."""
    text = passage.text
    start = text.find(TABLE_HEADER)
    if start < 0:
        return []
    terms: list[tuple[str, list[str]]] = []
    for line in text[start + len(TABLE_HEADER) :].split("\n"):
        line = line.strip()
        if not line or line.startswith("/Table"):
            continue
        head, tab, rest = line.partition("\t")
        if (
            tab
            and head[:1].isalnum()
            and head[:1].upper() == head[:1]
            and not (_LIST_MARKER.match(head))
        ):
            terms.append((head.strip(), [rest.strip()]))
        elif terms:
            terms[-1][1].append(line.replace("\t", " "))
    out = []
    for head, lines in terms:
        definition = " ".join(lines)[:DEFINITION_CHARS]
        out.extend(Term(name, definition, passage.pid) for name in _split_aliases(head))
    return out


def quoted_terms(passage: Passage) -> list[Term]:
    """Terms defined in running text, such as `"eligible depositor" means a Person ...`."""
    out = []
    for match in _QUOTED_DEFINITION.finditer(passage.text):
        definition = passage.text[match.end() : match.end() + DEFINITION_CHARS].strip()
        out.append(Term(match.group(1).strip(), definition, passage.pid))
    return out


def defined_terms(passages: Iterable[Passage]) -> list[Term]:
    """Every defined term in the corpus, once each (the Glossary wins over running text)."""
    found: dict[str, Term] = {}
    quoted: list[Term] = []
    for passage in passages:
        for term in glossary_terms(passage):
            found.setdefault(term.term.lower(), term)
        quoted.extend(quoted_terms(passage))
    for term in quoted:
        found.setdefault(term.term.lower(), term)
    return sorted(found.values(), key=lambda t: t.term.lower())


class Encoder(Protocol):
    def embed_terms(self, texts: list[str]) -> np.ndarray: ...

    def embed_query(self, text: str) -> np.ndarray: ...


class FastEmbedEncoder:
    """The dense model the vector retriever uses, with the same BGE query prefix."""

    def __init__(self, model: str | None = None, cache_dir: Path | None = None, encoder=None):
        """`cache_dir` holds the term vectors; the model files stay in NIYAM_CACHE_DIR."""
        from niyam.config import get_settings

        settings = get_settings()
        self.model = model or settings.embed_model
        self.cache_dir = Path(cache_dir or settings.cache_dir)
        if encoder is None:
            from fastembed import TextEmbedding

            encoder = TextEmbedding(
                model_name=self.model, cache_dir=str(settings.cache_dir / "fastembed"), threads=6
            )
        self._encoder = encoder
        bge = self.model.lower().startswith("baai/bge-") and "-en" in self.model
        self._prefix = "Represent this sentence for searching relevant passages: " if bge else ""

    def embed_terms(self, texts: list[str]) -> np.ndarray:
        digest = hashlib.sha256(self.model.encode())
        for text in texts:
            digest.update(b"\n" + text.encode())
        path = self.cache_dir / f"terms-{digest.hexdigest()[:24]}.npy"
        if path.exists():
            return np.load(path, allow_pickle=False)
        matrix = np.stack(list(self._encoder.passage_embed(texts, batch_size=32)))
        matrix = matrix.astype(np.float32)
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=self.cache_dir, delete=False) as tmp:
                np.save(tmp, matrix, allow_pickle=False)
            Path(tmp.name).replace(path)
        except OSError:  # a read-only cache only costs the next start the same time
            pass
        return matrix

    def embed_query(self, text: str) -> np.ndarray:
        return np.asarray(next(iter(self._encoder.query_embed(self._prefix + text))))


def _normalize(vectors: np.ndarray) -> np.ndarray:
    lengths = np.linalg.norm(vectors, axis=-1, keepdims=True)
    return vectors / np.maximum(lengths, 1e-12)


def _words(text: str) -> set[str]:
    return {w.rstrip("s") for w in _WORD.findall(text.lower())}


class TermRewriter:
    """Appends the defined terms whose definitions are closest to the question.

    `top`: at most this many terms are added. `min_score`: a term is added only when
    its cosine similarity to the question is at least this. Terms whose words are
    all in the question already are skipped.
    """

    def __init__(
        self,
        terms: list[Term],
        encoder: Encoder,
        *,
        top: int = 3,
        min_score: float = 0.0,
        label: str = "Defined terms:",
    ):
        self.terms = terms
        self.top = top
        self.min_score = min_score
        self.label = label
        self._encoder = encoder
        self._words = [_words(t.term) for t in terms]
        texts = [f"{t.term}: {t.definition}" for t in terms]
        self._matrix = _normalize(encoder.embed_terms(texts)) if terms else np.zeros((0, 1))

    @classmethod
    def from_passages(
        cls,
        passages: Iterable[Passage],
        encoder: Encoder | None = None,
        **settings,
    ) -> TermRewriter:
        return cls(defined_terms(passages), encoder or FastEmbedEncoder(), **settings)

    def matches(self, question: str) -> list[tuple[Term, float]]:
        """The terms to add, best first, with their similarity."""
        if not self.terms or self.top <= 0 or not question.strip():
            return []
        scores = self._matrix @ _normalize(self._encoder.embed_query(question))
        present = _words(question)
        out = []
        for index in np.argsort(-scores, kind="stable"):
            score = float(scores[index])
            if score < self.min_score or len(out) >= self.top:
                break
            if self._words[index] <= present:
                continue
            out.append((self.terms[index], score))
        return out

    def rewrite(self, question: str) -> str:
        found = self.matches(question)
        if not found:
            return question
        return f"{question}\n{self.label} " + "; ".join(term.term for term, _ in found)


# American to British spellings. Sarvam writes "authorized"; the rulebooks write "authorised".
_SPELLINGS = (
    ("izing", "ising"), ("ization", "isation"), ("izations", "isations"), ("ized", "ised"),
    ("izes", "ises"), ("ize", "ise"), ("yzing", "ysing"), ("yzed", "ysed"), ("yze", "yse"),
    ("ors", "ours"), ("or", "our"), ("ense", "ence"), ("eled", "elled"), ("eling", "elling"),
    ("ter", "tre"), ("ters", "tres"), ("og", "ogue"), ("ogs", "ogues"), ("am", "amme"),
    ("ams", "ammes"),
)  # fmt: skip
_TEXT_WORD = re.compile(r"[A-Za-z]+")


class Spelling:
    """Swaps a word for the spelling the corpus uses, when the corpus clearly prefers it.

    A word is swapped only when its British form is at least `ratio` times as common
    in the corpus as the word itself, and appears at least `min_count` times.
    """

    def __init__(self, passages: Iterable[Passage], *, ratio: float = 5.0, min_count: int = 3):
        counts: dict[str, int] = {}
        for passage in passages:
            for word in _WORD.findall(passage.text.lower()):
                counts[word] = counts.get(word, 0) + 1
        self.counts = counts
        self.ratio = ratio
        self.min_count = min_count

    def preferred(self, word: str) -> str:
        lower = word.lower()
        own = self.counts.get(lower, 0)
        for old, new in _SPELLINGS:
            if not lower.endswith(old) or len(lower) <= len(old) + 2:
                continue
            variant = lower[: -len(old)] + new
            count = self.counts.get(variant, 0)
            if count >= self.min_count and count >= self.ratio * max(own, 1):
                if word.isupper():
                    return variant.upper()
                return variant.capitalize() if word[:1].isupper() else variant
        return word

    def __call__(self, text: str) -> str:
        return _TEXT_WORD.sub(lambda m: self.preferred(m.group(0)), text)
