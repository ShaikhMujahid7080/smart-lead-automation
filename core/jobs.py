"""Scheduled summary and test-delivery jobs for registered sites."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from .daily_summary import build_summary, previous_day
from .notifications import dispatch_test, summary_event


class InvalidSummaryDate(ValueError):
    pass


def run_daily(registry, now=None, day=None):
    now = now or datetime.now(timezone.utc)
    completed = 0
    for config, storage in registry.values():
        if not config["scheduling"]["enabled"]:
            continue
        target = day or previous_day(config["scheduling"], now)
        if target >= now.astimezone(ZoneInfo(config["scheduling"]["timezone"])).date():
            raise InvalidSummaryDate("Summary date must be a completed local day")
        summary = build_summary(storage.ledger.records(), config, target)
        settings = config["notifications"]
        event = summary_event(summary, settings) if settings["enabled"] else None
        storage.ledger.save_summary(summary, event)
        completed += 1
    return {"summaries": completed}


def run_dispatch(registry):
    totals = {"sent": 0, "failed": 0}
    for config, storage in registry.values():
        result = dispatch_test(storage.ledger, config["notifications"], config["site"])
        totals["sent"] += result["sent"]
        totals["failed"] += result["failed"]
    return totals
