"""Retry pending Sheets writes from the durable Firestore ledger."""

import argparse
from pathlib import Path

from .config import load_config
from .google_storage import create_adapters
from .storage import LeadStorage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", nargs="?", type=Path, default=Path("config.yaml"))
    args = parser.parse_args()
    config = load_config(args.config)
    ledger, sheets = create_adapters(config)
    storage = LeadStorage(ledger, sheets)
    site = config["site"]
    destination = {key: config["storage"]["sheets"][key] for key in ("spreadsheet_id", "tab")}
    completed = failed = 0
    for record in ledger.pending():
        lead = record["lead"]
        if (lead["site"] != site["name"] or lead.get("form_id") != site.get("contact_form_7_id")
                or record["destination"] != destination):
            continue
        try:
            storage.store({k: v for k, v in lead.items() if k != "classification"}, config)
            completed += 1
        except Exception:
            failed += 1
    print(f"Reconciled: {completed}; failed: {failed}")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
