"""Model providers.

`nvidia` speaks the OpenAI chat-completions dialect against NVIDIA NIM, so the
same code path works for OpenAI and for a local Ollama server. `mock` keeps the
demo alive with no key and no network at all.
"""
import asyncio
import hashlib
import re
import time

import httpx

from app.config import settings
from app.quality import _content_words as _terms

SYSTEM = (
    "You are a railway helpdesk assistant. Answer only from the EVIDENCE block. "
    "If the evidence does not contain the answer, say that you do not have it. "
    "Keep the reply under four sentences and never invent a number, a date or a fee."
)


class LLMError(Exception):
    def __init__(self, reason, detail=""):
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


def build_prompt(question, contexts):
    evidence = "\n\n".join(
        "[%d] %s" % (i + 1, chunk.text) for i, chunk in enumerate(contexts))
    prompt = (
        "EVIDENCE:\n%s\n\nQUESTION: %s\n\nANSWER:" % (evidence or "(none)", question))
    return prompt


def _estimate_tokens(text):
    return max(1, len(text or "") // 4)


def _price(provider):
    if provider == "ollama":
        return 0.0, 0.0
    return settings.PRICE_IN_PER_1M, settings.PRICE_OUT_PER_1M


async def complete(question, contexts, failure_mode="none"):
    provider = settings.PROVIDER
    prompt = build_prompt(question, contexts)
    started = time.perf_counter()

    if failure_mode == "timeout":
        await asyncio.sleep(0.25)
        raise LLMError("timeout", "injected timeout")
    if failure_mode == "rate_limit":
        await asyncio.sleep(0.1)
        raise LLMError("rate_limit", "injected 429")

    if provider == "mock":
        result = await _mock(question, contexts, prompt)
    elif provider == "ollama":
        result = await _ollama(prompt)
    elif provider in ("nvidia", "openai"):
        result = await _openai_compatible(prompt, provider)
    else:
        raise LLMError("bad_provider", provider)

    result["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
    result["provider"] = provider
    return result


async def _openai_compatible(prompt, provider):
    if provider == "nvidia":
        base, key = settings.NVIDIA_BASE_URL, settings.NVIDIA_API_KEY
    else:
        base, key = settings.OPENAI_BASE_URL, settings.OPENAI_API_KEY

    if not key:
        raise LLMError("no_api_key", "%s key missing" % provider)

    url = base.rstrip("/") + "/chat/completions"
    body = {
        "model": settings.MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": prompt},
        ],
        "temperature": settings.TEMPERATURE,
        "max_tokens": settings.MAX_TOKENS,
        "stream": False,
    }
    headers = {"Authorization": "Bearer %s" % key, "Accept": "application/json"}

    try:
        async with httpx.AsyncClient(timeout=settings.TIMEOUT_S) as client:
            response = await client.post(url, json=body, headers=headers)
    except httpx.TimeoutException:
        raise LLMError("timeout", "provider timed out")
    except httpx.HTTPError as exc:
        raise LLMError("network", str(exc))

    if response.status_code in (401, 403):
        raise LLMError("auth", "status %s" % response.status_code)
    if response.status_code == 429:
        raise LLMError("rate_limit", "status 429")
    if response.status_code >= 400:
        raise LLMError("provider_error", "status %s" % response.status_code)

    payload = response.json()
    choice = (payload.get("choices") or [{}])[0]
    text = (choice.get("message") or {}).get("content", "") or ""
    usage = payload.get("usage") or {}
    return {
        "text": text.strip(),
        "prompt_tokens": usage.get("prompt_tokens") or _estimate_tokens(prompt),
        "completion_tokens": usage.get("completion_tokens") or _estimate_tokens(text),
        "model": payload.get("model") or settings.MODEL,
    }


async def _ollama(prompt):
    url = settings.OLLAMA_BASE_URL.rstrip("/") + "/api/chat"
    body = {
        "model": settings.MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": prompt},
        ],
        "stream": False,
        "options": {"temperature": settings.TEMPERATURE,
                    "num_predict": settings.MAX_TOKENS},
    }
    try:
        async with httpx.AsyncClient(timeout=settings.TIMEOUT_S) as client:
            response = await client.post(url, json=body)
    except httpx.TimeoutException:
        raise LLMError("timeout", "ollama timed out")
    except httpx.HTTPError as exc:
        raise LLMError("network", str(exc))

    if response.status_code >= 400:
        raise LLMError("provider_error", "status %s" % response.status_code)

    payload = response.json()
    text = ((payload.get("message") or {}).get("content") or "").strip()
    return {
        "text": text,
        "prompt_tokens": payload.get("prompt_eval_count") or _estimate_tokens(prompt),
        "completion_tokens": payload.get("eval_count") or _estimate_tokens(text),
        "model": payload.get("model") or settings.MODEL,
    }


