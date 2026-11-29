import pytest

from app.pii import redact


@pytest.mark.parametrize("text,secret,label", [
    ("My IBAN is FI21 1234 5600 0007 85", "FI21 1234 5600 0007 85", "IBAN"),
    ("Send to GB82WEST12345698765432 please", "GB82WEST12345698765432", "IBAN"),
    ("Card 4111 1111 1111 1111 was stolen", "4111 1111 1111 1111", "CARD"),
    ("card number 5500-0000-0000-0004", "5500-0000-0000-0004", "CARD"),
    ("Email me at jane.doe@example.com", "jane.doe@example.com", "EMAIL"),
    ("Call me on +358 40 123 4567", "+358 40 123 4567", "PHONE"),
    ("my number is 040-1234567", "040-1234567", "PHONE"),
    ("Hi, my name is Anna Virtanen", "Anna Virtanen", "NAME"),
    ("Thanks, Mikko", "Mikko", "NAME"),
])
def test_redacts_personal_data(text, secret, label):
    out, found = redact(text)
    assert secret not in out
    assert f"[{label}]" in out
    assert label in found


@pytest.mark.parametrize("text", [
    "What is the monthly fee for Plus?",
    "Quick Loan up to €25,000 for 1-7 years at 4.9% APR",
    "I am 18, can I get a loan?",
    "This is about the Premium account",
    "Can I withdraw 5 times a month?",
])
def test_leaves_normal_banking_questions_untouched(text):
    out, found = redact(text)
    assert out == text
    assert found == []


def test_iban_redaction_does_not_eat_following_words():
    out, _ = redact("IBAN FI2112345600000785 please refund")
    assert out == "IBAN [IBAN] please refund"
