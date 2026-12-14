"""Translator tests against respx mocks of Sarvam's documented REST API. No network."""

from __future__ import annotations

import json

import httpx
import pytest
import respx

from niyam.i18n.sarvam import (
    AUTH_HEADER,
    BASE_URL,
    Translator,
    TranslatorError,
    TranslatorUnavailable,
    UnsupportedLanguage,
    chunk_text,
    protect,
    restore,
    sarvam_code,
)

HINDI_QUESTION = "क्या उपयोगकर्ता नियम 19.17.1 की समय सीमा के बाद भी निवारण मांग सकता है?"


def fake_translate(request: httpx.Request) -> httpx.Response:
    """Pretends to translate: tags the text with the target code, keeps placeholders."""
    body = json.loads(request.content)
    assert request.headers[AUTH_HEADER] == "test-key"
    assert body["numerals_format"] == "international"
    text = f"<{body['target_language_code']}>{body['input']}"
    return httpx.Response(
        200,
        json={
            "request_id": "r1",
            "translated_text": text,
            "source_language_code": body["source_language_code"],
        },
    )


@pytest.fixture
def translator():
    t = Translator("test-key", backoff=0, sleep=lambda _: None)
    yield t
    t.close()


def test_protect_and_restore_round_trip():
    text = 'See Rule 19.17.1 and Section 102(2) [P1], which says "must refund the amount".'
    masked, spans = protect(text)
    assert "19.17.1" not in masked and "[P1]" not in masked and "refund" not in masked
    assert spans == ['"must refund the amount"', "[P1]", "19.17.1", "102(2)"]
    assert restore(masked, spans) == text


def test_restore_reads_native_digits_and_appends_lost_spans():
    assert restore("नियम ⟦०⟧ देखें", ["19.17.1"]) == "नियम 19.17.1 देखें"
    assert restore("नियम देखें", ["19.17.1"]) == "नियम देखें (19.17.1)"


def test_hindi_quotes_are_translated_not_protected():
    masked, spans = protect("उसने कहा “धन वापसी”")
    assert spans == []
    assert "धन वापसी" in masked


def test_chunk_text_stays_under_the_limit():
    text = " ".join(f"Sentence number {i} is here." for i in range(200))
    chunks = chunk_text(text, 300)
    assert len(chunks) > 1
    assert all(len(c) <= 300 for c in chunks)
    assert " ".join(chunks).split() == text.split()
    assert chunk_text("x" * 50, 20) == ["x" * 20, "x" * 20, "x" * 10]


def test_language_codes():
    assert sarvam_code("hi") == "hi-IN"
    assert sarvam_code("ta-IN") == "ta-IN"
    assert sarvam_code("or") == "od-IN"
    assert sarvam_code("ur") == "ur-IN"
    with pytest.raises(UnsupportedLanguage):
        sarvam_code("ur", model="mayura:v1")
    with pytest.raises(UnsupportedLanguage):
        sarvam_code("fr")


def test_no_key_passes_english_and_names_the_variable():
    t = Translator("")
    assert not t.available
    assert t.to_english("May the user still claim?") == ("May the user still claim?", "en")
    assert t.from_english("Yes.", "en") == "Yes."
    with pytest.raises(TranslatorUnavailable, match="SARVAM_API_KEY"):
        t.to_english(HINDI_QUESTION)
    with pytest.raises(TranslatorUnavailable, match="SARVAM_API_KEY"):
        t.from_english("Yes.", "hi")


@respx.mock(base_url=BASE_URL)
def test_detect_uses_text_lid(respx_mock, translator):
    route = respx_mock.post("/text-lid").mock(
        return_value=httpx.Response(
            200, json={"request_id": "r", "language_code": "hi-IN", "script_code": "Deva"}
        )
    )
    assert translator.detect(HINDI_QUESTION) == "hi"
    assert json.loads(route.calls.last.request.content) == {"input": HINDI_QUESTION}
    assert route.calls.last.request.headers[AUTH_HEADER] == "test-key"


@respx.mock(base_url=BASE_URL)
def test_round_trip_keeps_rule_numbers_and_tags(respx_mock, translator):
    respx_mock.post("/text-lid").mock(
        return_value=httpx.Response(200, json={"language_code": "hi-IN", "script_code": "Deva"})
    )
    route = respx_mock.post("/translate").mock(side_effect=fake_translate)

    english, lang = translator.to_english(HINDI_QUESTION)
    assert lang == "hi"
    assert english.startswith("<en-IN>")
    assert "19.17.1" in english
    sent = json.loads(route.calls.last.request.content)
    assert "19.17.1" not in sent["input"]
    assert sent["source_language_code"] == "hi-IN"
    assert sent["model"] == "sarvam-translate:v1"

    answer = 'Yes [P1]. Rule 19.17.2 says "the user is entitled to redress".'
    back = translator.from_english(answer, lang)
    assert back.startswith("<hi-IN>")
    assert "[P1]" in back and "19.17.2" in back
    assert '"the user is entitled to redress"' in back


@respx.mock(base_url=BASE_URL)
def test_long_text_is_sent_in_chunks(respx_mock, translator):
    route = respx_mock.post("/translate").mock(side_effect=fake_translate)
    text = " ".join(f"The provider must act under rule {i}." for i in range(300))
    out = translator.translate(text, "en", "ta")
    assert route.call_count > 1
    for call in route.calls:
        assert len(json.loads(call.request.content)["input"]) <= translator.limit
    assert out.count("<ta-IN>") == route.call_count


@respx.mock(base_url=BASE_URL)
def test_retries_on_server_error_then_succeeds(respx_mock, translator):
    route = respx_mock.post("/translate").mock(
        side_effect=[httpx.Response(503), httpx.ConnectTimeout("slow"), fake_translate]
    )
    assert translator.translate("Hello", "en", "hi") == "<hi-IN>Hello"
    assert route.call_count == 3


@respx.mock(base_url=BASE_URL)
def test_client_error_is_not_retried(respx_mock, translator):
    route = respx_mock.post("/translate").mock(
        return_value=httpx.Response(
            403, json={"error": {"message": "Invalid API key", "code": "invalid_api_key_error"}}
        )
    )
    with pytest.raises(TranslatorError, match="403: Invalid API key"):
        translator.translate("Hello", "en", "hi")
    assert route.call_count == 1


@respx.mock(base_url=BASE_URL)
def test_gives_up_after_retries(respx_mock, translator):
    route = respx_mock.post("/translate").mock(return_value=httpx.Response(429))
    with pytest.raises(TranslatorError, match="429"):
        translator.translate("Hello", "en", "hi")
    assert route.call_count == 3
