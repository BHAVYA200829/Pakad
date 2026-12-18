"""Tracing setup. One provider, OTLP over HTTP straight into Tempo."""
import logging

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from app.config import settings

log = logging.getLogger("pakad.telemetry")


def setup_tracing():
    resource = Resource.create({
        "service.name": settings.SERVICE,
        "service.version": "1.0.0",
        "deployment.environment": settings.ENV,
        "service.namespace": "pakad",
    })
    provider = TracerProvider(resource=resource)

    endpoint = settings.OTLP_ENDPOINT.rstrip("/")
    if not endpoint.endswith("/v1/traces"):
        endpoint = endpoint + "/v1/traces"

    try:
        exporter = OTLPSpanExporter(endpoint=endpoint, timeout=5)
        provider.add_span_processor(BatchSpanProcessor(
            exporter, max_queue_size=2048, schedule_delay_millis=2000))
        log.info("otlp exporter attached", extra={"endpoint": endpoint})
    except Exception as exc:  # noqa: BLE001
        log.warning("tracing disabled: %s", exc)

    trace.set_tracer_provider(provider)
    return provider


tracer = trace.get_tracer("pakad.llm")


def current_trace_id():
    ctx = trace.get_current_span().get_span_context()
    if ctx and ctx.trace_id:
        return format(ctx.trace_id, "032x")
    return ""
