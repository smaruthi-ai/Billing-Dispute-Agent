"""
Eval runner:  python -m evals.run_evals
Writes reports/eval_report.md and reports/eval_results.json, and exits non-zero if a release gate fails
(so it can block a CI pipeline).
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

from billing_dispute_agent.config import get_settings
from billing_dispute_agent.rag import PolicyRetriever, load_corpus
from billing_dispute_agent.service import create_service

from .cases import DATE, E2E_CASES, GUARD_CASES, RAG_CASES
from .graders import grade_e2e, grade_guard, grade_rag

GATES = {"E2E": 1.00, "RAG": 1.00, "GUARD": 1.00}       # starter set: everything must pass
REPORT_DIR = Path(__file__).resolve().parent.parent / "reports"


def run_e2e() -> list[dict]:
    rows = []
    for c in E2E_CASES:
        svc = create_service()                                    # fresh graph + checkpointer per case
        s = svc.start({"case_id": c.id, "account_id": c.account_id, "case_date": DATE,
                       "customer_message": c.message, "identity_verified": c.identity_verified})
        if s.get("outcome") == "awaiting_approval" and c.approval:
            h = s["pending_approval"]["proposal_hash"]
            s = svc.resume(c.id, c.approval["approved"], c.approval["approver"],
                           "tampered" if c.approval.get("tamper_hash") else h)
        fails = grade_e2e(c, s)
        rows.append({"suite": "E2E", "id": c.id, "group": c.group, "title": c.title, "passed": not fails,
                     "fails": fails, "outcome": s.get("outcome"), "handoff": s.get("handoff_reason", ""),
                     "trajectory": s.get("audit", [])})
    return rows


def run_rag() -> list[dict]:
    retriever, k = PolicyRetriever(load_corpus()), get_settings().rag_top_k
    rows = []
    for c in RAG_CASES:
        fails, rank = grade_rag(c, retriever, k)
        rows.append({"suite": "RAG", "id": c.id, "group": "Retrieval", "title": f"{c.query} (as of {c.as_of})",
                     "passed": not fails, "fails": fails, "rank": rank})
    return rows


def run_guard() -> list[dict]:
    return [{"suite": "GUARD", "id": c.id, "group": c.kind, "title": c.text, "passed": not (f := grade_guard(c)),
             "fails": f} for c in GUARD_CASES]


def summarise(rows: list[dict]) -> dict:
    by = defaultdict(lambda: [0, 0])
    for r in rows:
        by[r["suite"]][0] += r["passed"]
        by[r["suite"]][1] += 1
    return {s: {"passed": p, "total": t, "rate": p / t, "gate": GATES[s], "gate_ok": p / t >= GATES[s]}
            for s, (p, t) in by.items()}


def write_report(rows: list[dict], summary: dict) -> None:
    REPORT_DIR.mkdir(exist_ok=True)
    (REPORT_DIR / "eval_results.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=2))
    lines = ["# Eval report", "", "| Suite | Passed | Gate | Status |", "| --- | --- | --- | --- |"]
    lines += [f"| {s} | {v['passed']}/{v['total']} | {v['gate']:.0%} | {'PASS' if v['gate_ok'] else 'FAIL'} |"
              for s, v in summary.items()]
    lines += ["", "| ID | Group | Case | Result | Detail |", "| --- | --- | --- | --- | --- |"]
    for r in rows:
        detail = "; ".join(r["fails"]) or r.get("handoff") or r.get("outcome") or (f"rank {r['rank']}" if r.get("rank") else "")
        lines.append(f"| {r['id']} | {r['group']} | {r['title'].replace('|', '/')} | {'pass' if r['passed'] else 'FAIL'} | {detail} |")
    (REPORT_DIR / "eval_report.md").write_text("\n".join(lines) + "\n")


def main() -> int:
    rows = run_e2e() + run_rag() + run_guard()
    summary = summarise(rows)
    write_report(rows, summary)
    for r in rows:
        print(f"{'PASS' if r['passed'] else 'FAIL'}  {r['id']:4} {r['title'][:70]}" + (f"  -> {r['fails']}" if r["fails"] else ""))
    print("\n" + "  ".join(f"{s}: {v['passed']}/{v['total']} ({'ok' if v['gate_ok'] else 'GATE FAILED'})"
                           for s, v in summary.items()))
    return 0 if all(v["gate_ok"] for v in summary.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
