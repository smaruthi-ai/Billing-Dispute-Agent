"""
LangChain tools, built by a factory with their dependencies injected.

Tools are thin wrappers: they call the repository, the calculation service or the retriever,
and return JSON. Each sub-agent receives only the subset listed for it (least privilege).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date

from langchain_core.tools import BaseTool, tool

from ..adapters.accounts import AccountRepository
from ..config import Settings
from ..rag import PolicyRetriever, format_context
from ..services import calculations as calc


@dataclass(frozen=True)
class Toolkit:
    get_billing_history: BaseTool
    get_smart_meter_data: BaseTool
    calculate_rebill: BaseTool
    check_backbilling_cap: BaseTool
    search_policy_kb: BaseTool

    @property
    def investigator(self) -> list[BaseTool]:
        return [self.get_billing_history, self.get_smart_meter_data, self.calculate_rebill,
                self.check_backbilling_cap, self.search_policy_kb]

    @property
    def triage(self) -> list[BaseTool]:
        return []           # identity / profile tools go here

    @property
    def resolver(self) -> list[BaseTool]:
        return []           # proposes only; never executes

    @property
    def verifier(self) -> list[BaseTool]:
        return []           # read-only evidence arrives in the payload


def build_toolkit(repo: AccountRepository, retriever: PolicyRetriever, settings: Settings) -> Toolkit:
    @tool
    def get_billing_history(account_id: str) -> str:
        """Billed consumption, bill basis (actual/estimate) and account notes for the disputed period."""
        return repo.billing(account_id).model_dump_json()

    @tool
    def get_smart_meter_data(account_id: str) -> str:
        """Smart meter actual consumption for the billed period, with a data-quality flag."""
        return repo.smart_reading(account_id).model_dump_json()

    @tool
    def calculate_rebill(account_id: str, corrected_kwh: float) -> str:
        """Deterministic re-bill. delta_gbp > 0 means a credit to the customer."""
        b = repo.billing(account_id)
        return calc.rebill(account_id, b.billed_kwh, corrected_kwh, b.unit_rate_gbp,
                           settings.vat_multiplier).model_dump_json()

    @tool
    def check_backbilling_cap(account_id: str) -> str:
        """Applies the 12-month back-billing limit (SLC 21BA). Returns amount removed and chargeable."""
        b = repo.billing(account_id)
        return calc.backbill_cap(account_id, repo.unbilled_months(account_id), b.unit_rate_gbp,
                                 settings.vat_multiplier, settings.backbill_months_limit).model_dump_json()

    @tool
    def search_policy_kb(query: str, as_of: str) -> str:
        """RAG: policy and regulation chunks in force on `as_of` (YYYY-MM-DD), each with a citation id."""
        hits = retriever.search(query, date.fromisoformat(as_of), k=settings.rag_top_k)
        return json.dumps({"cite_ids": [c.cite_id for c, _ in hits], "context": format_context(hits)})

    return Toolkit(get_billing_history, get_smart_meter_data, calculate_rebill,
                   check_backbilling_cap, search_policy_kb)
