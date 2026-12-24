"""US Compliance & Recall Risk API — FastAPI entry point.

RapidAPI / API.market / Zyla ready: every business endpoint is a plain JSON POST
and the OpenAPI 3.1 schema is served at /openapi.json (a static copy lives in
docs/openapi.json, with stable operationIds that become MCP tool names).
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from typing import Any, Iterator

import httpx
from fastapi import Body, Depends, FastAPI, HTTPException, Request

from . import API_NAME, __version__
from .schemas import BatchRequest, RiskCheckRequest, SearchRequest
from .scoring import (
    InputError,
    SourceUnavailable,
    batch_screen_core,
    risk_check_core,
    search_core,
)
from .sources import USER_AGENT, SourceClient

DESCRIPTION = """
**Screen any product, brand, UPC or model against US recall data from five official free government feeds in one call.**

US Compliance & Recall Risk API unifies FDA food, drug and medical-device enforcement reports (openFDA),
CPSC consumer product recalls (SaferProducts) and NHTSA vehicle recalls into one **risk score (0–100)** with
an auditable point breakdown and a concrete seller / e-commerce / procurement action recommendation.

### What you get

- **`risk_score` (0–100)** + `risk_band` (`none` / `low` / `medium` / `high` / `critical`) computed from
  identifier matches (brand, product name, UPC, model number), recall class (FDA Class I/II/III) and recency.
- **`action_required`** — concrete next step (`STOP_SALE_AND_QUARANTINE` → `HOLD_AND_VERIFY` →
  `REVIEW_AND_MONITOR` → `MONITOR` → `NO_ACTION`) with 1–4 steps for sellers, e-commerce and buyers.
- **`recall_classes`** — Class I / II / III / unclassified counts for the **last 90 days** and the **last 365 days**
  with the class weights used in the score (CPSC/NHTSA publish no official class, so a transparent
  heuristic severity is applied and labelled in `severity_basis`).
- **`affected_regions`** — normalized distribution regions (United States, Canada, International, …) and `region_scope`.
- **`matched_recalls`** — compact recall records with official source URL, matched identifiers and points.
- **`risk_breakdown`** — the scoring formula, per-recall components and the scoring model constants.

### Endpoints

| Method | Path | operationId (MCP tool name) | Purpose |
| --- | --- | --- | --- |
| GET | `/health` | `health_check` | Liveness probe |
| GET | `/` | `service_index` | Service metadata + endpoint list |
| POST | `/v1/risk-check` | `compliance_risk_check` | Risk score + action recommendation for one product |
| POST | `/v1/recalls/search` | `search_recall_records` | Search normalized recall records by keyword / brand / UPC / model / class |
| POST | `/v1/batch-screen` | `batch_screen_products` | Screen up to 50 SKUs in one call |

### Sources (all public, keyless, no login)

openFDA food / drug / device enforcement (`api.fda.gov`), CPSC SaferProducts (`saferproducts.gov`),
NHTSA vehicle recalls (`api.nhtsa.gov`). Stateless: nothing is stored between calls.

### Notes and honest limits

- Informational screening only — not legal advice. Always verify against the official notice (each recall carries its `url`).
- CPSC keyword search reads the full recall feed for the window and matches locally on title, product names,
  hazards and description (the SaferProducts REST API has no hazard filter).
- NHTSA has no keyword search endpoint: outside `model_year` lookups it is scanned newest-first with a bounded
  `nhtsa_scan` block in `evidence` (by default up to 3 pages / 300 records or a ~6 s budget). When that scan does
  not reach the start of the window, `partial` is `true` with a `partial_reasons` note and a clean no-recall
  result is reported as `INCOMPLETE_COVERAGE` instead of `NO_ACTION`.
