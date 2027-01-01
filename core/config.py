"""Load and validate site configuration without exposing secret values."""

import argparse
import json
import os
import re
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    import yaml
except ImportError:
    yaml = None

ENV_PATTERN = re.compile(r"\$\{([A-Z_][A-Z0-9_]*)\}")


def read_env(path: Path) -> dict[str, str]:
    """Read simple KEY=value entries; process environment takes precedence."""
    values = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            key, separator, value = line.partition("=")
            if not separator or not re.fullmatch(r"[A-Z_][A-Z0-9_]*", key.strip()):
                raise ValueError("Invalid .env entry; expected KEY=value")
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            values[key.strip()] = value
    return {**values, **os.environ}


def load_config(path: Path, env_path: Path = Path(".env")) -> dict:
    env = read_env(env_path)
    contents = path.read_text(encoding="utf-8-sig")
    if yaml is None:
        try:
            raw = json.loads(contents)
        except json.JSONDecodeError as exc:
            raise ValueError("Install requirements.txt to read non-JSON YAML") from exc
    else:
        try:
            raw = yaml.safe_load(contents)
        except yaml.YAMLError as exc:
            raise ValueError("Invalid YAML configuration") from exc

    def expand(value):
        if isinstance(value, str):
            return ENV_PATTERN.sub(lambda match: env.get(match[1], ""), value)
        if isinstance(value, dict):
            return {key: expand(item) for key, item in value.items()}
        if isinstance(value, list):
            return [expand(item) for item in value]
        return value

    config = expand(raw)
    validate_config(config)
    return config


def validate_config(config: dict) -> None:
    if not isinstance(config, dict) or config.get("version") != 1:
        raise ValueError("Expected configuration version 1")
    if not isinstance(config.get("site"), dict) or not config["site"].get("name"):
        raise ValueError("site.name is required")
    fields = config.get("fields")
    if not isinstance(fields, dict) or not fields:
        raise ValueError("At least one field is required")
    for name, field in fields.items():
        if (not isinstance(name, str) or not isinstance(field, dict)
                or not isinstance(field.get("source"), str) or not field["source"]
                or field.get("type") not in {"string", "email", "number", "boolean"}
                or not isinstance(field.get("required"), bool)):
            raise ValueError(f"Invalid field definition: {name}")
        if "choices" in field:
            choices = field["choices"]
            if (not isinstance(choices, list) or not choices
                    or not all(isinstance(value, str) and value for value in choices)
                    or len(set(choices)) != len(choices)):
                raise ValueError(f"Invalid choices for field: {name}")
    for section in ("storage", "notifications", "classification"):
        if not isinstance(config.get(section), dict):
            raise ValueError(f"Missing section: {section}")
    storage = config["storage"]
    if not isinstance(storage.get("sheets"), dict) or not storage["sheets"].get("tab"):
        raise ValueError("storage.sheets.tab is required")
    if not isinstance(storage.get("database"), dict) or not storage["database"].get("provider"):
        raise ValueError("storage.database.provider is required")
    notifications = config["notifications"]
    if not isinstance(notifications.get("enabled"), bool) or not isinstance(notifications.get("routes"), dict):
        raise ValueError("notifications requires enabled and routes")
    if not isinstance(notifications.get("test_delivery_enabled"), bool):
        raise ValueError("notifications.test_delivery_enabled must be boolean")
    test_webhooks = notifications.get("test_webhooks", {})
    if not isinstance(test_webhooks, dict) or not all(isinstance(v, str) for v in test_webhooks.values()):
        raise ValueError("notifications.test_webhooks must map route names to URLs")
    routes = notifications["routes"]
    overrides = notifications.get("priority_routes", {})
    if not isinstance(overrides, dict) or not all(isinstance(v, str) and v for v in overrides.values()):
        raise ValueError("Invalid notification priority routes")
    if not all(isinstance(v, str) and v for v in routes.values()):
        raise ValueError("Notification routes must be nonempty strings")
    if not isinstance(notifications.get("summary_route"), str) or not notifications["summary_route"]:
        raise ValueError("notifications.summary_route is required")
    if notifications["test_delivery_enabled"]:
        destinations = set(routes.values()) | set(overrides.values()) | {notifications["summary_route"]}
        if any(not (test_webhooks.get(route) or notifications.get("test_webhook_url")) for route in destinations):
            raise ValueError("Every route requires a test webhook URL when test delivery is enabled")
    for key in ("types", "priorities"):
        values = config["classification"].get(key)
        if not isinstance(values, list) or not values or not all(isinstance(v, str) and v for v in values):
            raise ValueError(f"classification.{key} must be a nonempty string list")
    classification = config["classification"]
    if classification.get("provider") not in ("openai", "rules"):
        raise ValueError("classification.provider must be openai or rules")
    inputs = classification.get("input_fields")
    if (not isinstance(inputs, list) or not inputs or
            not all(isinstance(name, str) and name in fields for name in inputs)):
        raise ValueError("classification.input_fields must reference configured fields")
    if (classification.get("default_type") not in classification["types"] or
            classification.get("default_priority") not in classification["priorities"]):
        raise ValueError("Classification defaults must be configured labels")
    if not isinstance(classification.get("guidance"), str) or not classification["guidance"]:
        raise ValueError("classification.guidance is required")
    if classification["provider"] == "openai" and not classification.get("model"):
        raise ValueError("classification.model is required")
    for key, labels in (("type_rules", "types"), ("priority_rules", "priorities")):
        rules = classification.get(key, [])
        if not isinstance(rules, list) or any(
            not isinstance(rule, dict) or rule.get("label") not in classification[labels]
            or not isinstance(rule.get("terms"), list) or not rule["terms"]
            or not all(isinstance(term, str) and term for term in rule["terms"])
            for rule in rules
        ):
            raise ValueError(f"Invalid classification.{key}")
    if notifications["enabled"] and any(not (routes.get(t) or routes.get("default"))
                                        for t in classification["types"]):
        raise ValueError("Every classification type needs a notification route or default")
    if set(overrides) - set(classification["priorities"]):
        raise ValueError("Notification priority routes must use configured priorities")
    scheduling = config.get("scheduling")
    if not isinstance(scheduling, dict) or not isinstance(scheduling.get("enabled"), bool):
        raise ValueError("scheduling.enabled is required")
    try:
        ZoneInfo(scheduling["timezone"])
    except (KeyError, TypeError, ValueError, ZoneInfoNotFoundError):
        raise ValueError("Invalid scheduling.timezone; install tzdata") from None
    if scheduling.get("source_field") and scheduling["source_field"] not in fields:
        raise ValueError("scheduling.source_field must reference a configured field")
    for key in ("lookback_days", "min_history_days", "min_delta", "anomaly_report_days", "top_sources"):
        if type(scheduling.get(key)) is not int or not 1 <= scheduling[key] <= 365:
            raise ValueError(f"Invalid scheduling.{key}")
    if scheduling["min_history_days"] > scheduling["lookback_days"]:
        raise ValueError("Minimum history cannot exceed lookback")
    if not isinstance(scheduling.get("anomaly_z"), (int, float)) or not 0 < scheduling["anomaly_z"] <= 20:
        raise ValueError("Invalid scheduling.anomaly_z")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Validate a site configuration")
    parser.add_argument("config", nargs="?", type=Path, default=Path("config.yaml"))
    parser.add_argument("--env", type=Path, default=Path(".env"))
    args = parser.parse_args()
    try:
        load_config(args.config, args.env)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Configuration invalid: {exc}\n")
    print("Configuration structure valid. External credentials and services were not checked.")
