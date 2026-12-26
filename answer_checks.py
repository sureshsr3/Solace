"""Bounded arithmetic and conservative checks on retrieved facts."""
from fractions import Fraction
import re

NUMBER = r"(?:\d{1,18}(?:\.\d{1,12})?|\.\d{1,12})"
EXPRESSION = re.compile(
    rf"(?:(?:what is|what's|calculate|compute|solve)\s+)?"
    rf"([+-]?{NUMBER})\s*(\+|-|\*|×|x|/|÷|plus|minus|times|multiplied by|divided by|% of|percent of)"
    rf"\s*([+-]?{NUMBER})\s*[?=]?", re.I | re.ASCII)


def calculate(question):
    """Handle only explicit two-number requests, leaving prose to the model."""
    match = EXPRESSION.fullmatch(question.strip())
    if not match:
        return None
    left, operator, right = match.groups()
    a, b = Fraction(left), Fraction(right)
    op = operator.lower()
    if op in ("+", "plus"):
        value = a + b
    elif op in ("-", "minus"):
        value = a - b
    elif op in ("/", "÷", "divided by"):
        if not b:
            return "Division by zero is undefined."
        value = a / b
    elif op in ("% of", "percent of"):
        value = a * b / 100
    else:
        value = a * b
    # Use an exact fraction if the decimal would repeat or require many places.
    for places in range(13):
        scaled = value * 10**places
        if scaled.denominator == 1:
            digits = str(abs(scaled.numerator)).zfill(places + 1)
            if places:
                digits = digits[:-places] + "." + digits[-places:]
            return ("-" if value < 0 else "") + digits
    return str(value)


CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
FACT = re.compile(
    r"(?<!\w)(?:[$£€]?-?\d+(?:[.,:/-]\d+)*(?:%|\s?[ap]m\b)?"
    r"|(?:mon|tues|wednes|thurs|fri|satur|sun)days?\b"
    r"|january\b|february\b|march\b|april\b|june\b|july\b|august\b|september\b|october\b|november\b|december\b)",
    re.I)
MISSING = re.compile(
    r"\b(?:not (?:listed|provided|mentioned|given|specified|stated|available)|"
    r"does(?:n't| not) (?:mention|provide|specify|state)|no information|unknown|cannot determine)\b", re.I)


def facts(text):
    return {m.group().lower().replace(" ", "").rstrip("s") for m in FACT.finditer(text)}


def verify_reply(answer, evidence):
    """Check references and selected literal details, not semantic entailment."""
    docs = isinstance(evidence, dict)
    fallback = ("I couldn't verify that detail in the retrieved passages." if docs
                else "I couldn't verify that detail in your saved notes.")
    if not answer.strip():
        return fallback
    if docs:
        ids = {n.strip() for group in CITATION.findall(answer) for n in group.split(",")}
        if ids - evidence.keys() or re.search(r"\[\d", CITATION.sub("", answer)):
            return fallback
        if not re.search(r"\w", CITATION.sub("", answer)):
            # A citation alone is not an answer. Show only a short, identified
            # excerpt from the single passage actually referenced by the model.
            if len(ids) == 1:
                key = next(iter(ids))
                excerpt = evidence[key].strip()
                if 0 < len(excerpt) <= 240:
                    return f'Passage [{key}] says: "{excerpt}"'
            return fallback
        if not ids and not MISSING.search(answer):
            return fallback
        sources = [evidence[key] for key in ids]
    else:
        sources = [item["text"] for item in evidence]
    supported = facts("\n".join(sources))
    if not facts(CITATION.sub("", answer)) <= supported:
        return fallback
    if docs and not ids:
        return "The requested detail is not clear from the retrieved passages."
    return answer
