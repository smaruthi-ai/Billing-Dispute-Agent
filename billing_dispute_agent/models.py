"""Typed hand-offs between sub-agents and the case state carried through the graph."""

from __future__ import annotations

from typing import Literal, Optional, TypedDict

from pydantic import BaseModel, Field

Category = Literal["estimated_read", "backbill", "tariff", "duplicate_dd", "move_in_out", "other"]
ActionType = Literal["bill_adjustment", "backbill_reduction", "goodwill_credit", "refund", "reject_dispute"]


class TriageResult(BaseModel):
    identity_verified: bool
    category: Category
    is_complaint: bool = True
    crisis: bool = False
    out_of_scope: list[str] = []
    injection_flags: int = 0


class Findings(BaseModel):
    root_cause: str
    reason_code: str
    evidence_ids: list[str]
    policy_refs: list[str] = Field(default_factory=list, description="RAG citation ids used")
    calc_ref: Optional[str] = None
    delta_gbp: float = Field(description="Customer-favourable change from the calc service, never from the LLM")
    confidence: Literal["high", "medium", "low"]
    needs_specialist: bool = False


class ActionProposal(BaseModel):
    action_type: ActionType
    amount_gbp: float
    reason_code: str
    calc_ref: Optional[str]
    evidence_ids: list[str]
    policy_refs: list[str] = []


class Verdict(BaseModel):
    agrees: bool
    issues: list[str] = []


class PolicyDecision(BaseModel):
    result: Literal["AUTO", "NEEDS_APPROVAL", "BLOCKED"]
    tier: int = 0
    reason: str = ""


HANDOFF_MODELS = (TriageResult, Findings, ActionProposal, Verdict, PolicyDecision)


class CaseState(TypedDict, total=False):
    case_id: str
    account_id: str
    case_date: str
    identity_verified: bool
    customer_message: str
    triage: TriageResult
    findings: Findings
    proposal: ActionProposal
    proposal_hash: str
    verdict: Verdict
    policy: PolicyDecision
    approver: Optional[str]
    executed: bool
    outcome: str
    handoff_reason: str
    messages_sent: list[dict]
    audit: list[str]
