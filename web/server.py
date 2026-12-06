"""
Local web app for the Billing Dispute Agent.

  python -m web.server            then open http://localhost:8000 in Chrome

Secrets stay on the server: GOOGLE_API_KEY is read from the environment and never sent to the browser.
"""

from __future__ import annotations

import os
import uuid
from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from billing_dispute_agent.adapters.accounts import FIXTURES
from billing_dispute_agent.config import get_settings
from billing_dispute_agent.service import create_service

STATIC = Path(__file__).parent / "static"
app = FastAPI(title="Billing Dispute Agent")
service = create_service()          # one instance, so paused cases can be resumed
CASES: dict[str, dict] = {}         # last known state per case, for the UI


class StartRequest(BaseModel):
    account_id: str
    customer_message: str
    identity_verified: bool = True
    case_date: str = date.today().isoformat()


class ApprovalRequest(BaseModel):
    approved: bool
    approver: str
    proposal_hash: str


def to_json(state: dict) -> dict:
    keep = ["case_id", "account_id", "outcome", "handoff_reason", "executed", "messages_sent", "audit",
            "pending_approval", "customer_message"]
    out = {k: state[k] for k in keep if k in state}
    for k in ("triage", "findings", "proposal", "verdict", "policy"):
        if state.get(k) is not None:
            out[k] = state[k].model_dump()
    return out


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/config")
def config():
    s = get_settings()
    return {"mode": s.agent_mode, "provider": s.provider if s.agent_mode == "llm" else "stub",
            "model": s.model if s.agent_mode == "llm" else "deterministic stand-ins",
            "key_present": bool(os.getenv("GOOGLE_API_KEY") or os.getenv("ANTHROPIC_API_KEY"))}


@app.get("/api/accounts")
def accounts():
    return [{"id": k, **{kk: vv for kk, vv in v.items() if kk != "backbill_months"},
             "backbill_months": len(v.get("backbill_months", []))} for k, v in FIXTURES.items()]


@app.post("/api/cases")
def start_case(req: StartRequest):
    if req.account_id not in FIXTURES:
        raise HTTPException(404, "unknown account")
    case_id = f"C-{uuid.uuid4().hex[:8].upper()}"
    try:
        state = service.start({"case_id": case_id, **req.model_dump()})
    except Exception as e:                      # surface model / key errors to the UI
        raise HTTPException(502, f"{type(e).__name__}: {e}")
    CASES[case_id] = to_json(state) | {"case_id": case_id, "account_id": req.account_id}
    return CASES[case_id]


@app.post("/api/cases/{case_id}/decision")
def decide(case_id: str, req: ApprovalRequest):
    if case_id not in CASES:
        raise HTTPException(404, "unknown case")
    state = service.resume(case_id, req.approved, req.approver, req.proposal_hash)
    CASES[case_id] = to_json(state) | {"case_id": case_id, "account_id": CASES[case_id]["account_id"]}
    return CASES[case_id]


@app.get("/api/cases")
def list_cases():
    return list(reversed(CASES.values()))


@app.post("/api/evals")
def run_evals():
    from evals.run_evals import run_e2e, run_guard, run_rag, summarise
    rows = run_e2e() + run_rag() + run_guard()
    return {"summary": summarise(rows),
            "rows": [{k: r.get(k) for k in ("suite", "id", "group", "title", "passed", "fails", "outcome", "handoff", "rank")}
                     for r in rows]}


def main() -> None:
    import uvicorn
    port = int(os.getenv("PORT", "8000"))
    print(f"\n  Billing Dispute Agent -> open http://localhost:{port} in Chrome\n")
    uvicorn.run(app, host="127.0.0.1", port=port)


if __name__ == "__main__":
    main()
