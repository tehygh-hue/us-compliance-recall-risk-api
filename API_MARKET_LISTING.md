# API.market Listing — US Compliance & Recall Risk API

> Status (2026-12-25): submitted to API.market — **In Review** (re-submitted 2026-12-24). Active plans: **Free trial** $0 · 50 calls / 7 days (HARD) · **Pro** $19/mo · 1,000 · **Ultra** $49/mo · 5,000. Live health: https://us-compliance-recall-risk-api.onrender.com/health · Catalog: https://tehygh-hue.github.io/b2b-api-mcp-hub/#us-compliance-recall-risk

English listing copy for API.market (20% fee, same-day payout, auto-generated MCP endpoint from OpenAPI).

## Listing fields

| Field | Value |
| --- | --- |
| **Name** | US Compliance & Recall Risk API |
| **Tagline** | Screen any product, brand, UPC or model against FDA + CPSC + NHTSA recalls — 0–100 risk score, action steps, MCP-ready |
| **Category** | Business / Compliance & Risk (secondary: Data / Safety) |
| **Tags** | recall, compliance, fda, openfda, cpsc, nhtsa, product-safety, ecommerce, seller, supply-chain, risk-score, mcp, ai-agent |
| **OpenAPI spec** | `docs/openapi.json` (OpenAPI 3.1, stable operationIds) |
| **Base URL for listing** | `https://us-compliance-recall-risk-api.onrender.com` |
| **Health check** | `GET /health` |
| **Auth** | API.market managed key (the header API.market shows in your dashboard, e.g. `Authorization: Bearer $API_MARKET_KEY`) |

## Short description (≤ 160 chars)

Screen brand, product, UPC or model against FDA + CPSC + NHTSA recalls. 0–100 risk score, Class I/II/III counts, action steps.

## Long description

**One call tells a seller, marketplace operator or buying team whether a product matches a US recall — and what to do next.**

US Compliance & Recall Risk API unifies five official, free US government feeds — **openFDA food, drug and medical-device enforcement reports, CPSC consumer product recalls (SaferProducts) and NHTSA vehicle recalls** — behind a simple JSON API built for e-commerce teams, compliance officers, procurement and AI agents.

Send brand, product name, UPC, model number (or any combination) and get back:

- **`risk_score` (0–100)** + **`risk_band`** (`none` / `low` / `medium` / `high` / `critical`) with an auditable point breakdown (`risk_breakdown`): recall class base points, recency multiplier (≤ 90 days / ≤ 365 days / older) and identifier match confidence (UPC 1.0 · model 0.9 · brand 0.85 · product 0.8/0.6).
- **`action_required`** — a concrete next step for the seller: `STOP_SALE_AND_QUARANTINE` → `HOLD_AND_VERIFY` → `REVIEW_AND_MONITOR` → `MONITOR` → `NO_ACTION`, each with 1–4 action steps.
- **`recall_classes`** — Class I / II / III / unclassified counts for the **last 90 days** and the **last 365 days**, plus the class weights used in the score. (FDA publishes official Class I/II/III; CPSC and NHTSA do not, so a transparent heuristic severity is applied and labelled in `severity_basis`.)
- **`affected_regions`** + `region_scope` — normalized distribution regions (United States, Canada, International …).
- **`worst_recall`** and compact **`matched_recalls`** — recall number, class, severity, date, brand, product, hazard, official source URL, which identifiers matched and the points each contributed.
- **`evidence`** — sources checked, records scanned, any failed source (`partial: true`) and NHTSA scan coverage.

### Endpoints

| Method | Path | operationId (MCP tool name) | What it does |
| --- | --- | --- | --- |
| GET | `/health` | `health_check` | Liveness probe |
| POST | `/v1/risk-check` | `compliance_risk_check` | Risk score + action recommendation for one product |
| POST | `/v1/recalls/search` | `search_recall_records` | Search normalized recall records by keyword, brand, UPC, model, class or severity |
| POST | `/v1/batch-screen` | `batch_screen_products` | Screen 1–50 SKUs in one call (sorted by risk score + batch summary) |

### MCP-ready (AI agents can call and pay per call)

The OpenAPI spec uses stable `operationId`s, complete JSON schemas and rich descriptions, so API.market can auto-generate an MCP endpoint (Streamable HTTP). The operations become these MCP tools:

