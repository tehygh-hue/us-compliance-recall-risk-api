"""Matching, risk scoring and response building for the Compliance & Recall Risk API.

Scoring model (v1.0, deterministic and auditable):

    recall_points = base_points × recency_multiplier × match_confidence

    base_points        Class I 60 · Class II 38 · Class III 10
                       (CPSC / NHTSA have no official class — derived severity:
                        high 45 · medium 28 · low 12)
    recency_multiplier ≤ 90 days: 1.0 · 91–365 days: 0.55 · older: 0.25
    match_confidence   UPC 1.0 · model 0.9 · brand 0.85 · product 0.8 (all words)
                       / 0.6 (partial) · +0.05 per extra identifier matched

    risk_score = min(100, round(top_recall_points + 0.35 × sum(other_recall_points)))

    bands: 0 none · 1–12 low · 13–39 medium · 40–69 high · 70–100 critical
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

from .sources import (
    CATEGORIES,
    CATEGORY_TO_SOURCES,
    SOURCES,
    SOURCE_META,
    SOURCE_TO_CATEGORY,
    SourceClient,
    SourceError,
    clean_text,
    normalize_cpsc,
    normalize_fda,
    normalize_nhtsa_flat,
    normalize_nhtsa_vehicle,
    parse_date,
    safe_term,
    truncate,
)

SCORING_VERSION = "1.0"

CLASS_POINTS = {"Class I": 60.0, "Class II": 38.0, "Class III": 10.0}
SEVERITY_POINTS = {"high": 45.0, "medium": 28.0, "low": 12.0}
RECENCY_90D = 1.0
RECENCY_1Y = 0.55
RECENCY_OLDER = 0.25
ACCUMULATION_FACTOR = 0.35
MAX_SCORE = 100.0

CLASS_WEIGHTS = {
    "Class I": 1.0,
    "Class II": 0.63,
    "Class III": 0.17,
    "unclassified_high": 0.75,
    "unclassified_medium": 0.47,
    "unclassified_low": 0.2,
}

DISCLAIMER = (
    "Informational screening only — not legal advice. Verify any match against the official "
    "FDA / CPSC / NHTSA notice, your batch/lot codes and your SKU's UPC/model before acting."
)

STOPWORDS = frozenset({"the", "and", "or", "of", "for", "with", "to", "in", "on", "at", "by", "from", "a", "an"})
MIN_TERM_LEN = 2
MIN_MODEL_LEN = 3
MIN_UPC_LEN = 8

_ACTIONS: dict[str, dict[str, Any]] = {
    "critical": {
        "code": "STOP_SALE_AND_QUARANTINE",
        "priority": "P0_IMMEDIATE",
        "summary": "Critical recall risk: stop selling and quarantine the matched SKU(s) now.",
        "steps": [
            "Halt sale and shipment of every matched SKU until the recall notice is verified against your batch, lot, UPC or model.",
            "Quarantine on-hand inventory and notify your supplier / brand owner in writing for lot confirmation and remedy instructions.",
            "Check marketplace compliance rules (e.g. Amazon, Walmart) and keep the official recall number and URL as evidence.",
            "If units were already sold, prepare customer notification and refund/replacement per the official remedy.",
        ],
    },
    "high": {
        "code": "HOLD_AND_VERIFY",
        "priority": "P1_HIGH",
        "summary": "High recall risk: place the SKU on hold and verify the match with your supplier before further sales.",
        "steps": [
            "Put the matched SKU(s) on hold (do not reorder) while you verify batch/lot, UPC and model against the official notice.",
            "Request a written lot confirmation and remedy plan from your supplier / brand owner.",
            "Document the recall number and source URL; decide on customer notice and returns if the lot matches.",
        ],
    },
    "medium": {
        "code": "REVIEW_AND_MONITOR",
        "priority": "P2_MEDIUM",
        "summary": "Medium recall risk: review the matched records, confirm the lot, and keep the SKU under watch.",
        "steps": [
            "Check whether the matched recall covers your exact batch, lot, UPC or model.",
            "Ask your supplier for a statement and remedy instructions if the lot is affected.",
            "Re-check the SKU periodically (the API is stateless — re-run the risk check on your schedule).",
        ],
    },
    "low": {
        "code": "MONITOR",
        "priority": "P3_LOW",
        "summary": "Low recall risk: no immediate action; keep monitoring.",
        "steps": [
            "Keep the SKU in your regular screening cycle and re-check when the next batch arrives.",
        ],
    },
    "none": {
        "code": "NO_ACTION",
        "priority": "P4_NONE",
        "summary": "No matching recall found in the selected sources and window.",
        "steps": [
            "No action required. Re-run with an expanded lookback window or add identifiers (UPC, model) if you need broader coverage.",
        ],
    },
}

BANDS: list[tuple[str, int]] = [("critical", 70), ("high", 40), ("medium", 13), ("low", 1)]


class InputError(ValueError):
    """Invalid client input -> HTTP 422."""


class SourceUnavailable(Exception):
    """All requested sources failed -> HTTP 503."""


# --------------------------------------------------------------------------- #
# text / identifier matching
# --------------------------------------------------------------------------- #
def norm_text(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def digits_only(value: Any) -> str:
    return re.sub(r"\D", "", str(value or ""))


def compact_alnum(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def tokenize(value: Any) -> list[str]:
    return [t for t in norm_text(value).split() if t]


def phrase_in(haystack_norm: str, needle_norm: str) -> bool:
    if not needle_norm:
        return False
    return f" {needle_norm} " in f" {haystack_norm} "


def _upc_match(upc_digits: str, digit_blob: str) -> bool:
    if len(upc_digits) < MIN_UPC_LEN or not digit_blob:
        return False
    if upc_digits in digit_blob:
        return True
    # 12-digit UPC vs 13-digit EAN with a leading zero (and vice versa)
    core = upc_digits.lstrip("0")
    if len(core) >= 10 and core in digit_blob:
        return True
    return False


def _record_blobs(rec: dict[str, Any]) -> tuple[str, str, str, str, str]:
    brand_blob = norm_text(" ".join([rec.get("brand") or "", rec.get("title") or ""]))
    product_blob = norm_text(
        " ".join(
            [
                rec.get("title") or "",
                rec.get("product_name") or "",
                " ".join(rec.get("product_names") or []),
                rec.get("product_description") or "",
            ]
        )
    )
    codes_blob = norm_text(
        " ".join(
            [
                rec.get("codes") or "",
                " ".join(rec.get("upc") or []),
                " ".join(rec.get("models") or []),
                rec.get("recall_id") or "",
            ]
        )
    )
    full_blob = " ".join([brand_blob, product_blob, codes_blob, norm_text(rec.get("hazard") or "")])
    digit_blob = "".join(
        [
            digits_only(rec.get("codes")),
            digits_only(rec.get("product_description")),
            digits_only(rec.get("title")),
            "".join(digits_only(u) for u in (rec.get("upc") or [])),
            "".join(digits_only(m) for m in (rec.get("models") or [])),
        ]
    )
    return brand_blob, product_blob, codes_blob, full_blob, digit_blob


def match_record(rec: dict[str, Any], ids: dict[str, Any]) -> tuple[list[str], float]:
    """Match one recall against the query identifiers.

    Returns (matched_on, confidence). Empty matched_on means "no match".
    """
    brand_q = norm_text(ids.get("brand"))
    product_q = norm_text(ids.get("product"))
    model_q = norm_text(ids.get("model"))
    upc_q = digits_only(ids.get("upc"))

    brand_blob, product_blob, codes_blob, full_blob, digit_blob = _record_blobs(rec)

    matched: list[str] = []
    confidence = 0.0

    if upc_q and len(upc_q) >= MIN_UPC_LEN and _upc_match(upc_q, digit_blob):
        matched.append("upc")
        confidence = max(confidence, 1.0)

    if model_q and len(compact_alnum(model_q)) >= MIN_MODEL_LEN:
        compact_model = compact_alnum(model_q)
        if (
            phrase_in(product_blob, model_q)
            or phrase_in(codes_blob, model_q)
            or phrase_in(full_blob, model_q)
            or (len(compact_model) >= 4 and compact_model in compact_alnum(full_blob))
        ):
            matched.append("model")
            confidence = max(confidence, 0.9)

    if brand_q:
        if phrase_in(brand_blob, brand_q):
            matched.append("brand")
            confidence = max(confidence, 0.85)
        else:
            brand_tokens = [t for t in brand_q.split() if len(t) >= 3 and t not in STOPWORDS]
            if len(brand_tokens) >= 2 and all(phrase_in(brand_blob, t) for t in brand_tokens):
                matched.append("brand")
                confidence = max(confidence, 0.75)

    if product_q:
        q_tokens = [t for t in product_q.split() if len(t) >= MIN_TERM_LEN and t not in STOPWORDS]
        if q_tokens:
            blob_tokens = set(product_blob.split())
            hits = sum(1 for t in q_tokens if t in blob_tokens)
            if hits == len(q_tokens):
                matched.append("product")
                confidence = max(confidence, 0.8)
            elif len(q_tokens) >= 2 and hits >= 1 and hits / len(q_tokens) >= 0.5:
                matched.append("product")
                confidence = max(confidence, 0.6)

    if not matched:
        return [], 0.0

    confidence = min(1.0, confidence + 0.05 * (len(matched) - 1))
    return matched, round(confidence, 2)


def _keyword_blob(rec: dict[str, Any]) -> str:
    return norm_text(
        " ".join(
            [
                rec.get("title") or "",
                rec.get("product_name") or "",
                rec.get("product_description") or "",
                rec.get("brand") or "",
                rec.get("hazard") or "",
                rec.get("remedy") or "",
                rec.get("codes") or "",
                " ".join(rec.get("upc") or []),
                " ".join(rec.get("models") or []),
                rec.get("recall_id") or "",
            ]
        )
    )


# --------------------------------------------------------------------------- #
# scoring
# --------------------------------------------------------------------------- #
def _band_for_score(score: int) -> str:
    for name, threshold in BANDS:
        if score >= threshold:
            return name
    return "none"


def _class_key(rec: dict[str, Any]) -> str:
    return rec.get("recall_class") or "unclassified"


def evaluate_records(
    records: list[dict[str, Any]],
    ids: dict[str, Any],
    today: date | None = None,
) -> list[dict[str, Any]]:
    """Match + score every record. Returns matched entries sorted by points desc."""
    today = today or datetime.now(timezone.utc).date()
    matched: list[dict[str, Any]] = []

    for rec in records:
        matched_on, conf = match_record(rec, ids)
        if not matched_on:
            continue

        d = parse_date(rec.get("recall_date"))
        days = (today - d).days if d else None
        if days is not None and days < 0:
            days = 0

        recall_class = rec.get("recall_class")
        if recall_class in CLASS_POINTS:
            base = CLASS_POINTS[recall_class]
            sev_key = recall_class
        else:
            severity = rec.get("severity") or "medium"
            base = SEVERITY_POINTS.get(severity, SEVERITY_POINTS["medium"])
            sev_key = f"unclassified_{severity}"

        if days is None:
            recency = RECENCY_1Y
            recency_band = "unknown_date"
        elif days <= 90:
            recency = RECENCY_90D
            recency_band = "last_90_days"
        elif days <= 365:
            recency = RECENCY_1Y
            recency_band = "last_365_days"
        else:
            recency = RECENCY_OLDER
            recency_band = "older"

        points = round(base * recency * conf, 2)
        matched.append(
            {
                "record": rec,
                "matched_on": matched_on,
                "match_confidence": conf,
                "severity_key": sev_key,
                "base_points": base,
                "recency_multiplier": recency,
                "recency_band": recency_band,
                "days_ago": days,
                "points": points,
            }
        )

    matched.sort(key=lambda m: (m["points"], m["record"].get("recall_date") or ""), reverse=True)
    return matched


def _class_counts(matched: list[dict[str, Any]], max_days: int | None) -> dict[str, int]:
    counts = {"Class I": 0, "Class II": 0, "Class III": 0, "unclassified": 0}
    for m in matched:
        days = m["days_ago"]
        if max_days is not None and (days is None or days > max_days):
            continue
        counts[_class_key(m["record"])] += 1
    return counts


def _worst_class(matched: list[dict[str, Any]]) -> str:
    keys = {_class_key(m["record"]) for m in matched}
    for name in ("Class I", "Class II", "Class III"):
        if name in keys:
            return name
    if "unclassified" in keys:
        return "unclassified"
    return "none"


def _region_summary(matched: list[dict[str, Any]]) -> tuple[list[str], str]:
    if not matched:
        return [], "unknown"
    rank = {"unknown": 0, "regional": 1, "national": 2, "international": 3}
    regions: list[str] = []
    scope = "unknown"
    for m in matched:
        rec = m["record"]
        for r in rec.get("affected_regions") or []:
            if r not in regions:
                regions.append(r)
        rs = rec.get("region_scope") or "unknown"
        if rank.get(rs, 0) > rank.get(scope, 0):
            scope = rs
    if not regions:
        regions = ["United States"]
        scope = scope if scope != "unknown" else "national"
    return regions, scope


def _action_for(band: str) -> dict[str, Any]:
    action = _ACTIONS[band]
    return {
        "code": action["code"],
        "priority": action["priority"],
        "summary": action["summary"],
        "steps": list(action["steps"]),
    }


def compact_recall(m: dict[str, Any], detail: bool = False) -> dict[str, Any]:
    rec = m["record"]
    out = {
        "id": rec["id"],
        "source": rec["source"],
        "recall_id": rec["recall_id"],
        "recall_class": rec.get("recall_class"),
        "severity": rec.get("severity"),
        "recall_date": rec.get("recall_date"),
        "brand": truncate(rec.get("brand"), 120),
        "product_name": truncate(rec.get("product_name"), 160),
        "hazard": truncate(rec.get("hazard"), 260),
        "affected_regions": rec.get("affected_regions") or [],
        "url": rec.get("url"),
        "matched_on": m["matched_on"],
        "match_confidence": m["match_confidence"],
        "risk_points": m["points"],
        "recency_band": m["recency_band"],
    }
    if detail:
        out["product_description"] = truncate(rec.get("product_description"), 400)
        out["remedy"] = truncate(rec.get("remedy"), 300)
        out["severity_basis"] = rec.get("severity_basis")
        out["distribution"] = truncate(rec.get("distribution"), 160)
        out["units_affected"] = rec.get("units_affected")
        out["status"] = rec.get("status")
    return out


def search_view(rec: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": rec["id"],
        "source": rec["source"],
        "source_name": rec["source_name"],
        "category": rec["category"],
        "recall_id": rec["recall_id"],
        "recall_class": rec.get("recall_class"),
        "severity": rec.get("severity"),
        "severity_basis": rec.get("severity_basis"),
        "recall_date": rec.get("recall_date"),
        "brand": truncate(rec.get("brand"), 120),
        "product_name": truncate(rec.get("product_name"), 200),
        "product_description": truncate(rec.get("product_description"), 500),
        "hazard": truncate(rec.get("hazard"), 400),
        "remedy": truncate(rec.get("remedy"), 300),
        "status": rec.get("status"),
        "units_affected": rec.get("units_affected"),
        "distribution": truncate(rec.get("distribution"), 200),
        "affected_regions": rec.get("affected_regions") or [],
        "upc": rec.get("upc") or [],
        "models": rec.get("models") or [],
        "url": rec.get("url"),
    }


def scoring_model() -> dict[str, Any]:
    return {
        "version": SCORING_VERSION,
        "class_points": dict(CLASS_POINTS),
        "severity_points": dict(SEVERITY_POINTS),
        "recency_multiplier": {"last_90_days": RECENCY_90D, "last_365_days": RECENCY_1Y, "older": RECENCY_OLDER},
        "match_confidence": {
            "upc": 1.0,
            "model": 0.9,
            "brand": 0.85,
            "product_all_tokens": 0.8,
            "product_partial": 0.6,
            "multi_identifier_bonus": 0.05,
        },
        "accumulation_factor": ACCUMULATION_FACTOR,
        "formula": (
            "recall_points = base_points × recency_multiplier × match_confidence; "
            "score = min(100, round(top_recall_points + 0.35 × sum(other_recall_points)))"
        ),
        "bands": {"none": "0", "low": "1-12", "medium": "13-39", "high": "40-69", "critical": "70-100"},
    }


# --------------------------------------------------------------------------- #
# source fetching (shared by risk-check, search and batch)
# --------------------------------------------------------------------------- #
def resolve_sources(sources: list[str] | None, categories: list[str] | None) -> list[str]:
    if sources:
        bad = [s for s in sources if s not in SOURCES]
        if bad:
            raise InputError(f"Unknown source(s): {', '.join(bad)}. Allowed: {', '.join(SOURCES)}")
        picked = [s for s in SOURCES if s in sources]
    else:
        picked = list(SOURCES)
    if categories:
        bad_c = [c for c in categories if c not in CATEGORIES]
        if bad_c:
            raise InputError(f"Unknown category(ies): {', '.join(bad_c)}. Allowed: {', '.join(CATEGORIES)}")
        allowed = {s for c in categories for s in CATEGORY_TO_SOURCES[c]}
        picked = [s for s in picked if s in allowed]
    if not picked:
        raise InputError("No sources selected — check `sources` / `category`.")
    return picked


def _openfda_clauses(ids: dict[str, Any], keywords: list[str]) -> list[str]:
    clauses: list[str] = []
    brand = safe_term(ids.get("brand"))
    product = safe_term(ids.get("product"))
    upc = safe_term(ids.get("upc"))
    model = safe_term(ids.get("model"))

    if brand:
        clauses.append(f'recalling_firm:"{brand}"')
    if product:
        clauses.append(f'product_description:"{product}"')
    if upc:
        clauses.append(f'code_info:"{upc}"')
    if model:
        clauses.append(f'product_description:"{model}"')
        clauses.append(f'code_info:"{model}"')
    for kw in keywords[:4]:
        v = safe_term(kw)
        if not v:
            continue
        for field in ("product_description", "reason_for_recall", "recalling_firm", "code_info"):
            clauses.append(f'{field}:"{v}"')
    return list(dict.fromkeys(clauses))


def _cpsc_param_queries(ids: dict[str, Any], keywords: list[str], fast: bool = False) -> list[dict[str, str]]:
    """CPSC server-side queries for identifiers only.

    The SaferProducts REST API has no hazard filter (``Hazard=`` returns nothing) and its
    description filter only reads the top-level Description, so keyword search is done
    locally over title + products + hazards + description after reading the window once.
    """
    queries: list[dict[str, str]] = []
    brand = safe_term(ids.get("brand"))
    product = safe_term(ids.get("product"))
    upc = safe_term(ids.get("upc"))
    model = safe_term(ids.get("model"))

    if brand:
        queries.append({"Manufacturer": brand})
        queries.append({"RecallTitle": brand})
        if not fast:
            queries.append({"Retailer": brand})
    if product:
        queries.append({"ProductName": product})
        if not fast:
            queries.append({"RecallTitle": product})
    if upc:
        queries.append({"UPC": upc})
    if model:
        queries.append({"RecallTitle": model})
        if not fast:
            queries.append({"RecallDescription": model})

    seen: set[tuple[tuple[str, str], ...]] = set()
    deduped: list[dict[str, str]] = []
    for q in queries:
        key = tuple(sorted(q.items()))
        if key not in seen:
            seen.add(key)
            deduped.append(q)
    return deduped


def _in_window(rec: dict[str, Any], since: date, until: date) -> bool:
    d = parse_date(rec.get("recall_date"))
    if d is None:
        return True
    return since <= d <= until


def fetch_candidates(
    sc: SourceClient,
    *,
    ids: dict[str, Any],
    keywords: list[str],
    sources: list[str],
    since: date,
    until: date,
    model_year: int | None = None,
    nhtsa_pages: int = 3,
    nhtsa_time_budget: float = 6.0,
    fast: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fetch + normalize candidate records from the selected sources.

    Never raises for one dead source: failures are recorded in the evidence block.
    Raises SourceUnavailable only when *every* requested source failed.
    """
    records: list[dict[str, Any]] = []
    checked: list[str] = []
    failed: list[dict[str, str]] = []
    scanned: dict[str, int] = {}
    nhtsa_scan: dict[str, Any] | None = None

    for source in sources:
        try:
            source_recs: list[dict[str, Any]] = []
            if source in ("openfda_food", "openfda_drug", "openfda_device"):
                clauses = _openfda_clauses(ids, keywords)
                if not clauses:
                    checked.append(source)
                    scanned[source] = 0
                    continue
                raws = sc.query_openfda(source, clauses, since, until, limit=100)
                for raw in raws:
                    rec = normalize_fda(raw, source)
                    if rec:
                        source_recs.append(rec)
            elif source == "cpsc":
                merged: dict[str, dict[str, Any]] = {}
                if ids:
                    for q in _cpsc_param_queries(ids, keywords, fast=fast):
                        for raw in sc.query_cpsc(q, since, until):
                            rid = clean_text(raw.get("RecallNumber") or raw.get("RecallID"))
                            if rid and rid not in merged:
                                merged[rid] = raw
                if keywords:
                    # CPSC cannot filter hazard/product text server-side: read the whole date window
                    # (cached by TTL) and let the keyword matcher read title, products, hazards, description.
                    for raw in sc.query_cpsc({}, since, until):
                        rid = clean_text(raw.get("RecallNumber") or raw.get("RecallID"))
                        if rid and rid not in merged:
                            merged[rid] = raw
                for raw in merged.values():
                    rec = normalize_cpsc(raw)
                    if rec:
                        source_recs.append(rec)
            elif source == "nhtsa":
                if model_year and ids.get("brand") and ids.get("product"):
                    raws = sc.query_nhtsa_vehicle(str(ids["brand"]), str(ids["product"]), int(model_year))
                    for raw in raws:
                        rec = normalize_nhtsa_vehicle(raw)
                        if rec:
                            source_recs.append(rec)
                    nhtsa_scan = {"mode": "recalls_by_vehicle", "records_returned": len(raws)}
                else:
                    raws, scan = sc.query_nhtsa_flat(
                        since, max_pages=nhtsa_pages, time_budget=nhtsa_time_budget
                    )
                    for raw in raws:
                        rec = normalize_nhtsa_flat(raw)
                        if rec:
                            source_recs.append(rec)
                    nhtsa_scan = scan

            source_recs = [r for r in source_recs if _in_window(r, since, until)]
            checked.append(source)
            scanned[source] = len(source_recs)
            records.extend(source_recs)
        except SourceError as exc:
            failed.append({"source": source, "error": exc.message})

    if not checked:
        raise SourceUnavailable(
            "All requested sources failed: " + "; ".join(f"{f['source']}: {f['error']}" for f in failed)
        )

    # de-duplicate across queries (same recall can be returned by several CPSC queries)
    deduped: dict[str, dict[str, Any]] = {}
    for rec in records:
        if rec["id"] not in deduped:
            deduped[rec["id"]] = rec

    partial_reasons: list[str] = [f"{f['source']}: {f['error']}" for f in failed]
    if nhtsa_scan is not None and nhtsa_scan.get("mode") == "recent_scan" and not nhtsa_scan.get("window_covered", True):
        partial_reasons.append(
            f"NHTSA coverage incomplete: newest-first scan stopped after {nhtsa_scan.get('pages_fetched')} page(s) "
            f"({nhtsa_scan.get('records_in_window')} records, oldest {nhtsa_scan.get('oldest_record_date')}) "
            f"before reaching the window start {since.isoformat()}; pass `model_year` with brand+product "
            f"for a full recallsByVehicle lookup."
        )
    evidence: dict[str, Any] = {
        "sources_checked": checked,
        "sources_failed": failed,
        "records_scanned": scanned,
        "partial": bool(partial_reasons),
    }
    if partial_reasons:
        evidence["partial_reasons"] = partial_reasons
    if nhtsa_scan is not None:
        evidence["nhtsa_scan"] = nhtsa_scan
    return list(deduped.values()), evidence


