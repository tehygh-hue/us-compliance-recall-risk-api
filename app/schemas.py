"""Request models (Pydantic v2) for the US Compliance & Recall Risk API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

_CATEGORY_HELP = "Optional category filter: food, drug, device, consumer_product, vehicle (or a list of them)."


def _to_list(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        parts = [p.strip() for p in value.replace("\n", ",").split(",") if p.strip()]
        return parts or None
    return value


class RiskCheckRequest(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
        json_schema_extra={
            "examples": [
                {
                    "summary": "Brand + product name (consumer product)",
                    "value": {"brand": "Vuly Play", "product": "Vuly Play Max 2.1 Swing Sets", "lookback_days": 365},
                },
                {
                    "summary": "UPC / model / brand for an e-commerce SKU",
                    "value": {
                        "brand": "Medtronic",
                        "product": "MiniMed 720G Insulin Pump",
                        "model": "MMT-1809",
                        "upc": "763000643430",
                        "category": ["device"],
                        "lookback_days": 365,
                    },
                },
                {
                    "summary": "Vehicle (NHTSA recallsByVehicle when model_year is given)",
                    "value": {"brand": "Tesla", "product": "Model 3", "model_year": 2024, "category": "vehicle"},
                },
            ]
        },
    )

    brand: str | None = Field(None, description="Brand, recalling firm or manufacturer name (e.g. `Smith Teamaker`, `Teva`).")
    product: str | None = Field(None, description="Product name or a few distinctive words (e.g. `MiniMed 720G Insulin Pump`).")
    upc: str | None = Field(None, description="UPC / EAN / GTIN digits (8–14 digits). Matched against recall code/UDI/description fields.")
    model: str | None = Field(None, description="Model number or part number (e.g. `MMT-1809`, `3930M74`).")
    model_year: int | None = Field(None, ge=1980, le=2035, description="Vehicle model year. When brand + product + model_year are all given, NHTSA `recallsByVehicle` is used.")
    category: list[str] | None = Field(None, description=_CATEGORY_HELP)
    sources: list[str] | None = Field(
        None,
        description="Optional explicit source list: openfda_food, openfda_drug, openfda_device, cpsc, nhtsa. Overrides `category` narrowing.",
    )
    lookback_days: int = Field(365, ge=1, le=730, description="Days back from today (UTC) to search. Default 365. Risk bands always also report the last 90 days.")
    include_recalls: bool = Field(True, description="Include the compact matched recall list in the response.")
    max_recalls: int = Field(10, ge=0, le=50, description="Maximum matched recalls to return (default 10).")

    @field_validator("category", "sources", mode="before")
    @classmethod
    def _list_fields(cls, v: Any) -> Any:
        return _to_list(v)


class SearchRequest(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
        json_schema_extra={
            "examples": [
                {
                    "summary": "Keyword search across consumer products",
                    "value": {"keywords": "lithium battery", "category": "consumer_product", "lookback_days": 365, "limit": 25},
                },
                {
                    "summary": "Brand search with class filter",
                    "value": {"brand": "Smith Teamaker", "category": ["food"], "recall_class": "Class II", "lookback_days": 365},
                },
                {
                    "summary": "Explicit date window, newest first",
                    "value": {"keywords": ["recall", "allergen"], "since": "2026-01-01", "until": "2026-12-23", "limit": 50, "sort": "date"},
                },
            ]
        },
    )

    keywords: list[str] | None = Field(None, description="One or more keywords/phrases; a record matches when any keyword appears in its text.")
    brand: str | None = Field(None, description="Brand / recalling firm / manufacturer filter.")
    product: str | None = Field(None, description="Product name filter.")
    upc: str | None = Field(None, description="UPC / EAN / GTIN digits.")
    model: str | None = Field(None, description="Model / part number.")
    model_year: int | None = Field(None, ge=1980, le=2035, description="Vehicle model year (NHTSA recallsByVehicle when brand + product + model_year are given).")
    category: list[str] | None = Field(None, description=_CATEGORY_HELP)
    sources: list[str] | None = Field(None, description="Optional explicit source list (openfda_food, openfda_drug, openfda_device, cpsc, nhtsa).")
    lookback_days: int = Field(90, ge=1, le=730, description="Days back from `until` (default today) when `since` is not given. Default 90.")
    since: str | None = Field(None, description="Window start `YYYY-MM-DD` (overrides `lookback_days`).")
    until: str | None = Field(None, description="Window end `YYYY-MM-DD` (default today UTC).")
    limit: int = Field(25, ge=1, le=100, description="Max records returned (1–100). `total_matched` reports the full count.")
    min_severity: str = Field("any", description="Minimum derived severity: any, low, medium, high. Default any.")
    recall_class: str | None = Field(None, description="Exact class filter: Class I, Class II, Class III, or unclassified (CPSC/NHTSA).")
    sort: str = Field("date", description="`date` (newest first, default) or `severity` (Class I first).")

    @field_validator("keywords", mode="before")
    @classmethod
    def _keywords(cls, v: Any) -> Any:
        return _to_list(v)

    @field_validator("category", "sources", mode="before")
    @classmethod
    def _list_fields(cls, v: Any) -> Any:
        return _to_list(v)

    @field_validator("recall_class", mode="before")
    @classmethod
    def _empty_class(cls, v: Any) -> Any:
        if isinstance(v, str) and not v.strip():
            return None
        return v


class BatchItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    sku: str | None = Field(None, description="Your SKU / internal id (echoed back).")
    brand: str | None = Field(None, description="Brand, recalling firm or manufacturer.")
    product: str | None = Field(None, description="Product name or distinctive words.")
    upc: str | None = Field(None, description="UPC / EAN / GTIN digits.")
    model: str | None = Field(None, description="Model / part number.")
    model_year: int | None = Field(None, ge=1980, le=2035, description="Vehicle model year.")


class BatchRequest(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
        json_schema_extra={
            "examples": [
                {
                    "summary": "Screen a small catalog",
                    "value": {
                        "items": [
                            {"sku": "SKU-001", "brand": "Vuly Play", "product": "Vuly Play Max 2.1 Swing Sets"},
                            {"sku": "SKU-002", "brand": "Smith Teamaker", "product": "Lullaby Organic Wellness Tea"},
                            {"sku": "SKU-003", "brand": "Acme Nonexistent Goods", "product": "Widget"},
                        ],
                        "lookback_days": 365,
                        "max_recalls": 3,
                    },
                }
            ]
        },
    )

    items: list[BatchItem] = Field(..., min_length=1, max_length=50, description="1–50 products to screen.")
    category: list[str] | None = Field(None, description=_CATEGORY_HELP)
    sources: list[str] | None = Field(None, description="Optional explicit source list.")
    lookback_days: int = Field(365, ge=1, le=730, description="Days back from today (UTC). Default 365.")
    include_recalls: bool = Field(False, description="Include compact matched recalls per item.")
    max_recalls: int = Field(3, ge=0, le=10, description="Matched recalls per item when `include_recalls` is true.")

    @field_validator("category", "sources", mode="before")
    @classmethod
    def _list_fields(cls, v: Any) -> Any:
        return _to_list(v)