- FDA enforcement records are limited to the most recent 100 matches per source per call.
- Not affiliated with the FDA, CPSC or NHTSA. FDA, CPSC and NHTSA are US government agencies.
"""

from .openapi_examples import RESPONSE_EXAMPLES


app = FastAPI(
    title="US Compliance & Recall Risk API",
    version=__version__,
    description=DESCRIPTION,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    contact={"name": "US Compliance & Recall Risk API"},
    license_info={"name": "Commercial API - API.market listing"},
    servers=[{"url": "/", "description": "Current host (API.market gateway or direct deployment)"}],
    openapi_tags=[
        {"name": "health", "description": "Liveness and service info"},
        {"name": "compliance", "description": "Recall risk scoring, recall search and batch screening"},
        {"name": "recalls", "description": "Search normalized US recall records"},
    ],
)

def _install_openapi_examples(application: FastAPI) -> None:
    """Attach media-type-level 200 response examples (trimmed real live responses, 2026-12-25)."""
    base_openapi = application.openapi

    def custom_openapi():
        if application.openapi_schema:
            return application.openapi_schema
        schema = base_openapi()
        paths = schema.get("paths", {})
        for key, example in RESPONSE_EXAMPLES.items():
            method, _, path = key.partition(" ")
            operation = (paths.get(path) or {}).get(method.lower())
            if operation is None:
                continue
            responses = operation.setdefault("responses", {})
            content = responses.setdefault("200", {}).setdefault("content", {}).setdefault("application/json", {})
            content.setdefault("example", example)
        return schema

    application.openapi = custom_openapi


_install_openapi_examples(app)



def verify_proxy_secret(request: Request) -> None:
    """Optional RapidAPI gateway check.

    When ``RAPIDAPI_PROXY_SECRET`` is set in the environment, requests must carry the matching
    ``X-RapidAPI-Proxy-Secret`` header (RapidAPI sends this automatically for secret-protected APIs).
    When the variable is unset the check is disabled. The header is read from the raw
    request so it does not appear as an input parameter in the public OpenAPI schema.
    """
    expected = os.environ.get("RAPIDAPI_PROXY_SECRET")
    if not expected:
        return
    supplied = request.headers.get("X-RapidAPI-Proxy-Secret")
    if not supplied or supplied != expected:
        raise HTTPException(status_code=401, detail="Invalid or missing X-RapidAPI-Proxy-Secret header.")


def get_source_client() -> Iterator[SourceClient]:
    """FastAPI dependency: an httpx-backed source client scoped to one request.

    Tests override this dependency with an ``httpx.MockTransport`` client.
    """
    timeout = httpx.Timeout(20.0, connect=8.0)
    with httpx.Client(
        timeout=timeout,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        follow_redirects=True,
    ) as http:
        yield SourceClient(http)


def _envelope(endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "api_version": __version__,
        "service": API_NAME,
        "endpoint": endpoint,
        "request_id": uuid.uuid4().hex[:12],
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        **payload,
    }


def _handle_errors(fn, *args, **kwargs) -> dict[str, Any]:
    try:
        return fn(*args, **kwargs)
    except InputError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except SourceUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get(
    "/",
    tags=["health"],
    summary="Service index",
    operation_id="service_index",
    description="Service metadata, version, endpoint list and usage notes.",
)
def root() -> dict[str, Any]:
    return {
        "service": API_NAME,
        "name": "US Compliance & Recall Risk API",
        "version": __version__,
        "description": "Unified US recall risk scoring (openFDA food/drug/device + CPSC + NHTSA) for sellers, e-commerce and AI agents.",
        "docs": "/docs",
        "openapi": "/openapi.json",
        "endpoints": [
            "GET /health",
            "POST /v1/risk-check",
            "POST /v1/recalls/search",
            "POST /v1/batch-screen",
        ],
        "sources": ["openfda_food", "openfda_drug", "openfda_device", "cpsc", "nhtsa"],
        "disclaimer": "Informational screening only — not legal advice. Verify against the official FDA / CPSC / NHTSA notice.",
    }


@app.get(
    "/health",
    tags=["health"],
    summary="Health check",
    operation_id="health_check",
    description="Liveness probe. Returns status, service name, version and the live source list.",
)
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": API_NAME,
        "version": __version__,
        "sources": ["openfda_food", "openfda_drug", "openfda_device", "cpsc", "nhtsa"],
    }


@app.post(
    "/v1/risk-check",
    tags=["compliance"],
    summary="Recall risk score + action recommendation for one product",
    operation_id="compliance_risk_check",
    description=(
        "Match brand / product / UPC / model against openFDA (food, drug, device), CPSC and NHTSA recalls. "
        "Returns `risk_score` (0–100), `risk_band`, `action_required` (code + steps), `recall_classes` "
        "(Class I/II/III/unclassified counts for the last 90 days and last 365 days with weights), "
        "`affected_regions`, `worst_recall`, compact `matched_recalls` and an auditable `risk_breakdown`. "
        "At least one of `brand`, `product`, `upc`, `model` is required."
    ),
    dependencies=[Depends(verify_proxy_secret)],
    response_description="Risk score, band, action recommendation, class counts (90d/1y), affected regions, matched recalls and point breakdown.",
)
def risk_check(
    request: RiskCheckRequest = Body(...),
    sc: SourceClient = Depends(get_source_client),
) -> dict[str, Any]:
    payload = _handle_errors(
        risk_check_core,
        sc,
        ids_raw={
            "brand": request.brand,
            "product": request.product,
            "upc": request.upc,
            "model": request.model,
        },
        categories=request.category,
        sources=request.sources,
        lookback_days=request.lookback_days,
        model_year=request.model_year,
        include_recalls=request.include_recalls,
        max_recalls=request.max_recalls,
    )
    return _envelope("risk_check", payload)


@app.post(
    "/v1/recalls/search",
    tags=["recalls"],
    summary="Search normalized US recall records",
    operation_id="search_recall_records",
    description=(
        "Search normalized recall records from openFDA (food/drug/device), CPSC and NHTSA by keyword, brand, "
        "product, UPC, model, class or severity within a date window. At least one criterion "
        "(`keywords`, `brand`, `product`, `upc`, `model`) is required. Returns `total_matched`, `returned`, "
        "`truncated` and the `recalls` list (newest first by default, `sort=severity` for Class I first)."
    ),
    dependencies=[Depends(verify_proxy_secret)],
    response_description="Normalized recall records with class, severity, date, brand, hazard, remedy, regions and official URL.",
)
def recalls_search(
    request: SearchRequest = Body(...),
    sc: SourceClient = Depends(get_source_client),
) -> dict[str, Any]:
    payload = _handle_errors(
        search_core,
        sc,
        keywords=request.keywords or [],
        ids_raw={
            "brand": request.brand,
            "product": request.product,
            "upc": request.upc,
            "model": request.model,
        },
        categories=request.category,
        sources=request.sources,
        lookback_days=request.lookback_days,
        since=request.since,
        until=request.until,
        model_year=request.model_year,
        limit=request.limit,
        min_severity=request.min_severity,
        recall_class=request.recall_class,
        sort=request.sort,
    )
    return _envelope("recalls_search", payload)


@app.post(
    "/v1/batch-screen",
    tags=["compliance"],
    summary="Screen up to 50 SKUs for recall risk in one call",
    operation_id="batch_screen_products",
    description=(
        "Run the same recall risk score for 1–50 products (`items[]` with sku, brand, product, upc, model, "
        "model_year). Returns per-item risk_score, risk_band, action_required, recall_classes and "
        "affected_regions plus a summary (band counts, highest score, items requiring action). "
        "Identical source queries inside one batch are cached and shared."
    ),
    dependencies=[Depends(verify_proxy_secret)],
    response_description="Per-SKU risk results sorted by risk score, plus batch summary and source evidence.",
)
def batch_screen(
    request: BatchRequest = Body(...),
    sc: SourceClient = Depends(get_source_client),
) -> dict[str, Any]:
    payload = _handle_errors(
        batch_screen_core,
        sc,
        items=[item.model_dump() for item in request.items],
        categories=request.category,
        sources=request.sources,
        lookback_days=request.lookback_days,
        include_recalls=request.include_recalls,
        max_recalls=request.max_recalls,
    )
    return _envelope("batch_screen", payload)
