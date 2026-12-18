import os


def _f(key, default):
    try:
        return float(os.getenv(key, default))
    except (TypeError, ValueError):
        return float(default)


class Settings:
    """Everything is env driven so the same image runs on a laptop or a cluster."""

    ENV = os.getenv("APP_ENV", "dev")
    SERVICE = os.getenv("OTEL_SERVICE_NAME", "pakad-llm")

    # ---- model provider -------------------------------------------------
    PROVIDER = os.getenv("LLM_PROVIDER", "nvidia").lower()
    MODEL = os.getenv("LLM_MODEL", "meta/llama-3.1-8b-instruct")

    NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY", "")
    NVIDIA_BASE_URL = os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1")

    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
    OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")

    OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://ollama:11434")

    TIMEOUT_S = _f("LLM_TIMEOUT_S", 30)
    MAX_TOKENS = int(os.getenv("MAX_TOKENS", "400"))
    TEMPERATURE = _f("TEMPERATURE", 0.2)

    # ---- telemetry ------------------------------------------------------
    OTLP_ENDPOINT = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://tempo:4318")
    LOG_FILE = os.getenv("LOG_FILE", "/var/log/app/app.jsonl")

    # ---- product knobs --------------------------------------------------
    DOCS_DIR = os.getenv("DOCS_DIR", "/app/docs")
    TOP_K = int(os.getenv("TOP_K", "3"))

    GROUNDEDNESS_SLO = _f("GROUNDEDNESS_SLO", 0.60)
    COST_SLO_USD = _f("COST_SLO_USD", 0.004)  # about 0.35 rupees at 88/USD
    LATENCY_SLO_MS = _f("LATENCY_SLO_MS", 2500)

    # Nominal price table. NVIDIA credits are free, but the cost panel needs
    # a number to show, so these are configurable placeholders, not a quote.
    PRICE_IN_PER_1M = _f("PRICE_IN_PER_1M", 1.5)
    PRICE_OUT_PER_1M = _f("PRICE_OUT_PER_1M", 6.0)
    USD_TO_INR = _f("USD_TO_INR", 88.0)

    RATE_LIMIT_PER_MIN = int(os.getenv("RATE_LIMIT_PER_MIN", "240"))

    # Bounded label set. Anything outside the list collapses into "other" so a
    # client cannot explode Prometheus cardinality by inventing tenant names.
    TENANT_ALLOWLIST = os.getenv("TENANT_ALLOWLIST", "web,app,kiosk,public,red-team")

    # Full question and answer are stored for a sample of requests only.
    LOG_PAYLOAD_SAMPLE_RATE = _f("LOG_PAYLOAD_SAMPLE_RATE", 0.1)

    # Second look at flagged answers only. Off by default so the demo costs nothing.
    JUDGE_ESCALATE = os.getenv("JUDGE_ESCALATE", "false").lower() == "true"

    @property
    def price_in(self):
        return self.PRICE_IN_PER_1M

    @property
    def price_out(self):
        return self.PRICE_OUT_PER_1M


settings = Settings()
