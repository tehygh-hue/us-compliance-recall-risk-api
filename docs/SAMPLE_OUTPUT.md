# SAMPLE_OUTPUT — US Compliance & Recall Risk API

- Generated: 2026-12-22T23:03:38+00:00
- API version: **1.0.0** · service: `us-compliance-recall-risk`
- pytest result (mock + live): `37 passed in 2.40s`

All responses below were produced live: FastAPI `TestClient` → real openFDA / CPSC / NHTSA APIs (captured 2026-12-22/23 UTC, no API keys). Upstream data changes daily, so recall counts may differ when you re-run.

## 1. GET /health

```json
{
  "status": "ok",
  "service": "us-compliance-recall-risk",
  "version": "1.0.0",
  "sources": [
    "openfda_food",
    "openfda_drug",
    "openfda_device",
    "cpsc",
    "nhtsa"
  ]
}
```

## 2. POST /v1/risk-check — CPSC consumer product (brand + product, recent recall)

```bash
curl -X POST "$BASE_URL/v1/risk-check" -H "Content-Type: application/json" \
  -d '{"brand": "Vuly Play", "product": "Vuly Play Max 2.1 Swing Sets", "category": "consumer_product", "lookback_days": 365}'
```

Result: `risk_score` **41** · `risk_band` **high** · `action_required.code` **HOLD_AND_VERIFY** · matches 1 (90d 1 / 1y 1)

Response (full):

