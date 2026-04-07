import logging
import os

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.botocore import BotocoreInstrumentor
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

logger = logging.getLogger(__name__)


def setup_tracing(app=None, service_name="ioss-backend"):
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if not endpoint:
        logger.info(f"OTEL_EXPORTER_OTLP_ENDPOINT not set, tracing disabled for {service_name}.")
        return

    # Check if tracing is already configured
    if isinstance(trace.get_tracer_provider(), TracerProvider):
        return

    resource = Resource.create(attributes={"service.name": service_name})

    provider = TracerProvider(resource=resource)
    trace.set_tracer_provider(provider)

    # Note: OTLPSpanExporter reads from OTEL_EXPORTER_OTLP_ENDPOINT env variable directly if we don't pass it,
    # but we pass it explicitly here for clarity.
    exporter = OTLPSpanExporter(endpoint=endpoint)
    span_processor = BatchSpanProcessor(exporter)
    provider.add_span_processor(span_processor)

    # Instrument standard libraries
    if not BotocoreInstrumentor().is_instrumented_by_opentelemetry:
        BotocoreInstrumentor().instrument()
    if not HTTPXClientInstrumentor().is_instrumented_by_opentelemetry:
        HTTPXClientInstrumentor().instrument()

    # Instrument FastAPI app
    if app and getattr(app, "_is_instrumented_by_opentelemetry", False) is False:
        FastAPIInstrumentor.instrument_app(app)
        app._is_instrumented_by_opentelemetry = True

    logger.info(f"Tracing enabled for {service_name} exporting to {endpoint}")
