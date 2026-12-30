# Sheets and Firebase storage

The n8n workflow validates a submission and calls the internal storage API.
The API writes the lead to Firebase **Cloud Firestore in Native mode**, reserves
a row in the configured Google Sheet, and writes the same lead fields there.
MySQL is not implemented.

Reference material includes the [Firestore transaction guidance](https://docs.cloud.google.com/firestore/native/docs/transaction-data-contention),
[Sheets value updates](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets.values/update)
and [Firestore IAM roles](https://docs.cloud.google.com/iam/docs/roles-permissions/firestore).

## Configure Google resources

1. Create a Firebase project with a Firestore Native database. Enable the
   Google Sheets API in the Google Cloud project used by the service account.
2. Grant the service account Firestore data access, such as
   `roles/datastore.user`, and share the spreadsheet with that account as an
   editor. Use a dedicated spreadsheet tab for this service.
3. Supply `GOOGLE_SHEET_ID`, `FIREBASE_PROJECT_ID` and
   `FIREBASE_CREDENTIALS_PATH` in the ignored `.env` file. The last value is
   the path to a service-account JSON file kept outside the repository.
   Application Default Credentials can be used when the path is blank.
4. Set `STORAGE_API_KEY` to a random secret of at least 32 characters.
   Set `STORAGE_CONFIGS` to the comma-separated config paths served by this
   instance. For all three example forms use
   `examples/teztecchutkarsh/config.yaml,examples/teztecchutkarsh/trainer.config.yaml,examples/teztecchutkarsh/admissions.config.yaml`.
   The root demo uses `config.yaml`. Register only the configs you need.
5. Install dependencies and provision each distinct destination from the
   project root. Provisioning creates the tab if missing and writes headers
   and a Firestore row counter. It refuses existing unmanaged data.

```powershell
python -m pip install -r requirements.txt
python -m core.storage_setup config.yaml
python -m uvicorn core.storage_api:create_app --factory --host 127.0.0.1 --port 8000
```

For the example forms, run `python -m core.storage_setup` with the relevant
config path. A shared tab needs provisioning only once. The service reads
`.env` from the working directory, with process variables taking precedence.
`GET /healthz` confirms the process is running, not cloud connectivity.

## Configure n8n

Import the updated workflow from `n8n/`. Existing imported workflows do not
update automatically. Select the existing `X-Intake-Key` credential on
Webhook. On **Store lead**, select a separate Header Auth credential with
header name `X-Storage-Key` and value matching `STORAGE_API_KEY`.
Save and publish the workflow.

The default storage URL is `http://127.0.0.1:8000/leads`. If n8n runs in a
container or on another host, set `storage.persistence.url` in the site
config to an address reachable from n8n, then regenerate and import the
workflow. Bind the service to an appropriate private interface and use TLS
and network access controls in deployments. Never expose the storage key
to a browser.

Every submission now requires a stable `X-Submission-Id` header. Generate
one ID per original submission in the trusted sender and reuse it on every
retry. For a local test, use a new value for each new lead.

```powershell
$headers = @{ "X-Intake-Key" = $env:INTAKE_KEY; "X-Submission-Id" = "demo-001" }
$body = @{ full_name = "Sample Person"; email = "person@example.com"; message = "Hello" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://localhost:5678/webhook/leads-example" -Headers $headers -ContentType "application/json" -Body $body
```

Use the test URL while n8n is listening, or the production URL of a published
workflow. A successful response has `status: stored`. Check the sheet row
and Firestore `lead_records` document. Repeat the same request and confirm
the row count stays unchanged. Changing the content with the same ID returns
409. Missing IDs return 400. Storage failures return 503.

## Consistency and recovery

Firestore transactions reserve a unique row and create a pending lead record.
The Sheets API writes that fixed row using RAW values. After the write,
Firestore marks the record complete. A retry reuses the original record and
row, including after a crash between the Sheets write and completion marker.
These services do not share an atomic transaction. Pending records can be
replayed by retrying the request or running the reconciliation command:

```powershell
python -m core.storage_reconcile config.yaml
```

Run reconciliation periodically for each registered config in production and
monitor failures. Pending records remain in Firestore until reconciliation
succeeds. No automatic scheduler is installed yet.

The sheet has columns `submission_id`, `site`, `form_id`, `received_at`,
`fields_json` and `classification_json`. Firestore stores the same lead as structured fields plus
storage metadata. Keep the service tab append-only. Do not sort, move or
delete its rows, change headers, or reset its counter. Use a separate view
tab for sorting. Provision a new tab for migrations. All writers to a
destination must share the same Firestore project and counter.

Restrict access to both stores and define retention and backup policies.
Monitor API quotas and transaction contention at higher volumes. Production
deployment and live Google writes require your configured resources.

## Verification

```powershell
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
node --test tests/intake.test.cjs
python -m tests.smoke_n8n
```

Unit tests use in-memory adapters. The n8n smoke test uses a local storage
stub. These checks do not verify live Google credentials or cloud writes.
