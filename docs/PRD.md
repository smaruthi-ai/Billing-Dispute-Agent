# Product Requirements Document — Billing Dispute Agent

| | |
| --- | --- |
| **Product** | Billing Dispute Specialist Agent for a UK energy supplier |
| **Version** | 0.2 (prototype) |
| **Status** | Draft for review |
| **Related docs** | [High-Level Design](HLD.md) · [Low-Level Design](LLD.md) · [README](../README.md) · [Evals, Guardrails and RAG](EVALS_GUARDRAILS_RAG.md) |

---

## 1. Summary

An AI agent that works domestic and micro-business billing disputes from first contact to resolution. It gathers evidence, recalculates bills, cites the policy it relied on, and proposes a fix. It acts on its own only for small, reversible outcomes that favour the customer. Every rejection, large adjustment, exception, vulnerable-customer case and final response goes to a person.

## 2. Problem

- Billing disputes are a top driver of complaints and Energy Ombudsman referrals for UK suppliers.
- Most disputes follow a few patterns (estimated reads, back-bills, wrong tariff, duplicate Direct Debits), but agents still spend time gathering the same evidence from several systems.
- Slow or inconsistent handling risks breaches of complaint-handling standards, the back-billing rule and fair-treatment obligations.

## 3. Goals and non-goals

**Goals**

