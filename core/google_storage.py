"""Google Sheets and Firestore adapters. Credentials stay on the server."""

from .storage import HEADERS, LEGACY_HEADERS, StorageConflict, digest


class FirestoreLedger:
    def __init__(self, client):
        self.client = client

    def counter(self, destination):
        return self.client.collection("lead_sheet_counters").document(digest(destination))

    def lookup(self, document_id):
        snapshot = self.client.collection("lead_records").document(document_id).get()
        return snapshot.to_dict() if snapshot.exists else None

    def attach_classification(self, document_id, classification):
        from google.cloud import firestore
        ref = self.client.collection("lead_records").document(document_id)

        @firestore.transactional
        def attach(transaction):
            snapshot = ref.get(transaction=transaction)
            record = snapshot.to_dict()
            if "classification" not in record["lead"]:
                record["lead"]["classification"] = classification
                record["state"] = "pending"
                transaction.update(ref, {"lead": record["lead"], "state": "pending"})
            return record

        return attach(self.client.transaction())

    def reserve(self, document_id, content_hash, lead, destination):
        from google.cloud import firestore

        record_ref = self.client.collection("lead_records").document(document_id)
        counter_ref = self.counter(destination)

        @firestore.transactional
        def reserve_in_transaction(transaction):
            existing = record_ref.get(transaction=transaction)
            if existing.exists:
                record = existing.to_dict()
                if record["content_hash"] != content_hash or record["destination"] != destination:
                    raise StorageConflict("Submission ID already used for different content or destination")
                return record
            counter = counter_ref.get(transaction=transaction)
            if not counter.exists:
                raise RuntimeError("Sheet destination has not been provisioned")
            row = counter.to_dict()["next_row"]
            record = {"lead": lead, "content_hash": content_hash, "destination": destination,
                      "row": row, "state": "pending"}
            transaction.update(counter_ref, {"next_row": row + 1})
            transaction.create(record_ref, record)
            return record

        return reserve_in_transaction(self.client.transaction())

    def complete(self, document_id, event=None):
        if not event:
            self.client.collection("lead_records").document(document_id).update({"state": "complete"})
            return
        from google.cloud import firestore
        record_ref = self.client.collection("lead_records").document(document_id)
        event_ref = self.client.collection("lead_notifications").document(event["id"])

        @firestore.transactional
        def finish(transaction):
            exists = event_ref.get(transaction=transaction).exists
            if not exists:
                transaction.create(event_ref, event)
            transaction.update(record_ref, {"state": "complete"})

        finish(self.client.transaction())

    def enqueue(self, event):
        from google.cloud import firestore
        ref = self.client.collection("lead_notifications").document(event["id"])

        @firestore.transactional
        def enqueue_once(transaction):
            if not ref.get(transaction=transaction).exists:
                transaction.create(ref, event)

        enqueue_once(self.client.transaction())

    def pending_notifications(self, site):
        from google.cloud.firestore_v1.base_query import FieldFilter
        query = self.client.collection("lead_notifications").where(
            filter=FieldFilter("status", "in", ["pending", "sending"]))
        for snapshot in query.stream():
            event = snapshot.to_dict()
            payload = event["payload"]
            if payload["site"] == site["name"] and payload.get("form_id") == site.get("contact_form_7_id"):
                yield snapshot.id

    def claim_notification(self, event_id, now):
        from google.cloud import firestore
        from datetime import timedelta
        from uuid import uuid4
        ref = self.client.collection("lead_notifications").document(event_id)
        token = str(uuid4())

        @firestore.transactional
        def claim(transaction):
            snapshot = ref.get(transaction=transaction)
            if not snapshot.exists:
                return None
            event = snapshot.to_dict()
            if event["status"] not in ("pending", "sending"):
                return None
            if event.get("next_attempt_at") and event["next_attempt_at"] > now:
                return None
            if event["status"] == "sending" and event.get("lease_until") and event["lease_until"] > now:
                return None
            transaction.update(ref, {"status": "sending", "lease_token": token,
                                     "lease_until": now + timedelta(minutes=2),
                                     "attempts": event.get("attempts", 0) + 1})
            return {**event, "lease_token": token}

        return claim(self.client.transaction())

    def finish_notification(self, event_id, token, success, next_attempt):
        from google.cloud import firestore
        ref = self.client.collection("lead_notifications").document(event_id)

        @firestore.transactional
        def finish(transaction):
            event = ref.get(transaction=transaction).to_dict()
            if event and event.get("lease_token") == token:
                transaction.update(ref, {"status": "sent" if success else "pending",
                                         "next_attempt_at": next_attempt, "lease_token": None,
                                         "lease_until": None})

        finish(self.client.transaction())

    def save_summary(self, summary, notification=None):
        from google.cloud import firestore
        from .storage import digest
        key = digest(["summary", summary["site"], summary.get("form_id"), summary["date"]])
        ref = self.client.collection("lead_daily_summaries").document(key)
        event_ref = (self.client.collection("lead_notifications").document(notification["id"])
                     if notification else None)

        @firestore.transactional
        def save(transaction):
            existing = ref.get(transaction=transaction)
            event_exists = event_ref.get(transaction=transaction).exists if event_ref else True
            saved = existing.to_dict() if existing.exists else summary
            if not existing.exists:
                transaction.create(ref, saved)
            if event_ref and not event_exists:
                # Use the saved snapshot when retrying a daily job.
                event = {**notification, "payload": saved}
                transaction.create(event_ref, event)
            return saved

        return save(self.client.transaction())

    def pending(self):
        from google.cloud.firestore_v1.base_query import FieldFilter
        query = self.client.collection("lead_records").where(filter=FieldFilter("state", "==", "pending"))
        for snapshot in query.stream():
            yield snapshot.to_dict()

    def records(self):
        for snapshot in self.client.collection("lead_records").stream():
            yield snapshot.to_dict()

    def initialize_counter(self, destination):
        # Provisioning is explicit so an existing sheet is never assigned row 2 blindly.
        from google.cloud import firestore

        ref = self.counter(destination)

        @firestore.transactional
        def initialize(transaction):
            if not ref.get(transaction=transaction).exists:
                transaction.create(ref, {"next_row": 2})

        initialize(self.client.transaction())