def _best_sentences(question, contexts, limit=2):
    """Pick the sentences that actually answer the question, across all evidence."""
    wanted = set(_terms(question))
    scored = []
    for chunk in contexts:
        for sentence in re.split(r"(?<=[.!?])\s+", chunk.text):
            sentence = sentence.strip()
            if len(sentence) < 40:
                continue
            words = set(_terms(sentence))
            if not words:
                continue
            overlap = len(wanted & words) / max(len(wanted), 1)
            scored.append((overlap, sentence))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    picked = []
    for _, sentence in scored:
        if sentence not in picked:
            picked.append(sentence)
        if len(picked) == limit:
            break
    return picked


async def _mock(question, contexts, prompt):
    """Deterministic stand in. Honest about being a stand in."""
    await asyncio.sleep(0.04)
    seed = int(hashlib.sha256(question.encode()).hexdigest()[:8], 16)

    if not contexts:
        text = "I could not find this in the policy documents I have, so I will not guess."
    else:
        picked = _best_sentences(question, contexts)
        text = " ".join(picked).strip() or contexts[0].text.strip()

    # One in seven mock answers gets a fabricated figure, so the quality panel
    # has something real to catch during a demo.
    if seed % 7 == 0:
        text += " The fee for this is 245 rupees and it takes 11 working days."

    return {
        "text": text,
        "prompt_tokens": _estimate_tokens(prompt),
        "completion_tokens": _estimate_tokens(text),
        "model": "mock-llama",
    }


JUDGE_SYSTEM = (
    "You are checking another assistant's answer. Reply with one word only: YES if the "
    "answer is supported by the evidence, NO if it adds facts the evidence does not contain."
)


async def judge_escalation(question, answer, evidence):
    """Second look, only for answers the deterministic judge already flagged."""
    provider = settings.PROVIDER
    prompt = (
        "EVIDENCE:\n%s\n\nQUESTION: %s\n\nANSWER: %s\n\nSUPPORTED?"
        % (evidence[:4000], question, answer[:1500]))

    if provider == "mock":
        return "no"

    try:
        if provider == "ollama":
            raw = await _ollama_plain(prompt)
        elif provider in ("nvidia", "openai"):
            raw = await _openai_plain(prompt)
        else:
            return "error"
    except LLMError:
        return "error"

    text = (raw or "").strip().upper()
    if text.startswith("YES"):
        return "yes"
    if text.startswith("NO"):
        return "no"
    return "unclear"


async def _openai_plain(prompt):
    if settings.PROVIDER == "nvidia":
        base, key = settings.NVIDIA_BASE_URL, settings.NVIDIA_API_KEY
    else:
        base, key = settings.OPENAI_BASE_URL, settings.OPENAI_API_KEY
    if not key:
        raise LLMError("no_api_key", "missing")

    body = {
        "model": settings.MODEL,
        "messages": [{"role": "system", "content": JUDGE_SYSTEM},
                     {"role": "user", "content": prompt}],
        "temperature": 0.0,
        "max_tokens": 4,
        "stream": False,
    }
    async with httpx.AsyncClient(timeout=settings.TIMEOUT_S) as client:
        response = await client.post(base.rstrip("/") + "/chat/completions", json=body,
                                     headers={"Authorization": "Bearer %s" % key})
    if response.status_code >= 400:
        raise LLMError("provider_error", str(response.status_code))
    payload = response.json()
    return ((payload.get("choices") or [{}])[0].get("message") or {}).get("content", "")


async def _ollama_plain(prompt):
    body = {"model": settings.MODEL, "stream": False,
            "messages": [{"role": "system", "content": JUDGE_SYSTEM},
                         {"role": "user", "content": prompt}],
            "options": {"temperature": 0.0, "num_predict": 4}}
    async with httpx.AsyncClient(timeout=settings.TIMEOUT_S) as client:
        response = await client.post(settings.OLLAMA_BASE_URL.rstrip("/") + "/api/chat", json=body)
    if response.status_code >= 400:
        raise LLMError("provider_error", str(response.status_code))
    return ((response.json().get("message") or {}).get("content") or "")
