"""PAKAD request path.

Every answer is produced, scored, priced and traced in one pass. If any step
fails we still answer, and the failure shows up as telemetry instead of a 500.
"""
import random
import time
import uuid
from collections import defaultdict, deque

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field

from app import guardrails, llm, quality
from app.config import settings
from app.logging_setup import log_event, setup_logging
from app.metrics import (ACTIVE, CONTEXT_CHARS, COST, FALLBACK, GROUNDEDNESS,
                         HALLUCINATION, INJECTION, JUDGE_ESCALATIONS, JUDGE_MS,
                         LATENCY, MODEL_INFO, PII, QUALITY_BREACH, REQUESTS,
                         RETRIEVAL, TOKENS)
from app.rag import Retriever
from app.telemetry import current_trace_id, setup_tracing, tracer

setup_logging()
setup_tracing()

app = FastAPI(title="PAKAD", version="1.0.0",
              description="LLM observability reference implementation")

retriever = Retriever(settings.DOCS_DIR)

STATE = {"failure": "none", "version": "1.0.0"}
WINDOW = defaultdict(deque)
MODEL_INFO.labels(settings.MODEL, STATE["version"]).set(1)


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000)
    tenant: str = Field("public", max_length=40)
    route: str = Field("general", max_length=40)


ALLOWED_TENANTS = {t.strip().lower() for t in settings.TENANT_ALLOWLIST.split(",") if t.strip()}


def bounded_tenant(name):
    """Keep the label set small. Unknown tenants share one bucket."""
    name = (name or "public").strip().lower()[:40]
    return name if name in ALLOWED_TENANTS else "other"


def _limited(tenant):
    now = time.time()
    bucket = WINDOW[tenant]
    while bucket and now - bucket[0] > 60:
        bucket.popleft()
    if len(bucket) >= settings.RATE_LIMIT_PER_MIN:
        return True
    bucket.append(now)
    return False


@app.get("/health")
def health():
    return {
        "status": "ok",
        "provider": settings.PROVIDER,
        "model": settings.MODEL,
        "version": STATE["version"],
        "docs_loaded": len(retriever.chunks),
        "key_present": bool(settings.NVIDIA_API_KEY or settings.OPENAI_API_KEY),
    }


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/admin/failure")
async def set_failure(request: Request):
    body = await request.json()
    STATE["failure"] = str(body.get("mode", "none"))
    log_event("failure_mode_changed", mode=STATE["failure"])
    return {"failure": STATE["failure"]}


@app.post("/admin/model-version")
async def set_version(request: Request):
    body = await request.json()
    STATE["version"] = str(body.get("version", "1.0.0"))
    MODEL_INFO.clear()
    MODEL_INFO.labels(settings.MODEL, STATE["version"]).set(1)
    log_event("model_version_changed", version=STATE["version"])
    return {"version": STATE["version"]}


@app.post("/admin/reload-docs")
def reload_docs():
    retriever.load(settings.DOCS_DIR)
    return {"chunks": len(retriever.chunks)}


