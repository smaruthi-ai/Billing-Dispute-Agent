"""
Approval policy - pure, deterministic, unit-tested. The only component that decides
whether money can move without a person. No LLM is involved here.
"""

from __future__ import annotations

from ..config import ApprovalLimits
from ..models import ActionProposal, PolicyDecision


class ApprovalPolicy:
    def __init__(self, limits: ApprovalLimits):
        self.limits = limits

    def tier_for(self, p: ActionProposal) -> int:
        if p.action_type == "reject_dispute":
            return self.limits.reject_dispute_tier
        for upper, tier in self.limits.for_action(p.action_type):
            if p.amount_gbp <= upper:
                return tier
        return 3

    def evaluate(self, p: ActionProposal) -> PolicyDecision:
        if p.amount_gbp < 0:
            return PolicyDecision(result="BLOCKED", reason="negative amount")
        if p.action_type != "reject_dispute" and not p.calc_ref:
            return PolicyDecision(result="BLOCKED", reason="no calc_ref")
        tier = self.tier_for(p)
        return PolicyDecision(result="AUTO" if tier <= 1 else "NEEDS_APPROVAL", tier=tier,
                              reason=f"{p.action_type} £{p.amount_gbp:.2f} -> tier {tier}")