class GoogleSheets:
    def __init__(self, credentials):
        self.credentials = credentials

    def api(self):
        from googleapiclient.discovery import build
        # Discovery clients are not shared across request threads.
        return build("sheets", "v4", credentials=self.credentials, cache_discovery=False).spreadsheets()

    @staticmethod
    def range_for(tab, cells):
        return "'" + tab.replace("'", "''") + "'!" + cells

    def values(self, api, destination, cells):
        return api.values().get(
            spreadsheetId=destination["spreadsheet_id"],
            range=self.range_for(destination["tab"], cells),
        ).execute(num_retries=3).get("values", [])

    def metadata(self, api, destination):
        data = api.get(spreadsheetId=destination["spreadsheet_id"],
                       fields="sheets(properties(sheetId,title,gridProperties(rowCount,columnCount)))"
                       ).execute(num_retries=3)
        return next((s["properties"] for s in data.get("sheets", [])
                     if s["properties"]["title"] == destination["tab"]), None)

    def update(self, api, destination, cells, row):
        api.values().update(spreadsheetId=destination["spreadsheet_id"],
                            range=self.range_for(destination["tab"], cells),
                            valueInputOption="RAW", body={"values": [row]}).execute(num_retries=3)

    def provision(self, destination, ledger):
        api = self.api()
        meta = self.metadata(api, destination)
        if meta is None:
            api.batchUpdate(spreadsheetId=destination["spreadsheet_id"], body={
                "requests": [{"addSheet": {"properties": {"title": destination["tab"]}}}]
            }).execute(num_retries=3)
        counter_exists = ledger.counter(destination).get().exists
        rows = self.values(api, destination, "A:F")
        if rows and rows[0] == LEGACY_HEADERS:
            if any(len(row) > 5 and row[5] != "" for row in rows):
                raise StorageConflict("Column F contains existing data")
            self.update(api, destination, "A1:F1", HEADERS)
            rows[0] = HEADERS
        if rows and rows[0] != HEADERS:
            raise StorageConflict("Existing sheet has unexpected headers")
        if not counter_exists and any(any(cell != "" for cell in row) for row in rows[1:]):
            raise StorageConflict("Existing data requires a controlled migration")
        if counter_exists and not rows:
            raise StorageConflict("Counter exists but sheet headers are missing")
        if not rows:
            self.update(api, destination, "A1:F1", HEADERS)
        ledger.initialize_counter(destination)

    def write_row(self, destination, row_number, row):
        api = self.api()
        meta = self.metadata(api, destination)
        if not meta:
            raise RuntimeError("Sheet tab is missing")
        if self.values(api, destination, "A1:F1") != [HEADERS]:
            raise StorageConflict("Sheet headers changed")
        grid = meta["gridProperties"]
        if grid["columnCount"] < len(HEADERS):
            raise StorageConflict("Sheet has too few columns")
        if row_number > grid["rowCount"]:
            api.batchUpdate(spreadsheetId=destination["spreadsheet_id"], body={"requests": [
                {"appendDimension": {"sheetId": meta["sheetId"], "dimension": "ROWS",
                                     "length": max(1000, row_number - grid["rowCount"])}}
            ]}).execute(num_retries=3)
        existing = self.values(api, destination, f"A{row_number}:F{row_number}")
        if existing and (existing[0] + ["", "", ""])[:3] != row[:3]:
            raise StorageConflict("Reserved row contains a different lead")
        self.update(api, destination, f"A{row_number}:F{row_number}", row)


def create_adapters(config):
    import google.auth
    from google.cloud import firestore
    from google.oauth2 import service_account

    database = config["storage"]["database"]
    if database["provider"] != "firebase" or not database.get("project_id"):
        raise ValueError("Firebase project_id and provider are required")
    scopes = ["https://www.googleapis.com/auth/cloud-platform",
              "https://www.googleapis.com/auth/spreadsheets"]
    if database.get("credentials_path"):
        credentials = service_account.Credentials.from_service_account_file(
            database["credentials_path"], scopes=scopes)
    else:
        credentials, _ = google.auth.default(scopes=scopes)
    client = firestore.Client(project=database["project_id"], credentials=credentials)
    return FirestoreLedger(client), GoogleSheets(credentials)
