# Smart Lead Automation

A reusable, configurable pipeline for capturing website leads, classifying
them, storing them in Google Sheets and Firebase, and notifying the right team.

## Current status

Step 1 provides the project structure, requirements and configuration loader.
Step 2 provides importable n8n webhooks and configurable validation. Storage,
classification, notifications and scheduled jobs are planned. Teztecchutkarsh field names,
required markers and dropdown values were checked against public form markup.
The included samples are synthetic. Actual submission payloads and server-side
validation still need verification.

## Architecture

```text
Website form → n8n webhook → validate and normalize → classify
                                      ↓
                              Sheets + Firebase
                                      ↓
                            routed notification
                                      ↓
                                 run log
Daily schedule → volume analysis → anomaly flags → summary
```

The diagram describes the planned pipeline.

## Webhook intake

Import a workflow from `n8n/`, select a Header Auth credential on its Webhook
node, and test or publish it in n8n. See [webhook setup](docs/webhook-intake.md)
for request examples, workflow generation and verification.
The intake currently validates submissions only. Durable storage is planned
for Step 3.

## Setup

Use Python 3.10 or newer. From the project root in PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m core.config
python -m unittest discover -s tests -v
```

The loader supports YAML with PyYAML. The checked-in configuration also uses
JSON-compatible YAML, so validation and tests work without installing packages.
Blank integration settings are allowed during setup. Validation checks structure
only and does not verify credentials or connect to services.

## Configure a site

1. Copy `config.yaml` to `config.local.yaml` or create a site config under
   `examples/`. Set `site.name`.
2. Map each canonical field to the form's actual source key. For example,
   `"email": {"source": "contact_email", "type": "email", "required": true}`.
   Supported types are string, email, number and boolean.
3. Set the Sheets tab, database provider, classification types and priorities.
   Configure notification routes and keep `notifications.enabled` false until
   live delivery is approved.
4. Set the environment variables in `.env` or the process environment.
   Process variables take precedence. Never commit secrets or credentials.
5. Validate the selected configuration.

```powershell
python -m core.config config.local.yaml
python -m core.config examples/teztecchutkarsh/config.yaml
python -m core.config examples/teztecchutkarsh/trainer.config.yaml
python -m core.config examples/teztecchutkarsh/admissions.config.yaml
```

The `core` directory contains reusable components, `examples` contains
site-specific configurations and synthetic fixtures, and `docs` contains
requirements and the real-form confirmation checklist. See
[requirements](docs/requirements.md) before connecting a production form.
The [form inventory](docs/teztecchutkarsh-forms.md) documents the three
Teztecchutkarsh forms, their Contact Form 7 IDs and outstanding payload checks.
