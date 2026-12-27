from __future__ import annotations

import functools
import re

EMAIL_REGEX = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

# An "@" that is not part of an email address.
HANDLE_REGEX = re.compile(r"(?<![\w@.])@\w{2,}")

# Broad on purpose: _redact_phones only replaces matches with 7 or more digits.
PHONE_CANDIDATE_REGEX = re.compile(r"\+?\(?\d[\d\s().-]{5,}\d")

EMAIL_PLACEHOLDER = "[REDACTED_EMAIL]"
PHONE_PLACEHOLDER = "[REDACTED_PHONE]"
HANDLE_PLACEHOLDER = "[REDACTED_HANDLE]"
NAME_PLACEHOLDER = "[REDACTED_NAME]"

_SPACY_MODEL = "en_core_web_sm"
# Keeps short numbers such as "version 2.0.0" from being treated as phones.
_MIN_PHONE_DIGITS = 7

_NON_DIGIT = re.compile(r"\D")


@functools.lru_cache(maxsize=1)
def _nlp():
    """Load the spaCy model once, on first use."""
    import spacy

    return spacy.load(
        _SPACY_MODEL,
        disable=["tagger", "parser", "lemmatizer", "attribute_ruler"],
    )


def _redact_phones(text: str) -> str:
    def _replace(match: re.Match[str]) -> str:
        digit_count = len(_NON_DIGIT.sub("", match.group()))
        return PHONE_PLACEHOLDER if digit_count >= _MIN_PHONE_DIGITS else match.group()

    return PHONE_CANDIDATE_REGEX.sub(_replace, text)


def _redact_names(text: str) -> str:
    persons = [ent for ent in _nlp()(text).ents if ent.label_ == "PERSON"]
    if not persons:
        return text
    # Right to left, so earlier offsets stay valid.
    for ent in sorted(persons, key=lambda e: e.start_char, reverse=True):
        text = text[: ent.start_char] + NAME_PLACEHOLDER + text[ent.end_char :]
    return text


def redact(text: str) -> str:
    """Remove emails, phone numbers, @handles and names from text."""
    if not text:
        return text

    # Emails go first so their "@" is not mistaken for a handle.
    text = EMAIL_REGEX.sub(EMAIL_PLACEHOLDER, text)
    text = _redact_phones(text)
    text = HANDLE_REGEX.sub(HANDLE_PLACEHOLDER, text)
    text = _redact_names(text)
    return text
