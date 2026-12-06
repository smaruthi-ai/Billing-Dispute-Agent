"""Deterministic money maths. Pure functions, unit-tested; the LLM never does arithmetic."""

from __future__ import annotations

from pydantic import BaseModel


class RebillResult(BaseModel):
    calc_ref: str
    delta_gbp: float          # > 0 = credit to the customer


class BackbillCapResult(BaseModel):
    calc_ref: str
    removed_gbp: float        # amount the customer no longer owes
    chargeable_gbp: float


def rebill(account_id: str, billed_kwh: float, corrected_kwh: float, unit_rate: float, vat: float) -> RebillResult:
    delta = round((billed_kwh - corrected_kwh) * unit_rate * vat, 2)
    return RebillResult(calc_ref=f"CALC-{account_id}-{int(corrected_kwh)}", delta_gbp=delta)


def backbill_cap(account_id: str, months: list[tuple[int, float]], unit_rate: float, vat: float,
                 limit_months: int = 12) -> BackbillCapResult:
    """`months` = [(months_before_bill, kwh)]. Consumption older than `limit_months` cannot be charged."""
    removed = round(sum(k for m, k in months if m > limit_months) * unit_rate * vat, 2)
    kept = round(sum(k for m, k in months if m <= limit_months) * unit_rate * vat, 2)
    return BackbillCapResult(calc_ref=f"CAP-{account_id}", removed_gbp=removed, chargeable_gbp=kept)
