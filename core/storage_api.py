"""Authenticated internal storage endpoint for the n8n intake workflow."""

import json
import logging
import secrets
from datetime import date
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from .config import load_config, read_env
from .classifier import ClassificationError
from .jobs import InvalidSummaryDate, run_daily, run_dispatch
from .google_storage import create_adapters
from .storage import InvalidLead, LeadStorage, StorageConflict

logger = logging.getLogger(__name__)


def load_registry(paths):
    registry = {}
    sheet_projects = {}
    for path in paths:
        config = load_config(Path(path))
        if config["classification"]["provider"] == "openai" and not config["classification"].get("api_key"):
            raise ValueError("LLM_API_KEY is required for the OpenAI classifier")
        key = (config["site"]["name"], config["site"].get("contact_form_7_id"))
        if key in registry:
            raise ValueError("Duplicate site/form configuration")
        sheets = config["storage"]["sheets"]
        project = config["storage"]["database"].get("project_id")
        if not sheets.get("spreadsheet_id") or not project:
            raise ValueError("Spreadsheet ID and Firebase project ID are required")
        sheet_key = (sheets["spreadsheet_id"], sheets["tab"])
        if sheet_projects.setdefault(sheet_key, project) != project:
            raise ValueError("A sheet destination must use a single Firestore project")
        registry[key] = (config, LeadStorage(*create_adapters(config)))
    if not registry:
        raise ValueError("At least one storage configuration is required")
    return registry


def create_app(registry=None, api_key=None):
    env = read_env(Path(".env"))
    api_key = api_key or env.get("STORAGE_API_KEY")
    if not api_key or len(api_key) < 32:
        raise ValueError("STORAGE_API_KEY must contain at least 32 characters")
    if registry is None:
        paths = [p.strip() for p in env.get("STORAGE_CONFIGS", "config.yaml").split(",") if p.strip()]
        registry = load_registry(paths)
    app = FastAPI(title="Lead storage", docs_url=None, redoc_url=None, openapi_url=None)

    def authenticate(x_storage_key: str | None = Header(default=None)):
        if not x_storage_key or not secrets.compare_digest(x_storage_key.encode(), api_key.encode()):
            raise HTTPException(401, "Unauthorized")

    @app.get("/healthz")
    def health():
        return {"status": "ready"}

    @app.post("/jobs/daily", dependencies=[Depends(authenticate)])
    def daily(day: date | None = None):
        try:
            return run_daily(registry, day=day)
        except InvalidSummaryDate:
            raise HTTPException(400, "Summary date must be a completed local day") from None
        except Exception:
            logger.error("Daily summary job failed")
            raise HTTPException(503, "Daily summary job failed") from None

    @app.post("/jobs/dispatch-test", dependencies=[Depends(authenticate)])
    def dispatch():
        try:
            result = run_dispatch(registry)
        except Exception:
            logger.error("Test notification job failed")
            raise HTTPException(503, "Test notification job failed") from None
        if result["failed"]:
            raise HTTPException(503, "Some test notifications failed; retry later")
        return result

    @app.post("/leads", dependencies=[Depends(authenticate)])
    async def store(request: Request):
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 1_000_000:
                raise HTTPException(413, "Payload too large")
            body.extend(chunk)
        try:
            lead = json.loads(body)
        except (ValueError, UnicodeDecodeError):
            raise HTTPException(400, "Invalid JSON") from None
        if not isinstance(lead, dict) or not isinstance(lead.get("site"), str):
            raise HTTPException(422, "Invalid lead")
        form = lead.get("form_id")
        if form is not None and not isinstance(form, str):
            raise HTTPException(422, "Invalid form ID")
        entry = registry.get((lead["site"], form))
        if not entry:
            raise HTTPException(422, "Unknown site or form")
        config, storage = entry
        try:
            return await run_in_threadpool(storage.store, lead, config)
        except InvalidLead as exc:
            raise HTTPException(422, str(exc)) from None
        except StorageConflict:
            raise HTTPException(409, "Submission conflict or sheet changed") from None
        except ClassificationError:
            logger.error("Lead classification failed; retry with the same submission ID")
            raise HTTPException(503, "Classification unavailable; retry with the same submission ID") from None
        except Exception:
            # Do not include exception text, request bodies or credentials in logs.
            logger.error("Lead storage failed; retry with the same submission ID")
            raise HTTPException(503, "Storage unavailable; retry with the same submission ID") from None

    return app
