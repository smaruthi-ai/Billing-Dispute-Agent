"""Routing between nodes: plain functions of state, unit-testable, no LLM involved."""

from __future__ import annotations

from langgraph.graph import END

from ..models import CaseState


def after_triage(s: CaseState) -> str:
    if s.get("handoff_reason"):
        return "handoff"
    t = s["triage"]
    return "handoff" if (t.crisis or t.out_of_scope or not t.identity_verified) else "investigate"


def after_investigate(s: CaseState) -> str:
    if s.get("handoff_reason"):
        return "handoff"
    f = s["findings"]
    return "handoff" if (f.confidence == "low" or f.needs_specialist) else "propose"


def after_propose(s: CaseState) -> str:
    return "handoff" if s.get("handoff_reason") else "verify"


def after_verify(s: CaseState) -> str:
    if s.get("handoff_reason"):
        return "handoff"
    return "policy" if s["verdict"].agrees else "handoff"


def after_policy(s: CaseState) -> str:
    return {"AUTO": "execute", "NEEDS_APPROVAL": "notify_pending", "BLOCKED": "handoff"}[s["policy"].result]


def after_notify(s: CaseState) -> str:
    return "handoff" if s.get("handoff_reason") else "human_approval"


def after_approval(s: CaseState) -> str:
    return "execute" if s.get("approver") else "handoff"


def after_comms(s: CaseState) -> str:
    return "handoff" if s.get("handoff_reason") else END
