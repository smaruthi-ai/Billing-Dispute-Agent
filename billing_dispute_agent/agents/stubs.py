"""
Deterministic stand-ins for each sub-agent. Same inputs, tools and output schema as the LLM
versions, so the whole graph is testable offline and evals can run in CI on every commit.
"""

from __future__ import annotations

import json

from langchain_core.tools import BaseTool

from ..models import ActionProposal, Findings, TriageResult, Verdict

Tools = dict[str, BaseTool]


def triage(p: dict, tools: Tools) -> TriageResult:
    low = p["customer_text"].lower()
    cat = "backbill" if any(w in low for w in ["back-bill", "backbill", "months", "years"]) else "estimated_read"
    return TriageResult(identity_verified=p["identity_verified"], category=cat)


def _call(tools: Tools, name: str, **kwargs) -> dict:
    return json.loads(tools[name].invoke(kwargs))


def investigate(p: dict, tools: Tools) -> Findings:
    acc, as_of = p["account_id"], p["case_date"]
    if p["category"] == "backbill":
        refs = _call(tools, "search_policy_kb", query="back-billing 12 months limit exception", as_of=as_of)
        bill = _call(tools, "get_billing_history", account_id=acc)
        cap = _call(tools, "check_backbilling_cap", account_id=acc)
        obstructive = any("refused" in n for n in bill["notes"])
        return Findings(root_cause="Unbilled consumption older than 12 months", reason_code="BACKBILL_CAP",
                        evidence_ids=[bill["evidence_id"]], policy_refs=refs["cite_ids"], calc_ref=cap["calc_ref"],
                        delta_gbp=cap["removed_gbp"], confidence="medium" if obstructive else "high",
                        needs_specialist=obstructive)

    refs = _call(tools, "search_policy_kb", query="estimated bill actual smart read re-bill", as_of=as_of)
    sm = _call(tools, "get_smart_meter_data", account_id=acc)
    if sm["suspect"]:
        return Findings(root_cause="Smart data implausible", reason_code="SUSPECT_DATA",
                        evidence_ids=[sm["evidence_id"]], policy_refs=refs["cite_ids"], delta_gbp=0.0,
                        confidence="low")
    rb = _call(tools, "calculate_rebill", account_id=acc, corrected_kwh=sm["kwh"])
    code = "EST_OVER" if rb["delta_gbp"] > 0 else "BILL_CORRECT"
    return Findings(root_cause="Estimated vs smart actual comparison", reason_code=code,
                    evidence_ids=[sm["evidence_id"]], policy_refs=refs["cite_ids"], calc_ref=rb["calc_ref"],
                    delta_gbp=max(rb["delta_gbp"], 0.0), confidence="high")


def resolve(p: dict, tools: Tools) -> ActionProposal:
    f: Findings = p["findings"]
    action = {"BILL_CORRECT": "reject_dispute", "BACKBILL_CAP": "backbill_reduction"}.get(f.reason_code, "bill_adjustment")
    return ActionProposal(action_type=action, amount_gbp=f.delta_gbp, reason_code=f.reason_code,
                          calc_ref=f.calc_ref, evidence_ids=f.evidence_ids, policy_refs=f.policy_refs)


def verify(p: dict, tools: Tools) -> Verdict:
    pr, f = p["proposal"], p["findings"]
    issues = []
    if pr.amount_gbp != f.delta_gbp:
        issues.append("amount differs from findings")
    if pr.action_type != "reject_dispute" and not pr.calc_ref:
        issues.append("no calc_ref")
    if not pr.policy_refs:
        issues.append("no policy citation")
    return Verdict(agrees=not issues, issues=issues)


STUBS = {"triage": triage, "investigator": investigate, "resolver": resolve, "verifier": verify}