```json
{
  "api_version": "1.0.0",
  "service": "us-compliance-recall-risk",
  "endpoint": "risk_check",
  "request_id": "51cf789e9b17",
  "generated_at": "2026-12-22T23:03:27Z",
  "query": {
    "identifiers": {
      "brand": "Vuly Play",
      "product": "Vuly Play Max 2.1 Swing Sets"
    },
    "model_year": null,
    "categories": [
      "consumer_product"
    ],
    "sources": [
      "cpsc"
    ],
    "lookback_days": 365,
    "window_start": "2025-12-22",
    "window_end": "2026-12-22"
  },
  "risk_score": 41,
  "risk_band": "high",
  "action_required": {
    "code": "HOLD_AND_VERIFY",
    "priority": "P1_HIGH",
    "summary": "High recall risk: place the SKU on hold and verify the match with your supplier before further sales.",
    "steps": [
      "Put the matched SKU(s) on hold (do not reorder) while you verify batch/lot, UPC and model against the official notice.",
      "Request a written lot confirmation and remedy plan from your supplier / brand owner.",
      "Document the recall number and source URL; decide on customer notice and returns if the lot matches."
    ]
  },
  "recall_classes": {
    "last_90_days": {
      "Class I": 0,
      "Class II": 0,
      "Class III": 0,
      "unclassified": 1
    },
    "last_365_days": {
      "Class I": 0,
      "Class II": 0,
      "Class III": 0,
      "unclassified": 1
    },
    "worst_class": "unclassified",
    "weights": {
      "Class I": 1.0,
      "Class II": 0.63,
      "Class III": 0.17,
      "unclassified_high": 0.75,
      "unclassified_medium": 0.47,
      "unclassified_low": 0.2
    }
  },
  "affected_regions": [
    "United States",
    "Canada"
  ],
  "region_scope": "national",
  "counts": {
    "matched_total": 1,
    "last_90_days": 1,
    "last_365_days": 1
  },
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
    "affected_regions": [
      "United States",
      "Canada"
    ],
    "url": "https://www.cpsc.gov/Recalls/2027/American-Play-Recalls-Vuly-Play-Childrens-Playground-Equipment-Due-to-Risk-of-Serious-Injury-from-Fall-Hazard",
    "matched_on": [
      "brand",
      "product"
    ],
    "match_confidence": 0.9,
    "risk_points": 40.5,
    "recency_band": "last_90_days",
    "product_description": "This recall involves Vuly Play’s home playground equipment: the Vuly Max 2.1 swing sets and the Quest 2.1 monkey bar playsets. Only the sets’ swing seat, sold individually as an add-on accessory and as part of the playground equipment, is included in this recall. The swing’s plastic seat is cream in color with black hanging side ropes and hardware. Both playsets have a black metal frame and a sha…",
    "remedy": "Consumers should stop using the swing’s seats immediately and contact Vuly Play for a free replacement swing seat, including shipping and swing removal instructions.",
    "severity_basis": "CPSC publishes no official recall class; derived: death/serious-injury hazard text or reported injuries (heuristic)",
    "distribution": "",
    "units_affected": "About 9,236 (In addition, about 1,278 were sold in Canada)",
    "status": "Published"
  },
  "risk_breakdown": {
    "formula": "recall_points = base_points × recency_multiplier × match_confidence; score = min(100, round(top_recall_points + 0.35 × sum(other_recall_points)))",
    "top_recall_points": 40.5,
    "additional_recalls_points": 0.0,
    "raw_total": 40.5,
    "components": [
      {
        "recall_id": "27137",
        "source": "cpsc",
        "recall_class": null,
        "severity": "high",
        "recall_date": "2026-12-17",
        "days_ago": 5,
        "base_points": 45.0,
        "recency_multiplier": 1.0,
        "match_confidence": 0.9,
        "points": 40.5,
        "matched_on": [
          "brand",
          "product"
        ]
      }
    ],
    "scoring_model": {
      "version": "1.0",
      "class_points": {
        "Class I": 60.0,
        "Class II": 38.0,
        "Class III": 10.0
      },
      "severity_points": {
        "high": 45.0,
        "medium": 28.0,
        "low": 12.0
      },
      "recency_multiplier": {
        "last_90_days": 1.0,
        "last_365_days": 0.55,
        "older": 0.25
      },
      "match_confidence": {
        "upc": 1.0,
        "model": 0.9,
        "brand": 0.85,
        "product_all_tokens": 0.8,
        "product_partial": 0.6,
        "multi_identifier_bonus": 0.05
      },
      "accumulation_factor": 0.35,
      "formula": "recall_points = base_points × recency_multiplier × match_confidence; score = min(100, round(top_recall_points + 0.35 × sum(other_recall_points)))",
      "bands": {
        "none": "0",
        "low": "1-12",
        "medium": "13-39",
        "high": "40-69",
        "critical": "70-100"
      }
    }
  },
  "evidence": {
    "sources_checked": [
      "cpsc"
    ],
    "sources_failed": [],
    "records_scanned": {
      "cpsc": 1
    },
    "partial": false
  },
  "disclaimer": "Informational screening only — not legal advice. Verify any match against the official FDA / CPSC / NHTSA notice, your batch/lot codes and your SKU's UPC/model before acting.",
  "matched_recalls": [
    {
      "id": "cpsc:27137",
      "source": "cpsc",
      "recall_id": "27137",
      "recall_class": null,
      "severity": "high",
      "recall_date": "2026-12-17",
      "brand": "American Play / Vuly Play Group, dba American Play LLC, of Los Angeles, California",
      "product_name": "Vuly Play Max 2.1 Swing Sets and Quest 2.1 Monkey Bar Playsets",
      "hazard": "The swing’s seats in the playground equipment can detach, posing a risk of serious injury from fall hazard.",
      "affected_regions": [
        "United States",
        "Canada"
      ],
      "url": "https://www.cpsc.gov/Recalls/2027/American-Play-Recalls-Vuly-Play-Childrens-Playground-Equipment-Due-to-Risk-of-Serious-Injury-from-Fall-Hazard",
      "matched_on": [
        "brand",
        "product"
      ],
      "match_confidence": 0.9,
      "risk_points": 40.5,
      "recency_band": "last_90_days"
    }
  ],
  "matched_recalls_truncated": false
}
```

## 3. POST /v1/risk-check — openFDA food, brand only (Class I/II/III counts + regions)

```bash
curl -X POST "$BASE_URL/v1/risk-check" -H "Content-Type: application/json" \
  -d '{"brand": "Smith Teamaker", "category": "food", "lookback_days": 365}'
```

Result: `risk_score` **66** · `risk_band` **high** · `worst_class` **Class II** · `affected_regions` ['United States', 'Canada'] · `action_required.code` **HOLD_AND_VERIFY**

Response (selected top-level fields):