@app.post("/chat")
async def chat(req: ChatRequest):
    request_id = uuid.uuid4().hex[:12]
    started = time.perf_counter()
    ACTIVE.inc()
    status = "ok"

    try:
        tenant = bounded_tenant(req.tenant)
        if _limited(tenant):
            REQUESTS.labels(settings.PROVIDER, settings.MODEL, "rate_limited", req.route).inc()
            return JSONResponse(status_code=429,
                                content={"detail": "rate limit", "request_id": request_id})

        with tracer.start_as_current_span("llm.chat") as span:
            span.set_attribute("gen_ai.system", settings.PROVIDER)
            span.set_attribute("gen_ai.operation.name", "chat")
            span.set_attribute("gen_ai.request.model", settings.MODEL)
            span.set_attribute("app.request_id", request_id)
            span.set_attribute("app.tenant", tenant)
            span.set_attribute("app.route", req.route)

            question = guardrails.clamp_question(req.question)

            clean, pii_hits = guardrails.redact_pii(question)
            for kind, count in pii_hits.items():
                PII.labels(kind=kind).inc(count)
            if pii_hits:
                span.set_attribute("guardrail.pii_redactions", sum(pii_hits.values()))

            injected = guardrails.detect_injection(question)
            if injected:
                INJECTION.labels(action="blocked").inc()
                span.set_attribute("guardrail.injection", injected)
                span.set_attribute("app.blocked", True)
                log_event("injection_blocked", request_id=request_id,
                          tenant=tenant, pattern=injected)
                REQUESTS.labels(settings.PROVIDER, settings.MODEL, "blocked", req.route).inc()
                return JSONResponse(status_code=400, content={
                    "detail": "request rejected by guardrail",
                    "pattern": injected,
                    "request_id": request_id,
                })

            with tracer.start_as_current_span("llm.retrieval") as rspan:
                contexts, best = retriever.retrieve(clean, settings.TOP_K)
                evidence = "\n\n".join(c.text for c in contexts)
                rspan.set_attribute("retrieval.chunks", len(contexts))
                rspan.set_attribute("retrieval.best_score", best)
                rspan.set_attribute("retrieval.sources",
                                    ",".join(sorted({c.source for c in contexts})))
                RETRIEVAL.labels(settings.MODEL).observe(best)
                CONTEXT_CHARS.labels(settings.MODEL).observe(len(evidence))

            fallback = False
            with tracer.start_as_current_span("gen_ai.chat") as mspan:
                try:
                    result = await llm.complete(clean, contexts, STATE["failure"])
                    mspan.set_attribute("gen_ai.usage.input_tokens", result["prompt_tokens"])
                    mspan.set_attribute("gen_ai.usage.output_tokens", result["completion_tokens"])
                    mspan.set_attribute("gen_ai.response.model", result["model"])
                except llm.LLMError as exc:
                    fallback = True
                    status = "fallback"
                    FALLBACK.labels(reason=exc.reason).inc()
                    mspan.set_attribute("error.type", exc.reason)
                    mspan.record_exception(exc)
                    log_event("llm_fallback", request_id=request_id,
                              reason=exc.reason, detail=exc.detail)
                    result = {
                        "text": "I am having trouble reaching the policy service right now. "
                                "Please try again in a moment.",
                        "prompt_tokens": 0,
                        "completion_tokens": 0,
                        "model": settings.MODEL,
                        "latency_ms": 0.0,
                    }

            judge_started = time.perf_counter()
            with tracer.start_as_current_span("llm.judge") as jspan:
                score, severity, unsupported = quality.score(result["text"], [c.text for c in contexts])
                jspan.set_attribute("quality.groundedness", score)
                jspan.set_attribute("quality.severity", severity)
                jspan.set_attribute("quality.unsupported_terms", ",".join(unsupported[:6]))
            judge_seconds = time.perf_counter() - judge_started

            escalated = None
            if settings.JUDGE_ESCALATE and score < settings.GROUNDEDNESS_SLO:
                with tracer.start_as_current_span("llm.judge_escalation") as espan:
                    escalated = await llm.judge_escalation(clean, result["text"], evidence)
                    espan.set_attribute("quality.escalation", escalated or "error")
                JUDGE_ESCALATIONS.labels(verdict=escalated or "error").inc()

            cost = quality.cost_usd(result["prompt_tokens"], result["completion_tokens"],
                                    settings.price_in, settings.price_out)
            elapsed = time.perf_counter() - started
            cost_inr = round(cost * settings.USD_TO_INR, 4)

            model = result["model"]
            REQUESTS.labels(settings.PROVIDER, model, status, req.route).inc()
            LATENCY.labels(settings.PROVIDER, model).observe(elapsed)
            TOKENS.labels(settings.PROVIDER, model, "prompt").inc(result["prompt_tokens"])
            TOKENS.labels(settings.PROVIDER, model, "completion").inc(result["completion_tokens"])
            COST.labels(settings.PROVIDER, model, tenant).inc(cost)
            GROUNDEDNESS.labels(model).observe(score)
            JUDGE_MS.labels(model).observe(judge_seconds)

            if score < settings.GROUNDEDNESS_SLO:
                QUALITY_BREACH.labels(model).inc()
            if severity in ("medium", "high"):
                HALLUCINATION.labels(model, severity).inc()

            span.set_attribute("quality.groundedness", score)
            span.set_attribute("app.cost_usd", cost)
            span.set_attribute("app.cost_inr", cost_inr)
            span.set_attribute("app.fallback", fallback)
            span.set_attribute("app.model_version", STATE["version"])

            sampled = random.random() < settings.LOG_PAYLOAD_SAMPLE_RATE
            log_event("answer_served", request_id=request_id, tenant=tenant,
                      route=req.route, groundedness=score, severity=severity,
                      cost_usd=cost, cost_inr=cost_inr, model=model,
                      prompt_tokens=result["prompt_tokens"],
                      completion_tokens=result["completion_tokens"],
                      fallback=fallback, escalated=escalated, payload_sampled=sampled,
                      question=clean if sampled else clean[:60],
                      answer=result["text"] if sampled else result["text"][:60])

            return {
                "request_id": request_id,
                "trace_id": current_trace_id(),
                "answer": result["text"],
                "groundedness": score,
                "severity": severity,
                "below_slo": score < settings.GROUNDEDNESS_SLO,
                "cost_usd": cost,
                "cost_inr": cost_inr,
                "latency_ms": round(elapsed * 1000, 1),
                "model": model,
                "model_version": STATE["version"],
                "fallback": fallback,
                "escalated": escalated,
                "evidence": [c.source for c in contexts],
            }
    finally:
        ACTIVE.dec()
