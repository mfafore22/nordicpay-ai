"""Remove personal data from a question before it leaves the backend.

Everything here is regex/heuristic based, so it is a best-effort filter, not a
guarantee. It is tuned to over-redact rather than leak: a placeholder in the
question costs a little answer quality, a leaked IBAN costs trust.

Detected types: IBAN, card number, email, phone number, and names introduced
by common phrases ("my name is ...", "regards, ...").
"""
import re

# Order matters: IBANs and card numbers contain digit runs that the phone
# pattern would otherwise grab first.

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

# Country code + 2 check digits + BBAN in blocks of 4 (spaces optional), e.g.
# "FI21 1234 5600 0007 85". Upper-case only and must contain >= 10 digits
# (checked in _iban_sub), so it does not swallow ordinary words after it.
IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,3})?\b")

# 13..19 digits, optionally grouped with spaces or dashes (Visa, Mastercard, Amex...).
CARD_RE = re.compile(r"(?<![\w])(?:\d[ -]?){12,18}\d(?![\w])")

# Candidate phone numbers; the digit count is checked in _phone_sub.
PHONE_RE = re.compile(r"(?<![\w])(?:\+|00)?\(?\d[\d\s().-]{6,}\d(?![\w])")

_NAME = r"[A-ZÄÖÅÉ][a-zäöåéü'-]+(?:\s+[A-ZÄÖÅÉ][a-zäöåéü'-]+){0,2}"
NAME_RE = re.compile(
    r"(?P<lead>\b(?:[Mm]y name is|[Mm]y name's|[Nn]ame:|[Cc]all me"
    r"|[Rr]egards,|[Tt]hanks,|[Cc]heers,|[Ss]incerely,|[Bb]est,)\s+)"
    r"(?P<name>" + _NAME + r")"
)


def _phone_sub(match: re.Match) -> str:
    digits = re.sub(r"\D", "", match.group(0))
    if 8 <= len(digits) <= 15:
        return "[PHONE]"
    return match.group(0)


def _iban_sub(match: re.Match) -> str:
    if sum(c.isdigit() for c in match.group(0)) >= 10:
        return "[IBAN]"
    return match.group(0)


def redact(text: str) -> tuple[str, list[str]]:
    """Return (redacted_text, sorted list of PII types that were found)."""
    found: set[str] = set()

    def sub(pattern: re.Pattern, label: str, s: str) -> str:
        new, n = pattern.subn(f"[{label}]", s)
        if n:
            found.add(label)
        return new

    text = sub(EMAIL_RE, "EMAIL", text)
    before = text
    text = IBAN_RE.sub(_iban_sub, text)
    if text != before:
        found.add("IBAN")
    text = sub(CARD_RE, "CARD", text)

    before = text
    text = PHONE_RE.sub(_phone_sub, text)
    if text != before:
        found.add("PHONE")

    text, n = NAME_RE.subn(lambda m: m.group("lead") + "[NAME]", text)
    if n:
        found.add("NAME")

    return text, sorted(found)
