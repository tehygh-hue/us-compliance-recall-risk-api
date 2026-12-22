"""Regenerate docs/openapi.json and docs/SAMPLE_OUTPUT.md from the live app.

Usage (from the project root):
    python scripts/build_docs.py

Runs the full pytest suite (mocked + live smoke), captures the summary line,
then records real request/response pairs for every endpoint (live upstream
openFDA / CPSC / NHTSA calls) into docs/SAMPLE_OUTPUT.md.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.sources import clear_cache  # noqa: E402

DOCS = ROOT / "docs"


def _j(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)


def _run_pytest() -> str:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--no-header"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    out = (proc.stdout or "") + (proc.stderr or "")
    lines = [ln for ln in out.strip().splitlines() if ln.strip()]
    summary = lines[-1] if lines else "(no pytest output)"
    if proc.returncode != 0:
        print(out)
        raise SystemExit(f"pytest failed with exit code {proc.returncode}")
    return summary


def _post(client: TestClient, path: str, body: dict) -> dict:
    r = client.post(path, json=body)
    if r.status_code != 200:
        raise SystemExit(f"live call failed: POST {path} -> {r.status_code} {r.text[:300]}")
    return r.json()


def main() -> None:
    DOCS.mkdir(parents=True, exist_ok=True)
    clear_cache()
    client = TestClient(app)

    # ---- static OpenAPI (for RapidAPI / API.market / Zyla import)
    spec = client.get("/openapi.json").json()
    (DOCS / "openapi.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # ---- full pytest (mocked + live)
    pytest_summary = _run_pytest()

    # ---- live request/response pairs
    health = client.get("/health").json()
    vuly = _post(
        client,
        "/v1/risk-check",
        {"brand": "Vuly Play", "product": "Vuly Play Max 2.1 Swing Sets", "category": "consumer_product", "lookback_days": 365},
    )
    tea = _post(
        client,
        "/v1/risk-check",
        {"brand": "Smith Teamaker", "category": "food", "lookback_days": 365},
    )
    tesla = _post(
        client,
        "/v1/risk-check",
        {"brand": "Tesla", "product": "Model 3", "model_year": 2024, "category": "vehicle", "lookback_days": 730},
    )
    search = _post(
        client,
        "/v1/recalls/search",
        {"keywords": "lithium", "category": "consumer_product", "lookback_days": 90, "limit": 3},
    )
    batch = _post(
        client,
        "/v1/batch-screen",
        {
            "items": [
                {"sku": "SKU-001", "brand": "Vuly Play", "product": "Vuly Play Max 2.1 Swing Sets"},
                {"sku": "SKU-002", "brand": "Smith Teamaker", "product": "Lullaby Organic Wellness Tea"},
                {"sku": "SKU-003", "brand": "Acme Nonexistent Goods", "product": "Widget"},
            ],
            "lookback_days": 365,
            "max_recalls": 3,
        },
    )
    err_empty = client.post("/v1/risk-check", json={}).json()
    err_search = client.post("/v1/recalls/search", json={}).json()

    md: list[str] = []
    md.append("# SAMPLE_OUTPUT — US Compliance & Recall Risk API")
    md.append("")
    md.append(f"- Generated: {datetime.now(timezone.utc).isoformat(timespec='seconds')}")
    md.append(f"- API version: **{health['version']}** · service: `{health['service']}`")
    md.append(f"- pytest result (mock + live): `{pytest_summary}`")
    md.append("")
    md.append(
        "All responses below were produced live: FastAPI `TestClient` → real openFDA / CPSC / NHTSA APIs "
        "(captured 2026-12-22/23 UTC, no API keys). Upstream data changes daily, so recall counts may differ when you re-run."
    )
    md.append("")

    md.append("## 1. GET /health")
    md.append("")
    md.append("```json")
    md.append(_j(health))
    md.append("```")
    md.append("")

    md.append("## 2. POST /v1/risk-check — CPSC consumer product (brand + product, recent recall)")
    md.append("")
    md.append("```bash")
    md.append('curl -X POST "$BASE_URL/v1/risk-check" -H "Content-Type: application/json" \\')
    md.append(
        '  -d \'{"brand": "Vuly Play", "product": "Vuly Play Max 2.1 Swing Sets", "category": "consumer_product", "lookback_days": 365}\''
    )
    md.append("```")
    md.append("")
    md.append(
        f"Result: `risk_score` **{vuly['risk_score']}** · `risk_band` **{vuly['risk_band']}** · "
        f"`action_required.code` **{vuly['action_required']['code']}** · "
        f"matches {vuly['counts']['matched_total']} (90d {vuly['counts']['last_90_days']} / 1y {vuly['counts']['last_365_days']})"
    )
    md.append("")
    md.append("Response (full):")
    md.append("")
    md.append("```json")
    md.append(_j(vuly))
    md.append("```")
    md.append("")

    md.append("## 3. POST /v1/risk-check — openFDA food, brand only (Class I/II/III counts + regions)")
    md.append("")
    md.append("```bash")
    md.append('curl -X POST "$BASE_URL/v1/risk-check" -H "Content-Type: application/json" \\')
    md.append('  -d \'{"brand": "Smith Teamaker", "category": "food", "lookback_days": 365}\'')
    md.append("```")
    md.append("")
    md.append(
        f"Result: `risk_score` **{tea['risk_score']}** · `risk_band` **{tea['risk_band']}** · "
        f"`worst_class` **{tea['recall_classes']['worst_class']}** · "
        f"`affected_regions` {tea['affected_regions']} · "
        f"`action_required.code` **{tea['action_required']['code']}**"
    )
    md.append("")
    md.append("Response (selected top-level fields):")
    md.append("")
    md.append("```json")
    md.append(
        _j(
            {
                k: tea[k]
                for k in (
                    "api_version",
                    "service",
                    "endpoint",
                    "request_id",
                    "generated_at",
                    "query",
                    "risk_score",
                    "risk_band",
                    "action_required",
                    "recall_classes",
                    "affected_regions",
                    "region_scope",
                    "counts",
                    "worst_recall",
                    "evidence",
                    "disclaimer",
                )
            }
        )
    )
    md.append("```")
    md.append("")
    md.append("`risk_breakdown` (same response):")
    md.append("")
    md.append("```json")
    md.append(_j(tea["risk_breakdown"]))
    md.append("```")
    md.append("")

    md.append("## 4. POST /v1/risk-check — NHTSA vehicle (brand + model + model_year → recallsByVehicle)")
    md.append("")
    md.append("```bash")
    md.append('curl -X POST "$BASE_URL/v1/risk-check" -H "Content-Type: application/json" \\')
    md.append(
        '  -d \'{"brand": "Tesla", "product": "Model 3", "model_year": 2024, "category": "vehicle", "lookback_days": 730}\''
    )
    md.append("```")
    md.append("")
    md.append(
        f"Result: `risk_score` **{tesla['risk_score']}** · `risk_band` **{tesla['risk_band']}** · "
        f"matches {tesla['counts']['matched_total']} · nhtsa_scan `{_j(tesla['evidence'].get('nhtsa_scan'))}`"
    )
    md.append("")
    md.append("Response (selected fields):")
    md.append("")
    md.append("```json")
    md.append(
        _j(
            {
                "query": tesla["query"],
                "risk_score": tesla["risk_score"],
                "risk_band": tesla["risk_band"],
                "action_required": tesla["action_required"],
                "recall_classes": tesla["recall_classes"],
                "counts": tesla["counts"],
                "worst_recall": tesla["worst_recall"],
                "evidence": tesla["evidence"],
            }
        )
    )
    md.append("```")
    md.append("")

    md.append("## 5. POST /v1/recalls/search — keywords + category + window")
    md.append("")
    md.append("```bash")
    md.append('curl -X POST "$BASE_URL/v1/recalls/search" -H "Content-Type: application/json" \\')
    md.append(
        '  -d \'{"keywords": "lithium", "category": "consumer_product", "lookback_days": 90, "limit": 3}\''
    )
    md.append("```")
    md.append("")
    md.append(
        f"Result: `total_matched` **{search['total_matched']}** · `returned` **{search['returned']}** · "
        f"`truncated` **{search['truncated']}**"
    )
    md.append("")
    md.append("Response (full):")
    md.append("")
    md.append("```json")
    md.append(_j(search))
    md.append("```")
    md.append("")

    md.append("## 6. POST /v1/batch-screen — 3 SKUs, all five sources")
    md.append("")
    md.append("```bash")
    md.append('curl -X POST "$BASE_URL/v1/batch-screen" -H "Content-Type: application/json" \\')
    md.append(
        '  -d \'{"items": [{"sku": "SKU-001", "brand": "Vuly Play", "product": "Vuly Play Max 2.1 Swing Sets"}, '
        '{"sku": "SKU-002", "brand": "Smith Teamaker", "product": "Lullaby Organic Wellness Tea"}, '
        '{"sku": "SKU-003", "brand": "Acme Nonexistent Goods", "product": "Widget"}], "lookback_days": 365, "max_recalls": 3}\''
    )
    md.append("```")
    md.append("")
    md.append(f"Summary: `{_j(batch['summary'])}`")
    md.append("")
    md.append("Response (first result + summary):")
    md.append("")
    md.append("```json")
    md.append(_j({"summary": batch["summary"], "results[0]": batch["results"][0], "evidence": batch["evidence"]}))
    md.append("```")
    md.append("")
    md.append("| SKU | Risk score | Band | Action | Matched recalls |")
    md.append("| --- | --- | --- | --- | --- |")
    for item in batch["results"]:
        md.append(
            f"| {item['sku']} | {item['risk_score']} | {item['risk_band']} | {item['action_required']['code']} | {item['matched_recall_count']} |"
        )
    md.append("")

    md.append("## 7. Error responses")
    md.append("")
    md.append("`POST /v1/risk-check` with `{}` → HTTP 422:")
    md.append("")
    md.append("```json")
    md.append(_j(err_empty))
    md.append("```")
    md.append("")
    md.append("`POST /v1/recalls/search` with `{}` → HTTP 422:")
    md.append("")
    md.append("```json")
    md.append(_j(err_search))
    md.append("```")
    md.append("")
    md.append(
        "Validation failures return HTTP **422** (`detail` string or Pydantic error list); when `RAPIDAPI_PROXY_SECRET` is "
        "configured, a missing/invalid `X-RapidAPI-Proxy-Secret` returns **401**; if every requested upstream source fails, "
        "the API returns **503**."
    )
    md.append("")

    md.append("## 8. Reproduce")
    md.append("")
    md.append("```bash")
    md.append("cd monetization_2500/rapidapi-02-compliance-risk")
    md.append("python3 -m pytest -q            # 37 tests (32 mocked + 5 live)")
    md.append("python3 -m pytest -q -m 'not live'  # mocked only (offline)")
    md.append("uvicorn app.main:app --reload --port 8000")
    md.append("curl -s http://127.0.0.1:8000/health")
    md.append("curl -s -X POST http://127.0.0.1:8000/v1/risk-check \\")
    md.append("  -H 'Content-Type: application/json' \\")
    md.append('  -d \'{"brand": "Vuly Play", "product": "Vuly Play Max 2.1 Swing Sets", "category": "consumer_product"}\'')
    md.append("```")
    md.append("")

    (DOCS / "SAMPLE_OUTPUT.md").write_text("\n".join(md), encoding="utf-8")
    print("wrote docs/openapi.json and docs/SAMPLE_OUTPUT.md")
    print("pytest:", pytest_summary)
    print("live summary:", {k: (v.get("risk_score") if isinstance(v, dict) and "risk_score" in v else None) for k, v in (("vuly", vuly), ("tea", tea), ("tesla", tesla))})
    print("search total_matched:", search["total_matched"], "batch summary:", batch["summary"])


if __name__ == "__main__":
    main()
