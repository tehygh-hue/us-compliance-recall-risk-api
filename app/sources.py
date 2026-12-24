"""Public US recall data sources (openFDA, CPSC, NHTSA) — fetch + normalize.

All five feeds are official, free and keyless (no login, no API key, no proxy):

  * openFDA food enforcement reports     https://api.fda.gov/food/enforcement.json
  * openFDA drug enforcement reports     https://api.fda.gov/drug/enforcement.json
  * openFDA device enforcement reports   https://api.fda.gov/device/enforcement.json
  * CPSC consumer product recalls        https://www.saferproducts.gov/RestWebServices/Recall
  * NHTSA vehicle recalls                https://api.nhtsa.gov/recalls
                                         https://api.nhtsa.gov/recalls/recallsByVehicle

Every record is normalized into one common shape (see ``normalize_*``) and the
source-specific class/severity information is preserved with an explicit
``severity_basis`` so the caller can tell official FDA classes apart from the
transparent CPSC/NHTSA heuristics.
"""

from __future__ import annotations

import os
import re
import threading
import time
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import quote

import httpx

USER_AGENT = "us-compliance-recall-risk-api/1.0 (+https://api.market)"
OPENFDA_BASE = "https://api.fda.gov"
CPSC_URL = "https://www.saferproducts.gov/RestWebServices/Recall"
NHTSA_FLAT_URL = "https://api.nhtsa.gov/recalls"
NHTSA_VEHICLE_URL = "https://api.nhtsa.gov/recalls/recallsByVehicle"

SOURCES = ["openfda_food", "openfda_drug", "openfda_device", "cpsc", "nhtsa"]
CATEGORIES = ["food", "drug", "device", "consumer_product", "vehicle"]

CATEGORY_TO_SOURCES = {
    "food": ["openfda_food"],
    "drug": ["openfda_drug"],
    "device": ["openfda_device"],
    "consumer_product": ["cpsc"],
    "vehicle": ["nhtsa"],
}
SOURCE_TO_CATEGORY = {
    "openfda_food": "food",
    "openfda_drug": "drug",
    "openfda_device": "device",
    "cpsc": "consumer_product",
    "nhtsa": "vehicle",
}
SOURCE_META = {
    "openfda_food": {
        "name": "FDA Food Enforcement (openFDA)",
        "category": "food",
        "endpoint": "food",
        "url": "https://api.fda.gov/food/enforcement.json",
    },
    "openfda_drug": {
        "name": "FDA Drug Enforcement (openFDA)",
        "category": "drug",
        "endpoint": "drug",
        "url": "https://api.fda.gov/drug/enforcement.json",
    },
    "openfda_device": {
        "name": "FDA Device Enforcement (openFDA)",
        "category": "device",
        "endpoint": "device",
        "url": "https://api.fda.gov/device/enforcement.json",
    },
    "cpsc": {
        "name": "CPSC Consumer Product Recalls (SaferProducts)",
        "category": "consumer_product",
        "endpoint": None,
        "url": CPSC_URL,
    },
    "nhtsa": {
        "name": "NHTSA Vehicle Recalls",
        "category": "vehicle",
        "endpoint": None,
        "url": NHTSA_FLAT_URL,
    },
}

FDA_CLASS_TO_SEVERITY = {"Class I": "high", "Class II": "medium", "Class III": "low"}

CPSC_HIGH_RE = re.compile(
    r"\b(death|deaths|fatal|fatally|died|dies|strangulat\w*|suffocat\w*|drown\w*|"
    r"electrocut\w*|entrap\w*|amputat\w*)\b",
    re.IGNORECASE,
)
CPSC_MEDIUM_RE = re.compile(
    r"\b(injur\w*|burn\w*|fire|chok\w*|laceration\w*|fall\w*|hazard\w*|risk|"
    r"tip[- ]?over|explos\w*|shock\w*)\b",
    re.IGNORECASE,
)
INJURY_RE = re.compile(r"\binjur\w*", re.IGNORECASE)
NO_INJURY_RE = re.compile(r"\bno\s+(?:injur\w*|reports?\s+of\s+injur\w*)", re.IGNORECASE)