# --------------------------------------------------------------------------- #
# risk-check
# --------------------------------------------------------------------------- #
def _normalize_ids(raw: dict[str, Any]) -> dict[str, str]:
    ids: dict[str, str] = {}
    for key in ("brand", "product", "upc", "model"):
        val = clean_text(raw.get(key))
        if val:
            ids[key] = val
    if not ids:
        raise InputError(
            "Provide at least one identifier: `brand`, `product`, `upc`, or `model`."
        )
    if ids.get("upc") and len(digits_only(ids["upc"])) < MIN_UPC_LEN:
        raise InputError("`upc` must contain at least 8 digits.")
    return ids


def risk_check_core(
    sc: SourceClient,
    *,
    ids_raw: dict[str, Any],
    categories: list[str] | None = None,
    sources: list[str] | None = None,
    lookback_days: int = 365,
    model_year: int | None = None,
    include_recalls: bool = True,
    max_recalls: int = 10,
    nhtsa_pages: int = 3,
    nhtsa_time_budget: float = 6.0,
    fast: bool = False,
    today: date | None = None,
) -> dict[str, Any]:
    ids = _normalize_ids(ids_raw)
    picked_sources = resolve_sources(sources, categories)
    if not isinstance(lookback_days, int) or lookback_days < 1 or lookback_days > 730:
        raise InputError("`lookback_days` must be an integer between 1 and 730.")

    today = today or datetime.now(timezone.utc).date()
    since = today - timedelta(days=lookback_days)

    records, evidence = fetch_candidates(
        sc,
        ids=ids,
        keywords=[],
        sources=picked_sources,
        since=since,
        until=today,
        model_year=model_year,
        nhtsa_pages=nhtsa_pages,
        nhtsa_time_budget=nhtsa_time_budget,
        fast=fast,
    )

    matched = evaluate_records(records, ids, today=today)

    if matched:
        top = matched[0]["points"]
        rest = sum(m["points"] for m in matched[1:])
        raw_total = top + ACCUMULATION_FACTOR * rest
        score = int(min(MAX_SCORE, max(1.0, math.floor(raw_total + 0.5))))
        band = _band_for_score(score)
    else:
        top = 0.0
        rest = 0.0
        raw_total = 0.0
        score = 0
        band = "none"

    counts_90 = _class_counts(matched, 90)
    counts_1y = _class_counts(matched, 365)
    regions, region_scope = _region_summary(matched)

    breakdown_components = [
        {
            "recall_id": m["record"]["recall_id"],
            "source": m["record"]["source"],
            "recall_class": m["record"].get("recall_class"),
            "severity": m["record"].get("severity"),
            "recall_date": m["record"].get("recall_date"),
            "days_ago": m["days_ago"],
            "base_points": m["base_points"],
            "recency_multiplier": m["recency_multiplier"],
            "match_confidence": m["match_confidence"],
            "points": m["points"],
            "matched_on": m["matched_on"],
        }
        for m in matched[:10]
    ]

    result: dict[str, Any] = {
        "query": {
            "identifiers": ids,
            "model_year": model_year,
            "categories": categories or [SOURCE_TO_CATEGORY[s] for s in picked_sources],
            "sources": picked_sources,
            "lookback_days": lookback_days,
            "window_start": since.isoformat(),
            "window_end": today.isoformat(),
        },
        "risk_score": score,
        "risk_band": band,
        "action_required": _action_for(band),
        "recall_classes": {
            "last_90_days": counts_90,
            "last_365_days": counts_1y,
            "worst_class": _worst_class(matched),
            "weights": dict(CLASS_WEIGHTS),
        },
        "affected_regions": regions,
        "region_scope": region_scope,
        "counts": {
            "matched_total": len(matched),
            "last_90_days": sum(counts_90.values()),
            "last_365_days": sum(counts_1y.values()),
        },
        "worst_recall": compact_recall(matched[0], detail=True) if matched else None,
        "risk_breakdown": {
            "formula": scoring_model()["formula"],
            "top_recall_points": top if matched else 0.0,
            "additional_recalls_points": round(ACCUMULATION_FACTOR * rest, 2) if matched else 0.0,
            "raw_total": round(raw_total, 2) if matched else 0.0,
            "components": breakdown_components,
            "scoring_model": scoring_model(),
        },
        "evidence": evidence,
        "disclaimer": DISCLAIMER,
    }

    if include_recalls and max_recalls > 0:
        result["matched_recalls"] = [compact_recall(m) for m in matched[:max_recalls]]
        result["matched_recalls_truncated"] = len(matched) > max_recalls
    else:
        result["matched_recalls"] = []

    result["partial"] = bool(evidence.get("partial"))
    if evidence.get("partial_reasons"):
        result["partial_reasons"] = evidence["partial_reasons"]
    if result["partial"] and band in ("none", "low"):
        # Coverage was incomplete: do not present an incomplete scan as a clean NO_ACTION.
        result["action_required"] = {
            "code": "INCOMPLETE_COVERAGE",
            "priority": "P3_LOW",
            "summary": (
                "Incomplete coverage: part of the selected sources or window could not be scanned, "
                "so a clean result is not confirmed."
            ),
            "steps": [
                "Treat this score as unconfirmed: coverage was incomplete (see `partial_reasons`).",
                "Narrow `category` to the product's source, or pass `model_year` with brand+product for NHTSA.",
                "Re-run the check before relying on a no-recall result.",
            ],
        }
        if "partial_reasons" in result:
            result["action_required"]["steps"] = result["action_required"]["steps"][:4]

    return result


