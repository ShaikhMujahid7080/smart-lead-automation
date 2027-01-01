# Changelog

All notable changes are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- Add classification-based notification routing, a durable test outbox and
  opt-in Slack test delivery.
- Add scheduled daily summaries with top sources and spike/drop detection.
- Add n8n schedules, authenticated job endpoints and notification tests.

### Changed

- Configure notification routes and anomaly thresholds per site.

### Added

- Add configurable OpenAI structured classification and an explicit offline
  rules provider for lead type and priority.
- Add synthetic labeled datasets, cleaning, charts and evaluation reports.
- Store classification in Firestore and Sheets, with retry reuse and a
  backfill command for existing records.

### Changed

- Extend the Sheets header with `classification_json`. Re-run provisioning
  before using the updated storage service.

### Added

- Add a Google Sheets and Firebase Firestore storage service with transactional
  row reservations, conflict detection and pending-write reconciliation.
- Connect generated n8n workflows to the storage service and require stable
  submission IDs for retries.
- Add provisioning commands, storage tests and a deployment guide.

- Add authenticated n8n intake workflows for the example site and all three
  Teztecchutkarsh forms.
- Add configurable normalization, validation, error responses and a workflow
  generator.
- Add intake unit tests, an isolated n8n HTTP smoke test and setup documentation.
- Establish the core, examples, documentation and test directories.
- Add configurable field mappings, storage, classification and notification settings.
- Add configuration validation, environment loading and tests.
- Add synthetic Teztecchutkarsh fixtures and a real-form confirmation checklist.
- Document setup and the planned pipeline architecture.

### Changed

- Verify Teztecchutkarsh control names, required markers and form IDs against
  public HTML. Update all three mappings and synthetic fixtures accordingly.

- Update Teztecchutkarsh configurations and fixtures from supplied screenshots
  for student, trainer and admissions forms.
- Document observed labels and dropdown choices, and distinguish proposed
  payload keys from confirmed information.
- Validate optional field choice lists in configuration.
