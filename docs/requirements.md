# Project requirements

## Scope

The pipeline will accept website form submissions, normalize them to a common
lead record, classify type and priority, store records in Google Sheets and
Firebase, route notifications, log runs, and summarize volume and anomalies.
Each site supplies its own field mapping and integration settings.

## Functional requirements

1. Receive submissions through an n8n webhook and reject invalid input with a
   clear response. An optional FastAPI adapter may be added later.
2. Map source field names to canonical fields using the selected site config.
   Enforce required fields and types, and preserve a submission identifier.
3. Write the same classified lead to Sheets and Firebase. Retries must reuse
   the identifier and reconcile partial writes without duplicate rows.
4. Classify leads against configured types and priorities using an LLM.
5. Route notifications by classification. Keep notifications disabled or in
   test mode until the owner approves live delivery.
6. Produce a daily count and top sources, including flagged volume anomalies.
7. Log each run's timestamp, status and payload reference. Surface failures.

## Quality and security

- Keep site-specific mappings outside core code.
- Store credentials in environment variables or the deployment's secret store.
  Never commit credentials or raw personal submissions.
- Use synthetic fixtures for tests. Validate configurations and test webhook
  and classifier behavior before enabling live integrations.
- Avoid logging message bodies, credentials or unnecessary personal data.
- Document setup, recovery and configuration for another site owner.

## Real form confirmation

The supplied screenshots and public HTML confirm visible Teztecchutkarsh
fields, control names, dropdown values and markup required markers. See
[form inventory](teztecchutkarsh-forms.md). Actual submitted payloads and
server-side rules remain unverified.
Before connecting a live form, obtain from its owner

- Exact field keys, types, required/optional status and allowed values.
- Two or more authorized, redacted payload examples, including missing fields.
- Submission ID and retry behavior, content type and webhook authentication.
- Target spreadsheet, Firebase project and approved notification routes.

Update the example mapping and fixtures after confirmation. Keep the owner’s
approval and real personal data outside the repository.