# --------------------------------------------------------------------------- #
# recalls/search
# --------------------------------------------------------------------------- #
def search_core(
    sc: SourceClient,
    *,
    keywords: list[str],
    ids_raw: dict[str, Any],
    categories: list[str] | None = None,
    sources: list[str] | None = None,
    lookback_days: int = 90,
    since: str | None = None,
    until: str | None = None,
    model_year: int | None = None,
    limit: int = 25,
    min_severity: str = "any",
    recall_class: str | None = None,
    sort: str = "date",
    nhtsa_pages: int = 3,
    nhtsa_time_budget: float = 6.0,
    today: date | None = None,
) -> dict[str, Any]:
    keywords = [clean_text(k) for k in keywords if clean_text(k)]
    ids = {k: clean_text(v) for k, v in ids_raw.items() if clean_text(v)}
    if not keywords and not ids:
        raise InputError(
            "Provide at least one search criterion: `keywords`, `brand`, `product`, `upc`, or `model`."
        )
    if min_severity not in ("any", "low", "medium", "high"):
        raise InputError("`min_severity` must be one of: any, low, medium, high.")
    if recall_class is not None and recall_class not in ("Class I", "Class II", "Class III", "unclassified"):
        raise InputError("`recall_class` must be one of: Class I, Class II, Class III, unclassified.")
    if sort not in ("date", "severity"):
        raise InputError("`sort` must be one of: date, severity.")
    if not isinstance(limit, int) or limit < 1 or limit > 100:
        raise InputError("`limit` must be an integer between 1 and 100.")

    today = today or datetime.now(timezone.utc).date()
    if until:
        until_d = parse_date(until)
        if until_d is None:
            raise InputError("`until` must be a date in YYYY-MM-DD format.")
    else:
        until_d = today
    if since:
        since_d = parse_date(since)
        if since_d is None:
            raise InputError("`since` must be a date in YYYY-MM-DD format.")
    else:
        if not isinstance(lookback_days, int) or lookback_days < 1 or lookback_days > 730:
            raise InputError("`lookback_days` must be an integer between 1 and 730.")
        since_d = until_d - timedelta(days=lookback_days)
    if since_d > until_d:
        raise InputError("`since` must be on or before `until`.")

    picked_sources = resolve_sources(sources, categories)

    records, evidence = fetch_candidates(
        sc,
        ids=ids,
        keywords=keywords,
        sources=picked_sources,
        since=since_d,
        until=until_d,
        model_year=model_year,
        nhtsa_pages=nhtsa_pages,
        nhtsa_time_budget=nhtsa_time_budget,
        fast=False,
    )

    sev_rank = {"low": 1, "medium": 2, "high": 3}
    kw_norm = [norm_text(k) for k in keywords if norm_text(k)]

    filtered: list[dict[str, Any]] = []
    for rec in records:
        if kw_norm:
            blob = _keyword_blob(rec)
            if not any(phrase_in(blob, k) or k in blob for k in kw_norm):
                continue
        if ids:
            matched_on, _conf = match_record(rec, ids)
            if not matched_on:
                continue
        if min_severity != "any" and sev_rank.get(rec.get("severity") or "low", 0) < sev_rank[min_severity]:
            continue
        if recall_class is not None:
            cls = rec.get("recall_class") or "unclassified"
            if cls != recall_class:
                continue
        filtered.append(rec)

    if sort == "severity":
        cls_rank = {"Class I": 0, "Class II": 1, "Class III": 2, "unclassified": 3}
        sev_weight = {"high": 0, "medium": 1, "low": 2}
        filtered.sort(
            key=lambda r: (
                cls_rank.get(r.get("recall_class") or "unclassified", 3),
                sev_weight.get(r.get("severity") or "low", 2),
                "" if not r.get("recall_date") else _neg_date(r["recall_date"]),
            )
        )
    else:
        filtered.sort(key=lambda r: r.get("recall_date") or "", reverse=True)

    total_matched = len(filtered)
    page = filtered[:limit]

    return {
        "query": {
            "keywords": keywords,
            "identifiers": ids,
            "model_year": model_year,
            "categories": categories or [SOURCE_TO_CATEGORY[s] for s in picked_sources],
            "sources": picked_sources,
            "since": since_d.isoformat(),
            "until": until_d.isoformat(),
            "min_severity": min_severity,
            "recall_class": recall_class,
            "sort": sort,
            "limit": limit,
        },
        "total_matched": total_matched,
        "returned": len(page),
        "truncated": total_matched > limit,
        "recalls": [search_view(r) for r in page],
        "evidence": evidence,
        "disclaimer": DISCLAIMER,
    }