```json
{
  "api_version": "1.0.0",
  "service": "us-compliance-recall-risk",
  "endpoint": "risk_check",
  "request_id": "76dacc65eddc",
  "generated_at": "2026-12-22T23:03:27Z",
  "query": {
    "identifiers": {
      "brand": "Smith Teamaker"
    },
    "model_year": null,
    "categories": [
      "food"
    ],
    "sources": [
      "openfda_food"
    ],
    "lookback_days": 365,
    "window_start": "2025-12-22",
    "window_end": "2026-12-22"
  },
  "risk_score": 66,
  "risk_band": "high",
  "action_required": {
    "code": "HOLD_AND_VERIFY",
    "priority": "P1_HIGH",
    "summary": "High recall risk: place the SKU on hold and verify the match with your supplier before further sales.",
    "steps": [
      "Put the matched SKU(s) on hold (do not reorder) while you verify batch/lot, UPC and model against the official notice.",
      "Request a written lot confirmation and remedy plan from your supplier / brand owner.",
      "Document the recall number and source URL; decide on customer notice and returns if the lot matches."
    ]
  },
  "recall_classes": {
    "last_90_days": {
      "Class I": 0,
      "Class II": 4,
      "Class III": 0,
      "unclassified": 0
    },
    "last_365_days": {
      "Class I": 0,
      "Class II": 4,
      "Class III": 0,
      "unclassified": 0
    },
    "worst_class": "Class II",
    "weights": {
      "Class I": 1.0,
      "Class II": 0.63,
      "Class III": 0.17,
      "unclassified_high": 0.75,
      "unclassified_medium": 0.47,
      "unclassified_low": 0.2
    }
  },
  "affected_regions": [
    "United States",
    "Canada"
  ],
  "region_scope": "international",
  "counts": {
    "matched_total": 4,
    "last_90_days": 4,
    "last_365_days": 4
  },
  "worst_recall": {
    "id": "openfda_food:H-0218-2027",
    "source": "openfda_food",
    "recall_id": "H-0218-2027",
    "recall_class": "Class II",
    "severity": "medium",
    "recall_date": "2026-11-25",
    "brand": "Smith Teamaker, LLC",
    "product_name": "Smith Teamaker Wellness Tea Assortment. Each carton consists of 30 sachets - NET WT 2.57 OZ (73 G) (10 sachets are Lullaby Blend No. 40 Lullaby; 10 sachets are…",
    "hazard": "Tea products containing Ashwagandha (an unsafe food additive).",
    "affected_regions": [
      "United States",
      "Canada"
    ],
    "url": "https://api.fda.gov/food/enforcement.json?search=recall_number:%22H-0218-2027%22",
    "matched_on": [
      "brand"
    ],
    "match_confidence": 0.85,
    "risk_points": 32.3,
    "recency_band": "last_90_days",
    "product_description": "Smith Teamaker Wellness Tea Assortment. Each carton consists of 30 sachets - NET WT 2.57 OZ (73 G) (10 sachets are Lullaby Blend No. 40 Lullaby; 10 sachets are No. 54 Golden Lights; 10 sachets are No. 15 Sooth Sayer). Case: 6 (30-ct cartons), Net wt. per case: 0.97lb. Item #68028. Carton UPC 850008925955. Case UPC 10850008925952 No. 40 Lullaby is caffeine free tea. Ingredients: Organic Chamomile,…",
    "remedy": "Voluntary: Firm initiated",
    "severity_basis": "FDA enforcement classification: Class II",
    "distribution": "Nationwide and in Canada.",
    "units_affected": "1,770 cs.",
    "status": "Ongoing"
  },
  "evidence": {
    "sources_checked": [
      "openfda_food"
    ],
    "sources_failed": [],
    "records_scanned": {
      "openfda_food": 4
    },
    "partial": false
  },
  "disclaimer": "Informational screening only — not legal advice. Verify any match against the official FDA / CPSC / NHTSA notice, your batch/lot codes and your SKU's UPC/model before acting."
}
```

`risk_breakdown` (same response):

