"""Generate an importable n8n intake workflow from a site configuration."""

import argparse
import json
import re
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from core.config import load_config

NORMALIZER = Path(__file__).with_name("intake.js")


def build_workflow(config: dict, path: str) -> dict:
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", path):
        raise ValueError("Webhook path must be a lowercase hyphenated slug")
    # Only intake metadata is embedded. Never export storage or API credentials.
    schema = {
        "site": config["site"]["name"],
        "fields": {
            name: {key: field[key] for key in ("source", "type", "required", "choices") if key in field}
            for name, field in config["fields"].items()
        },
    }
    if config["site"].get("contact_form_7_id"):
        schema["formId"] = str(config["site"]["contact_form_7_id"])
    code = NORMALIZER.read_text(encoding="utf-8") + """
const item = $input.first();
const schema = """ + json.dumps(schema, ensure_ascii=True) + """;
const envelope = { ...item.json, hasBinary: Object.keys(item.binary || {}).length > 0 };
return [{ json: normalizeSubmission(envelope, schema, $execution.id) }];
"""

    def node(name, kind, version, position, parameters):
        return {
            "id": str(uuid5(NAMESPACE_URL, f"smart-lead-automation/{path}/{name}")),
            "name": name, "type": f"n8n-nodes-base.{kind}", "typeVersion": version,
            "position": position, "parameters": parameters,
        }

    webhook = node("Webhook", "webhook", 2.1, [0, 0], {
        "httpMethod": "POST", "path": path, "authentication": "headerAuth",
        "responseMode": "responseNode", "options": {},
    })
    webhook["webhookId"] = str(uuid5(NAMESPACE_URL, f"smart-lead-automation/{path}/webhook"))
    return {
        "name": f"Lead intake - {path}",
        "nodes": [
            webhook,
            node("Normalize and validate", "code", 2, [240, 0], {"jsCode": code}),
            node("Respond", "respondToWebhook", 1.4, [480, 0], {
                "respondWith": "json", "responseBody": "={{ $json.response }}",
                "options": {"responseCode": "={{ $json.statusCode }}"},
            }),
        ],
        "connections": {
            "Webhook": {"main": [[{"node": "Normalize and validate", "type": "main", "index": 0}]]},
            "Normalize and validate": {"main": [[{"node": "Respond", "type": "main", "index": 0}]]},
        },
        "settings": {"executionOrder": "v1", "saveDataSuccessExecution": "none",
                     "saveDataErrorExecution": "none"},
        "active": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--path", required=True, help="Unique webhook path slug")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        workflow = build_workflow(load_config(args.config), args.path)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(workflow, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Cannot generate workflow: {exc}\n")
    print(f"Workflow written to {args.output}")


if __name__ == "__main__":
    main()
