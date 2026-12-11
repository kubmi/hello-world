"""Tiny Flask shop used to send OpenTelemetry traces to Splunk Observability Cloud."""

from __future__ import annotations

import logging
import time
from collections import defaultdict, deque
from threading import Lock

from flask import Flask, jsonify, render_template, request
from opentelemetry import trace
from opentelemetry.instrumentation.flask import FlaskInstrumentor
from opentelemetry.trace import Status, StatusCode
from werkzeug.exceptions import HTTPException

from telemetry import get_tracer, setup_telemetry, status as telemetry_status

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("coffee-shop")

setup_telemetry()
tracer = get_tracer()

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024
FlaskInstrumentor().instrument_app(app, excluded_urls="^/static/.*")

MENU = {
    "espresso": {"id": "espresso", "name": "Espresso", "price_cents": 250},
    "latte": {"id": "latte", "name": "Latte", "price_cents": 420},
    "tea": {"id": "tea", "name": "Tea", "price_cents": 280},
}

_RATE_WINDOW_SEC = 60
_RATE_MAX = 30
_hits: dict[str, deque[float]] = defaultdict(deque)
_hits_lock = Lock()


@app.after_request
def _security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "img-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'"
    )
    return response


def _client_ip() -> str:
    return request.remote_addr or "unknown"


def _rate_limited() -> bool:
    now = time.monotonic()
    ip = _client_ip()
    with _hits_lock:
        bucket = _hits[ip]
        while bucket and now - bucket[0] > _RATE_WINDOW_SEC:
            bucket.popleft()
        if len(bucket) >= _RATE_MAX:
            return True
        bucket.append(now)
    return False


def _current_trace_id() -> str | None:
    span = trace.get_current_span()
    context = span.get_span_context()
    if not context or not context.is_valid:
        return None
    return f"{context.trace_id:032x}"


@app.get("/")
def home():
    return render_template("index.html", menu=list(MENU.values()), status=telemetry_status())


@app.get("/api/status")
def api_status():
    return jsonify(telemetry_status())


@app.post("/api/order")
def api_order():
    if _rate_limited():
        return jsonify({"ok": False, "error": "Too many requests, wait a minute."}), 429

    payload = request.get_json(silent=True) or {}
    drink_id = payload.get("drink") if isinstance(payload.get("drink"), str) else ""
    drink_id = drink_id.strip().lower()
    drink = MENU.get(drink_id)
    if drink is None:
        return jsonify({"ok": False, "error": "Unknown drink. Choose espresso, latte, or tea."}), 400

    span = trace.get_current_span()
    span.set_attribute("app.drink", drink["id"])
    span.set_attribute("app.price_cents", drink["price_cents"])

    with tracer.start_as_current_span("validate-order") as child:
        child.set_attribute("app.drink", drink["id"])
        time.sleep(0.04)

    with tracer.start_as_current_span("check-inventory") as child:
        child.set_attribute("app.inventory.item", drink["id"])
        child.set_attribute("app.inventory.in_stock", True)
        time.sleep(0.08)

    with tracer.start_as_current_span("charge-payment") as child:
        child.set_attribute("app.payment.amount_cents", drink["price_cents"])
        child.set_attribute("app.payment.result", "approved")
        time.sleep(0.06)

    return jsonify(
        {
            "ok": True,
            "message": f"Order placed: {drink['name']}.",
            "drink": drink["name"],
            "price_cents": drink["price_cents"],
            "trace_id": _current_trace_id(),
        }
    )


@app.post("/api/fail")
def api_fail():
    if _rate_limited():
        return jsonify({"ok": False, "error": "Too many requests, wait a minute."}), 429

    span = trace.get_current_span()
    try:
        with tracer.start_as_current_span("charge-payment") as child:
            child.set_attribute("app.payment.result", "declined")
            time.sleep(0.05)
            raise RuntimeError("Payment declined: card issuer timeout")
    except RuntimeError as exc:
        span.record_exception(exc)
        span.set_status(Status(StatusCode.ERROR, str(exc)))
        log.info("Simulated payment failure (trace_id=%s)", _current_trace_id())
        return jsonify(
            {
                "ok": False,
                "error": "Payment declined (this is the demo error button).",
                "trace_id": _current_trace_id(),
            }
        ), 502


@app.errorhandler(Exception)
def _unhandled(exc: Exception):
    if isinstance(exc, HTTPException):
        return exc
    log.exception("Unhandled error")
    return jsonify({"ok": False, "error": "Something went wrong.", "trace_id": _current_trace_id()}), 500


if __name__ == "__main__":
    info = telemetry_status()
    log.info(
        "Starting coffee-shop service=%s mode=%s realm=%s",
        info["service_name"],
        info["mode"],
        info["realm"] or "-",
    )
    app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False)
