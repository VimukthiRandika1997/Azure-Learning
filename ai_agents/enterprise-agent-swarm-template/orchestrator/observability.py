"""Observability & OpenTelemetry setup for tracing agent swarms across sandboxes."""

import logging
import os
from contextlib import contextmanager
from typing import Any, Dict, Generator

logger = logging.getLogger("orchestrator.observability")

_otel_propagate = None
_tracer = None

try:
    from opentelemetry import propagate as _propagate
    from opentelemetry import trace as _trace
    _otel_propagate = _propagate
    _tracer = _trace.get_tracer("enterprise.agent.orchestrator")
except ImportError:
    pass


def setup_telemetry(connection_string: str = "") -> None:
    """Initialize Azure Monitor OpenTelemetry exporter if connection string is available."""
    conn = connection_string or os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING", "")
    if not conn:
        logger.info("Application Insights connection string not set. Local tracing mode.")
        return

    try:
        from azure.monitor.opentelemetry import configure_azure_monitor
        configure_azure_monitor(connection_string=conn)
        logger.info("Configured Azure Monitor OpenTelemetry exporter.")
    except Exception as ex:
        logger.warning(f"Could not configure Azure Monitor OpenTelemetry: {ex}")


@contextmanager
def trace_span(name: str, **attributes: Any) -> Generator[Any, None, None]:
    """Start an OpenTelemetry span, or yield None if tracing is unconfigured."""
    if _tracer is None:
        yield None
        return

    with _tracer.start_as_current_span(name) as span:
        for k, v in attributes.items():
            if v is not None:
                span.set_attribute(k, str(v))
        yield span


def inject_traceparent() -> Dict[str, str]:
    """Capture current W3C trace-context to pass to child sandboxes."""
    if _otel_propagate is None:
        return {}
    carrier: Dict[str, str] = {}
    _otel_propagate.inject(carrier)
    env: Dict[str, str] = {}
    if carrier.get("traceparent"):
        env["TRACEPARENT"] = carrier["traceparent"]
    if carrier.get("tracestate"):
        env["TRACESTATE"] = carrier["tracestate"]
    return env