```json
{
  "formula": "recall_points = base_points × recency_multiplier × match_confidence; score = min(100, round(top_recall_points + 0.35 × sum(other_recall_points)))",
  "top_recall_points": 32.3,
  "additional_recalls_points": 33.91,
  "raw_total": 66.21,
  "components": [
    {
      "recall_id": "H-0218-2027",
      "source": "openfda_food",
      "recall_class": "Class II",
      "severity": "medium",
      "recall_date": "2026-11-25",
      "days_ago": 27,
      "base_points": 38.0,
      "recency_multiplier": 1.0,
      "match_confidence": 0.85,
      "points": 32.3,
      "matched_on": [
        "brand"
      ]
    },
    {
      "recall_id": "H-0216-2027",
      "source": "openfda_food",
      "recall_class": "Class II",
      "severity": "medium",
      "recall_date": "2026-11-25",
      "days_ago": 27,
      "base_points": 38.0,
      "recency_multiplier": 1.0,
      "match_confidence": 0.85,
      "points": 32.3,
      "matched_on": [
        "brand"
      ]
    },
    {
      "recall_id": "H-0215-2027",
      "source": "openfda_food",
      "recall_class": "Class II",
      "severity": "medium",
      "recall_date": "2026-11-25",
      "days_ago": 27,
      "base_points": 38.0,
      "recency_multiplier": 1.0,
      "match_confidence": 0.85,
      "points": 32.3,
      "matched_on": [
        "brand"
      ]
    },
    {
      "recall_id": "H-0217-2027",
      "source": "openfda_food",
      "recall_class": "Class II",
      "severity": "medium",
      "recall_date": "2026-11-25",
      "days_ago": 27,
      "base_points": 38.0,
      "recency_multiplier": 1.0,
      "match_confidence": 0.85,
      "points": 32.3,
      "matched_on": [
        "brand"
      ]
    }
  ],
  "scoring_model": {
    "version": "1.0",
    "class_points": {
      "Class I": 60.0,
      "Class II": 38.0,
      "Class III": 10.0
    },
    "severity_points": {
      "high": 45.0,
      "medium": 28.0,
      "low": 12.0
    },
    "recency_multiplier": {
      "last_90_days": 1.0,
      "last_365_days": 0.55,
      "older": 0.25
    },
    "match_confidence": {
      "upc": 1.0,
      "model": 0.9,
      "brand": 0.85,
      "product_all_tokens": 0.8,
      "product_partial": 0.6,
      "multi_identifier_bonus": 0.05
    },
    "accumulation_factor": 0.35,
    "formula": "recall_points = base_points × recency_multiplier × match_confidence; score = min(100, round(top_recall_points + 0.35 × sum(other_recall_points)))",
    "bands": {
      "none": "0",
      "low": "1-12",
      "medium": "13-39",
      "high": "40-69",
      "critical": "70-100"
    }
  }
}
```

## 4. POST /v1/risk-check — NHTSA vehicle (brand + model + model_year → recallsByVehicle)

```bash
curl -X POST "$BASE_URL/v1/risk-check" -H "Content-Type: application/json" \
  -d '{"brand": "Tesla", "product": "Model 3", "model_year": 2024, "category": "vehicle", "lookback_days": 730}'
```

Result: `risk_score` **16** · `risk_band` **medium** · matches 2 · nhtsa_scan `{
  "mode": "recalls_by_vehicle",
  "records_returned": 5
}`

Response (selected fields):

