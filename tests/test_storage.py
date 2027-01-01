import copy
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient

from core.config import load_config
from core.classifier import LeadClassifier
from core.storage import InvalidLead, LeadStorage, StorageConflict
from core.storage_api import create_app

ROOT = Path(__file__).resolve().parents[1]


class MemoryLedger:
    def __init__(self):
        self.records = {}
        self.next_row = 2
        self.lock = threading.Lock()
        self.fail_complete = False
        self.notifications = {}

    def reserve(self, key, content_hash, lead, destination):
        with self.lock:
            if key in self.records:
                record = self.records[key]
                if record["content_hash"] != content_hash or record["destination"] != destination:
                    raise StorageConflict()
            else:
                record = {"content_hash": content_hash, "lead": copy.deepcopy(lead),
                          "destination": destination.copy(), "row": self.next_row, "state": "pending"}
                self.next_row += 1
                self.records[key] = record
            return record.copy()

    def lookup(self, key):
        with self.lock:
            return self.records.get(key)

    def attach_classification(self, key, classification):
        with self.lock:
            record = self.records[key]
            if "classification" not in record["lead"]:
                record["lead"]["classification"] = classification
                record["state"] = "pending"
            return record.copy()

    def enqueue(self, event):
        with self.lock:
            self.notifications.setdefault(event["id"], event)

    def complete(self, key, event=None):
        with self.lock:
            if self.fail_complete:
                self.fail_complete = False
                raise OSError()
            self.records[key]["state"] = "complete"
            if event:
                self.notifications.setdefault(event["id"], event)


class MemorySheets:
    def __init__(self):
        self.rows = {}
        self.fail = False
        self.lock = threading.Lock()

    def write_row(self, destination, number, row):
        with self.lock:
            if self.fail:
                self.fail = False
                raise OSError()
            self.rows[(destination["spreadsheet_id"], destination["tab"], number)] = row.copy()


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config(ROOT / "config.yaml", ROOT / "nonexistent.env")
        self.config["storage"]["sheets"]["spreadsheet_id"] = "test-sheet"
        self.ledger = MemoryLedger()
        self.sheets = MemorySheets()
        self.config["classification"]["provider"] = "rules"
        self.storage = LeadStorage(self.ledger, self.sheets, LeadClassifier(self.config["classification"]))
        self.lead = {"submission_id": "submission-1", "site": "example",
                     "received_at": "2026-12-28T07:00:00.000Z",
                     "fields": {"name": "Sample", "email": "sample@example.com", "message": "=1+1"}}

    def test_store_and_retry_preserve_original_record(self):
        self.storage.store(self.lead, self.config)
        retry = {**self.lead, "received_at": "2026-12-28T07:10:00Z"}
        self.storage.store(retry, self.config)
        self.assertEqual(len(self.ledger.records), 1)
        self.assertEqual(len(self.sheets.rows), 1)
        record = next(iter(self.ledger.records.values()))
        self.assertEqual(record["state"], "complete")
        self.assertEqual({k: v for k, v in record["lead"].items() if k != "classification"}, self.lead)
        self.assertEqual(record["lead"]["classification"], {"type": "other", "priority": "low"})
        self.assertIn('=1+1', next(iter(self.sheets.rows.values()))[4])
        self.assertIn('"priority":"low"', next(iter(self.sheets.rows.values()))[5])

    def test_retry_reuses_classification(self):
        self.storage.store(self.lead, self.config)

        class Unavailable:
            def classify(self, fields):
                raise AssertionError("Retry must not call the classifier")

        self.storage.classifier = Unavailable()
        self.storage.store(self.lead, self.config)
        self.assertEqual(len(self.sheets.rows), 1)

    def test_classifier_failure_does_not_reserve(self):
        from core.classifier import ClassificationError

        class Unavailable:
            def classify(self, fields):
                raise ClassificationError()

        self.storage.classifier = Unavailable()
        with self.assertRaises(ClassificationError):
            self.storage.store(self.lead, self.config)
        self.assertFalse(self.ledger.records)
        self.assertFalse(self.sheets.rows)

    def test_partial_failure_reconciles_same_row(self):
        self.sheets.fail = True
        with self.assertRaises(OSError):
            self.storage.store(self.lead, self.config)
        self.ledger.fail_complete = True
        with self.assertRaises(OSError):
            self.storage.store(self.lead, self.config)
        self.storage.store(self.lead, self.config)
        self.assertEqual(len(self.sheets.rows), 1)
        self.assertEqual(self.ledger.next_row, 3)
        self.assertEqual(next(iter(self.ledger.records.values()))["state"], "complete")

    def test_conflict_and_invalid_data(self):
        self.storage.store(self.lead, self.config)
        changed = copy.deepcopy(self.lead)
        changed["fields"]["message"] = "Different"
        with self.assertRaises(StorageConflict):
            self.storage.store(changed, self.config)
        changed["fields"]["email"] = "bad"
        with self.assertRaises(InvalidLead):
            self.storage.store(changed, self.config)

    def test_concurrent_retries_and_distinct_ids(self):
        leads = [self.lead] * 12 + [{**self.lead, "submission_id": f"id-{n}"} for n in range(12)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda lead: self.storage.store(lead, self.config), leads))
        self.assertEqual(len(self.ledger.records), 13)
        self.assertEqual(len(self.sheets.rows), 13)

    def test_api_auth_validation_and_failure(self):
        key = "test-key-" * 5
        with TestClient(create_app({("example", None): (self.config, self.storage)}, key)) as client:
            self.assertEqual(client.post("/leads", json=self.lead).status_code, 401)
            headers = {"X-Storage-Key": key}
            self.assertEqual(client.post("/leads", content="{", headers=headers).status_code, 400)
            self.assertEqual(client.post("/leads", json={"site": "unknown"}, headers=headers).status_code, 422)
            self.sheets.fail = True
            self.assertEqual(client.post("/leads", json=self.lead, headers=headers).status_code, 503)
            self.assertEqual(client.post("/leads", json=self.lead, headers=headers).json()["status"], "stored")
            changed = copy.deepcopy(self.lead)
            changed["fields"]["message"] = "Different"
            self.assertEqual(client.post("/leads", json=changed, headers=headers).status_code, 409)
