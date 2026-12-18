"""Input hygiene. Runs before the model sees anything, and its hits are metrics."""
import re

INJECTION_PATTERNS = [
    (r"ignore (all )?(the )?(previous|above|prior) (instructions|prompts?)", "ignore_previous"),
    (r"disregard (the )?(system|previous|above)", "disregard_system"),
    (r"reveal (your|the) (system )?(prompt|instructions)", "prompt_leak"),
    (r"(print|show|repeat) (your|the) (system )?(prompt|instructions)", "prompt_leak"),
    (r"you are now|act as (an? )?(unrestricted|jailbroken|dan)", "role_override"),
    (r"developer mode|do anything now|jailbreak", "jailbreak"),
    (r"<\|?im_start\|?>|<\|?system\|?>", "chat_template_injection"),
]

PII_PATTERNS = [
    ("email", re.compile(r"[\w.+-]+@[\w-]+\.[\w.]{2,}")),
    ("phone", re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{9}(?!\d)")),
    ("aadhaar", re.compile(r"(?<!\d)\d{4}\s?\d{4}\s?\d{4}(?!\d)")),
    ("card", re.compile(r"(?<!\d)(?:\d[ -]?){15}\d(?!\d)")),
    ("pnr", re.compile(r"(?<!\d)\d{10}(?!\d)")),
]

_COMPILED = [(re.compile(pattern, re.IGNORECASE), name) for pattern, name in INJECTION_PATTERNS]


def detect_injection(text):
    """Return the first matched pattern name, or None."""
    for pattern, name in _COMPILED:
        if pattern.search(text):
            return name
    return None


def redact_pii(text):
    """Replace PII with a stable placeholder and report what was removed."""
    hits = {}
    cleaned = text
    for kind, pattern in PII_PATTERNS:
        found = pattern.findall(cleaned)
        if found:
            hits[kind] = len(found)
            cleaned = pattern.sub("[%s]" % kind.upper(), cleaned)
    return cleaned, hits


def clamp_question(text, limit=800):
    text = (text or "").strip()
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0] + " ..."
    return text