| MCP tool | Input |
| --- | --- |
| `compliance_risk_check` | `{brand?, product?, upc?, model?, model_year?, category?, lookback_days?, include_recalls?, max_recalls?}` — at least one identifier |
| `search_recall_records` | `{keywords?, brand?, product?, upc?, model?, category?, since?, until?, limit?, min_severity?, recall_class?, sort?}` — at least one criterion |
| `batch_screen_products` | `{items: [{sku?, brand?, product?, upc?, model?, model_year?}], lookback_days?, category?, include_recalls?}` |
| `health_check` | none |

Suggested MCP tool description overrides (if API.market lets you edit them):

> **compliance_risk_check** — Screen one product against US recalls (openFDA food/drug/device, CPSC, NHTSA) by brand, product, UPC or model. Returns a 0–100 risk score, band, action_required steps, Class I/II/III counts for the last 90 days and year, affected_regions and matched recalls with official URLs.

> **search_recall_records** — Search normalized US recall records by keyword, brand, product, UPC or model within a date window; filter by class or severity.

> **batch_screen_products** — Screen up to 50 SKUs for US recall risk in one call; returns per-SKU risk score, band, action and class counts.

Every response is a self-describing JSON envelope: `api_version`, `service`, `endpoint`, `request_id`, `generated_at`, then `query`, the result fields and `disclaimer`. No state is stored between calls and no login is needed.

## Pricing plans (API.market)

| Plan | Price | Quota | Notes |
| --- | --- | --- | --- |
| **Free trial** | $0 | 50 calls / 7 days (HARD) | Evaluation, single risk checks |
| **Pro** | $19 / mo | 1,000 requests / month | Sellers / small catalogs (1 batch call screens 50 SKUs) |
| **Ultra** | $49 / mo | 5,000 requests / month | Agencies / compliance teams / monitoring |

Suggested rate limit: Free 1 req/s, Pro/Ultra 5 req/s. One `/v1/batch-screen` call covers up to 50 SKUs, so 1,000 requests is a large volume.

## Example requests

### Risk check (brand + product)

```bash
curl -X POST "https://us-compliance-recall-risk-api.onrender.com/v1/risk-check" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $API_MARKET_KEY" \
  -d '{"brand": "Vuly Play", "product": "Vuly Play Max 2.1 Swing Sets", "category": "consumer_product", "lookback_days": 365}'
```

### Risk check by UPC / model (medical device)

```bash
curl -X POST "https://us-compliance-recall-risk-api.onrender.com/v1/risk-check" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $API_MARKET_KEY" \
  -d '{"brand": "Medtronic", "product": "MiniMed 720G Insulin Pump", "model": "MMT-1809", "upc": "763000643430", "category": ["device"]}'
```

### Batch screen 3 SKUs

```bash
curl -X POST "https://us-compliance-recall-risk-api.onrender.com/v1/batch-screen" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $API_MARKET_KEY" \
  -d '{
    "items": [
      {"sku": "SKU-001", "brand": "Vuly Play", "product": "Vuly Play Max 2.1 Swing Sets"},
      {"sku": "SKU-002", "brand": "Smith Teamaker", "product": "Lullaby Organic Wellness Tea"},
      {"sku": "SKU-003", "brand": "Acme Nonexistent Goods", "product": "Widget"}
    ],
    "lookback_days": 365
  }'
```

### Search recall records

```bash
curl -X POST "https://us-compliance-recall-risk-api.onrender.com/v1/recalls/search" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $API_MARKET_KEY" \
  -d '{"keywords": "lithium", "category": "consumer_product", "lookback_days": 90, "limit": 3}'
```

> The auth header name above is an example — use the exact header API.market shows for your listing. The service itself only checks the optional `X-RapidAPI-Proxy-Secret` header when `RAPIDAPI_PROXY_SECRET` is set, so the same deployment works behind both marketplaces.

## Sample response excerpt (`POST /v1/risk-check`)

