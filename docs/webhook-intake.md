# Webhook intake

## Import and run

Use n8n 2.x (tested with 2.14.2). Import one of the JSON files in `n8n/`
through the n8n workflow editor. Each Teztecchutkarsh form has its own workflow.
The example workflow uses the root `config.yaml`.

1. Create a Header Auth credential in n8n. Set the header name to
   `X-Intake-Key` and the value to a long random secret.
2. Select that credential in the Webhook node. Authentication is required.
3. Save the workflow. Use the test URL while listening for a test event, or
   publish the workflow to register its production URL.
4. Configure the site's trusted server to POST to the URL with the same header.
   Keep the key on the server. Never embed it in browser code.
5. Configure the storage service and the **Store lead** credential as described
   in [storage setup](storage.md). Supply a stable `X-Submission-Id` per lead.

The webhook accepts JSON objects, URL-encoded forms and multipart text fields.
For Contact Form 7, forward the appropriate form's fields to its matching
workflow from a server-side integration. The existing form does not forward
automatically. If supplied, `_wpcf7` must match the configured form ID.
Files and array-valued fields are unsupported.

## Try a local request

Set `INTAKE_KEY` in your shell to the credential value and replace the URL
with the one shown by n8n. This example targets the root configuration.

```powershell
$headers = @{ "X-Intake-Key" = $env:INTAKE_KEY; "X-Submission-Id" = [guid]::NewGuid().ToString() }
$body = @{ full_name = "Sample Person"; email = "person@example.com"; message = "Hello" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://localhost:5678/webhook/leads-example" -Headers $headers -ContentType "application/json" -Body $body
```

The response contains `status: stored` and a `submission_id`. The
Normalize and validate node also outputs a `lead` with site, timestamp,
submission ID and canonical fields. Unknown fields are discarded. Strings are
trimmed, emails lowercased, numbers and booleans converted, and configured
choices checked. Optional empty fields are omitted.

## Errors and references

- Invalid body, file, submission ID or mismatched form ID returns 400.
- Missing required fields, invalid types or choices return 422 with field
  names and error codes. Submitted values are omitted from error responses.
- Missing or incorrect credentials are rejected by n8n. Malformed JSON and
  oversized requests can be rejected by n8n before validation.
- Supply a stable `X-Submission-Id` for each submission and reuse it on
  retries. Missing IDs return 400. Conflicting content returns 409.
- Storage failures return 503. Retry with the same ID and content.

## Generate a workflow for another site

Edit a copy of `config.yaml`, then run

```powershell
python -m core.build_intake config.local.yaml --path my-site-leads --output n8n/my-site.json
```

Import the result and select credentials for Webhook and Store lead. Regenerate
and reimport after changing mappings. Secrets are not embedded in the workflow.

## Deployment boundaries

The workflow validates the lead and calls the storage service before returning
200. Configure and provision both stores before accepting real submissions.
Classification and test notification queuing run in the storage service.
See [notifications and scheduling](notifications-scheduling.md).

Use HTTPS and rate limits at the reverse proxy. Configure request size limits
in n8n and the proxy. Review n8n execution retention and access controls because
execution data can contain personal information and request headers. The
generated workflows disable saved successful and failed production executions.
Manual executions may still retain data.

## Verification

```powershell
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
node --test tests/intake.test.cjs
python -m tests.smoke_n8n
```

The optional smoke test requires Node.js and a global n8n installation. It
starts an isolated local n8n instance with temporary credentials and checks
authentication, validation and the three supported content types.
