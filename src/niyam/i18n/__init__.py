"""Indian-language questions and answers through Sarvam."""

from niyam.i18n.sarvam import (
    Translator,
    TranslatorError,
    TranslatorUnavailable,
    UnsupportedLanguage,
)

__all__ = ["Translator", "TranslatorError", "TranslatorUnavailable", "UnsupportedLanguage"]
