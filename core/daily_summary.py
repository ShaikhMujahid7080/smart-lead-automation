"""Daily counts and robust volume anomaly detection in the site's timezone."""

import math
from collections import Counter
from datetime import date, datetime, timedelta
from statistics import median
from zoneinfo import ZoneInfo


def detect_anomaly(day, counts, first_day, settings):
    start = max(first_day, day - timedelta(days=settings["lookback_days"]))
    history = [counts.get(start + timedelta(days=i), 0) for i in range((day - start).days)]
    if len(history) < settings["min_history_days"]:
        return None
    center = median(history)
    mad = median(abs(value - center) for value in history)
    # A Poisson scale floor handles flat histories where MAD is zero.
    scale = max(1.4826 * mad, math.sqrt(max(center, 1)))
    difference = counts.get(day, 0) - center
    threshold = max(settings["min_delta"], settings["anomaly_z"] * scale)
    if abs(difference) < threshold:
        return None
    return {"date": day.isoformat(), "direction": "spike" if difference > 0 else "drop",
            "count": counts.get(day, 0), "baseline": center}


def build_summary(records, config, day: date):
    settings = config["scheduling"]
    zone = ZoneInfo(settings["timezone"])
    site = config["site"]
    counts = Counter()
    sources = Counter()
    first_day = None
    for record in records:
        lead = record["lead"]
        if (record["state"] != "complete" or lead["site"] != site["name"]
                or lead.get("form_id") != site.get("contact_form_7_id")):
            continue
        timestamp = datetime.fromisoformat(lead["received_at"].replace("Z", "+00:00"))
        local_day = timestamp.astimezone(zone).date()
        if local_day > day:
            continue
        first_day = min(first_day, local_day) if first_day else local_day
        counts[local_day] += 1
        if local_day == day:
            source = lead["fields"].get(settings.get("source_field", ""))
            source = str(source or lead.get("form_id") or site["name"])[:80]
            sources[source] += 1
    anomalies = []
    if first_day:
        for offset in reversed(range(settings["anomaly_report_days"])):
            current = day - timedelta(days=offset)
            if current < first_day:
                continue
            anomaly = detect_anomaly(current, counts, first_day, settings)
            if anomaly:
                anomalies.append(anomaly)
    return {
        "site": site["name"], "form_id": site.get("contact_form_7_id"),
        "date": day.isoformat(), "timezone": settings["timezone"],
        "count": counts.get(day, 0),
        "top_sources": [{"source": source, "count": count} for source, count in
                        sorted(sources.items(), key=lambda pair: (-pair[1], pair[0]))[:settings["top_sources"]]],
        "anomalies": anomalies,
    }


def previous_day(settings, now):
    return now.astimezone(ZoneInfo(settings["timezone"])).date() - timedelta(days=1)
