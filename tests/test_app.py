import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ["OTEL_TEST"] = "1"
os.environ.pop("SPLUNK_ACCESS_TOKEN", None)
os.environ.pop("SPLUNK_REALM", None)
os.environ["OTEL_SERVICE_NAME"] = "coffee-shop-test"

from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter  # noqa: E402

import telemetry  # noqa: E402

EXPORTER = InMemorySpanExporter()
telemetry.setup_telemetry(test_exporter=EXPORTER)

import app as shop  # noqa: E402


class CoffeeShopTests(unittest.TestCase):
    def setUp(self):
        EXPORTER.clear()
        shop._hits.clear()
        self.client = shop.app.test_client()

    def test_home_page(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Coffee shop", response.data)
        self.assertIn(b"Latte", response.data)
        self.assertNotIn(b"SPLUNK_ACCESS_TOKEN", response.data)

    def test_status_never_includes_token(self):
        response = self.client.get("/api/status")
        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("token", payload)
        self.assertNotIn("SPLUNK_ACCESS_TOKEN", str(payload))
        self.assertIn(payload["mode"], ("test", "console", "splunk"))

    def test_order_success_returns_trace_id(self):
        response = self.client.post("/api/order", json={"drink": "latte"})
        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(len(payload["trace_id"]), 32)
        spans = EXPORTER.get_finished_spans()
        names = {span.name for span in spans}
        self.assertTrue({"validate-order", "check-inventory", "charge-payment"} <= names)

    def test_unknown_drink_rejected(self):
        response = self.client.post("/api/order", json={"drink": "not-a-drink"})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.get_json()["ok"])

    def test_order_rejects_oversized_body(self):
        response = self.client.post(
            "/api/order",
            data=b"{" + (b"x" * 20_000) + b"}",
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 413)

    def test_simulated_failure_has_error_span(self):
        response = self.client.post("/api/fail", json={})
        payload = response.get_json()
        self.assertEqual(response.status_code, 502)
        self.assertFalse(payload["ok"])
        self.assertEqual(len(payload["trace_id"]), 32)
        error_spans = [
            span
            for span in EXPORTER.get_finished_spans()
            if span.status.status_code.name == "ERROR" or span.events
        ]
        self.assertTrue(error_spans)

    def test_rate_limit(self):
        shop._RATE_MAX = 3
        try:
            codes = []
            for _ in range(4):
                codes.append(self.client.post("/api/order", json={"drink": "tea"}).status_code)
            self.assertIn(429, codes)
        finally:
            shop._RATE_MAX = 30


if __name__ == "__main__":
    unittest.main()
