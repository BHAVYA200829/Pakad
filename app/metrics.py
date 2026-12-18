"""Prometheus instruments. Names are fixed here so the dashboards and the
recording rules can never drift away from the code."""
from prometheus_client import Counter, Gauge, Histogram

LAT_BUCKETS = (0.05, 0.1, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 5.0, 8.0, 13.0, 21.0)
SCORE_BUCKETS = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)

REQUESTS = Counter(
    "llm_requests_total", "Answers produced, by outcome",
    ["provider", "model", "status", "route"])

LATENCY = Histogram(
    "llm_request_duration_seconds", "End to end answer latency",
    ["provider", "model"], buckets=LAT_BUCKETS)

TOKENS = Counter(
    "llm_tokens_total", "Tokens consumed",
    ["provider", "model", "kind"])

COST = Counter(
    "llm_cost_usd_total", "Nominal cost of the request",
    ["provider", "model", "tenant"])

GROUNDEDNESS = Histogram(
    "llm_groundedness_score", "Answer groundedness, 0 to 1",
    ["model"], buckets=SCORE_BUCKETS)

QUALITY_BREACH = Counter(
    "llm_quality_slo_breach_total", "Answers that fell below the groundedness SLO",
    ["model"])

HALLUCINATION = Counter(
    "llm_hallucination_total", "Answers flagged as unsupported",
    ["model", "severity"])

INJECTION = Counter(
    "llm_prompt_injection_total", "Prompt injection attempts seen",
    ["action"])

PII = Counter(
    "llm_pii_redactions_total", "PII spans removed before the model saw them",
    ["kind"])

FALLBACK = Counter(
    "llm_fallback_total", "Requests that had to fall back",
    ["reason"])

ACTIVE = Gauge(
    "llm_active_requests", "Requests currently in flight")

RETRIEVAL = Histogram(
    "llm_retrieval_score", "Best retrieval similarity for the question",
    ["model"], buckets=SCORE_BUCKETS)

JUDGE_MS = Histogram(
    "llm_judge_duration_seconds", "Time spent scoring the answer",
    ["model"], buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25))

JUDGE_ESCALATIONS = Counter(
    "llm_judge_escalations_total", "Flagged answers sent back to the model for a second look",
    ["verdict"])

MODEL_INFO = Gauge(
    "llm_model_version_info", "Active model version, always 1",
    ["model", "version"])

CONTEXT_CHARS = Histogram(
    "llm_context_chars", "Characters of evidence handed to the model",
    ["model"], buckets=(200, 500, 1000, 2000, 4000, 8000, 16000))