def _neg_date(iso: str) -> str:
    # invert the sort key so "newest first" works inside ascending tuples
    return "".join(chr(0x10FFFF - ord(c)) for c in iso)


# --------------------------------------------------------------------------- #
# batch-screen
# --------------------------------------------------------------------------- #
def batch_screen_core(
    sc: SourceClient,
    *,
    items: list[dict[str, Any]],
    categories: list[str] | None = None,
    sources: list[str] | None = None,
    lookback_days: int = 365,
    include_recalls: bool = False,
    max_recalls: int = 3,
    nhtsa_pages: int = 3,
    nhtsa_time_budget: float = 6.0,
    today: date | None = None,
) -> dict[str, Any]:
    if not items:
        raise InputError("`items` must contain at least one product.")
    if len(items) > 50:
        raise InputError("`items` supports at most 50 products per call.")

    results: list[dict[str, Any]] = []
    bands = {"none": 0, "low": 0, "medium": 0, "high": 0, "critical": 0}
    highest = 0
    requires_action = 0
    sources_checked: list[str] = []
    sources_failed: list[dict[str, str]] = []
    partial_reasons: list[str] = []
    failures_by_source: dict[str, str] = {}

    for idx, item in enumerate(items):
        try:
            ids = _normalize_ids(item)
        except InputError as exc:
            raise InputError(f"items[{idx}]: {exc}") from exc
        sku = clean_text(item.get("sku")) or clean_text(item.get("id")) or f"item-{idx + 1}"
        model_year = item.get("model_year")

        try:
            core = risk_check_core(
                sc,
                ids_raw=ids,
                categories=categories,
                sources=sources,
                lookback_days=lookback_days,
                model_year=model_year,
                include_recalls=include_recalls,
                max_recalls=max_recalls,
                nhtsa_pages=nhtsa_pages,
                nhtsa_time_budget=nhtsa_time_budget,
                fast=True,
                today=today,
            )
        except SourceUnavailable as exc:
            raise SourceUnavailable(str(exc)) from exc

        for reason in core["evidence"].get("partial_reasons", []):
            if reason not in partial_reasons:
                partial_reasons.append(reason)
        for s in core["evidence"]["sources_checked"]:
            if s not in sources_checked:
                sources_checked.append(s)
        for f in core["evidence"]["sources_failed"]:
            if f["source"] not in failures_by_source:
                failures_by_source[f["source"]] = f["error"]
                sources_failed.append(f)

        band = core["risk_band"]
        bands[band] += 1
        highest = max(highest, core["risk_score"])
        if core["action_required"]["code"] not in ("NO_ACTION", "MONITOR"):
            requires_action += 1

        entry: dict[str, Any] = {
            "sku": sku,
            "identifiers": core["query"]["identifiers"],
            "risk_score": core["risk_score"],
            "risk_band": band,
            "action_required": core["action_required"],
            "recall_classes": core["recall_classes"],
            "affected_regions": core["affected_regions"],
            "region_scope": core["region_scope"],
            "matched_recall_count": core["counts"]["matched_total"],
            "counts": core["counts"],
            "worst_recall": core["worst_recall"],
        }
        if include_recalls:
            entry["matched_recalls"] = core.get("matched_recalls", [])
        results.append(entry)

    results.sort(key=lambda r: r["risk_score"], reverse=True)

    return {
        "query": {
            "items": len(items),
            "categories": categories or sorted({SOURCE_TO_CATEGORY[s] for s in sources_checked}),
            "sources": sources_checked,
            "lookback_days": lookback_days,
        },
        "summary": {
            "items": len(results),
            "bands": bands,
            "highest_risk_score": highest,
            "items_requiring_action": requires_action,
            "sources_checked": sources_checked,
            "partial": bool(sources_failed or partial_reasons),
            **({"partial_reasons": partial_reasons} if partial_reasons else {}),
        },
        "results": results,
        "evidence": {
            "sources_checked": sources_checked,
            "sources_failed": sources_failed,
            "partial": bool(sources_failed or partial_reasons),
            **({"partial_reasons": partial_reasons} if partial_reasons else {}),
        },
        "disclaimer": DISCLAIMER,
    }
