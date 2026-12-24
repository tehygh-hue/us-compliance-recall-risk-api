"""pytest suite for the US Compliance & Recall Risk API.

- Unit tests: matching + scoring math (deterministic, fixed `today`).
- Integration tests: FastAPI endpoints with all five upstream feeds mocked
  through ``httpx.MockTransport`` (fixtures recorded from the live APIs).
- Live smoke tests (``@pytest.mark.live``): hit the real openFDA / CPSC / NHTSA
  APIs through the running app. Deselect with ``-m "not live"``.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app, get_source_client
from app.scoring import (
    ACCUMULATION_FACTOR,
    CLASS_POINTS,
    SEVERITY_POINTS,
    _band_for_score,
    evaluate_records,
    match_record,
    risk_check_core,
)
from app.sources import SourceClient, clear_cache

FIXTURES = Path(__file__).parent / "fixtures"


def _load(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


OPENFDA_FOOD = _load("openfda_food_smith.json")
OPENFDA_DRUG = _load("openfda_drug_teva.json")
OPENFDA_DEVICE = _load("openfda_device_medtronic.json")
CPSC_VULY = _load("cpsc_vuly.json")
CPSC_LITHIUM = _load("cpsc_lithium.json")
NHTSA_FLAT = _load("nhtsa_flat.json")
NHTSA_VEHICLE = _load("nhtsa_vehicle_tesla.json")

CPSC_ROWS = CPSC_VULY + CPSC_LITHIUM
CPSC_HAZARD_BATTERY = _load("cpsc_hazard_battery.json")


# --------------------------------------------------------------------------- #
# Mock upstream (mirrors the real feeds closely enough for the engine)
# --------------------------------------------------------------------------- #
class FakeSources:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.fail_paths: set[str] = set()  # e.g. {"/device/enforcement.json"}
        self.fail_hosts: set[str] = set()  # e.g. {"api.nhtsa.gov"}
        self.extra_cpsc: list[dict[str, Any]] = []  # extra CPSC rows for a single test
        self.nhtsa_flat_rows: list[dict[str, Any]] = NHTSA_FLAT["results"]

    # ---- helpers ------------------------------------------------------- #
    def _should_fail(self, request: httpx.Request) -> bool:
        host = request.url.host or ""
        path = request.url.path or ""
        if "all" in self.fail_paths or host in self.fail_hosts:
            return True
        return path in self.fail_paths

    @staticmethod
    def _cpsc_field(row: dict[str, Any], field: str) -> str:
        if field == "RecallTitle":
            return str(row.get("Title") or "")
        if field == "RecallDescription":
            return str(row.get("Description") or "")
        if field == "ProductName":
            return " ".join(
                f"{p.get('Name', '')} {p.get('Description', '')}" for p in row.get("Products") or []
            )
        if field == "Manufacturer":
            return " ".join(m.get("Name", "") for m in row.get("Manufacturers") or [])
        if field == "UPC":
            return " ".join(u.get("UPC", "") for u in row.get("ProductUPCs") or [])
        if field == "RecallNumber":
            return str(row.get("RecallNumber") or "")
        if field == "Hazard":
            return " ".join(h.get("Name", "") for h in row.get("Hazards") or [])
        if field == "Retailer":
            return " ".join(r.get("Name", "") for r in row.get("Retailers") or [])
        if field == "Importer":
            return " ".join(r.get("Name", "") for r in row.get("Importers") or [])
        if field == "Distributor":
            return " ".join(r.get("Name", "") for r in row.get("Distributors") or [])
        return ""

    def _cpsc(self, params: dict[str, str]) -> list[dict[str, Any]]:
        rows = list(CPSC_ROWS) + list(self.extra_cpsc)
        start = params.get("RecallDateStart")
        end = params.get("RecallDateEnd")
        if start:
            rows = [r for r in rows if str(r.get("RecallDate", ""))[:10] >= start]
        if end:
            rows = [r for r in rows if str(r.get("RecallDate", ""))[:10] <= end]
        for field in (
            "RecallTitle",
            "RecallDescription",
            "ProductName",
            "Manufacturer",
            "Retailer",
            "Importer",
            "Distributor",
            "UPC",
            "RecallNumber",
            "Hazard",
        ):
            if field in params and params[field]:
                needle = params[field].lower()
                rows = [r for r in rows if needle in self._cpsc_field(r, field).lower()]
        return rows

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(str(request.url))
        if self._should_fail(request):
            raise httpx.ConnectError("simulated upstream failure", request=request)

        host = request.url.host or ""
        path = request.url.path or ""
        params = {k: v for k, v in request.url.params.items()}

        # ---- openFDA ---------------------------------------------------- #
        if host == "api.fda.gov":
            search = params.get("search", "").lower()
            limit = int(params.get("limit", "100"))
            if path == "/food/enforcement.json":
                if "smith" in search or "lullaby" in search:
                    return httpx.Response(200, json={**OPENFDA_FOOD, "results": OPENFDA_FOOD["results"][:limit]})
                return httpx.Response(404, json={"error": {"code": "NOT_FOUND", "message": "No matches found!"}})
            if path == "/drug/enforcement.json":
                if "teva" in search:
                    return httpx.Response(200, json={**OPENFDA_DRUG, "results": OPENFDA_DRUG["results"][:limit]})
                return httpx.Response(404, json={"error": {"code": "NOT_FOUND", "message": "No matches found!"}})
            if path == "/device/enforcement.json":
                if "medtronic" in search or "763000643430" in search:
                    return httpx.Response(200, json={**OPENFDA_DEVICE, "results": OPENFDA_DEVICE["results"][:limit]})
                return httpx.Response(404, json={"error": {"code": "NOT_FOUND", "message": "No matches found!"}})
            return httpx.Response(400, json={"error": {"code": "BAD_REQUEST", "message": "unexpected path"}})

        # ---- CPSC ------------------------------------------------------- #
        if host == "www.saferproducts.gov":
            return httpx.Response(200, json=self._cpsc(params))

        # ---- NHTSA ------------------------------------------------------ #
        if host == "api.nhtsa.gov":
            if "recallsByVehicle" in path:
                make = params.get("make", "").lower()
                if "tesla" in make:
                    return httpx.Response(200, json=NHTSA_VEHICLE)
                return httpx.Response(200, json={"Count": 0, "Message": "Results returned successfully", "results": []})
            if path == "/recalls":
                offset = int(params.get("offset", "0"))
                max_rows = int(params.get("max", "100"))
                rows = self.nhtsa_flat_rows[offset : offset + max_rows]
                return httpx.Response(200, json={"meta": NHTSA_FLAT["meta"], "results": rows})
            return httpx.Response(404, json={"error": "not found"})

        return httpx.Response(599, json={"error": f"unexpected host {host}"})

    def client(self) -> SourceClient:
        http = httpx.Client(transport=httpx.MockTransport(self.handle), headers={"User-Agent": "pytest"})
        return SourceClient(http)


@pytest.fixture(autouse=True)
def _clear_cache():
    clear_cache()
    yield
    clear_cache()


@pytest.fixture
def fake() -> FakeSources:
    return FakeSources()


@pytest.fixture
def client(fake: FakeSources):
    def _override() -> SourceClient:
        return fake.client()

    app.dependency_overrides[get_source_client] = _override
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


# --------------------------------------------------------------------------- #
# Pure-unit helpers: synthetic records
# --------------------------------------------------------------------------- #
TODAY = date(2026, 12, 23)


def _rec(**overrides: Any) -> dict[str, Any]:
    base = {
        "id": "openfda_food:T-0001",
        "source": "openfda_food",
        "source_name": "FDA Food Enforcement (openFDA)",
        "category": "food",
        "recall_id": "T-0001",
        "title": "Acme Foods: Acme Widget Snack",
        "product_name": "Acme Widget Snack",
        "brand": "Acme Foods",
        "product_description": "Acme Widget Snack, 12 oz bag",
        "hazard": "Undeclared milk allergen",
        "remedy": "",
        "recall_class": "Class II",
        "severity": "medium",
        "severity_basis": "FDA enforcement classification: Class II",
        "recall_date": "2026-12-01",
        "status": "Ongoing",
        "units_affected": "",
        "distribution": "Nationwide",
        "affected_regions": ["United States"],
        "region_scope": "national",
        "upc": [],
        "models": [],
        "codes": "",
        "url": "https://example.test/T-0001",
    }
    base.update(overrides)
    return base


# --------------------------------------------------------------------------- #
# Unit tests: matching
# --------------------------------------------------------------------------- #
def test_match_identifier_confidence_levels():
    rec = _rec(
        codes="UDI-DI 00763000643430",
        models=["MMT-1809"],
        upc=[],
        brand="Medtronic MiniMed, Inc.",
        title="Medtronic MiniMed: MiniMed 720G Insulin Pump (MMT-1809)",
        product_name="MiniMed 720G Insulin Pump",
        product_description="MiniMed 720G Insulin Pump MMT-1809, MMT-1810",
    )

    matched, conf = match_record(rec, {"upc": "763000643430"})
    assert matched == ["upc"] and conf == 1.0

    matched, conf = match_record(rec, {"model": "MMT-1809"})
    assert matched == ["model"] and conf == 0.9

    matched, conf = match_record(rec, {"brand": "Medtronic"})
    assert matched == ["brand"] and conf == 0.85

    matched, conf = match_record(rec, {"product": "MiniMed 720G Insulin Pump"})
    assert matched == ["product"] and conf == 0.8

    # brand + product -> +0.05 multi-identifier bonus
    matched, conf = match_record(rec, {"brand": "Medtronic", "product": "MiniMed 720G Insulin Pump"})
    assert set(matched) == {"brand", "product"} and conf == 0.9

    # brand + product + upc -> capped at 1.0
    matched, conf = match_record(rec, {"brand": "Medtronic", "product": "MiniMed 720G Insulin Pump", "upc": "763000643430"})
    assert set(matched) == {"brand", "product", "upc"} and conf == 1.0


def test_match_partial_product_and_no_match():
    rec = _rec()
    matched, conf = match_record(rec, {"product": "Acme Widget Snack 12 oz"})
    # tokens: acme, widget, snack, 12, oz -> all present in title/description -> 0.8
    assert matched == ["product"] and conf == 0.8

    matched, conf = match_record(rec, {"product": "Acme Widget Chili"})
    # 2/3 tokens -> partial 0.6
    assert matched == ["product"] and conf == 0.6

    matched, conf = match_record(rec, {"product": "Totally Different Thing"})
    assert matched == [] and conf == 0.0

    assert match_record(rec, {"brand": "Acmee"})[0] == []
    assert match_record(rec, {"model": "ZZZ-9999"})[0] == []


def test_match_respects_word_boundaries():
    rec = _rec(brand="Smith Teamaker, LLC", title="Smith Teamaker: Wellness Tea")
    assert match_record(rec, {"brand": "Smit"})[0] == []  # no partial-token brand match
    assert match_record(rec, {"brand": "Smith Teamaker"})[0] == ["brand"]
    # multi-token brand without the full phrase still matches when >=2 tokens hit
    assert match_record(rec, {"brand": "Smith Teamaker LLC"})[0] == ["brand"]


# --------------------------------------------------------------------------- #
# Unit tests: scoring
# --------------------------------------------------------------------------- #
def test_class_and_severity_base_points():
    assert CLASS_POINTS == {"Class I": 60.0, "Class II": 38.0, "Class III": 10.0}
    assert SEVERITY_POINTS == {"high": 45.0, "medium": 28.0, "low": 12.0}

    c1 = _rec(recall_class="Class I", severity="high")
    m = evaluate_records([c1], {"brand": "Acme Foods"}, today=TODAY)
    assert m[0]["base_points"] == 60.0 and m[0]["points"] == 51.0  # 60 × 1.0 × 0.85

    uncl = _rec(recall_class=None, severity="high")
    m = evaluate_records([uncl], {"brand": "Acme Foods"}, today=TODAY)
    assert m[0]["base_points"] == 45.0 and m[0]["points"] == 38.25  # 45 × 1.0 × 0.85

    uncl_med = _rec(recall_class=None, severity="medium")
    assert evaluate_records([uncl_med], {"brand": "Acme Foods"}, today=TODAY)[0]["points"] == 23.8


def test_recency_multiplier_windows():
    recent = _rec(recall_date=(TODAY - timedelta(days=30)).isoformat())  # 90d window
    within_year = _rec(recall_date=(TODAY - timedelta(days=120)).isoformat())  # 1y window
    older = _rec(recall_date=(TODAY - timedelta(days=400)).isoformat())

    for rec, expected_mult, expected_band in (
        (recent, 1.0, "last_90_days"),
        (within_year, 0.55, "last_365_days"),
        (older, 0.25, "older"),
    ):
        m = evaluate_records([rec], {"brand": "Acme Foods"}, today=TODAY)[0]
        assert m["recency_multiplier"] == expected_mult
        assert m["recency_band"] == expected_band
        assert m["points"] == round(38.0 * expected_mult * 0.85, 2)

    # boundary: exactly 90 days ago is still the 90-day window; 91 is not
    b90 = _rec(recall_date=(TODAY - timedelta(days=90)).isoformat())
    b91 = _rec(recall_date=(TODAY - timedelta(days=91)).isoformat())
    assert evaluate_records([b90], {"brand": "Acme Foods"}, today=TODAY)[0]["recency_band"] == "last_90_days"
    assert evaluate_records([b91], {"brand": "Acme Foods"}, today=TODAY)[0]["recency_band"] == "last_365_days"


def test_band_thresholds():
    cases = {0: "none", 1: "low", 12: "low", 13: "medium", 39: "medium", 40: "high", 69: "high", 70: "critical", 100: "critical"}
    for score, band in cases.items():
        assert _band_for_score(score) == band


def test_score_accumulation_and_band_mapping():
    # build records with identical dates so only class differs
    def run(classes: list[str]) -> tuple[int, str, list[float]]:
        records = [_rec(id=f"x:{i}", recall_id=f"R{i}", recall_class=c) for i, c in enumerate(classes)]
        m = evaluate_records(records, {"brand": "Acme Foods"}, today=TODAY)
        top = m[0]["points"]
        rest = sum(x["points"] for x in m[1:])
        raw = top + ACCUMULATION_FACTOR * rest
        score = int(min(100, max(1, round(raw + 1e-9))))
        return score, _band_for_score(score), [x["points"] for x in m]

    score, band, _ = run(["Class I"])
    assert score == 51 and band == "high"

    score, band, _ = run(["Class I", "Class I", "Class I"])
    assert score == 87 and band == "critical"  # 51 + 0.35 × 102 = 86.7

    score, band, _ = run(["Class II"])
    assert score == 32 and band == "medium"

    score, band, _ = run(["Class II", "Class II"])
    assert score == 44 and band == "high"  # 32.3 + 0.35 × 32.3 = 43.6 -> 44

    score, band, _ = run(["Class III"])
    assert score == 9 and band == "low"  # 10 × 0.85 = 8.5

    assert _band_for_score(0) == "none"


def test_upc_matches_udi_digits_in_codes():
    rec = _rec(
        source="openfda_device",
        codes="3930M74 UDI-DI 00763000643430, 00763000643447",
        brand="Medtronic, Inc.",
        title="Medtronic, Inc.: OmniaSecure Model 3930M74",
    )
    matched, conf = match_record(rec, {"upc": "763000643430"})
    assert matched == ["upc"] and conf == 1.0
    # leading-zero mismatch still matches on the 12-digit core
    assert match_record(rec, {"upc": "0763000643430"})[0] == ["upc"]
    assert match_record(rec, {"upc": "999999999999"})[0] == []


def test_evaluate_ignores_unmatched_and_sorts_by_points():
    a = _rec(id="a", recall_id="A", recall_class="Class III", brand="Acme Foods")
    b = _rec(id="b", recall_id="B", recall_class="Class I", brand="Acme Foods")
    c = _rec(id="c", recall_id="C", recall_class="Class I", brand="Other Brand", title="Other Brand: X", product_name="X")
    m = evaluate_records([a, b, c], {"brand": "Acme Foods"}, today=TODAY)
    assert [x["record"]["recall_id"] for x in m] == ["B", "A"]


# --------------------------------------------------------------------------- #
# API tests: health / index / openapi
# --------------------------------------------------------------------------- #
def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "ok"
    assert j["service"] == "us-compliance-recall-risk"
    assert j["version"] == "1.0.0"
    assert j["sources"] == ["openfda_food", "openfda_drug", "openfda_device", "cpsc", "nhtsa"]


def test_service_index(client):
    r = client.get("/")
    assert r.status_code == 200
    j = r.json()
    assert j["service"] == "us-compliance-recall-risk"
    assert "POST /v1/risk-check" in j["endpoints"]
    assert "POST /v1/recalls/search" in j["endpoints"]
    assert "POST /v1/batch-screen" in j["endpoints"]
    assert j["openapi"] == "/openapi.json"


def test_openapi_schema_and_operation_ids(client):
    r = client.get("/openapi.json")
    assert r.status_code == 200
    spec = r.json()
    assert spec["openapi"].startswith("3.1")
    assert spec["info"]["title"] == "US Compliance & Recall Risk API"
    ops = {}
    for path, methods in spec["paths"].items():
        for method, op in methods.items():
            if isinstance(op, dict) and "operationId" in op:
                ops[op["operationId"]] = (method.upper(), path)
    assert ops["health_check"] == ("GET", "/health")
    assert ops["compliance_risk_check"] == ("POST", "/v1/risk-check")
    assert ops["search_recall_records"] == ("POST", "/v1/recalls/search")
    assert ops["batch_screen_products"] == ("POST", "/v1/batch-screen")
    assert ops["service_index"] == ("GET", "/")
    # schemas the marketplaces will generate MCP tools from
    for model in ("RiskCheckRequest", "SearchRequest", "BatchRequest", "BatchItem"):
        assert model in spec["components"]["schemas"]


# --------------------------------------------------------------------------- #
# API tests: /v1/risk-check (mocked upstream)
# --------------------------------------------------------------------------- #
def _days_since(iso: str) -> int:
    today = datetime.now(timezone.utc).date()
    return (today - date.fromisoformat(iso)).days


def test_risk_check_cpsc_vuly_high(client):
    r = client.post(
        "/v1/risk-check",
        json={"brand": "Vuly Play", "product": "Vuly Play Max 2.1 Swing Sets", "category": "consumer_product", "lookback_days": 365},
    )
    assert r.status_code == 200
    j = r.json()

    # envelope
    assert j["api_version"] == "1.0.0"
    assert j["service"] == "us-compliance-recall-risk"
    assert j["endpoint"] == "risk_check"
    assert len(j["request_id"]) == 12
    assert j["generated_at"].endswith("Z")

    # score: high-severity CPSC recall (heuristic), brand + product -> 45 × 1.0 × 0.9 = 40.5 -> 41
    assert j["risk_score"] == 41
    assert j["risk_band"] == "high"
    assert j["action_required"]["code"] == "HOLD_AND_VERIFY"
    assert j["action_required"]["priority"] == "P1_HIGH"
    assert 2 <= len(j["action_required"]["steps"]) <= 4

    # class counts are in the 90-day and 1-year windows
    days = _days_since("2026-12-17")
    expected_90 = 1 if days <= 90 else 0
    expected_1y = 1 if days <= 365 else 0
    assert j["recall_classes"]["last_90_days"] == {"Class I": 0, "Class II": 0, "Class III": 0, "unclassified": expected_90}
    assert j["recall_classes"]["last_365_days"] == {"Class I": 0, "Class II": 0, "Class III": 0, "unclassified": expected_1y}
    assert j["recall_classes"]["worst_class"] == "unclassified"
    assert j["recall_classes"]["weights"]["Class I"] == 1.0

    assert j["affected_regions"] == ["United States", "Canada"]
    assert j["region_scope"] == "national"
    assert j["counts"]["matched_total"] == 1

    worst = j["worst_recall"]
    assert worst["recall_id"] == "27137"
    assert worst["source"] == "cpsc"
    assert worst["severity"] == "high"
    assert worst["recall_class"] is None
    assert set(worst["matched_on"]) == {"brand", "product"}
    assert worst["match_confidence"] == 0.9
    assert worst["risk_points"] == 40.5
    assert worst["url"].startswith("https://www.cpsc.gov/")
    assert "heuristic" in worst["severity_basis"]

    assert len(j["matched_recalls"]) == 1
    assert j["matched_recalls_truncated"] is False

    # breakdown is auditable
    bd = j["risk_breakdown"]
    assert bd["top_recall_points"] == 40.5
    assert bd["additional_recalls_points"] == 0.0
    assert bd["components"][0]["base_points"] == 45.0
    assert bd["components"][0]["recency_multiplier"] == (1.0 if days <= 90 else 0.55)
    assert bd["scoring_model"]["class_points"]["Class I"] == 60.0

    ev = j["evidence"]
    assert ev["sources_checked"] == ["cpsc"]
    assert ev["sources_failed"] == []
    assert ev["partial"] is False
    assert ev["records_scanned"]["cpsc"] == 1
    assert j["disclaimer"].startswith("Informational screening only")


def test_risk_check_openfda_food_brand_classes_and_regions(client):
    r = client.post("/v1/risk-check", json={"brand": "Smith Teamaker", "category": ["food"], "lookback_days": 365})
    assert r.status_code == 200
    j = r.json()

    assert j["evidence"]["sources_checked"] == ["openfda_food"]
    assert j["evidence"]["records_scanned"]["openfda_food"] == 3
    assert j["counts"]["matched_total"] == 3

    # all three fixture records are FDA Class II
    assert j["recall_classes"]["worst_class"] == "Class II"
    assert j["recall_classes"]["last_365_days"]["Class II"] == 3
    assert j["recall_classes"]["last_365_days"]["Class I"] == 0

    # 3 recent Class II brand matches: 32.3 + 0.35 × 64.6 = 54.91 -> 55 -> high
    assert j["risk_score"] == 55
    assert j["risk_band"] == "high"
    assert j["action_required"]["code"] == "HOLD_AND_VERIFY"

    assert "Canada" in j["affected_regions"]
    assert j["affected_regions"][0] == "United States"
    assert j["region_scope"] == "international"

    worst = j["worst_recall"]
    assert worst["recall_class"] == "Class II"
    assert worst["severity"] == "medium"
    assert worst["recall_id"].startswith("H-")
    assert worst["matched_on"] == ["brand"]
    assert worst["risk_points"] == 32.3
    assert "api.fda.gov/food/enforcement.json" in worst["url"]

    # newest first
    dates = [m["recall_date"] for m in j["matched_recalls"]]
    assert dates == sorted(dates, reverse=True)


def test_risk_check_device_upc_priority(client):
    r = client.post(
        "/v1/risk-check",
        json={"brand": "Medtronic", "upc": "763000643430", "category": "device", "lookback_days": 365},
    )
    assert r.status_code == 200
    j = r.json()
    assert j["evidence"]["sources_checked"] == ["openfda_device"]
    assert j["counts"]["matched_total"] == 3  # brand matches all three fixture records

    # the OmniaSecure record is matched by UPC (1.0) + brand -> confidence 1.0 and is the top component
    top = j["risk_breakdown"]["components"][0]
    assert "upc" in top["matched_on"] and "brand" in top["matched_on"]
    assert top["match_confidence"] == 1.0
    assert top["base_points"] == 38.0  # Class II
    assert top["recall_id"].startswith("Z-")


def test_risk_check_vehicle_by_vehicle_endpoint(client):
    r = client.post(
        "/v1/risk-check",
        json={"brand": "Tesla", "product": "Model 3", "model_year": 2024, "category": "vehicle", "lookback_days": 730},
    )
    assert r.status_code == 200
    j = r.json()
    ev = j["evidence"]
    assert ev["sources_checked"] == ["nhtsa"]
    assert ev["nhtsa_scan"]["mode"] == "recalls_by_vehicle"
    assert ev["nhtsa_scan"]["records_returned"] == 5

    ids = [m["recall_id"] for m in j["matched_recalls"]]
    assert "26V445000" in ids
    assert j["risk_band"] in ("low", "medium", "high")
    assert j["action_required"]["code"] in ("MONITOR", "REVIEW_AND_MONITOR", "HOLD_AND_VERIFY")
    assert j["worst_recall"]["source"] == "nhtsa"
    assert "nhtsa.gov/recalls?nhtsaId=" in j["worst_recall"]["url"]


def test_risk_check_nhtsa_flat_scan_default_sources(client):
    r = client.post("/v1/risk-check", json={"brand": "Winnebago", "lookback_days": 365})
    assert r.status_code == 200
    j = r.json()
    ev = j["evidence"]
    assert "nhtsa" in ev["sources_checked"]
    assert ev["nhtsa_scan"]["mode"] == "recent_scan"
    assert ev["nhtsa_scan"]["window_covered"] is True  # mock returns an empty page right after page 1
    assert ev["nhtsa_scan"]["truncated"] is False
    assert ev["nhtsa_scan"]["records_in_window"] == 100

    assert j["counts"]["matched_total"] == 3
    top = j["worst_recall"]
    assert top["source"] == "nhtsa"
    assert top["recall_id"] == "26V837000"
    assert top["matched_on"] == ["brand"]
    assert top["risk_points"] == 23.8  # 28 (NHTSA medium) × 1.0 × 0.85
    assert j["risk_score"] == 40  # 23.8 + 0.35 × (23.8 × 2) = 40.46 -> 40
    assert j["risk_band"] == "high"
    assert j["action_required"]["code"] == "HOLD_AND_VERIFY"


def test_risk_check_no_match_returns_none_band(client):
    r = client.post("/v1/risk-check", json={"brand": "Nonexistent Brand Zzz", "category": ["food", "consumer_product"]})
    assert r.status_code == 200
    j = r.json()
    assert j["risk_score"] == 0
    assert j["risk_band"] == "none"
    assert j["action_required"]["code"] == "NO_ACTION"
    assert j["matched_recalls"] == []
    assert j["worst_recall"] is None
    assert j["counts"]["matched_total"] == 0
    assert j["risk_breakdown"]["top_recall_points"] == 0
    assert j["evidence"]["sources_checked"] == ["openfda_food", "cpsc"]


def test_risk_check_include_recalls_false_and_max_recalls(client):
    r = client.post(
        "/v1/risk-check",
        json={"brand": "Smith Teamaker", "category": "food", "include_recalls": True, "max_recalls": 2},
    )
    j = r.json()
    assert len(j["matched_recalls"]) == 2
    assert j["matched_recalls_truncated"] is True

    r = client.post("/v1/risk-check", json={"brand": "Smith Teamaker", "category": "food", "include_recalls": False})
    j = r.json()
    assert j["matched_recalls"] == []
    assert j["risk_score"] == 55  # scoring unaffected


def test_risk_check_validation_errors(client):
    assert client.post("/v1/risk-check", json={}).status_code == 422
    r = client.post("/v1/risk-check", json={})
    assert "identifier" in r.json()["detail"].lower()

    r = client.post("/v1/risk-check", json={"upc": "12345"})
    assert r.status_code == 422

    r = client.post("/v1/risk-check", json={"brand": "x", "category": ["not_a_category"]})
    assert r.status_code == 422
    assert "category" in r.json()["detail"].lower()

    r = client.post("/v1/risk-check", json={"brand": "x", "sources": ["bogus_source"]})
    assert r.status_code == 422

    assert client.post("/v1/risk-check", json={"brand": "x", "lookback_days": 0}).status_code == 422
    assert client.post("/v1/risk-check", json={"brand": "x", "lookback_days": 9999}).status_code == 422


def test_risk_check_partial_source_failure(client, fake: FakeSources):
    fake.fail_paths = {"/device/enforcement.json"}
    r = client.post("/v1/risk-check", json={"brand": "Smith Teamaker", "category": ["food", "device"]})
    assert r.status_code == 200
    j = r.json()
    assert j["evidence"]["partial"] is True
    assert j["evidence"]["sources_checked"] == ["openfda_food"]
    assert j["evidence"]["sources_failed"][0]["source"] == "openfda_device"
    assert j["risk_score"] == 55


def test_risk_check_all_sources_fail_returns_503(client, fake: FakeSources):
    fake.fail_paths = {"/food/enforcement.json"}
    r = client.post("/v1/risk-check", json={"brand": "Smith Teamaker", "category": "food"})
    assert r.status_code == 503
    assert "All requested sources failed" in r.json()["detail"]


def test_risk_check_uses_cache_for_repeated_calls(client, fake: FakeSources):
    body = {"brand": "Smith Teamaker", "category": "food"}
    r1 = client.post("/v1/risk-check", json=body)
    assert r1.status_code == 200
    calls_after_first = len(fake.calls)
    assert calls_after_first >= 1

    r2 = client.post("/v1/risk-check", json=body)
    assert r2.status_code == 200
    assert len(fake.calls) == calls_after_first  # all upstream responses served from cache
    assert r2.json()["risk_score"] == r1.json()["risk_score"]
    assert r2.json()["request_id"] != r1.json()["request_id"]


# --------------------------------------------------------------------------- #
# API tests: /v1/recalls/search (mocked upstream)
# --------------------------------------------------------------------------- #
def test_recalls_search_keywords_lithium(client):
    r = client.post(
        "/v1/recalls/search",
        json={"keywords": "lithium", "category": "consumer_product", "lookback_days": 365, "limit": 3},
    )
    assert r.status_code == 200
    j = r.json()
    assert j["endpoint"] == "recalls_search"
    assert j["total_matched"] == 7
    assert j["returned"] == 3
    assert j["truncated"] is True
    assert len(j["recalls"]) == 3
    dates = [x["recall_date"] for x in j["recalls"]]
    assert dates == sorted(dates, reverse=True)
    first = j["recalls"][0]
    for key in ("id", "source", "source_name", "category", "recall_id", "recall_class", "severity", "recall_date", "brand", "product_name", "hazard", "url"):
        assert key in first
    assert first["source"] == "cpsc"
    assert j["evidence"]["sources_checked"] == ["cpsc"]
    assert j["query"]["since"] < j["query"]["until"]

    # limit above total -> not truncated
    r2 = client.post("/v1/recalls/search", json={"keywords": ["lithium"], "category": "consumer_product", "lookback_days": 365, "limit": 50})
    j2 = r2.json()
    assert j2["total_matched"] == 7 and j2["returned"] == 7 and j2["truncated"] is False


def test_recalls_search_brand_and_class_filter(client):
    r = client.post(
        "/v1/recalls/search",
        json={"brand": "Smith Teamaker", "category": "food", "recall_class": "Class II", "lookback_days": 365},
    )
    assert r.status_code == 200
    j = r.json()
    assert j["total_matched"] == 3
    assert all(x["recall_class"] == "Class II" for x in j["recalls"])

    r = client.post(
        "/v1/recalls/search",
        json={"brand": "Smith Teamaker", "category": "food", "recall_class": "Class I", "lookback_days": 365},
    )
    assert r.json()["total_matched"] == 0

    r = client.post(
        "/v1/recalls/search",
        json={"brand": "Smith Teamaker", "category": "food", "min_severity": "high", "lookback_days": 365},
    )
    assert r.json()["total_matched"] == 0  # Class II => medium

    r = client.post(
        "/v1/recalls/search",
        json={"brand": "Smith Teamaker", "category": "food", "min_severity": "medium", "lookback_days": 365},
    )
    assert r.json()["total_matched"] == 3


def test_recalls_search_sort_by_severity(client):
    r = client.post(
        "/v1/recalls/search",
        json={"keywords": "lithium", "category": "consumer_product", "lookback_days": 365, "sort": "severity", "limit": 20},
    )
    assert r.status_code == 200
    recalls = r.json()["recalls"]
    rank = {"high": 0, "medium": 1, "low": 2}
    ranks = [rank[x["severity"]] for x in recalls]
    assert ranks == sorted(ranks)


def test_recalls_search_explicit_window_and_upc(client):
    r = client.post(
        "/v1/recalls/search",
        json={"keywords": "lithium", "category": "consumer_product", "since": "2026-01-01", "until": "2026-06-30"},
    )
    assert r.status_code == 200
    j = r.json()
    assert all("2026-01-01" <= x["recall_date"] <= "2026-06-30" for x in j["recalls"])
    assert j["query"]["since"] == "2026-01-01" and j["query"]["until"] == "2026-06-30"

    r = client.post(
        "/v1/recalls/search",
        json={"upc": "763000643430", "category": "device", "lookback_days": 365},
    )
    assert r.status_code == 200
    assert r.json()["total_matched"] >= 1


def test_recalls_search_validation(client):
    r = client.post("/v1/recalls/search", json={})
    assert r.status_code == 422
    assert "criterion" in r.json()["detail"].lower()

    assert client.post("/v1/recalls/search", json={"keywords": "x", "since": "2026-13-40"}).status_code == 422
    assert client.post("/v1/recalls/search", json={"keywords": "x", "since": "2026-12-31", "until": "2026-01-01"}).status_code == 422
    assert client.post("/v1/recalls/search", json={"keywords": "x", "min_severity": "extreme"}).status_code == 422
    assert client.post("/v1/recalls/search", json={"keywords": "x", "recall_class": "Class IV"}).status_code == 422
    assert client.post("/v1/recalls/search", json={"keywords": "x", "sort": "popularity"}).status_code == 422
    assert client.post("/v1/recalls/search", json={"keywords": "x", "limit": 0}).status_code == 422
    assert client.post("/v1/recalls/search", json={"keywords": "x", "limit": 101}).status_code == 422


# --------------------------------------------------------------------------- #
# API tests: /v1/batch-screen (mocked upstream)
# --------------------------------------------------------------------------- #
def test_batch_screen_mixed_catalog(client):
    body = {
        "items": [
            {"sku": "SKU-001", "brand": "Vuly Play", "product": "Vuly Play Max 2.1 Swing Sets"},
            {"sku": "SKU-002", "brand": "Smith Teamaker", "product": "Lullaby Organic Wellness Tea"},
            {"sku": "SKU-003", "brand": "Acme Nonexistent Goods", "product": "Widget"},
        ],
        "category": ["food", "consumer_product"],
        "lookback_days": 365,
        "max_recalls": 3,
    }
    r = client.post("/v1/batch-screen", json=body)
    assert r.status_code == 200
    j = r.json()
    assert j["endpoint"] == "batch_screen"
    summary = j["summary"]
    assert summary["items"] == 3
    assert summary["bands"] == {"none": 1, "low": 0, "medium": 0, "high": 2, "critical": 0}
    assert summary["highest_risk_score"] == max(x["risk_score"] for x in j["results"])
    assert summary["items_requiring_action"] == 2
    assert summary["sources_checked"] == ["openfda_food", "cpsc"]

    results = j["results"]
    assert [x["sku"] for x in results][0] == "SKU-002"
    assert [x["sku"] for x in results][-1] == "SKU-003"
    top = results[0]
    assert top["risk_score"] == 58
    assert top["risk_band"] == "high"
    assert top["action_required"]["code"] == "HOLD_AND_VERIFY"
    assert top["recall_classes"]["worst_class"] == "Class II"
    assert top["matched_recall_count"] == 3
    assert top["worst_recall"]["recall_class"] == "Class II"

    vuly = next(x for x in results if x["sku"] == "SKU-001")
    assert vuly["risk_score"] == 41
    assert vuly["action_required"]["code"] == "HOLD_AND_VERIFY"
    assert vuly["affected_regions"] == ["United States", "Canada"]

    none_item = next(x for x in results if x["sku"] == "SKU-003")
    assert none_item["risk_score"] == 0
    assert none_item["risk_band"] == "none"
    assert none_item["action_required"]["code"] == "NO_ACTION"
    assert none_item["worst_recall"] is None

    assert all("matched_recalls" not in x for x in results)  # include_recalls defaults to False


def test_batch_screen_include_recalls_and_shared_cache(client, fake: FakeSources):
    body = {
        "items": [
            {"sku": "A", "brand": "Smith Teamaker"},
            {"sku": "B", "brand": "Smith Teamaker"},
        ],
        "category": "food",
        "include_recalls": True,
        "max_recalls": 2,
    }
    r = client.post("/v1/batch-screen", json=body)
    assert r.status_code == 200
    j = r.json()
    assert len(j["results"][0]["matched_recalls"]) == 2
    # the second item reuses cached upstream responses: 1 openFDA call for both items
    openfda_calls = [c for c in fake.calls if "api.fda.gov" in c]
    assert len(openfda_calls) == 1


def test_batch_screen_validation(client):
    assert client.post("/v1/batch-screen", json={"items": []}).status_code == 422
    too_many = [{"sku": f"x{i}", "brand": "Smith Teamaker"} for i in range(51)]
    assert client.post("/v1/batch-screen", json={"items": too_many}).status_code == 422

    r = client.post("/v1/batch-screen", json={"items": [{"sku": "x"}]})
    assert r.status_code == 422
    assert "items[0]" in r.json()["detail"]


# --------------------------------------------------------------------------- #
# Proxy secret guard
# --------------------------------------------------------------------------- #
def test_proxy_secret_guard(client, monkeypatch):
    monkeypatch.setenv("RAPIDAPI_PROXY_SECRET", "s3cret-value")
    body = {"brand": "Smith Teamaker", "category": "food"}

    assert client.post("/v1/risk-check", json=body).status_code == 401
    assert client.post("/v1/recalls/search", json={"brand": "Smith Teamaker", "category": "food"}).status_code == 401
    assert client.post("/v1/batch-screen", json={"items": [{"brand": "Smith Teamaker"}]}).status_code == 401

    r = client.post("/v1/risk-check", json=body, headers={"X-RapidAPI-Proxy-Secret": "s3cret-value"})
    assert r.status_code == 200
    assert client.get("/health").status_code == 200  # health is always open


# --------------------------------------------------------------------------- #
# Live smoke tests (real openFDA / CPSC / NHTSA)
# --------------------------------------------------------------------------- #
@pytest.mark.live
def test_live_cpsc_risk_check():
    with TestClient(app) as c:
        r = c.post(
            "/v1/risk-check",
            json={"brand": "Vuly Play", "product": "Vuly Play Max 2.1 Swing Sets", "category": "consumer_product", "lookback_days": 365},
        )
        assert r.status_code == 200
        j = r.json()
        assert j["evidence"]["sources_failed"] == []
        assert "cpsc" in j["evidence"]["sources_checked"]
        assert j["risk_score"] > 0
        assert any(x["recall_id"] == "27137" for x in j["matched_recalls"])
        assert j["action_required"]["code"] in ("HOLD_AND_VERIFY", "STOP_SALE_AND_QUARANTINE")


@pytest.mark.live
def test_live_openfda_food_risk_check():
    with TestClient(app) as c:
        r = c.post("/v1/risk-check", json={"brand": "Smith Teamaker", "category": "food", "lookback_days": 365})
        assert r.status_code == 200
        j = r.json()
        assert j["evidence"]["sources_failed"] == []
        assert j["counts"]["matched_total"] >= 1
        assert j["recall_classes"]["worst_class"] == "Class II"
        assert "Canada" in j["affected_regions"]
        assert j["worst_recall"]["url"].startswith("https://api.fda.gov/food/enforcement.json")


@pytest.mark.live
def test_live_recalls_search_keyword():
    with TestClient(app) as c:
        r = c.post(
            "/v1/recalls/search",
            json={"keywords": "lithium", "category": "consumer_product", "lookback_days": 90, "limit": 5},
        )
        assert r.status_code == 200
        j = r.json()
        assert j["evidence"]["sources_failed"] == []
        assert j["total_matched"] >= 1
        assert all(x["source"] == "cpsc" for x in j["recalls"])


@pytest.mark.live
def test_live_nhtsa_vehicle_risk_check():
    with TestClient(app) as c:
        r = c.post(
            "/v1/risk-check",
            json={"brand": "Tesla", "product": "Model 3", "model_year": 2024, "category": "vehicle", "lookback_days": 730},
        )
        assert r.status_code == 200
        j = r.json()
        assert j["evidence"]["sources_failed"] == []
        assert j["evidence"]["nhtsa_scan"]["mode"] == "recalls_by_vehicle"
        assert any(x["recall_id"] == "26V445000" for x in j["matched_recalls"])


@pytest.mark.live
def test_live_health_and_errors():
    with TestClient(app) as c:
        assert c.get("/health").json()["status"] == "ok"
        assert c.post("/v1/risk-check", json={}).status_code == 422


# --------------------------------------------------------------------------- #
# reviewer fixes (2026-12-24)
# --------------------------------------------------------------------------- #

def test_reviewer_cpsc_keyword_reads_hazard_and_product_text(client, fake: FakeSources):
    fake.extra_cpsc = CPSC_HAZARD_BATTERY
    r = client.post(
        "/v1/recalls/search",
        json={"keywords": ["battery"], "category": ["consumer_product"], "lookback_days": 365, "limit": 100},
    )
    assert r.status_code == 200
    j = r.json()
    ids = {x["recall_id"] for x in j["recalls"]}
    # 27056 / 27131 / 27153 say "battery" only in the hazard text (not in the title)
    assert {"27056", "27131", "27153"} <= ids
    for rec in j["recalls"]:
        if rec["recall_id"] in {"27056", "27131", "27153"}:
            assert "battery" in rec["hazard"].lower()
            assert "battery" not in rec["product_name"].lower()


def test_reviewer_nhtsa_truncated_scan_sets_partial_and_no_clean_no_action(client, fake: FakeSources):
    # 350 recent NHTSA records: the default 3-page (300 record) scan cannot reach the window start.
    fake.nhtsa_flat_rows = [
        {
            "campaignId": f"26V{i:06d}",
            "manufacturerName": "Some Other Maker",
            "subject": "Unrelated component",
            "description": "unrelated",
            "consequence": "none",
            "correctiveAction": "inspect",
            "recall573Date": "2026-12-01T00:00:00",
            "potaff": 10,
        }
        for i in range(350)
    ]
    r = client.post(
        "/v1/risk-check",
        json={"brand": "Nonexistent Brand Zzz", "category": ["vehicle"], "lookback_days": 365},
    )
    assert r.status_code == 200
    j = r.json()
    ev = j["evidence"]
    assert ev["nhtsa_scan"]["window_covered"] is False
    assert ev["nhtsa_scan"]["truncated"] is True
    assert ev["partial"] is True
    assert j["partial"] is True
    assert any("NHTSA coverage incomplete" in x for x in j["partial_reasons"])
    assert j["action_required"]["code"] == "INCOMPLETE_COVERAGE"
    assert j["risk_band"] == "none"


def test_reviewer_nhtsa_full_window_stays_not_partial(client):
    r = client.post("/v1/risk-check", json={"brand": "Winnebago", "lookback_days": 365})
    assert r.status_code == 200
    j = r.json()
    assert j["evidence"]["partial"] is False
    assert j["partial"] is False
    assert j["action_required"]["code"] == "HOLD_AND_VERIFY"
