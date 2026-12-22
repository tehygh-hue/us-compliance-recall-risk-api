# RapidAPI Listing — US Compliance & Recall Risk API

Copy-paste copy for the RapidAPI Hub listing form. Everything below is English (buyer-facing).

## Listing fields

| Field | Value |
| --- | --- |
| **API Name** | US Compliance & Recall Risk API |
| **Title (≤ 50 chars)** | US Compliance & Recall Risk API |
| **One-line summary** | Screen any product, brand, UPC or model against FDA + CPSC + NHTSA recalls — risk score + actions |
| **Category** | Business → Compliance & Risk (secondary: Data) |
| **Tags / keywords** | recall, compliance, fda, openfda, cpsc, nhtsa, product safety, ecommerce, amazon seller, supply chain, risk score, upc, mcp |
| **Base URL** | `https://us-compliance-recall-risk-api.onrender.com` (replace with your Render URL) |
| **OpenAPI import** | Upload `docs/openapi.json` (RapidAPI → Add API → Import OpenAPI) |
| **Auth** | API Key (RapidAPI managed: `X-RapidAPI-Key` + `X-RapidAPI-Host`) |
| **Proxy secret** | Optional `X-RapidAPI-Proxy-Secret` (set `RAPIDAPI_PROXY_SECRET` on the server and the same value in RapidAPI's Secret Headers) |
| **Health check** | `GET /health` → `{"status":"ok"}` |

## Short description (≤ 160 chars)

Screen brand, product, UPC or model against FDA + CPSC + NHTSA recalls. 0–100 risk score, Class I/II/III counts, action steps.

## Long description (Markdown for the listing page)

**Know in one call whether a product matches a US recall — and what to do about it.**

US Compliance & Recall Risk API unifies five official free US government feeds — **openFDA food, drug and medical-device enforcement reports, CPSC consumer product recalls (SaferProducts) and NHTSA vehicle recalls** — into one normalized, seller-friendly risk response:

- **`POST /v1/risk-check`** — send `brand`, `product`, `upc`, `model` (any combination; plus optional `model_year`, `category`, `lookback_days`) and get back:
  - **`risk_score` (0–100)** + `risk_band` (`none` / `low` / `medium` / `high` / `critical`) with an auditable `risk_breakdown`
  - **`action_required`** — `STOP_SALE_AND_QUARANTINE` / `HOLD_AND_VERIFY` / `REVIEW_AND_MONITOR` / `MONITOR` / `NO_ACTION` with concrete steps for sellers and buyers
  - **`recall_classes`** — Class I / II / III / unclassified counts for the **last 90 days** and **last 365 days**, with the weights used in the score
  - **`affected_regions`** (+ `region_scope`) — United States / Canada / International … derived from each notice's distribution
  - **`worst_recall`** + compact **`matched_recalls`** — recall number, class, severity, date, brand, product, hazard, official source URL, matched identifiers, per-recall points
  - **`evidence`** — sources checked, records scanned, failed sources (`partial: true`), NHTSA scan coverage
- **`POST /v1/recalls/search`** — search normalized recall records by `keywords`, `brand`, `product`, `upc`, `model`, `recall_class`, `min_severity`, `since`/`until` or `lookback_days`; `sort=date` (default) or `sort=severity`; `limit` 1–100 with `total_matched`.
- **`POST /v1/batch-screen`** — screen 1–50 SKUs in one call. Per-item risk score, band, action, class counts and regions + a batch summary (band counts, highest score, items requiring action), sorted by risk score.

### Requests

| Endpoint | operationId | Body (key fields) |
| --- | --- | --- |
| `GET /health` | `health_check` | — |
| `POST /v1/risk-check` | `compliance_risk_check` | `brand`, `product`, `upc`, `model`, `model_year`, `category`, `sources`, `lookback_days` (default 365, 1–730), `include_recalls`, `max_recalls` |
| `POST /v1/recalls/search` | `search_recall_records` | `keywords` (string or list), `brand`, `product`, `upc`, `model`, `category`, `since`, `until`, `lookback_days` (default 90), `limit` (1–100), `min_severity`, `recall_class`, `sort` |
| `POST /v1/batch-screen` | `batch_screen_products` | `items[]` (1–50: `sku`, `brand`, `product`, `upc`, `model`, `model_year`), `category`, `lookback_days`, `include_recalls`, `max_recalls` |

`category` accepts `food`, `drug`, `device`, `consumer_product`, `vehicle` (single string or list) and restricts the sources queried: openFDA food/drug/device, CPSC, NHTSA respectively.

### Scoring model (v1.0, auditable)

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

- **Official vs heuristic:** FDA enforcement records carry an official classification (Class I/II/III). CPSC and NHTSA do not publish a class, so a transparent keyword heuristic is applied (`severity` + `severity_basis` tell you which one was used).
- **Matching:** case-insensitive phrase/token matching on brand, title, product description, code/UDI/lot fields, UPC digits and model numbers; UPC/EAN leading-zero variants are handled.

### What it can and cannot do (be honest with buyers)

- Supported: brand, product, UPC/EAN/GTIN, model/part number, vehicle `model_year` (uses NHTSA `recallsByVehicle` when brand + product + model_year are given), category/source filters, 1–730-day lookback, keyword recall search, 1–50 SKU batch screening.
- **Not legal advice** — screening only. Always verify a match against the official notice (every recall includes its `url`) and your batch/lot codes.
- FDA enforcement data is capped at the 100 most recent matches per source per call. CPSC has no paging. NHTSA has no keyword search endpoint: outside `model_year` lookups it is scanned newest-first (default up to 3 pages / 300 records or ~6 s; `evidence.nhtsa_scan.truncated` flags partial coverage).
- Independent tool. Not affiliated with the FDA, CPSC or NHTSA.

## Endpoints

| Method | Path | operationId | Description |
| --- | --- | --- | --- |
| GET | `/health` | `health_check` | Liveness probe |
| POST | `/v1/risk-check` | `compliance_risk_check` | Risk score + action recommendation for one product |
| POST | `/v1/recalls/search` | `search_recall_records` | Search normalized recall records |
| POST | `/v1/batch-screen` | `batch_screen_products` | Screen 1–50 SKUs in one call |

## Pricing plans (RapidAPI)

| Plan | Price | Quota | Notes |
| --- | --- | --- | --- |
| **Free** | $0 / mo | 20 requests / month | Evaluation, single risk checks |
| **Pro** | $19 / mo | 1,000 requests / month | Sellers / small catalogs (1 batch call screens 50 SKUs) |
| **Ultra** | $49 / mo | 5,000 requests / month | Agencies / compliance teams / monitoring |

Suggested RapidAPI settings: hard quota per plan (no pay-per-request overage), Free plan rate limit 1 request/second, Pro/Ultra 5 requests/second.

## Example requests

### 1) Risk check — brand + product

```bash
curl -X POST "https://us-compliance-recall-risk-api.onrender.com/v1/risk-check" \
  -H "Content-Type: application/json" \
  -H "X-RapidAPI-Key: $RAPIDAPI_KEY" \
  -H "X-RapidAPI-Host: us-compliance-recall-risk.p.rapidapi.com" \
  -d '{"brand": "Vuly Play", "product": "Vuly Play Max 2.1 Swing Sets", "category": "consumer_product", "lookback_days": 365}'
```

### 2) Risk check — UPC / model (medical device)

```bash
curl -X POST "https://us-compliance-recall-risk-api.onrender.com/v1/risk-check" \
  -H "Content-Type: application/json" \
  -H "X-RapidAPI-Key: $RAPIDAPI_KEY" \
  -H "X-RapidAPI-Host: us-compliance-recall-risk.p.rapidapi.com" \
  -d '{"brand": "Medtronic", "product": "MiniMed 720G Insulin Pump", "model": "MMT-1809", "upc": "763000643430", "category": ["device"], "lookback_days": 365}'
```

### 3) Batch screen

```bash
curl -X POST "https://us-compliance-recall-risk-api.onrender.com/v1/batch-screen" \
  -H "Content-Type: application/json" \
  -H "X-RapidAPI-Key: $RAPIDAPI_KEY" \
  -H "X-RapidAPI-Host: us-compliance-recall-risk.p.rapidapi.com" \
  -d '{"items": [{"sku": "SKU-001", "brand": "Vuly Play", "product": "Vuly Play Max 2.1 Swing Sets"}, {"sku": "SKU-002", "brand": "Smith Teamaker", "product": "Lullaby Organic Wellness Tea"}, {"sku": "SKU-003", "brand": "Acme Nonexistent Goods", "product": "Widget"}], "lookback_days": 365}'
```

### 4) Search recalls

```bash
curl -X POST "https://us-compliance-recall-risk-api.onrender.com/v1/recalls/search" \
  -H "Content-Type: application/json" \
  -H "X-RapidAPI-Key: $RAPIDAPI_KEY" \
  -H "X-RapidAPI-Host: us-compliance-recall-risk.p.rapidapi.com" \
  -d '{"keywords": "lithium", "category": "consumer_product", "lookback_days": 90, "limit": 3}'
```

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

Full real responses: see `docs/SAMPLE_OUTPUT.md`.

## Error codes

| HTTP | Meaning |
| --- | --- |
| 200 | OK |
| 401 | Missing/invalid `X-RapidAPI-Proxy-Secret` (only when the server has `RAPIDAPI_PROXY_SECRET` set) |
| 422 | Invalid input: no identifier / criterion, bad `category`/`source`, bad date, `limit` out of range, >50 batch items, missing identifiers on a batch item |
| 503 | Every requested upstream source (FDA / CPSC / NHTSA) failed or timed out |

## RapidAPI publish checklist

1. Deploy the service (Render free — `render.yaml` included — or Docker).
2. Confirm `GET https://<service>/health` returns `{"status":"ok"}`.
3. In RapidAPI Studio: **Add API → Import OpenAPI** with `docs/openapi.json`.
4. Set the base URL to `https://<service>` and add the proxy-secret header (optional but recommended).
5. Create the three plans above (Free / Pro / Ultra) and attach the endpoints.
6. Run the RapidAPI "test endpoint" console against `/health` and `/v1/risk-check` with the sample body in this document.

## Notes / FAQ

- **Is anything stored?** No database, no logging of query contents. Upstream responses are cached in-process for up to 5 minutes (`CACHE_TTL_SECONDS`) to speed up batches and repeated calls.
- **Does the free Render instance sleep?** Yes — Render free web services spin down after ~15 minutes of inactivity, so the first request after idle can take ~30–60 s.
- **Why does the score differ between Class II and unclassified?** FDA records carry an official class (Class I/II/III → 60/38/10 base points). CPSC and NHTSA publish no class, so `severity` (high 45 / medium 28 / low 12) is derived from hazard text / NHTSA do-not-drive flags and the exact basis is returned in `severity_basis`.
- **Can I check a vehicle?** Yes — include `model_year` with brand + product (e.g. `Tesla` + `Model 3` + `2024`) and category `vehicle`; the API calls NHTSA `recallsByVehicle`. Without `model_year`, NHTSA is scanned newest-first.
- **What does "partial" mean?** One of the upstream government APIs was down or timed out; the other sources still returned. The failed source is listed in `evidence.sources_failed`.