_WS_RE = re.compile(r"\s+")

_COUNTRY_WORDS = {
    "canada": "Canada",
    "mexico": "Mexico",
    "united kingdom": "United Kingdom",
    "germany": "Germany",
    "france": "France",
    "italy": "Italy",
    "spain": "Spain",
    "japan": "Japan",
    "china": "China",
    "australia": "Australia",
    "new zealand": "New Zealand",
    "brazil": "Brazil",
    "india": "India",
    "netherlands": "Netherlands",
    "belgium": "Belgium",
    "switzerland": "Switzerland",
    "ireland": "Ireland",
    "south korea": "South Korea",
    "singapore": "Singapore",
}


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def clean_text(value: Any) -> str:
    if value is None:
        return ""
    return _WS_RE.sub(" ", str(value)).strip()


def truncate(value: Any, limit: int) -> str:
    text = clean_text(value)
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def safe_term(value: Any, limit: int = 80) -> str:
    """Make a user-supplied term safe for a quoted query phrase."""
    text = re.sub(r'["\\\r\n\t()]', " ", str(value or ""))
    text = _WS_RE.sub(" ", text).strip()
    return text[:limit]


def parse_date(value: Any) -> date | None:
    """Parse 'YYYYMMDD', 'YYYY-MM-DD', ISO-8601, or NHTSA 'DD/MM/YYYY'."""
    if value is None or value == "":
        return None
    raw = str(value).strip()
    if not raw:
        return None
    if len(raw) == 8 and raw.isdigit():
        try:
            return datetime.strptime(raw, "%Y%m%d").date()
        except ValueError:
            pass
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", raw)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
    iso = raw.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc)
    return dt.date()


def iso_or_none(value: Any) -> str | None:
    d = parse_date(value)
    return d.isoformat() if d else None


def infer_regions(distribution: Any, source: str) -> tuple[list[str], str]:
    """Normalize a free-text distribution pattern into region labels + scope."""
    text = clean_text(distribution).lower()
    regions = ["United States"]
    if source in ("cpsc", "nhtsa") or not text:
        return regions, "national"

    scope = "national"
    if any(w in text for w in ("worldwide", "world-wide", "international", "globally", "global ")):
        regions.append("International")
        scope = "international"
    for word, label in _COUNTRY_WORDS.items():
        if re.search(rf"\b{re.escape(word)}\b", text) and label not in regions:
            regions.append(label)
    if len(regions) > 1:
        scope = "international"
    if (
        "nationwide" not in text
        and scope != "international"
        and any(w in text for w in ("states of", "only in", "limited to", "within "))
    ):
        scope = "regional"
    return regions, scope


