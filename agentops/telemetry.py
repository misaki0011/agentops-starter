"""Tracing setup. The ONLY place that knows which backend receives traces.

Your agent code just uses OpenTelemetry. Moving from Phoenix to Azure is a
config change (TRACE_BACKEND=azure), not a code change.
"""
import os

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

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

    # Auto-create a "chat <model>" span for every OpenAI SDK call
    # (model, tokens, latency, and optionally message content).
    try:
        from opentelemetry.instrumentation.openai_v2 import OpenAIInstrumentor

        OpenAIInstrumentor().instrument()
    except ImportError:
        pass

    _configured = True


def shutdown_tracing() -> None:
    """Flush spans before the process exits (short scripts lose them otherwise)."""
    provider = trace.get_tracer_provider()
    if hasattr(provider, "force_flush"):
        provider.force_flush()


def capture_content() -> bool:
    return os.getenv("OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT", "false").lower() == "true"
