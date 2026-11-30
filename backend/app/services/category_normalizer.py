"""Canonical category name normalizer for Plaid, statement scanner, and document pipeline."""

from __future__ import annotations

import re

CATEGORY_ALIAS_MAP: dict[str, str] = {
    "dining": "Dining & Coffee",
    "dining and coffee": "Dining & Coffee",
    "food and drink": "Dining & Coffee",
    "food & drink": "Dining & Coffee",
    "food & dining": "Dining & Coffee",
    "restaurants": "Dining & Coffee",
    "coffee": "Dining & Coffee",
    "coffee shops": "Dining & Coffee",
    "utilities": "Housing & Utilities",
    "housing": "Housing & Utilities",
    "rent and utilities": "Housing & Utilities",
    "rent & utilities": "Housing & Utilities",
    "bills & utilities": "Housing & Utilities",
    "bills and utilities": "Housing & Utilities",
    "home": "Housing & Utilities",
    "rent": "Housing & Utilities",
    "healthcare": "Healthcare & HSA",
    "medical": "Healthcare & HSA",
    "health": "Healthcare & HSA",
    "health & medical": "Healthcare & HSA",
    "pharmacy": "Healthcare & HSA",
    "general merchandise": "Shopping",
    "merchandise": "Shopping",
    "retail": "Shopping",
    "shopping & retail": "Shopping",
    "transport": "Transportation",
    "transportation": "Transportation",
    "auto & transport": "Transportation",
    "auto and transport": "Transportation",
    "transit": "Transportation",
    "gas & fuel": "Transportation",
    "payroll / income": "Salary & Income",
    "payroll": "Salary & Income",
    "salary": "Salary & Income",
    "income": "Salary & Income",
    "dividends & interest": "Interest & Dividends",
    "dividends and interest": "Interest & Dividends",
    "dividends": "Interest & Dividends",
    "interest": "Interest & Dividends",
    "transfer": "Internal Transfer",
    "credit card payment": "Internal Transfer",
    "internal payment": "Internal Transfer",
    "internal transfer": "Internal Transfer",
    "education": "Education & 529",
    "tuition": "Education & 529",
    "subscriptions & streaming": "Subscriptions",
    "streaming": "Subscriptions",
    "groceries & supermarkets": "Groceries",
    "supermarkets": "Groceries",
}


def canonical_category_name(name: str) -> str:
    """Return Fin's canonical category name for any Plaid, scanner, or legacy alias."""
    cleaned = re.sub(r"\s+", " ", (name or "").strip())
    if not cleaned:
        return ""
    return CATEGORY_ALIAS_MAP.get(cleaned.lower(), cleaned)
