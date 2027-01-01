"""Classify legacy stored leads using their existing rows and submission IDs."""

import argparse
from pathlib import Path

from .config import load_config
from .google_storage import create_adapters
from .storage import LeadStorage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", nargs="?", type=Path, default=Path("config.yaml"))
    parser.add_argument("--apply", action="store_true", help="Call the classifier and write changes")
    args = parser.parse_args()
    config = load_config(args.config)
    ledger, sheets = create_adapters(config)
    storage = LeadStorage(ledger, sheets)
    site = config["site"]
    destination = {key: config["storage"]["sheets"][key] for key in ("spreadsheet_id", "tab")}
    found = completed = failed = 0
    for record in ledger.records():
        lead = record["lead"]
        if (lead["site"] != site["name"] or lead.get("form_id") != site.get("contact_form_7_id")
                or record["destination"] != destination or "classification" in lead):
            continue
        found += 1
        if args.apply:
            try:
                storage.store(lead, config, notify=False)
                completed += 1
            except Exception:
                failed += 1
    print(f"Unclassified: {found}; completed: {completed}; failed: {failed}")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