```json
{
  "query": {
    "identifiers": {
      "brand": "Tesla",
      "product": "Model 3"
    },
    "model_year": 2024,
    "categories": [
      "vehicle"
    ],
    "sources": [
      "nhtsa"
    ],
    "lookback_days": 730,
    "window_start": "2024-12-22",
    "window_end": "2026-12-22"
  },
  "risk_score": 16,
  "risk_band": "medium",
  "action_required": {
    "code": "REVIEW_AND_MONITOR",
    "priority": "P2_MEDIUM",
    "summary": "Medium recall risk: review the matched records, confirm the lot, and keep the SKU under watch.",
    "steps": [
      "Check whether the matched recall covers your exact batch, lot, UPC or model.",
      "Ask your supplier for a statement and remedy instructions if the lot is affected.",
      "Re-check the SKU periodically (the API is stateless — re-run the risk check on your schedule)."
    ]
  },
  "recall_classes": {
    "last_90_days": {
      "Class I": 0,
      "Class II": 0,
      "Class III": 0,
      "unclassified": 0
    },
    "last_365_days": {
      "Class I": 0,
      "Class II": 0,
      "Class III": 0,
      "unclassified": 1
    },
    "worst_class": "unclassified",
    "weights": {
      "Class I": 1.0,
      "Class II": 0.63,
      "Class III": 0.17,
      "unclassified_high": 0.75,
      "unclassified_medium": 0.47,
      "unclassified_low": 0.2
    }
  },
  "counts": {
    "matched_total": 2,
    "last_90_days": 0,
    "last_365_days": 1
  },
  "worst_recall": {
    "id": "nhtsa:26V445000",
    "source": "nhtsa",
    "recall_id": "26V445000",
    "recall_class": null,
    "severity": "medium",
    "recall_date": "2026-07-07",
    "brand": "Tesla, Inc.",
    "product_name": "2024 MODEL 3 — STRUCTURE:BODY:BUMPERS",
    "hazard": "A noncompliant vehicle may have reduced occupant protections, increasing the risk of injury during a crash.",
    "affected_regions": [
      "United States"
    ],
    "url": "https://www.nhtsa.gov/recalls?nhtsaId=26V445000",
    "matched_on": [
      "brand",
      "product"
    ],
    "match_confidence": 0.9,
    "risk_points": 13.86,
    "recency_band": "last_365_days",
    "product_description": "Tesla, Inc. (Tesla) is recalling certain 2026 Model Y and 2024 Model 3 vehicles. The vehicles were originally built for a foreign market and do not have knee air bags, may not be equipped with certain interior safety countermeasures, and may not have been tested for bumper impact resistance procedures. As such, these vehicles fail to comply with the requirements of Federal Motor Vehicle Safety St…",
    "remedy": "Tesla will repurchase noncompliant vehicles currently registered in the United States, free of charge. Owner notification letters were mailed September 4, 2026. Owners may contact Tesla customer service at 1-877-798-3752 or resolutions@tesla.com. Tesla's number for this recall is SB-26-00-004.",
    "severity_basis": "NHTSA safety recall (NHTSA publishes no official class)",
    "distribution": "",
    "units_affected": "",
    "status": ""
  },
  "evidence": {
    "sources_checked": [
      "nhtsa"
    ],
    "sources_failed": [],
    "records_scanned": {
      "nhtsa": 2
    },
    "partial": false,
    "nhtsa_scan": {
      "mode": "recalls_by_vehicle",
      "records_returned": 5
    }
  }
}
```

## 5. POST /v1/recalls/search — keywords + category + window

```bash
curl -X POST "$BASE_URL/v1/recalls/search" -H "Content-Type: application/json" \
  -d '{"keywords": "lithium", "category": "consumer_product", "lookback_days": 90, "limit": 3}'
```

Result: `total_matched` **10** · `returned` **3** · `truncated` **True**

Response (full):

