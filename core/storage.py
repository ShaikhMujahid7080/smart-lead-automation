"""Retry-safe lead storage with a Firestore reservation and fixed Sheets row."""

import hashlib
import json
import math
import re
from datetime import datetime

HEADERS = ["submission_id", "site", "form_id", "received_at", "fields_json", "classification_json"]
LEGACY_HEADERS = HEADERS[:-1]
ID_PATTERN = re.compile(r"[A-Za-z0-9._:-]{1,128}")
EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class InvalidLead(ValueError):
    pass


class StorageConflict(Exception):
    pass


def canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def validate_lead(lead, config):
    """Validate the normalized n8n record against its registered site schema."""
    if not isinstance(lead, dict) or set(lead) - {
        "submission_id", "site", "form_id", "received_at", "fields"
    }:
        raise InvalidLead("Invalid lead envelope")
    if not isinstance(lead.get("submission_id"), str) or not ID_PATTERN.fullmatch(lead["submission_id"]):
        raise InvalidLead("A stable submission ID is required")
    try:
        timestamp = datetime.fromisoformat(lead["received_at"].replace("Z", "+00:00"))
        if timestamp.tzinfo is None:
            raise ValueError()
    except (KeyError, TypeError, AttributeError, ValueError):
        raise InvalidLead("A timezone-aware received_at is required") from None
    site = config["site"]
    if lead.get("site") != site["name"] or lead.get("form_id") != site.get("contact_form_7_id"):
        raise InvalidLead("Unknown site or form")
    fields = lead.get("fields")
    if not isinstance(fields, dict) or set(fields) - set(config["fields"]):
        raise InvalidLead("Invalid fields")
    for name, field in config["fields"].items():
        value = fields.get(name)
        if value is None or value == "":
            if field["required"]:
                raise InvalidLead(f"Missing field: {name}")
            continue
        kind = field["type"]
        valid = (
            (kind == "string" and isinstance(value, str) and len(value) <= 10000)
            or (kind == "email" and isinstance(value, str) and len(value) <= 254 and EMAIL_PATTERN.fullmatch(value))
            or (kind == "number" and type(value) in (int, float) and math.isfinite(value))
            or (kind == "boolean" and type(value) is bool)
        )
        if not valid or ("choices" in field and value not in field["choices"]):
            raise InvalidLead(f"Invalid field: {name}")


class LeadStorage:
    """Adapters provide reserve, complete and write_row operations."""

    def __init__(self, ledger, sheets, classifier=None):
        self.ledger = ledger
        self.sheets = sheets
        self.classifier = classifier

    def store(self, lead, config, notify=True):
        validate_lead(lead, config)
        destination = {
            "spreadsheet_id": config["storage"]["sheets"]["spreadsheet_id"],
            "tab": config["storage"]["sheets"]["tab"],
        }
        if not destination["spreadsheet_id"]:
            raise ValueError("Spreadsheet ID is not configured")
        identity = [lead["site"], lead.get("form_id"), lead["submission_id"]]
        # A new webhook execution has a new timestamp on retry.
        content = {key: value for key, value in lead.items() if key != "received_at"}
        document_id = digest(identity)
        from .classifier import LeadClassifier, validate_classification
        classifier = self.classifier or LeadClassifier(config["classification"])
        existing = self.ledger.lookup(document_id)
        if existing:
            candidate = lead
        else:
            result = validate_classification(classifier.classify(lead["fields"]), config["classification"])
            candidate = {**lead, "classification": result}
        reservation = self.ledger.reserve(document_id, digest(content), candidate, destination)
        # Older records can be enriched without changing their identity or row.
        if "classification" not in reservation["lead"]:
            result = validate_classification(classifier.classify(reservation["lead"]["fields"]),
                                             config["classification"])
            reservation = self.ledger.attach_classification(document_id, result)
        saved = reservation["lead"]
        event = None
        if notify and config["notifications"]["enabled"]:
            from .notifications import notification_event
            event = notification_event(saved, config["notifications"])
        if reservation["state"] != "complete":
            row = [saved["submission_id"], saved["site"], saved.get("form_id", ""),
                   saved["received_at"], canonical_json(saved["fields"]),
                   canonical_json(saved["classification"])]
            self.sheets.write_row(destination, reservation["row"], row)
            self.ledger.complete(document_id, event)
        elif event:
            self.ledger.enqueue(event)
        return {"status": "stored", "submission_id": lead["submission_id"]}
