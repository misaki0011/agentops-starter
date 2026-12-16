"""Tracing setup. The ONLY place that knows which backend receives traces.

Your agent code just uses OpenTelemetry. Moving from Phoenix to Azure is a
config change (TRACE_BACKEND=azure), not a code change.

Optionally TRACE_FILE=<path> also writes every span as one JSON line to a file,
whatever the backend. The dashboard (dashboard/) is built from that file.
"""
import os
import threading

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SpanExporter,
    SpanExportResult,
)

_configured = False


def setup_tracing() -> None:
    global _configured
    if _configured:
        return
    backend = os.getenv("TRACE_BACKEND", "console").lower()
    service = os.getenv("SERVICE_NAME", "agentops-starter")

    if backend == "azure":
        # Sends traces to Application Insights. If that resource is linked to
        # your Foundry project, they appear in Foundry's Tracing view too.
        from azure.monitor.opentelemetry import configure_azure_monitor

        os.environ.setdefault("OTEL_SERVICE_NAME", service)
        configure_azure_monitor(
            connection_string=os.environ["APPLICATIONINSIGHTS_CONNECTION_STRING"]
        )
    else:
        provider = TracerProvider(resource=Resource.create({"service.name": service}))
        if backend == "otlp":
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                OTLPSpanExporter,
            )

            endpoint = os.getenv(
                "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "http://localhost:6006/v1/traces"
            )
            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
        else:
            provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
        trace.set_tracer_provider(provider)

    trace_file = os.getenv("TRACE_FILE")
    if trace_file:
        # Added to whichever provider is active (ours, or Azure Monitor's).
        trace.get_tracer_provider().add_span_processor(
            BatchSpanProcessor(JsonlFileSpanExporter(trace_file)))

    # Auto-create a "chat <model>" span for every OpenAI SDK call
    # (model, tokens, latency, and optionally message content).
    try:
        from opentelemetry.instrumentation.openai_v2 import OpenAIInstrumentor

        OpenAIInstrumentor().instrument()
    except ImportError as e:
        # Don't fail the run, but say so: without it, traces have no "chat" spans or tokens.
        import logging

        logging.getLogger(__name__).warning(
            "OpenAI instrumentation unavailable, model calls won't be traced: %s", e)

    _configured = True


def shutdown_tracing() -> None:
    """Flush spans before the process exits (short scripts lose them otherwise)."""
    provider = trace.get_tracer_provider()
    if hasattr(provider, "force_flush"):
        provider.force_flush()


def capture_content() -> bool:
    return os.getenv("OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT", "false").lower() == "true"


class JsonlFileSpanExporter(SpanExporter):
    """Appends each finished span to a file as one line of JSON."""

    def __init__(self, path: str):
        self._path = path
        self._lock = threading.Lock()

    def export(self, spans) -> SpanExportResult:
        with self._lock, open(self._path, "a", encoding="utf-8") as f:
            for span in spans:
                f.write(span.to_json(indent=None) + "\n")
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        pass