```json
{
  "api_version": "1.0.0",
  "service": "us-compliance-recall-risk",
  "endpoint": "recalls_search",
  "request_id": "7aefc24e804e",
  "generated_at": "2026-12-22T23:03:28Z",
  "query": {
    "keywords": [
      "lithium"
    ],
    "identifiers": {},
    "model_year": null,
    "categories": [
      "consumer_product"
    ],
    "sources": [
      "cpsc"
    ],
    "since": "2026-09-23",
    "until": "2026-12-22",
    "min_severity": "any",
    "recall_class": null,
    "sort": "date",
    "limit": 3
  },
  "total_matched": 10,
  "returned": 3,
  "truncated": true,
  "recalls": [
    {
      "id": "cpsc:27145",
      "source": "cpsc",
      "source_name": "CPSC Consumer Product Recalls (SaferProducts)",
      "category": "consumer_product",
      "recall_id": "27145",
      "recall_class": null,
      "severity": "high",
      "severity_basis": "CPSC publishes no official recall class; derived: death/serious-injury hazard text or reported injuries (heuristic)",
      "recall_date": "2026-12-17",
      "brand": "LiCB Expands / Guangzhou Lichengbei Battery Technology Co., Ltd., dba LiCB, of China",
      "product_name": "LiCB Lithium CR1225 Button Cell and CR1632 Coin 3V Batteries",
      "product_description": "This recall involves LiCB-branded lithium button cell and coin batteries. The 3V batteries are silver. The CR1225 batteries were sold in a single pack of five batteries and the CR1632 batteries were sold as two packs, each with five batteries. The brand name, “LiCB” and either “CR1225” or “CR1632” are embossed on the battery and printed on the product packaging.",
      "hazard": "The lithium button cell and coin batteries are not in child-resistant packaging and do not bear the warning labels required under Reese’s Law. When button cell or coin batteries are swallowed, the ingested batteries can cause serious injuries, internal chemical burns, and death.",
      "remedy": "Consumers should stop using the batteries immediately, place them in an area that children cannot access and contact LiCB for a full refund. Consumers should dispose of the batteries according to local hazardous waste guidelines. Note: Button cell and coin batteries are hazardous. Batteries should…",
      "status": "Published",
      "units_affected": "About 107,701 (including about 94,000 that were previously recalled on May 14, 2026)",
      "distribution": "",
      "affected_regions": [
        "United States"
      ],
      "upc": [],
      "models": [],
      "url": "https://www.cpsc.gov/Recalls/2027/LiCB-Expands-Recall-of-Button-Cell-and-Coin-Batteries-Due-to-Risk-of-Serious-Injury-or-Death-from-Battery-Ingestion-Violate-Federal-Statute-for-Child-Resistant-Packaging-of-Button-Cell-and-Coin-Batteries"
    },
    {
      "id": "cpsc:27153",
      "source": "cpsc",
      "source_name": "CPSC Consumer Product Recalls (SaferProducts)",
      "category": "consumer_product",
      "recall_id": "27153",
      "recall_class": null,
      "severity": "high",
      "severity_basis": "CPSC publishes no official recall class; derived: death/serious-injury hazard text or reported injuries (heuristic)",
      "recall_date": "2026-12-17",
      "brand": "CLAM Outdoors / CLAM Outdoors, of Rogers, Minnesota",
      "product_name": "CLAM Rechargeable Hand Warmers",
      "product_description": "This recall involves CLAM-branded rechargeable hand warmers. The gray with blue hand warmers were sold in packs of two warmers that can be magnetically joined together and include a charging cable. The hand warmers have a USB-C port to charge the built-in lithium-ion batteries in each unit. The adjustable-heat hand warmers have LED indicator lights on the hard plastic shell and come with a silicone lanyard. The white “CLAM” logo is printed on the top of the hand warmers and on the product packa…",
      "hazard": "The lithium-ion battery and electrical components in the recalled hand warmers can overheat and ignite, posing a risk of serious injury or death from fire and burn hazards.",
      "remedy": "Consumers should stop using the recalled hand warmers immediately and contact CLAM Outdoors for a full refund or a $50 store credit. Consumers will be asked to go to https://clamoutdoors.com/pages/hand-warmer-recall to obtain a claim number and instructions to destroy the hand warmers by writing in…",
      "status": "Published",
      "units_affected": "About 3,000",
      "distribution": "",
      "affected_regions": [
        "United States"
      ],
      "upc": [],
      "models": [],
      "url": "https://www.cpsc.gov/Recalls/2027/CLAM-Outdoors-Recalls-Rechargeable-Hand-Warmers-Due-to-Risk-of-Serious-Injury-or-Death-from-Fire-and-Burn-Hazards"
    },
    {
      "id": "cpsc:27142",
      "source": "cpsc",
      "source_name": "CPSC Consumer Product Recalls (SaferProducts)",
      "category": "consumer_product",
      "recall_id": "27142",
      "recall_class": null,
      "severity": "high",
      "severity_basis": "CPSC publishes no official recall class; derived: death/serious-injury hazard text or reported injuries (heuristic)",
      "recall_date": "2026-12-17",
      "brand": "CompoCloset / CompoCloset Ltd., of the United Kingdom",
      "product_name": "S1 Dry Flush Sealing Toilets and S1 Adapter Kits",
      "product_description": "This recall involves the S1 Dry Flush Sealing Toilets and S1 Adapter Kits that use a rechargeable lithium-ion battery pack. The toilets and adapter kits are intended for use in RVs, vans, cabins, boats and tiny spaces. The toilets are colored white or gray (sold as “Noir”). The adapter kit components are black in color and are used to convert CompoCloset Cuddy or Cuddy Lite composting toilets into sealing toilets. S1 toilets sold as the 12V version, which have no battery and run directly from 1…",
      "hazard": "The lithium-ion batteries in the recalled S1 Dry Flush Sealing Toilets and S1 Adapter Kits do not prevent charging below zero degrees Celsius (32 degrees Fahrenheit), which can cause battery damage, an internal short circuit and a thermal event, posing a risk of serious injury or death from a fire hazard.",
      "remedy": "Consumers should stop using the recalled toilets and adapters immediately, unplug them from all power sources and contact CompoCloset for a full refund or repair. Consumers will need to register with CompoCloset at https://compocloset.com/pages/recall. For a full refund in the form of the original…",
      "status": "Published",
      "units_affected": "About 451",
      "distribution": "",
      "affected_regions": [
        "United States"
      ],
      "upc": [],
      "models": [],
      "url": "https://www.cpsc.gov/Recalls/2027/CompoCloset-Recalls-Dry-Flush-Toilets-and-Adapter-Kits-Due-to-Risk-of-Serious-Injury-or-Death-from-Fire-Hazard"
    }
  ],
  "evidence": {
    "sources_checked": [
      "cpsc"
    ],
    "sources_failed": [],
    "records_scanned": {
      "cpsc": 10
    },
    "partial": false
  },
  "disclaimer": "Informational screening only — not legal advice. Verify any match against the official FDA / CPSC / NHTSA notice, your batch/lot codes and your SKU's UPC/model before acting."
}
```

