"""Provision the configured empty Sheets tab and Firestore row counter."""

import argparse
from pathlib import Path

from .config import load_config
from .google_storage import create_adapters


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", nargs="?", type=Path, default=Path("config.yaml"))
    args = parser.parse_args()
    config = load_config(args.config)
    ledger, sheets = create_adapters(config)
    destination = config["storage"]["sheets"]
    destination = {key: destination[key] for key in ("spreadsheet_id", "tab")}
    if not destination["spreadsheet_id"]:
        parser.error("Set the spreadsheet ID before provisioning")
    sheets.provision(destination, ledger)
    print("Sheet headers and Firestore counter are ready.")


if __name__ == "__main__":
    main()
