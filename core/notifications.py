"""Test-only notification routing and Slack delivery."""

import json
import urllib.request
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from .storage import digest


def notification_event(lead, settings):
    classification = lead["classification"]
    route = settings.get("priority_routes", {}).get(classification["priority"])
    route = route or settings["routes"].get(classification["type"]) or settings["routes"].get("default")
    if not route:
        raise ValueError("No notification route for classification")
    identity = ["lead", lead["site"], lead.get("form_id"), lead["submission_id"]]
    return {
        "id": digest(identity), "kind": "lead", "route": route, "mode": "test",
        "payload": {"site": lead["site"], "form_id": lead.get("form_id"),
                    "submission_id": lead["submission_id"], **classification},
        "status": "pending", "attempts": 0,
    }


def summary_event(summary, settings):
    return {
        "id": digest(["summary", summary["site"], summary.get("form_id"), summary["date"]]),
        "kind": "summary", "route": settings["summary_route"], "mode": "test",
        "payload": summary, "status": "pending", "attempts": 0,
    }


def slack_message(event):
    # Only IDs, labels and aggregate counts are sent. Never include form text.
    payload = event["payload"]
    if event["kind"] == "lead":
        text = (f"Lead {payload['submission_id']} | site {payload['site']} | "
                f"type {payload['type']} | priority {payload['priority']}")
    else:
        anomalies = ", ".join(f"{a['date']} ({a['direction']})" for a in payload["anomalies"]) or "none"
        sources = ", ".join(f"{s['source']}: {s['count']}" for s in payload["top_sources"]) or "none"
        text = (f"Daily summary {payload['site']} {payload['date']} | "
                f"count {payload['count']} | sources {sources} | anomalies {anomalies}")
    text = f"[TEST · intended route: {event['route']}] {text}"
    return {"text": text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")}


def send_slack_test(event, url):
    parsed = urlsplit(url)
    # Production Slack test webhooks must be explicitly supplied. Loopback is
    # permitted for local integration tests.
    if not ((parsed.scheme == "https" and parsed.hostname == "hooks.slack.com")
            or (parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost"))):
        raise ValueError("A Slack test webhook or loopback test endpoint is required")
    request = urllib.request.Request(url, data=json.dumps(slack_message(event)).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=10) as response:
        if response.status != 200:
            raise OSError("Slack test delivery failed")


def dispatch_test(ledger, settings, site, sender=send_slack_test):
    if not settings["enabled"] or not settings["test_delivery_enabled"]:
        return {"sent": 0, "failed": 0, "enabled": False}
    sent = failed = 0
    for event_id in ledger.pending_notifications(site):
        if sent + failed >= 10:
            break
        event = ledger.claim_notification(event_id, datetime.now(timezone.utc))
        if not event:
            continue
        try:
            url = settings.get("test_webhooks", {}).get(event["route"]) or settings.get("test_webhook_url")
            if not url:
                raise ValueError("No test webhook configured for route")
            sender(event, url)
        except Exception:
            ledger.finish_notification(event_id, event["lease_token"], False,
                                       datetime.now(timezone.utc) + timedelta(minutes=5))
            failed += 1
        else:
            ledger.finish_notification(event_id, event["lease_token"], True, None)
            sent += 1
    return {"sent": sent, "failed": failed, "enabled": True}