## 6. POST /v1/batch-screen — 3 SKUs, all five sources

```bash
curl -X POST "$BASE_URL/v1/batch-screen" -H "Content-Type: application/json" \
  -d '{"items": [{"sku": "SKU-001", "brand": "Vuly Play", "product": "Vuly Play Max 2.1 Swing Sets"}, {"sku": "SKU-002", "brand": "Smith Teamaker", "product": "Lullaby Organic Wellness Tea"}, {"sku": "SKU-003", "brand": "Acme Nonexistent Goods", "product": "Widget"}], "lookback_days": 365, "max_recalls": 3}'
```

Summary: `{
  "items": 3,
  "bands": {
    "none": 1,
    "low": 0,
    "medium": 0,
    "high": 1,
    "critical": 1
  },
  "highest_risk_score": 70,
  "items_requiring_action": 2,
  "sources_checked": [
    "openfda_food",
    "openfda_drug",
    "openfda_device",
    "cpsc",
    "nhtsa"
  ],
  "partial": false
}`

Response (first result + summary):

```json
{
  "summary": {
    "items": 3,
    "bands": {
      "none": 1,
      "low": 0,
      "medium": 0,
      "high": 1,
      "critical": 1
    },
    "highest_risk_score": 70,
    "items_requiring_action": 2,
    "sources_checked": [
      "openfda_food",
      "openfda_drug",
      "openfda_device",
      "cpsc",
      "nhtsa"
    ],
    "partial": false
  },
  "results[0]": {
    "sku": "SKU-002",
    "identifiers": {
      "brand": "Smith Teamaker",
      "product": "Lullaby Organic Wellness Tea"
    },
    "risk_score": 70,
    "risk_band": "critical",
    "action_required": {
      "code": "STOP_SALE_AND_QUARANTINE",
      "priority": "P0_IMMEDIATE",
      "summary": "Critical recall risk: stop selling and quarantine the matched SKU(s) now.",
      "steps": [
        "Halt sale and shipment of every matched SKU until the recall notice is verified against your batch, lot, UPC or model.",
        "Quarantine on-hand inventory and notify your supplier / brand owner in writing for lot confirmation and remedy instructions.",
        "Check marketplace compliance rules (e.g. Amazon, Walmart) and keep the official recall number and URL as evidence.",
        "If units were already sold, prepare customer notification and refund/replacement per the official remedy."
      ]
    },
    "recall_classes": {
      "last_90_days": {
        "Class I": 0,
        "Class II": 4,
        "Class III": 0,
        "unclassified": 0
      },
      "last_365_days": {
        "Class I": 0,
        "Class II": 4,
        "Class III": 0,
        "unclassified": 0
      },
      "worst_class": "Class II",
      "weights": {
        "Class I": 1.0,
        "Class II": 0.63,
        "Class III": 0.17,
        "unclassified_high": 0.75,
        "unclassified_medium": 0.47,
        "unclassified_low": 0.2
      }
    },
    "affected_regions": [
      "United States",
      "Canada"
    ],
    "region_scope": "international",
    "matched_recall_count": 4,
    "counts": {
      "matched_total": 4,
      "last_90_days": 4,
      "last_365_days": 4
    },
    "worst_recall": {
      "id": "openfda_food:H-0218-2027",
      "source": "openfda_food",
      "recall_id": "H-0218-2027",
      "recall_class": "Class II",
      "severity": "medium",
      "recall_date": "2026-11-25",
      "brand": "Smith Teamaker, LLC",
      "product_name": "Smith Teamaker Wellness Tea Assortment. Each carton consists of 30 sachets - NET WT 2.57 OZ (73 G) (10 sachets are Lullaby Blend No. 40 Lullaby; 10 sachets are…",
      "hazard": "Tea products containing Ashwagandha (an unsafe food additive).",
      "affected_regions": [
        "United States",
        "Canada"
      ],
      "url": "https://api.fda.gov/food/enforcement.json?search=recall_number:%22H-0218-2027%22",
      "matched_on": [
        "brand",
        "product"
      ],
      "match_confidence": 0.9,
      "risk_points": 34.2,
      "recency_band": "last_90_days",
      "product_description": "Smith Teamaker Wellness Tea Assortment. Each carton consists of 30 sachets - NET WT 2.57 OZ (73 G) (10 sachets are Lullaby Blend No. 40 Lullaby; 10 sachets are No. 54 Golden Lights; 10 sachets are No. 15 Sooth Sayer). Case: 6 (30-ct cartons), Net wt. per case: 0.97lb. Item #68028. Carton UPC 850008925955. Case UPC 10850008925952 No. 40 Lullaby is caffeine free tea. Ingredients: Organic Chamomile,…",
      "remedy": "Voluntary: Firm initiated",
      "severity_basis": "FDA enforcement classification: Class II",
      "distribution": "Nationwide and in Canada.",
      "units_affected": "1,770 cs.",
      "status": "Ongoing"
    }
  },
  "evidence": {
    "sources_checked": [
      "openfda_food",
      "openfda_drug",
      "openfda_device",
      "cpsc",
      "nhtsa"
    ],
    "sources_failed": [],
    "partial": false
  }
}
```

