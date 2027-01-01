# Notifications and scheduling

New stored leads create a test notification in Firestore `lead_notifications`.
The lead and its notification are marked complete/created in the same
Firestore transaction after the Sheets write. Daily summaries are saved in
`lead_daily_summaries` and queued through the same outbox.

## Routing and test delivery

In each site config, `notifications.routes` maps classification types to
intended team routes. Optional `priority_routes` overrides the type route.
The `summary_route` selects the digest destination. Replace the example route
names with your team's actual routing labels.

`notifications.enabled` controls queue creation. Delivery remains disabled
while `test_delivery_enabled` is false. To test Slack delivery, create an
incoming webhook for a dedicated test channel, put its URL in
`SLACK_TEST_WEBHOOK_URL` in the ignored `.env`, then explicitly set
`test_delivery_enabled` to true. Restart the storage service after changes.
Optional `test_webhooks` maps route names to separate test webhook URLs.
The default URL is used when no route-specific URL is set.

Every message is marked TEST and includes the intended route. Slack incoming
webhooks are tied to their configured conversation, so create each test
webhook in the appropriate test channel. No live delivery mode is provided.
Messages contain lead references and labels or aggregate counts. Use a
controlled, non-personal source field for summaries.

Enabling test delivery sends existing pending test notifications too. The
dispatcher processes up to 10 per run. Failed deliveries are retried after
five minutes. Firestore leases reduce concurrent duplicate sends. A crash
after Slack accepts a message can still produce a duplicate on retry.

## Schedule in n8n

1. Start the storage service using the [storage guide](storage.md).
2. Import `n8n/scheduled-jobs.json` into n8n.
3. On both HTTP Request nodes select the Header Auth credential with
   `X-Storage-Key` matching `STORAGE_API_KEY`.
4. If n8n cannot reach `127.0.0.1:8000`, regenerate with the service's private
   URL using `python -m core.build_jobs --base-url <service-url>`.
5. Save and publish the workflow. The default schedule builds summaries at
   00:15 UTC and checks the test outbox every five minutes.

Each site uses `scheduling.timezone` to determine its previous completed day.
Adjust the n8n schedule for your operating timezone if needed. For missed
days, POST to `/jobs/daily?day=YYYY-MM-DD` with the storage header. A date must
be a completed local day for all enabled sites. Historical runs can queue
test notifications.

## Summaries and anomalies

Summaries count completed leads by site and form, list the top sources and
include flagged days from the configured reporting window. Set
`scheduling.source_field` to a canonical source field. Without a value,
the form ID or site name is used.

The detector compares each day with preceding daily counts using a rolling
median and median absolute deviation. A square-root count scale floor
handles flat baselines. `lookback_days`, `min_history_days`, `anomaly_z`,
`min_delta` and `anomaly_report_days` control sensitivity. Days without
submissions count as zero after the first recorded day. A short history
produces no flag.

Daily summaries are immutable snapshots. Retrying a date reuses its stored
summary and notification. Late arrivals do not change an existing snapshot.
The initial implementation scans Firestore lead records for each site.
For large datasets, use indexed daily aggregates and monitor read costs.

## Local verification

```powershell
python -m unittest discover -s tests -v
```

Tests cover routing, disabled delivery, local webhook delivery, retries,
summary idempotency, timezone boundaries, spikes and drops. Live Slack and
cloud delivery require your configured resources.

See [Slack incoming webhooks](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks/)
for creating a test webhook.
