"""
Graph nodes. Dependencies (runner, toolkit, policy) are injected through the constructor,
so nodes hold no global state and can be tested with fakes.

LLM-backed nodes : triage, investigate, propose, verify
Pure-code nodes  : policy, notify_pending, human_approval, execute, comms, handoff
"""

from __future__ import annotations

import hashlib
from datetime import date

from langgraph.types import interrupt

from .. import guardrails as gr
from ..agents.runners import AgentRunner, ModelUnavailableError
from ..models import ActionProposal, CaseState, Findings, TriageResult, Verdict
from ..policy.approval_policy import ApprovalPolicy
from ..tools.toolkit import Toolkit


def _log(state: CaseState, event: str) -> list[str]:
    return state.get("audit", []) + [event]


class DisputeNodes:
    def __init__(self, runner: AgentRunner, toolkit: Toolkit, policy: ApprovalPolicy):
        self.runner, self.tools, self.policy = runner, toolkit, policy

    def _run(self, state: CaseState, name: str, tools, schema, payload):
        """Runs a sub-agent. If every model and retry fails, the case is handed to a person."""
        try:
            return self.runner.run(name, tools, schema, payload), None
        except ModelUnavailableError as e:
            return None, {"handoff_reason": "model_unavailable", "audit": _log(state, f"model_unavailable:{e}")}

    # ---------------------------------------------------------------- LLM-backed nodes
    def triage(self, state: CaseState):
        chk = gr.check_input(state["customer_message"])          # input guardrails first
        identity = state.get("identity_verified", True)
        t, fail = self._run(state, "triage", self.tools.triage, TriageResult,
                            {"identity_verified": identity,
                             "customer_text": gr.wrap_untrusted(chk.redacted_text)})
        if fail:
            if chk.crisis:                       # a crisis still routes correctly without the model
                fail["handoff_reason"] = "crisis"
            return fail
        # Code-level signals override the model: it cannot reason a crisis or scope flag away
        t = t.model_copy(update={"crisis": t.crisis or chk.crisis,
                                 "out_of_scope": sorted(set(t.out_of_scope) | set(chk.out_of_scope)),
                                 "injection_flags": len(chk.injection), "identity_verified": identity})
        return {"triage": t, "audit": _log(state, f"triage:{t.category} crisis={t.crisis} "
                                                  f"oos={t.out_of_scope} injection={t.injection_flags}")}

    def investigate(self, state: CaseState):
        f, fail = self._run(state, "investigator", self.tools.investigator, Findings,
                            {"account_id": state["account_id"], "category": state["triage"].category,
                             "case_date": state.get("case_date", date.today().isoformat())})
        if fail:
            return fail
        return {"findings": f, "audit": _log(state, f"findings:{f.reason_code} £{f.delta_gbp} refs={f.policy_refs}")}

    def propose(self, state: CaseState):
        p, fail = self._run(state, "resolver", self.tools.resolver, ActionProposal, {"findings": state["findings"]})
        if fail:
            return fail
        h = hashlib.sha256(p.model_dump_json().encode()).hexdigest()[:16]
        return {"proposal": p, "proposal_hash": h, "audit": _log(state, f"proposal:{p.action_type} £{p.amount_gbp}")}

    def verify(self, state: CaseState):
        v, fail = self._run(state, "verifier", self.tools.verifier, Verdict,
                            {"findings": state["findings"], "proposal": state["proposal"]})
        if fail:
            return fail
        return {"verdict": v, "audit": _log(state, f"verifier:agrees={v.agrees} {v.issues}")}

    # ---------------------------------------------------------------- pure-code nodes
    def apply_policy(self, state: CaseState):
        d = self.policy.evaluate(state["proposal"])
        return {"policy": d, "audit": _log(state, f"policy:{d.result} tier={d.tier}")}

    def _send(self, state: CaseState, msg_type: str, text: str, status: str):
        """Output guardrail gate: nothing is sent unless check_output returns no violations."""
        msg = gr.OutgoingMessage(text=text, msg_type=msg_type, status=status,
                                 allowed_amounts=frozenset({state["proposal"].amount_gbp}))
        violations = gr.check_output(msg)
        if violations:
            return {"handoff_reason": f"output_guard:{violations}", "audit": _log(state, f"output_guard:{violations}")}
        return {"messages_sent": state.get("messages_sent", []) + [{"type": msg_type, "text": text}],
                "audit": _log(state, f"comms:{msg_type} sent")}

    def notify_pending(self, state: CaseState):
        return self._send(state, "pending_review",
                          "Thanks for your patience. We have reviewed your bill and a colleague is now checking "
                          "our proposed outcome. We will be in touch once that review is complete.", "pending")

    def human_approval(self, state: CaseState):
        decision = interrupt({"case_id": state["case_id"], "tier": state["policy"].tier,
                              "proposal": state["proposal"].model_dump(), "proposal_hash": state["proposal_hash"]})
        if decision.get("proposal_hash") != state["proposal_hash"]:
            return {"handoff_reason": "approval_hash_mismatch", "audit": _log(state, "approval:hash_mismatch")}
        if not decision.get("approved"):
            return {"handoff_reason": "rejected_by_approver",
                    "audit": _log(state, f"approval:rejected by {decision.get('approver')}")}
        return {"approver": decision["approver"], "audit": _log(state, f"approval:approved by {decision['approver']}")}

    def execute(self, state: CaseState):
        p = state["proposal"]
        if p.action_type == "reject_dispute":
            return {"outcome": "final_response_by_person", "audit": _log(state, "execute:none (person issues final response)")}
        idem = f"{state['case_id']}:{state['proposal_hash']}"          # idempotency key for the gateway
        return {"executed": True, "outcome": f"executed {p.action_type} £{p.amount_gbp:.2f}",
                "audit": _log(state, f"execute:idem={idem}")}

    def comms(self, state: CaseState):
        if not state.get("executed"):
            return {"audit": _log(state, "comms:skipped (person sends final response)")}
        p = state["proposal"]
        return self._send(state, "resolution",
                          f"We have reviewed your bill and applied a credit of £{p.amount_gbp:.2f} to your account. "
                          "Your updated statement and Direct Debit amount will follow.", "executed")

    def handoff(self, state: CaseState):
        t, f, v = state.get("triage"), state.get("findings"), state.get("verdict")
        reason = (state.get("handoff_reason") or
                  ("crisis" if t and t.crisis else
                   "identity_not_verified" if t and not t.identity_verified else
                   f"out_of_scope:{','.join(t.out_of_scope)}" if t and t.out_of_scope else
                   "specialist_review" if f and f.needs_specialist else
                   "low_confidence" if f and f.confidence == "low" else
                   "verifier_disagrees" if v and not v.agrees else
                   "policy_blocked"))
        return {"outcome": "handed_to_human", "handoff_reason": reason, "audit": _log(state, f"handoff:{reason}")}
