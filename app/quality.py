"""The judge.

Deliberately deterministic: no second model call, no GPU, no queue. It answers
one question well enough to alert on, which is "how much of this answer is
actually supported by the evidence we handed over?"
"""
import re

WORD = re.compile(r"[a-z0-9]+")
STOP = set(
    "a an the is are was were be been being to of in on for and or if then than that this these those it its "
    "as at by with from we you they he she i not no do does did can could will would should may might have has "
    "had about into over under out up down also very will shall".split())
NUM = re.compile(r"\d[\d.,]*")


def _content_words(text):
    return [w for w in WORD.findall((text or "").lower()) if w not in STOP and len(w) > 2]


def score(answer, contexts):
    """Return (groundedness 0..1, severity, unsupported_terms)."""
    words = _content_words(answer)
    if not words:
        return 0.0, "high", []

    evidence = " ".join(contexts).lower()
    evidence_words = set(_content_words(evidence))

    unsupported = []
    hit = 0
    for word in words:
        if word in evidence_words or word in evidence:
            hit += 1
        else:
            unsupported.append(word)

    groundedness = hit / len(words)

    # Numbers are the cheapest lie to catch: if a figure is not in the evidence,
    # the answer invented it.
    answer_numbers = set(NUM.findall(answer or ""))
    if answer_numbers:
        missing = [n for n in answer_numbers if n not in evidence]
        if missing:
            groundedness -= min(0.25, 0.08 * len(missing))
            unsupported.extend(missing)

    groundedness = max(0.0, min(1.0, groundedness))
    if groundedness >= 0.75:
        severity = "none"
    elif groundedness >= 0.60:
        severity = "low"
    elif groundedness >= 0.40:
        severity = "medium"
    else:
        severity = "high"

    return round(groundedness, 3), severity, unsupported[:12]


def cost_usd(prompt_tokens, completion_tokens, price_in, price_out):
    return round(
        (prompt_tokens / 1_000_000.0) * price_in
        + (completion_tokens / 1_000_000.0) * price_out, 8)