# --------------------------------------------------------------------------- #
# TTL cache (HTTP responses keyed by URL + query params)
# --------------------------------------------------------------------------- #
class TTLCache:
    def __init__(self, ttl: float = 300.0, max_entries: int = 512) -> None:
        self.ttl = float(ttl)
        self.max_entries = int(max_entries)
        self._data: dict[Any, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def get(self, key: Any) -> Any:
        if self.ttl <= 0:
            return None
        with self._lock:
            item = self._data.get(key)
            if item is None:
                return None
            expires, value = item
            if expires < time.monotonic():
                self._data.pop(key, None)
                return None
            return value

    def set(self, key: Any, value: Any) -> None:
        if self.ttl <= 0:
            return
        with self._lock:
            if len(self._data) >= self.max_entries:
                # drop the oldest ~10% (cheap approximate eviction)
                for k in list(self._data.keys())[: max(1, self.max_entries // 10)]:
                    self._data.pop(k, None)
            self._data[key] = (time.monotonic() + self.ttl, value)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


def _env_ttl() -> float:
    try:
        return float(os.environ.get("CACHE_TTL_SECONDS", "300"))
    except ValueError:
        return 300.0


_CACHE = TTLCache(ttl=_env_ttl())


def clear_cache() -> None:
    _CACHE.clear()


class SourceError(Exception):
    def __init__(self, source: str, message: str) -> None:
        super().__init__(f"{source}: {message}")
        self.source = source
        self.message = message


# --------------------------------------------------------------------------- #
# HTTP client wrapper
# --------------------------------------------------------------------------- #
class SourceClient:
    """Thin wrapper around an httpx.Client with retries and a response cache."""

    def __init__(self, http: httpx.Client, cache: TTLCache | None = None) -> None:
        self.http = http
        self.cache = cache if cache is not None else _CACHE
        self.request_count = 0
        self.error_count = 0

    def _get_json(
        self,
        source: str,
        url: str,
        params: dict[str, Any],
        allow_not_found: bool = False,
    ) -> Any | None:
        key = (url, tuple(sorted((k, str(v)) for k, v in params.items())))
        cached = self.cache.get(key)
        if cached is not None:
            return cached

        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                resp = self.http.get(url, params=params)
            except httpx.HTTPError as exc:
                last_exc = exc
                self.error_count += 1
                if attempt == 0:
                    time.sleep(0.3)
                    continue
                raise SourceError(source, f"request failed: {exc!r}") from exc

            self.request_count += 1
            status = resp.status_code

            if status == 200:
                try:
                    data = resp.json()
                except ValueError as exc:
                    self.error_count += 1
                    raise SourceError(source, "non-JSON response") from exc
                self.cache.set(key, data)
                return data

            if status == 404 and allow_not_found:
                # openFDA answers 404 NOT_FOUND when a query matches zero records
                self.cache.set(key, [])
                return []

            if status == 429 or status >= 500:
                self.error_count += 1
                if attempt == 0:
                    time.sleep(0.5)
                    continue
                raise SourceError(source, f"HTTP {status}")

            self.error_count += 1
            raise SourceError(source, f"HTTP {status}")

        raise SourceError(source, f"request failed: {last_exc!r}")

    # ---- openFDA ----------------------------------------------------------- #
    def query_openfda(
        self,
        source: str,
        clauses: list[str],
        since: date,
        until: date,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        endpoint = SOURCE_META[source]["endpoint"]
        url = f"{OPENFDA_BASE}/{endpoint}/enforcement.json"
        search = f"({' OR '.join(clauses)}) AND report_date:[{since:%Y%m%d} TO {until:%Y%m%d}]"
        data = self._get_json(
            source,
            url,
            {"search": search, "limit": max(1, min(limit, 100)), "sort": "report_date:desc"},
            allow_not_found=True,
        )
        if not isinstance(data, dict):
            return []
        return [r for r in (data.get("results") or []) if isinstance(r, dict)]

    # ---- CPSC -------------------------------------------------------------- #
    def query_cpsc(self, params: dict[str, str], since: date, until: date) -> list[dict[str, Any]]:
        query = {
            "format": "json",
            "RecallDateStart": since.isoformat(),
            "RecallDateEnd": until.isoformat(),
        }
        query.update(params)
        data = self._get_json("cpsc", CPSC_URL, query)
        if not isinstance(data, list):
            return []
        rows = [r for r in data if isinstance(r, dict)]
        # The CPSC API has no paging; guard against a runaway query.
        if len(rows) > 1500:
            rows.sort(key=lambda r: str(r.get("RecallDate") or ""), reverse=True)
            rows = rows[:1500]
        return rows

    # ---- NHTSA ------------------------------------------------------------- #
    def query_nhtsa_flat(
        self,
        since: date,
        max_pages: int = 3,
        time_budget: float = 6.0,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Scan the newest NHTSA recalls (no keyword filter exists server-side)."""
        started = time.monotonic()
        records: list[dict[str, Any]] = []
        offset = 0
        pages = 0
        reached_since = False

        while pages < max_pages:
            if pages > 0 and time.monotonic() - started > time_budget:
                break
            data = self._get_json(
                "nhtsa",
                NHTSA_FLAT_URL,
                {"sort": "recall573Date", "order": "desc", "max": 100, "offset": offset},
            )
            rows = [r for r in ((data or {}).get("results") or []) if isinstance(r, dict)]
            if not rows:
                reached_since = True
                break
            pages += 1
            for r in rows:
                d = parse_date(r.get("recall573Date") or r.get("createDate"))
                if d is not None and d < since:
                    reached_since = True
                    break
                records.append(r)
            if reached_since or len(rows) < 100:
                reached_since = True
                break
            offset += 100

        oldest = None
        if records:
            oldest = iso_or_none(records[-1].get("recall573Date") or records[-1].get("createDate"))
        scan = {
            "mode": "recent_scan",
            "pages_fetched": pages,
            "records_in_window": len(records),
            "oldest_record_date": oldest,
            "window_covered": bool(reached_since),
            "truncated": not reached_since,
            "max_pages": max_pages,
        }
        return records, scan

    def query_nhtsa_vehicle(self, make: str, model: str, model_year: int) -> list[dict[str, Any]]:
        data = self._get_json(
            "nhtsa",
            NHTSA_VEHICLE_URL,
            {"make": make, "model": model, "modelYear": str(model_year)},
        )
        if not isinstance(data, dict):
            return []
        return [r for r in (data.get("results") or []) if isinstance(r, dict)]


# --------------------------------------------------------------------------- #
# normalization
# --------------------------------------------------------------------------- #
def normalize_class(value: Any) -> str | None:
    v = clean_text(value).lower().replace(" ", "")
    if v in ("classi", "class1", "i"):
        return "Class I"
    if v in ("classii", "class2", "ii"):
        return "Class II"
    if v in ("classiii", "class3", "iii"):
        return "Class III"
    return None


def normalize_fda(raw: dict[str, Any], source: str) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    recall_number = clean_text(raw.get("recall_number") or raw.get("event_id"))
    if not recall_number:
        return None
    meta = SOURCE_META[source]
    endpoint = meta["endpoint"]

    firm = clean_text(raw.get("recalling_firm"))
    product_desc = clean_text(raw.get("product_description"))
    reason = clean_text(raw.get("reason_for_recall"))
    classification = clean_text(raw.get("classification"))
    recall_class = normalize_class(classification)

    if recall_class:
        severity = FDA_CLASS_TO_SEVERITY[recall_class]
        severity_basis = f"FDA enforcement classification: {recall_class}"
    else:
        severity = "medium"
        severity_basis = "FDA enforcement record without a class (classified as medium by default)"

    recall_date = iso_or_none(raw.get("report_date")) or iso_or_none(raw.get("recall_initiation_date"))
    distribution = clean_text(raw.get("distribution_pattern"))
    regions, scope = infer_regions(distribution, source)

    title = f"{firm}: {product_desc}" if firm else product_desc
    search_url = (
        f"{OPENFDA_BASE}/{endpoint}/enforcement.json"
        f"?search=recall_number:%22{quote(recall_number, safe='')}%22"
    )

    return {
        "id": f"{source}:{recall_number}",
        "source": source,
        "source_name": meta["name"],
        "category": meta["category"],
        "recall_id": recall_number,
        "title": truncate(title, 240),
        "product_name": truncate(product_desc, 200),
        "brand": truncate(firm, 120),
        "product_description": truncate(product_desc, 700),
        "hazard": truncate(reason, 500),
        "remedy": truncate(raw.get("voluntary_mandated"), 120),
        "recall_class": recall_class,
        "severity": severity,
        "severity_basis": severity_basis,
        "recall_date": recall_date,
        "status": clean_text(raw.get("status")),
        "units_affected": truncate(raw.get("product_quantity"), 120),
        "distribution": truncate(distribution, 220),
        "affected_regions": regions,
        "region_scope": scope,
        "upc": [],
        "models": [],
        "codes": truncate(raw.get("code_info"), 700),
        "url": search_url,
    }


def _cpsc_brand(raw: dict[str, Any], title: str) -> str:
    m = re.match(r"^(.*?)\s+Recalls?\b", title)
    parts: list[str] = []
    if m and m.group(1).strip():
        parts.append(m.group(1).strip())
    for key in ("Manufacturers", "Importers", "Distributors", "Retailers"):
        for company in raw.get(key) or []:
            if not isinstance(company, dict):
                continue
            name = clean_text(company.get("Name"))
            if not name or len(name) > 90:
                continue
            if name.lower().startswith(("sold ", "available ", "online ")):
                continue
            if not any(name.lower() in p.lower() for p in parts):
                parts.append(name)
        if len(parts) >= 2:
            break
    return " / ".join(parts[:2])


def _cpsc_severity(title: str, hazard_text: str, injuries_text: str) -> tuple[str, str]:
    combined = f"{title} {hazard_text}"
    injury_reported = bool(INJURY_RE.search(injuries_text)) and not bool(NO_INJURY_RE.search(injuries_text))
    if CPSC_HIGH_RE.search(combined) or injury_reported:
        return (
            "high",
            "CPSC publishes no official recall class; derived: death/serious-injury hazard text or "
            "reported injuries (heuristic)",
        )
    if CPSC_MEDIUM_RE.search(combined):
        return (
            "medium",
            "CPSC publishes no official recall class; derived: hazard text mentions injury/fire/fall/risk (heuristic)",
        )
    return (
        "low",
        "CPSC publishes no official recall class; no serious-hazard keyword found (heuristic)",
    )


def normalize_cpsc(raw: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    recall_number = clean_text(raw.get("RecallNumber") or raw.get("RecallID"))
    if not recall_number:
        return None
    meta = SOURCE_META["cpsc"]
    title = clean_text(raw.get("Title"))

    products = [p for p in (raw.get("Products") or []) if isinstance(p, dict)]
    product_names = [clean_text(p.get("Name")) for p in products if clean_text(p.get("Name"))]
    product_name = product_names[0] if product_names else title
    models = [m for m in (clean_text(p.get("Model")) for p in products) if m]
    units = next((clean_text(p.get("NumberOfUnits")) for p in products if clean_text(p.get("NumberOfUnits"))), "")
    desc_parts = [clean_text(p.get("Description")) for p in products if clean_text(p.get("Description"))]
    description = " | ".join(desc_parts) if desc_parts else clean_text(raw.get("Description"))

    hazards = [clean_text(h.get("Name")) for h in (raw.get("Hazards") or []) if isinstance(h, dict) and clean_text(h.get("Name"))]
    injuries = [clean_text(i.get("Name")) for i in (raw.get("Injuries") or []) if isinstance(i, dict) and clean_text(i.get("Name"))]
    remedies = [clean_text(r.get("Name")) for r in (raw.get("Remedies") or []) if isinstance(r, dict) and clean_text(r.get("Name"))]

    brand = _cpsc_brand(raw, title)
    hazard = " ".join(hazards)
    severity, basis = _cpsc_severity(title, hazard, " ".join(injuries))

    upcs: list[str] = []
    for u in raw.get("ProductUPCs") or []:
        if isinstance(u, dict):
            val = clean_text(u.get("UPC"))
            if val:
                upcs.append(val)

    regions = ["United States"]
    if "canada" in f"{description} {title}".lower() or raw.get("Inconjunctions"):
        regions.append("Canada")

    return {
        "id": f"cpsc:{recall_number}",
        "source": "cpsc",
        "source_name": meta["name"],
        "category": "consumer_product",
        "recall_id": recall_number,
        "title": truncate(title, 240),
        "product_name": truncate(product_name, 200),
        "product_names": [truncate(n, 200) for n in product_names[:10]],
        "brand": truncate(brand, 120),
        "product_description": truncate(description, 700),
        "hazard": truncate(hazard, 500),
        "remedy": truncate(" ".join(remedies), 400),
        "recall_class": None,
        "severity": severity,
        "severity_basis": basis,
        "recall_date": iso_or_none(raw.get("RecallDate")),
        "status": "Published",
        "units_affected": truncate(units, 120),
        "distribution": "",
        "affected_regions": regions,
        "region_scope": "national",
        "upc": upcs,
        "models": models[:10],
        "codes": "",
        "url": clean_text(raw.get("URL")) or "https://www.cpsc.gov/Recalls",
    }


def normalize_nhtsa_flat(raw: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    campaign = clean_text(raw.get("campaignId") or raw.get("nhtsaCampaignNumber"))
    if not campaign:
        return None
    meta = SOURCE_META["nhtsa"]
    manufacturer = clean_text(raw.get("manufacturerName"))
    subject = clean_text(raw.get("subject"))
    description = clean_text(raw.get("description"))
    consequence = clean_text(raw.get("consequence"))
    remedy = clean_text(raw.get("correctiveAction"))
    park = bool(raw.get("parkVehicleYn")) or bool(raw.get("parkOutsideYn"))

    if park:
        severity = "high"
        basis = "NHTSA 'do not drive' / park-it flag"
    else:
        severity = "medium"
        basis = "NHTSA safety recall (NHTSA publishes no official class)"

    potaff = raw.get("potaff")
    title = f"{manufacturer}: {subject}" if manufacturer and subject else (subject or manufacturer)

    return {
        "id": f"nhtsa:{campaign}",
        "source": "nhtsa",
        "source_name": meta["name"],
        "category": "vehicle",
        "recall_id": campaign,
        "title": truncate(title, 240),
        "product_name": truncate(subject or description, 200),
        "brand": truncate(manufacturer, 120),
        "product_description": truncate(description, 700),
        "hazard": truncate(consequence, 500),
        "remedy": truncate(remedy, 400),
        "recall_class": None,
        "severity": severity,
        "severity_basis": basis,
        "recall_date": iso_or_none(raw.get("recall573Date") or raw.get("createDate")),
        "status": clean_text(raw.get("recallType")),
        "units_affected": "" if potaff is None else str(potaff),
        "distribution": "",
        "affected_regions": ["United States"],
        "region_scope": "national",
        "upc": [],
        "models": [],
        "codes": clean_text(raw.get("mfrRecallNumber")),
        "url": f"https://www.nhtsa.gov/recalls?nhtsaId={quote(campaign, safe='')}",
    }


def normalize_nhtsa_vehicle(raw: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    campaign = clean_text(raw.get("NHTSACampaignNumber"))
    if not campaign:
        return None
    meta = SOURCE_META["nhtsa"]
    manufacturer = clean_text(raw.get("Manufacturer"))
    component = clean_text(raw.get("Component"))
    summary = clean_text(raw.get("Summary"))
    consequence = clean_text(raw.get("Consequence"))
    remedy = clean_text(raw.get("Remedy"))
    model = clean_text(raw.get("Model"))
    model_year = clean_text(raw.get("ModelYear"))
    park = bool(raw.get("parkIt")) or bool(raw.get("parkOutSide"))

    if park:
        severity = "high"
        basis = "NHTSA 'do not drive' / park-it flag"
    else:
        severity = "medium"
        basis = "NHTSA safety recall (NHTSA publishes no official class)"

    product_name = " ".join(x for x in [model_year, model] if x).strip()
    if component:
        product_name = f"{product_name} — {component}".strip(" —") if product_name else component
    title = f"{manufacturer}: {component}" if manufacturer else component

    return {
        "id": f"nhtsa:{campaign}",
        "source": "nhtsa",
        "source_name": meta["name"],
        "category": "vehicle",
        "recall_id": campaign,
        "title": truncate(title, 240),
        "product_name": truncate(product_name or summary, 200),
        "brand": truncate(manufacturer, 120),
        "product_description": truncate(summary, 700),
        "hazard": truncate(consequence, 500),
        "remedy": truncate(remedy, 400),
        "recall_class": None,
        "severity": severity,
        "severity_basis": basis,
        "recall_date": iso_or_none(raw.get("ReportReceivedDate")),
        "status": "",
        "units_affected": "",
        "distribution": "",
        "affected_regions": ["United States"],
        "region_scope": "national",
        "upc": [],
        "models": [model] if model else [],
        "codes": "",
        "url": f"https://www.nhtsa.gov/recalls?nhtsaId={quote(campaign, safe='')}",
    }
