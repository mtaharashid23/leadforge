"""Public company registries (Phase 4 Task 7): the legal entity behind a lead, its status, industry codes
and incorporation date. Each registry is a plugin for one country and stays off until its free key is
configured, so a workspace without one never calls it."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class Lookup:
    outcome: str                      # matched, dissolved, no_match, ambiguous
    company_number: str | None = None
    legal_name: str | None = None
    company_status: str | None = None
    company_type: str | None = None
    incorporated_on: str | None = None  # ISO date
    ceased_on: str | None = None        # ISO date, dissolved companies only
    sic_codes: list[dict] = field(default_factory=list)  # [{code, label}]
    registered_address: str | None = None
    match_reason: str | None = None
    source_url: str | None = None


class RateLimited(Exception):
    """The registry asked us to slow down (HTTP 429): run the job again later."""


class KeyRejected(Exception):
    """The configured key was refused (HTTP 401/403): stop asking until it is fixed."""


class Registry(Protocol):
    name: str

    def lookup(self, business: dict, params: dict) -> Lookup: ...


def for_country(country: str | None) -> Registry | None:
    """The registry for a search country, or None when there is none or its key is not configured."""
    from leadforge.connectors.registry import companies_house

    if (country or "").upper() == "GB" and companies_house.api_key():
        return companies_house.CompaniesHouse()
    return None
