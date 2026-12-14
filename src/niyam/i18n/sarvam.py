"""Questions and answers in Indian languages through Sarvam's REST API.

Endpoints used (docs.sarvam.ai, API reference, December 2026):

- `POST https://api.sarvam.ai/translate` with `input`, `source_language_code`,
  `target_language_code`, `model`, `mode`, `numerals_format`. Returns
  `translated_text` and `source_language_code`. Input is at most 1000 characters
  for `mayura:v1` and 2000 for `sarvam-translate:v1`.
- `POST https://api.sarvam.ai/text-lid` with `input` (at most 1000 characters).
  Returns `language_code` (for example `hi-IN`) and `script_code`.
- Both take the key in the `api-subscription-key` header.

Rule numbers (19.17.1, 102(2)), passage tags such as [P1] and quoted English text are
swapped for placeholders before translation and put back afterwards, so they reach
the reader unchanged. Long text is split into chunks under the input limit.

With no key, English passes through untouched and any other language raises
`TranslatorUnavailable`, which names SARVAM_API_KEY.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable

import httpx

from niyam.config import Settings, get_settings

BASE_URL = "https://api.sarvam.ai"
TRANSLATE_PATH = "/translate"
IDENTIFY_PATH = "/text-lid"
AUTH_HEADER = "api-subscription-key"
KEY_VARIABLE = "SARVAM_API_KEY"

DEFAULT_MODEL = "sarvam-translate:v1"
# Most characters of `input` per call, by model.
INPUT_LIMITS = {"mayura:v1": 1000, "sarvam-translate:v1": 2000}
IDENTIFY_LIMIT = 1000

# The 11 languages both models support, plus the 11 more that sarvam-translate:v1 adds.
MAYURA_LANGUAGES = {
    "bn": "bn-IN", "en": "en-IN", "gu": "gu-IN", "hi": "hi-IN", "kn": "kn-IN", "ml": "ml-IN",
    "mr": "mr-IN", "od": "od-IN", "pa": "pa-IN", "ta": "ta-IN", "te": "te-IN",
}  # fmt: skip
LANGUAGES = MAYURA_LANGUAGES | {
    "as": "as-IN", "brx": "brx-IN", "doi": "doi-IN", "kok": "kok-IN", "ks": "ks-IN",
    "mai": "mai-IN", "mni": "mni-IN", "ne": "ne-IN", "sa": "sa-IN", "sat": "sat-IN",
    "sd": "sd-IN", "ur": "ur-IN",
}  # fmt: skip
# Common alternative spelling: ISO 639-1 uses "or" for Odia, Sarvam uses "od".
ALIASES = {"or": "od"}

_RETRY_STATUS = {429, 500, 502, 503, 504}


class TranslatorError(RuntimeError):
    """A call to Sarvam failed."""


class TranslatorUnavailable(TranslatorError):
    """Translation is needed but no API key is set."""


class UnsupportedLanguage(TranslatorError, ValueError):
    """The language code is not one Sarvam translates."""


def short_code(language: str) -> str:
    """'hi-IN', 'HI' and 'hi' all give 'hi'."""
    code = language.strip().split("-")[0].lower()
    return ALIASES.get(code, code)


def sarvam_code(language: str, model: str = DEFAULT_MODEL) -> str:
    """The code Sarvam expects, such as 'hi-IN', checked against the model's languages."""
    short = short_code(language)
    table = MAYURA_LANGUAGES if model == "mayura:v1" else LANGUAGES
    if short not in table:
        raise UnsupportedLanguage(
            f"language {language!r} is not supported by {model}; known: {sorted(table)}"
        )
    return table[short]


# Protected spans

_PLACEHOLDER = re.compile(r"⟦\s*(\d+)\s*⟧")
_QUOTED = re.compile(r"\"[^\"\n]{1,800}\"|“[^”\n]{1,800}”")
_TAG = re.compile(r"\[[A-Z]{1,3}\d{1,4}\]")
_RULE_NUMBER = re.compile(
    r"\b\d+(?:\.\d+)+(?:\.?\([0-9A-Za-z]{1,4}\))*"  # 19.17.1, 19.19.1.(1)
    r"|\b\d+(?:\([0-9A-Za-z]{1,4}\))+"  # 102(2), 4(1)(a)
)


def _mostly_latin(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c.isascii() for c in letters) / len(letters) >= 0.8


def protect(text: str) -> tuple[str, list[str]]:
    """Swap rule numbers, passage tags and quoted English for placeholders like ⟦0⟧."""
    spans: list[str] = []

    def keep(match: re.Match[str]) -> str:
        spans.append(match.group(0))
        return f"⟦{len(spans) - 1}⟧"

    def keep_quote(match: re.Match[str]) -> str:
        return keep(match) if _mostly_latin(match.group(0)) else match.group(0)

    text = _QUOTED.sub(keep_quote, text)
    text = _TAG.sub(keep, text)
    text = _RULE_NUMBER.sub(keep, text)
    return text, spans


def restore(text: str, spans: list[str]) -> str:
    """Put the protected spans back. A placeholder the translation lost is appended."""
    used: set[int] = set()

    def put_back(match: re.Match[str]) -> str:
        index = int(match.group(1))  # int() also reads native digits such as ०
        if index >= len(spans):
            return match.group(0)
        used.add(index)
        return spans[index]

    text = _PLACEHOLDER.sub(put_back, text)
    missing = [span for i, span in enumerate(spans) if i not in used]
    if missing:
        text = f"{text} ({' '.join(missing)})"
    return text


