"""
Vertex AI Agent Engine wrapper (custom agent template).

Agent Engine pickles this object at deploy time, so __init__ only stores plain settings.
Clients, models and the graph are built in set_up(), which runs once inside the managed runtime.
"""

from __future__ import annotations

import os
from typing import Optional


class BillingDisputeApp:
    def __init__(self, model: str = "gemini-3.5-flash", agent_mode: str = "llm"):
        self.model = model
        self.agent_mode = agent_mode
        self.service = None

    def set_up(self) -> None:
        os.environ.setdefault("AGENT_PROVIDER", "google")
        os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "true")   # use the runtime's service account
        os.environ["AGENT_MODEL"] = self.model
        os.environ["AGENT_MODE"] = self.agent_mode
        from billing_dispute_agent.service import create_service
        self.service = create_service()

    def query(self, *, action: str = "start", case: Optional[dict] = None, case_id: str = "",
              approved: bool = False, approver: str = "", proposal_hash: str = "") -> dict:
        """
        action="start"  : case = {"case_id", "account_id", "case_date", "customer_message", "identity_verified"}
        action="resume" : case_id, approved, approver, proposal_hash (from the pending_approval payload)
        """
        if action == "start":
            state = self.service.start(case)
        elif action == "resume":
            state = self.service.resume(case_id, approved, approver, proposal_hash)
        else:
            raise ValueError(f"unknown action {action!r}")
        return _to_json(state)


def _to_json(state: dict) -> dict:
    keep = ["case_id", "outcome", "handoff_reason", "executed", "messages_sent", "audit", "pending_approval"]
    out = {k: state[k] for k in keep if k in state}
    for k in ("triage", "findings", "proposal", "verdict", "policy"):
        if state.get(k) is not None:
            out[k] = state[k].model_dump()
    return out