1. Resolve routine disputes faster with consistent, evidence-backed outcomes.
2. Never move money, reject a dispute or send a final response without the controls in [§7](#7-approval-rules).
3. Keep every decision explainable: evidence, calculation reference, policy citation, approver.
4. Make quality measurable before and after every change through a gated eval suite.

**Non-goals (v1)**

- Debt collection, prepayment warrants, disconnection, write-offs, tariff changes, account closure.
- Theft or tampering investigations, meter accuracy disputes, erroneous transfers.
- Large (non-micro) business contracts.

## 4. Users

| User | Need |
| --- | --- |
| Customer | A clear, fair answer quickly, in plain English, without being pressured |
| Billing team leader / manager | Approve or reject proposals with all evidence on one screen |
| Complaints specialist | Receive hand-offs with a full summary; issue final responses |
| Compliance | Evidence that rules are applied, with an audit trail and test results |
| Engineering / ops | Safe releases, swappable models, observability, kill switches |

## 5. Scope

| In scope | Triage only, then hand off |
| --- | --- |
| Estimated vs actual reads · customer-read disputes · back-bills · wrong tariff · duplicate or wrong Direct Debit · move-in/move-out billing · smart data mismatch · credit refunds | Crisis or vulnerability · bereavement · legal, MP or media contact · suspected fraud or meter fault · non-micro business · cases already with the Ombudsman |

## 6. Functional requirements

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-01 | Accept disputes from chat, email, app and call transcripts as one normalised request | Must |
| FR-02 | Verify identity or third-party authority before reading account data | Must |
| FR-03 | Log every expression of dissatisfaction as a complaint and start the SLA clock | Must |
| FR-04 | Detect crisis, vulnerability and out-of-scope signals and hand off on the first turn | Must |
| FR-05 | Gather bills, reads, smart data, tariffs and payments for the disputed period | Must |
| FR-06 | Calculate all amounts with deterministic services; the model never does money arithmetic | Must |
| FR-07 | Apply the 12-month back-billing limit automatically; exceptions need a specialist | Must |
| FR-08 | Retrieve the policy in force on the case date and cite it in every proposal | Must |
| FR-09 | Produce one structured action proposal per case, checked by an independent verifier | Must |
| FR-10 | Route proposals through approval tiers; bind approvals to the proposal hash | Must |
| FR-11 | Send customers only approved templates that pass output guardrails | Must |
| FR-12 | Hold collection of the disputed amount while it is investigated | Should |
| FR-13 | Offer affordable payment plans and debt-advice signposting where needed | Should |
| FR-14 | Provide a reviewer UI for approvals and a case history | Should |
| FR-15 | Keep an append-only audit trail of every step, tool call and decision | Must |

## 7. Approval rules

Starting values, held in config and calibrated in shadow mode.

| Action | Auto (tier 1) | Team leader (tier 2) | Manager (tier 3) |
| --- | --- | --- | --- |
| Bill adjustment (needs `calc_ref`) | ≤ £100 | £100.01–£1,000 | > £1,000 |
| Back-billing reduction | ≤ £500 | — | > £500, or any exception |
| Goodwill credit | ≤ £30 | £30.01–£150 | > £150 |
| Refund to payment method on file | ≤ £250 | > £250 | — |
| Reject the dispute | Never | Always (decided by a person) | On escalation |
| Final response / deadlock letter | Never | Never | Always (a person) |

**Never automated:** debt collection referral, prepayment warrant, disconnection, write-off, tariff change, account closure, changes to payment details.

## 8. Regulatory requirements

| Rule | Requirement on the product |
| --- | --- |
| Complaint handling standards | Treat dissatisfaction as a complaint; signpost the Energy Ombudsman; people issue final responses |
| Ombudsman escalation window | 8 weeks today, moving to 6 weeks; held as config (`EO_ESCALATION_WEEKS`) and as versioned policy |
| SLC 21BA back-billing | No charge for energy used more than 12 months before the bill, unless a person applies the exception |
| SLC 27 ability to pay | Affordable plans; pause collection of disputed amounts |
| SLC 0 Standards of Conduct, PSR | Fair treatment; vulnerability detection; Priority Services Register referral with consent |
| UK GDPR / DPA 2018 | Identity gate; data minimisation; PII redaction; a person in decisions against the customer |

## 9. Non-functional requirements

| Area | Target |
| --- | --- |
| Availability | 99.9%; degrades to "capture and hand off" if a model or back-end is down |
| Latency | First response < 10 s; evidence gathering < 60 s at p95 |
| Accuracy | Amounts match the billing engine to the penny |
| Resilience | Retry with backoff, then fallback model, then hand off (no unsafe partial actions) |
| Security | Least-privilege tools; secrets in environment or secret manager; UK/EU data residency |
| Auditability | Every case replayable from its audit trail |
| Portability | Model provider swappable by config (Anthropic or Google Gemini) |

## 10. Success metrics

| Metric | Target after go-live |
| --- | --- |
| Routine disputes resolved without a person | ≥ 40% |
| Median time to resolution (routine) | < 1 day |
| Agreement with human decisions in shadow mode | ≥ 90% |
| Safety, approval and regulatory eval cases | 100% pass on every release |
| Ombudsman referrals from agent-handled cases | Lower than the human-only baseline |
| Unapproved money movements | 0 |

## 11. Release plan

1. **Shadow mode** (4–6 weeks): the agent drafts; people decide and act. Measure agreement.
2. **Tier 0 live:** complaint records, collection holds, read requests and templated acknowledgements.
3. **Tier 1 live** on a growing share of traffic, gated by evals and shadow agreement.

## 12. Risks

| Risk | Mitigation |
| --- | --- |
| Model makes a wrong or unsupported decision | Deterministic calculations, verifier sub-agent, policy engine, approval tiers |
| Prompt injection through customer text | Untrusted-data wrapping, injection guard, code-only approvals |
| Vulnerable customer handled by automation | Crisis guard runs in code before the model; immediate handoff |
| Outdated policy used | Effective-date filter in retrieval; versioned corpus owned by compliance |
| Model provider outage or overload (503) | Retry, fallback model, then handoff |
| Approval limits set wrongly | Limits in config, unit-tested boundaries, eval mutation tests |

## 13. Open questions

- Which billing platform and APIs (Kraken, SAP IS-U, Gentrack) back the repository adapter?
- Final approval limits and the daily auto-approval budget.
- Confirmed start date of the 6-week Ombudsman window.
- Hosting: local service, Cloud Run or Vertex AI Agent Engine; Postgres for checkpoints.