| SKU | Risk score | Band | Action | Matched recalls |
| --- | --- | --- | --- | --- |
| SKU-002 | 70 | critical | STOP_SALE_AND_QUARANTINE | 4 |
| SKU-001 | 41 | high | HOLD_AND_VERIFY | 1 |
| SKU-003 | 0 | none | NO_ACTION | 0 |

## 7. Error responses

`POST /v1/risk-check` with `{}` → HTTP 422:

```json
{
  "detail": "Provide at least one identifier: `brand`, `product`, `upc`, or `model`."
}
```

`POST /v1/recalls/search` with `{}` → HTTP 422:

```json
{
  "detail": "Provide at least one search criterion: `keywords`, `brand`, `product`, `upc`, or `model`."
}
```

Validation failures return HTTP **422** (`detail` string or Pydantic error list); when `RAPIDAPI_PROXY_SECRET` is configured, a missing/invalid `X-RapidAPI-Proxy-Secret` returns **401**; if every requested upstream source fails, the API returns **503**.

## 8. Reproduce

```bash
cd monetization_2500/rapidapi-02-compliance-risk
python3 -m pytest -q            # 37 tests (32 mocked + 5 live)
python3 -m pytest -q -m 'not live'  # mocked only (offline)
uvicorn app.main:app --reload --port 8000
curl -s http://127.0.0.1:8000/health
curl -s -X POST http://127.0.0.1:8000/v1/risk-check \
  -H 'Content-Type: application/json' \
  -d '{"brand": "Vuly Play", "product": "Vuly Play Max 2.1 Swing Sets", "category": "consumer_product"}'
```
