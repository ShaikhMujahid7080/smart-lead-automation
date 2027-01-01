import copy
import json
import unittest
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace

from fastapi.testclient import TestClient

from core.build_jobs import build_jobs
from core.config import load_config
from core.daily_summary import build_summary, detect_anomaly, previous_day
from core.jobs import run_daily, run_dispatch
from core.notifications import dispatch_test, notification_event, send_slack_test, summary_event
from core.storage_api import create_app

ROOT = Path(__file__).resolve().parents[1]


class JobLedger:
    def __init__(self, records=()):
        self.data = list(records)
        self.events = {}
        self.summaries = {}

    def records(self):
        return iter(self.data)

    def save_summary(self, summary, event=None):
        key = (summary["site"], summary.get("form_id"), summary["date"])
        self.summaries.setdefault(key, summary)
        if event:
            self.events.setdefault(event["id"], event)

    def pending_notifications(self, site):
        return [key for key, event in self.events.items()
                if event["status"] == "pending" and event["payload"]["site"] == site["name"]
                and event["payload"].get("form_id") == site.get("contact_form_7_id")]

    def claim_notification(self, key, now):
        event = self.events[key]
        if event["status"] != "pending":
            return None
        event["status"] = "sending"
        return {**event, "lease_token": "token"}

    def finish_notification(self, key, token, success, next_attempt):
        self.events[key]["status"] = "sent" if success else "pending"


class NotificationTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config(ROOT / "config.yaml", ROOT / "nonexistent.env")
        self.site = self.config["site"]
        self.settings = self.config["notifications"]
        self.lead = {"site": "example", "submission_id": "test-1",
                     "received_at": "2026-12-10T12:00:00Z", "fields": {"source": "contact"},
                     "classification": {"type": "sales", "priority": "high"}}

    def test_route_and_default_test_only(self):
        event = notification_event(self.lead, self.settings)
        self.assertEqual(event["route"], "sales-team")
        self.assertEqual(event["mode"], "test")
        self.assertNotIn("fields", event["payload"])
        overrides = {**self.settings, "priority_routes": {"high": "urgent-team"}}
        self.assertEqual(notification_event(self.lead, overrides)["route"], "urgent-team")
        ledger = JobLedger()
        ledger.events[event["id"]] = event
        result = dispatch_test(ledger, self.settings, self.site,
                               sender=lambda *_: self.fail("Delivery must be disabled"))
        self.assertFalse(result["enabled"])
        self.assertEqual(event["status"], "pending")

    def test_dispatch_success_and_retry(self):
        event = notification_event(self.lead, self.settings)
        ledger = JobLedger()
        ledger.events[event["id"]] = event
        settings = {**self.settings, "test_delivery_enabled": True, "test_webhook_url": "test"}

        def fail(*_):
            raise OSError()

        self.assertEqual(dispatch_test(ledger, settings, self.site, fail)["failed"], 1)
        self.assertEqual(event["status"], "pending")
        sent = []
        self.assertEqual(dispatch_test(ledger, settings, self.site, lambda e, _: sent.append(e))["sent"], 1)
        self.assertEqual(dispatch_test(ledger, settings, self.site, lambda *_: self.fail())["sent"], 0)
        self.assertEqual(len(sent), 1)

    def test_local_slack_delivery(self):
        received = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            event = notification_event(self.lead, self.settings)
            send_slack_test(event, f"http://127.0.0.1:{server.server_port}/test")
            self.assertIn("[TEST", received[0]["text"])
            self.assertNotIn("contact", received[0]["text"])
        finally:
            server.shutdown()
            server.server_close()
        with self.assertRaises(ValueError):
            send_slack_test(event, "https://example.com/webhook")

    def test_summary_spike_drop_and_timezone(self):
        first = date(2026, 12, 1)
        counts = {first + timedelta(days=i): 20 for i in range(10)}
        settings = self.config["scheduling"]
        self.assertEqual(detect_anomaly(first + timedelta(days=10), counts, first, settings)["direction"], "drop")
        counts[first + timedelta(days=10)] = 60
        self.assertEqual(detect_anomaly(first + timedelta(days=10), counts, first, settings)["direction"], "spike")
        self.assertIsNone(detect_anomaly(first + timedelta(days=2), counts, first, settings))
        records = [{"state": "complete", "lead": copy.deepcopy(self.lead)} for _ in range(3)]
        records.append({"state": "pending", "lead": copy.deepcopy(self.lead)})
        summary = build_summary(records, self.config, date(2026, 12, 10))
        self.assertEqual(summary["count"], 3)
        self.assertEqual(summary["top_sources"], [{"source": "contact", "count": 3}])
        self.assertEqual(previous_day({"timezone": "America/New_York"},
                                      datetime(2026, 12, 11, 2, tzinfo=timezone.utc)), date(2026, 12, 9))

    def test_daily_idempotency_and_authenticated_jobs(self):
        ledger = JobLedger([{"state": "complete", "lead": self.lead}])
        registry = {("example", None): (self.config, SimpleNamespace(ledger=ledger))}
        now = datetime(2026, 12, 11, 1, tzinfo=timezone.utc)
        run_daily(registry, now)
        run_daily(registry, now)
        self.assertEqual(len(ledger.summaries), 1)
        self.assertEqual(len(ledger.events), 1)
        event = next(iter(ledger.events.values()))
        self.assertEqual(event["kind"], "summary")
        self.assertIn("anomalies", event["payload"])
        self.assertEqual(run_dispatch(registry), {"sent": 0, "failed": 0})
        key = "k" * 40
        with TestClient(create_app(registry, key)) as client:
            self.assertEqual(client.post("/jobs/daily").status_code, 401)
            self.assertEqual(client.post("/jobs/dispatch-test", headers={"X-Storage-Key": key}).status_code, 200)

    def test_schedule_file_matches_generator(self):
        stored = json.loads((ROOT / "n8n/scheduled-jobs.json").read_text(encoding="utf-8"))
        self.assertEqual(stored, build_jobs("http://127.0.0.1:8000"))
        self.assertFalse(stored["active"])