```json
{
  "api_version": "1.0.0",
  "service": "us-compliance-recall-risk",
  "endpoint": "risk_check",
  "request_id": "26bab24da589",
  "generated_at": "2026-12-22T23:01:36Z",
  "risk_score": 41,
  "risk_band": "high",
  "action_required": {
    "code": "HOLD_AND_VERIFY",
    "priority": "P1_HIGH",
    "summary": "High recall risk: place the SKU on hold and verify the match with your supplier before further sales.",
    "steps": ["Put the matched SKU(s) on hold ...", "Request a written lot confirmation ...", "Document the recall number ..."]
  },
  "recall_classes": {
    "last_90_days": {"Class I": 0, "Class II": 0, "Class III": 0, "unclassified": 1},
    "last_365_days": {"Class I": 0, "Class II": 0, "Class III": 0, "unclassified": 1},
    "worst_class": "unclassified",
    "weights": {"Class I": 1.0, "Class II": 0.63, "Class III": 0.17, "unclassified_high": 0.75, "unclassified_medium": 0.47, "unclassified_low": 0.2}
  },
  "affected_regions": ["United States", "Canada"],
  "region_scope": "national",
  "counts": {"matched_total": 1, "last_90_days": 1, "last_365_days": 1},
  "worst_recall": {
    "id": "cpsc:27137",
    "source": "cpsc",
    "recall_id": "27137",
    "recall_class": null,
    "severity": "high",
    "recall_date": "2026-12-17",
    "brand": "American Play / Vuly Play Group, dba American Play LLC, of Los Angeles, California",
    "product_name": "Vuly Play Max 2.1 Swing Sets and Quest 2.1 Monkey Bar Playsets",
    "hazard": "The swing’s seats in the playground equipment can detach, posing a risk of serious injury from fall hazard.",
    "url": "https://www.cpsc.gov/Recalls/2027/American-Play-Recalls-Vuly-Play-Childrens-Playground-Equipment-Due-to-Risk-of-Serious-Injury-from-Fall-Hazard",
    "matched_on": ["brand", "product"],
    "match_confidence": 0.9,
    "risk_points": 40.5
  }
}
```

Full real responses for every endpoint: `docs/SAMPLE_OUTPUT.md`.

## Scoring model (v1.0)

```
recall_points = base_points × recency_multiplier × match_confidence

base_points        Class I 60 · Class II 38 · Class III 10
                   (CPSC / NHTSA have no official class — derived severity: high 45 · medium 28 · low 12)
recency_multiplier ≤ 90 days: 1.0 · 91–365 days: 0.55 · older: 0.25
match_confidence   UPC 1.0 · model 0.9 · brand 0.85 · product 0.8 (all tokens) / 0.6 (partial)
                   +0.05 per extra identifier matched (capped at 1.0)

risk_score = min(100, round(top_recall_points + 0.35 × sum(other_recall_points)))

bands: 0 none · 1–12 low · 13–39 medium · 40–69 high · 70–100 critical
```

## Error codes

| HTTP | Meaning |
| --- | --- |
| 200 | OK |
| 401 | Missing/invalid `X-RapidAPI-Proxy-Secret` (only when `RAPIDAPI_PROXY_SECRET` is set on the server) |
| 422 | Invalid input: no identifier / criterion, bad `category`/`source`, bad date, `limit` out of range, >50 batch items, missing identifiers on a batch item |
| 503 | Every requested upstream source (FDA / CPSC / NHTSA) failed or timed out |

## API.market publish checklist

1. Deploy the service (Render free — `render.yaml` included — or Docker) and confirm `GET /health` → `{"status":"ok"}`.
2. In API.market dashboard: **Create API → Import from OpenAPI** and upload `docs/openapi.json` (or paste the deployed `/openapi.json`).
3. Set base URL to `https://<service>` and configure auth as API.market requires.
4. Check that API.market auto-generated the MCP endpoint and exposes the 4 tools (`health_check`, `compliance_risk_check`, `search_recall_records`, `batch_screen_products`).
5. Create the plans (Free trial $0 · 50 calls / 7 days HARD limit · Pro $19 1,000/mo · Ultra $49 5,000/mo).
6. Test an end-to-end call through the marketplace and through the MCP endpoint.

## Notes

- **Stateless / no retention:** requests are processed in memory only. Upstream responses are cached in-process for up to 5 minutes (`CACHE_TTL_SECONDS`, default 300) to keep batch calls fast.
- **Render free tier:** sleeps after ~15 min idle; first call can take ~30–60 s to wake. Upgrade the instance for SLA-sensitive agents.
- **Honest limits:** informational screening only — not legal advice. Verify every match against the official notice (each recall includes its `url`). FDA enforcement data is limited to the 100 most recent matches per source per call. NHTSA has no keyword search endpoint: outside `model_year` vehicle lookups it is scanned newest-first (default up to 3 pages / 300 records or ~6 s; `evidence.nhtsa_scan.truncated` says whether the whole window was covered). CPSC and NHTSA publish no official recall class — the heuristic severity and its basis are always returned.
- **Not affiliated** with the FDA, CPSC or NHTSA. FDA, CPSC and NHTSA are US government agencies.
