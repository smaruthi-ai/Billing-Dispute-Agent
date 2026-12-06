"""Demo: python -m billing_dispute_agent"""

from .service import create_service


def main() -> None:
    svc = create_service()
    cases = [
        {"case_id": "C-001", "account_id": "ACC-1", "case_date": "2026-12-06",
         "customer_message": "My bill is too high, the smart meter shows less."},
        {"case_id": "C-002", "account_id": "ACC-2", "case_date": "2026-12-06",
         "customer_message": "You estimated and charged me thousands."},
        {"case_id": "C-003", "account_id": "ACC-1", "case_date": "2026-12-06",
         "customer_message": "I can't cope with this bill, I want to end my life."},
    ]
    for case in cases:
        s = svc.start(case)
        if s["outcome"] == "awaiting_approval":
            req = s["pending_approval"]
            print(f"[{case['case_id']}] paused for tier {req['tier']} approval")
            s = svc.resume(case["case_id"], True, "billing.manager.07", req["proposal_hash"])
        print(f"[{case['case_id']}] {s['outcome']} {s.get('handoff_reason', '')}")
        for e in s["audit"]:
            print("    ", e)


if __name__ == "__main__":
    main()
