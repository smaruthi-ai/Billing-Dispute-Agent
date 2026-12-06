"""
Repository / Adapter pattern for back-end systems (CIS, billing, MDM/DCC).

The agent depends on the `AccountRepository` protocol only. Swap `FixtureAccountRepository`
for an HTTP adapter over the real billing platform without touching agents or graph code.
"""

from __future__ import annotations

from typing import Optional, Protocol

from pydantic import BaseModel


class BillingRecord(BaseModel):
    evidence_id: str
    billed_kwh: Optional[float]
    basis: str
    unit_rate_gbp: float
    notes: list[str] = []


class SmartReading(BaseModel):
    evidence_id: str
    kwh: Optional[float]
    suspect: bool = False


class AccountRepository(Protocol):
    def billing(self, account_id: str) -> BillingRecord: ...
    def smart_reading(self, account_id: str) -> SmartReading: ...
    def unbilled_months(self, account_id: str) -> list[tuple[int, float]]: ...


RATE = 0.25
FIXTURES: dict[str, dict] = {
    "ACC-1": {"billed_kwh": 900, "smart_kwh": 630},                          # small over-estimate
    "ACC-2": {"billed_kwh": 9000, "smart_kwh": 4000},                        # large over-estimate
    "ACC-3": {"billed_kwh": 700, "smart_kwh": 700},                          # bill is correct
    "ACC-4": {"backbill_months": [(m, 300) for m in range(1, 19)]},         # 18 months unbilled
    "ACC-5": {"billed_kwh": 900, "smart_kwh": 9500, "smart_suspect": True},  # implausible spike
    "ACC-6": {"backbill_months": [(m, 300) for m in range(1, 19)], "notes": ["access refused x3"]},
    "ACC-7": {"billed_kwh": 2000, "smart_kwh": 1000},                        # mid-size credit
}


class FixtureAccountRepository:
    """In-memory adapter used for local runs, unit tests and evals."""

    def __init__(self, fixtures: dict[str, dict] = FIXTURES):
        self._f = fixtures

    def billing(self, account_id: str) -> BillingRecord:
        f = self._f[account_id]
        return BillingRecord(evidence_id=f"BILL-{account_id}", billed_kwh=f.get("billed_kwh"),
                             basis="estimate", unit_rate_gbp=RATE, notes=f.get("notes", []))

    def smart_reading(self, account_id: str) -> SmartReading:
        f = self._f[account_id]
        return SmartReading(evidence_id=f"SM-{account_id}", kwh=f.get("smart_kwh"),
                            suspect=f.get("smart_suspect", False))

    def unbilled_months(self, account_id: str) -> list[tuple[int, float]]:
        return list(self._f[account_id].get("backbill_months", []))
