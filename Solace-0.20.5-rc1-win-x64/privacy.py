"""Best-effort detection for text crossing external or persistent boundaries."""
import logging
import security_audit as audit
import configuration
import re
import unicodedata
from urllib.parse import unquote


class PrivacyError(ValueError):
    def __init__(self):
        super().__init__("Privacy filter blocked possible sensitive data. Remove private details and retry.")


LABEL = (r"(?:password|passwd|passphrase|pin|api[ _-]?key|secret|client[ _-]?secret|"
         r"access[ _-]?token|refresh[ _-]?token|token|private[ _-]?key|"
         r"ssn|social security number|cvv|bank account|routing number|credit card)")
PRIVATE_FIELD = re.compile(r"(?:^|[_-])" + LABEL + r"$", re.I)
PATTERNS = [
    re.compile(pattern, re.I) for pattern in (
        r"(?<!\w)(?:sk-[\w-]{16,}|AIza[\w-]{30,}|gh[pousr]_[\w]{20,}|github_pat_[\w]{20,}|AKIA[A-Z0-9]{16})",
        r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----|\bbearer\s+\S{6,}",
        r"\beyJ[\w-]{6,}\.[\w-]+\.[\w-]+",
        r"(?:^|[\W_])" + LABEL + r"""['"]?\s*(?:[:=]|\bis\b)\s*\S""",
        r"\b(?:my|our)\s+" + LABEL + r"\s+(?!is\b)\S+",
        r"\b(?:password|passphrase|api[ _-]?key|secret|token|pin)\s+\S*\d\S*",
        r"\b(?:https?|postgres(?:ql)?|mysql|mongodb)://[^\s/]+:[^\s/]+@",
        r"[\w.+-]{1,128}@[\w.-]{1,190}\.[a-z]{2,63}\b",
        r"(?<!\d)\d{3}[- ]?\d{2}[- ]?\d{4}(?!\d)",
        r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)",
        r"(?<!\d)(?:\+?1[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]?\d{3}[ .-]?\d{4}(?!\d)",
        r"(?<!\d)\+[1-9]\d{7,14}(?!\d)",
        r"\b(?:ssn|pin|otp|verification code|passcode|social security number)\D{0,12}\d{4,9}\b",
    )
]


def normalized(text):
    text = unicodedata.normalize("NFKC", unquote(text))
    return re.sub(r"[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]", "", text)


def contains_credential(text, bearer="", *, canonical=None):
    key = configuration.value("GEMINI_API_KEY")
    candidates = [secret for secret in (bearer, key if len(key) >= 8 else "") if secret]
    if not candidates:
        return False
    if canonical is None:
        canonical = normalized(text)
    return any(secret in text or secret in canonical for secret in candidates)


def sensitive(text):
    canonical = normalized(text)
    return (contains_credential(text, canonical=canonical)
            or any(pattern.search(canonical) for pattern in PATTERNS))


def check(value):
    """Inspect structured Gemini messages, including nested tool arguments and results."""
    if isinstance(value, str):
        if sensitive(value):
            audit.record("privacy", "blocked")
            raise PrivacyError()
    elif isinstance(value, dict):
        for key, item in value.items():
            field = normalized(str(key)).strip()
            if PRIVATE_FIELD.search(field):
                audit.record("privacy", "blocked")
                raise PrivacyError()
            check(str(key))
            check(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            check(item)
    elif isinstance(value, int):
        check(str(value))
    elif hasattr(value, "model_dump"):
        check(value.model_dump(exclude_none=True))


class PrivacyLogFilter(logging.Filter):
    def filter(self, record):
        if record.exc_info or record.exc_text or record.stack_info or sensitive(record.getMessage()):
            record.msg = "[Private log entry suppressed]"
            record.args = ()
            record.exc_info = record.exc_text = record.stack_info = None
        return True