def chunk_text(text: str, limit: int) -> list[str]:
    """Split text into pieces of at most `limit` characters, at paragraph or sentence ends."""
    if limit <= 0:
        raise ValueError("limit must be positive")
    if len(text) <= limit:
        return [text] if text else []
    pieces = re.split(r"(?<=\n)|(?<=[.!?।])\s+", text)
    chunks: list[str] = []
    current = ""
    for piece in pieces:
        if not piece:
            continue
        candidate = f"{current} {piece}" if current and not current.endswith("\n") else (
            current + piece
        )
        if len(candidate) <= limit:
            current = candidate
            continue
        if current:
            chunks.append(current)
        while len(piece) > limit:  # one sentence longer than the limit: cut at a space
            cut = piece.rfind(" ", 0, limit + 1)
            cut = cut if cut > 0 else limit
            chunks.append(piece[:cut])
            piece = piece[cut:].lstrip()
        current = piece
    if current:
        chunks.append(current)
    return chunks


class Translator:
    """Detects the language of a question and translates to and from English."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        settings: Settings | None = None,
        model: str = DEFAULT_MODEL,
        base_url: str = BASE_URL,
        timeout: float = 20.0,
        retries: int = 2,
        backoff: float = 0.5,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        if model not in INPUT_LIMITS:
            raise ValueError(f"unknown Sarvam model {model!r}; known: {sorted(INPUT_LIMITS)}")
        if api_key is None:
            api_key = (settings or get_settings()).sarvam_api_key
        self._key = api_key or None
        self.model = model
        self.limit = INPUT_LIMITS[model]
        self._retries = retries
        self._backoff = backoff
        self._sleep = sleep
        self._client = client or httpx.Client(
            base_url=base_url, timeout=httpx.Timeout(timeout, connect=5.0)
        )

    @property
    def available(self) -> bool:
        """True when a key is set, so languages other than English can be served."""
        return self._key is not None

    def close(self) -> None:
        self._client.close()

    # Public calls

    def detect(self, text: str) -> str:
        """The short language code of `text`, such as 'hi' or 'en'."""
        if not text.strip():
            return "en"
        if not self.available:
            if _mostly_latin(text):
                return "en"
            raise self._missing_key("detect the language of the question")
        body = self._post(IDENTIFY_PATH, {"input": text[:IDENTIFY_LIMIT]})
        code = body.get("language_code")
        if not code:
            return "en" if _mostly_latin(text) else "und"
        return short_code(code)

    def translate(self, text: str, source: str, target: str) -> str:
        """Translate `text` from `source` to `target`, keeping protected spans."""
        if short_code(source) == short_code(target) or not text.strip():
            return text
        if not self.available:
            raise self._missing_key(f"translate from {source} to {target}")
        src = sarvam_code(source, self.model)
        tgt = sarvam_code(target, self.model)
        masked, spans = protect(text)
        out = []
        for chunk in chunk_text(masked, self.limit):
            body = self._post(
                TRANSLATE_PATH,
                {
                    "input": chunk,
                    "source_language_code": src,
                    "target_language_code": tgt,
                    "model": self.model,
                    "mode": "formal",
                    "numerals_format": "international",
                },
            )
            translated = body.get("translated_text")
            if translated is None:
                raise TranslatorError("Sarvam translate returned no translated_text")
            out.append(translated)
        return restore(" ".join(out), spans)

    def to_english(self, text: str, language: str = "auto") -> tuple[str, str]:
        """(English text, short code of the original language)."""
        lang = self.detect(text) if language in ("", "auto") else short_code(language)
        if lang == "und":
            raise UnsupportedLanguage("could not identify the language of the question")
        return self.translate(text, lang, "en"), lang

    def from_english(self, text: str, language: str) -> str:
        return self.translate(text, "en", language)

    # HTTP

    def _missing_key(self, action: str) -> TranslatorUnavailable:
        return TranslatorUnavailable(
            f"cannot {action}: {KEY_VARIABLE} is not set. Set it in the environment or "
            ".env to use Sarvam, or ask in English."
        )

    def _post(self, path: str, payload: dict) -> dict:
        headers = {AUTH_HEADER: self._key or "", "Content-Type": "application/json"}
        for attempt in range(self._retries + 1):
            last = attempt == self._retries
            try:
                response = self._client.post(path, json=payload, headers=headers)
            except httpx.TransportError as error:  # connect errors and timeouts
                if last:
                    raise TranslatorError(f"Sarvam {path} unreachable: {error}") from error
                self._sleep(self._backoff * 2**attempt)
                continue
            if response.status_code in _RETRY_STATUS and not last:
                self._sleep(self._backoff * 2**attempt)
                continue
            if response.status_code >= 400:
                raise TranslatorError(
                    f"Sarvam {path} failed with HTTP {response.status_code}: "
                    f"{_error_message(response)}"
                )
            return response.json()
        raise TranslatorError(f"Sarvam {path} failed")  # pragma: no cover


def _error_message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text[:200]
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict):
        return str(error.get("message") or error.get("code") or error)
    return str(body)[:200]
