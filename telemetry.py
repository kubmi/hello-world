"""OpenTelemetry setup for the coffee-shop demo.

Call setup_telemetry() once, before the Flask app starts handling traffic.
The Splunk ingest token is read from the environment only. It is never
returned, logged, or sent to the browser.
"""

from __future__ import annotations

import atexit
import logging
import os
import re
from typing import Any

from dotenv import load_dotenv
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
    SpanExporter,
)

if os.environ.get("OTEL_TEST") != "1":
    load_dotenv()

log = logging.getLogger("telemetry")

SERVICE_NAME_DEFAULT = "coffee-shop"
REALM_RE = re.compile(r"^[a-z]{2,4}[0-9]$")

_STATUS: dict[str, Any] = {
    "service_name": SERVICE_NAME_DEFAULT,
    "mode": "console",
    "realm": None,
    "token_configured": False,
    "traces_endpoint": None,
    "ready": False,
}


def status() -> dict[str, Any]:
    """Public telemetry status. Safe to show in the UI."""
    return dict(_STATUS)


def get_tracer():
    return trace.get_tracer("coffee-shop")


def _service_name() -> str:
    name = os.environ.get("OTEL_SERVICE_NAME", SERVICE_NAME_DEFAULT).strip()
    return name or SERVICE_NAME_DEFAULT


def _realm() -> str | None:
    raw = os.environ.get("SPLUNK_REALM", "").strip().lower()
    if not raw:
        return None
    if not REALM_RE.fullmatch(raw):
        log.warning("SPLUNK_REALM is not a valid realm name (example: eu0, us1).")
        return None
    return raw


def _ingest_host(realm: str) -> str:
    override = os.environ.get("SPLUNK_INGEST_HOST", "").strip()
    if override:
        return override.removeprefix("https://").removeprefix("http://").rstrip("/")
    return f"ingest.{realm}.signalfx.com"


def _resource(service_name: str) -> Resource:
    attrs = {
        "service.name": service_name,
        "deployment.environment": "demo",
        "service.version": "0.1.0",
    }
    extra = os.environ.get("OTEL_RESOURCE_ATTRIBUTES", "").strip()
    if extra:
        for part in extra.split(","):
            if "=" not in part:
                continue
            key, value = part.split("=", 1)
            key = key.strip()
            value = value.strip()
            if key and value:
                attrs[key] = value
    return Resource.create(attrs)


def _otlp_span_exporter(endpoint: str, token: str) -> SpanExporter:
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

    return OTLPSpanExporter(
        endpoint=endpoint,
        headers={"X-SF-Token": token},
        timeout=10,
    )


def setup_telemetry(*, test_exporter: SpanExporter | None = None) -> dict[str, Any]:
    """Configure tracing once. Safe to call again; later calls are ignored."""
    if _STATUS["ready"]:
        return status()

    service_name = _service_name()
    realm = _realm()
    token = os.environ.get("SPLUNK_ACCESS_TOKEN", "").strip()
    test_mode = test_exporter is not None or os.environ.get("OTEL_TEST") == "1"

    provider = TracerProvider(resource=_resource(service_name))

    if test_mode:
        exporter = test_exporter or ConsoleSpanExporter()
        provider.add_span_processor(SimpleSpanProcessor(exporter))
        mode = "test"
        traces_endpoint = None
    elif token and realm:
        traces_endpoint = f"https://{_ingest_host(realm)}/v2/trace/otlp"
        provider.add_span_processor(
            BatchSpanProcessor(_otlp_span_exporter(traces_endpoint, token))
        )
        mode = "splunk"
    else:
        provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
        mode = "console"
        traces_endpoint = None

    trace.set_tracer_provider(provider)
    atexit.register(provider.shutdown)

    _STATUS.update(
        {
            "service_name": service_name,
            "mode": mode,
            "realm": realm,
            "token_configured": bool(token),
            "traces_endpoint": traces_endpoint,
            "ready": True,
        }
    )
    return status()
