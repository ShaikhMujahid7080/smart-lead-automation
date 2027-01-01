"""Generate the n8n daily-summary and test-dispatch schedules."""

import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5


def build_jobs(base_url):
    parsed = urlsplit(base_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or parsed.username or parsed.password:
        raise ValueError("Expected an HTTP(S) service URL without credentials")
    base_url = base_url.rstrip("/")

    def node(name, kind, version, position, params):
        return {"id": str(uuid5(NAMESPACE_URL, "smart-lead-automation/jobs/" + name)),
                "name": name, "type": "n8n-nodes-base." + kind, "typeVersion": version,
                "position": position, "parameters": params}

    def trigger(name, interval, y):
        return node(name, "scheduleTrigger", 1.2, [0, y], {"rule": {"interval": [interval]}})

    def request(name, path, y):
        return node(name, "httpRequest", 4.2, [300, y], {
            "method": "POST", "url": base_url + path, "authentication": "genericCredentialType",
            "genericAuthType": "httpHeaderAuth", "options": {"timeout": 120000},
        })

    return {
        "name": "Lead summaries and test notifications",
        "nodes": [
            trigger("Daily at 00:15 UTC", {"field": "cronExpression", "expression": "15 0 * * *"}, 0),
            request("Build daily summaries", "/jobs/daily", 0),
            trigger("Every five minutes", {"field": "minutes", "minutesInterval": 5}, 240),
            request("Dispatch test notifications", "/jobs/dispatch-test", 240),
        ],
        "connections": {
            "Daily at 00:15 UTC": {"main": [[{"node": "Build daily summaries", "type": "main", "index": 0}]]},
            "Every five minutes": {"main": [[{"node": "Dispatch test notifications", "type": "main", "index": 0}]]},
        },
        "settings": {"executionOrder": "v1", "timezone": "UTC",
                     "saveDataSuccessExecution": "none", "saveDataErrorExecution": "none"},
        "active": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path, default=Path("n8n/scheduled-jobs.json"))
    args = parser.parse_args()
    workflow = build_jobs(args.base_url)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(workflow, indent=2) + "\n", encoding="utf-8")
    print(f"Workflow written to {args.output}")


if __name__ == "__main__":
    main()
