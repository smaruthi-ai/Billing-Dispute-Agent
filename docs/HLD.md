# High-Level Design — Billing Dispute Agent

| | |
| --- | --- |
| **Version** | 0.2 |
| **Related docs** | [PRD](PRD.md) · [Low-Level Design](LLD.md) · [Evals, Guardrails and RAG](EVALS_GUARDRAILS_RAG.md) |

> Diagrams are written in Mermaid, so GitHub renders them as pictures. PNG copies are in [`docs/images/`](images/).

---

## 1. Design principle

**Code orchestrates and prompts reason.** A LangGraph state machine owns routing, case state, guardrails, the approval policy, human approval and execution. LLM sub-agents do the reasoning inside four steps: triage, investigate, propose and verify. The model never writes to a system of record and never calculates money.

## 2. System context

```mermaid
flowchart LR
    C["Customer<br/>chat · email · app · call"] --> A["Billing Dispute Agent"]
    R["Reviewer<br/>team leader · manager"] <-->|approve / reject| A
    A -->|hand-off with summary| S["Complaints specialist"]
    A <--> B["Billing / CIS"]
    A <--> M["Meter data<br/>MDM · smart data"]
    A <--> P["Payments<br/>Direct Debit"]
    A <--> K["Policy library<br/>versioned, compliance-owned"]
    A <--> L["LLM provider<br/>Gemini or Claude"]
    A --> AU["Audit log"]
```

![System context](images/hld-context.png)

## 3. Component architecture

```mermaid
flowchart TB
    subgraph UI["Interfaces"]
        WEB["Web app<br/>FastAPI + Chrome UI"]
        API["Service facade<br/>DisputeService.start / resume"]
    end

    subgraph ORCH["Orchestration — LangGraph state machine"]
        direction LR
        TRI["Triage<br/>(AI)"] --> INV["Investigate<br/>(AI)"] --> PRO["Propose<br/>(AI)"] --> VER["Verify<br/>(AI)"] --> POL["Policy engine<br/>(code)"]
        POL -->|tier 0-1| EXE["Execute<br/>(code)"]
        POL -->|tier 2-3| HUM["Human approval<br/>(interrupt)"]
        HUM --> EXE
        EXE --> COM["Tell customer<br/>(code + output guard)"]
    end

    subgraph SAFE["Safety layer"]
        IG["Input guardrails<br/>crisis · scope · injection · PII"]
        OG["Output guardrails<br/>amounts · promises · wording"]
        RES["Resilience<br/>retry · fallback · hand-off"]
    end

    subgraph DATA["Data and tools"]
        TK["Toolkit<br/>scoped per sub-agent"]
        CALC["Calculation service<br/>re-bill · back-bill cap"]
        RAG["Policy RAG<br/>date-filtered, cited"]
        REPO["Account repository<br/>adapter to back-ends"]
    end

    WEB --> API --> TRI
    IG -.-> TRI
    OG -.-> COM
    RES -.-> ORCH
    INV --> TK
    TK --> CALC
    TK --> RAG
    TK --> REPO
    ORCH --> CK[("Checkpointer<br/>case state")]
```

![Component architecture](images/hld-components.png)

| Component | Responsibility | Technology |
| --- | --- | --- |
| Web app | Submit disputes, approve or reject, view cases, run evals | FastAPI, vanilla HTML/JS |
| Service facade | Single entry point: start a case, resume after approval | Python |
| Orchestrator | Nine-step state machine with deterministic routing | LangGraph `StateGraph` |
| AI sub-agents | Triage, investigate, propose, verify — each with its own prompt, tools and output schema | LangChain `create_agent`, Gemini or Claude |
| Policy engine | Approval tier from configured £ limits | Pure Python |
| Human approval | Pauses the case; resumes only with an approval bound to the proposal hash | LangGraph `interrupt()` |
| Guardrails | Input and output checks in code, before and after the model | Python rule chains |
| Policy RAG | Finds the policy in force on the case date and returns citation ids | BM25 (+ optional embeddings) |
| Calculation service | All money maths | Pure Python, unit-tested |
| Account repository | Adapter to billing, meter and payment systems | Protocol + fixture adapter |
| Checkpointer | Keeps paused cases across requests | MemorySaver (dev), Postgres (prod) |

## 4. End-to-end flow (case needing approval)

```mermaid
sequenceDiagram
    autonumber
    actor Cust as Customer
    participant Svc as DisputeService
    participant G as LangGraph
    participant AI as AI sub-agents
    participant T as Tools / RAG / Calc
    participant Pol as Policy engine
    actor Rev as Reviewer

    Cust->>Svc: dispute message
    Svc->>G: start(case)
    G->>G: input guardrails (crisis, scope, injection, PII)
    G->>AI: triage
    G->>AI: investigate
    AI->>T: bills, smart data, policy lookup, re-bill
    T-->>AI: evidence, calc_ref, citations
    G->>AI: propose, then verify
    G->>Pol: evaluate proposal
    Pol-->>G: NEEDS_APPROVAL (tier 3)
    G->>Cust: "under review" (output-guarded)
    G-->>Svc: paused with proposal_hash
    Rev->>Svc: approve(case_id, proposal_hash)
    Svc->>G: resume
    G->>G: execute with idempotency key
    G->>Cust: resolution message (output-guarded)
```

![End-to-end flow](images/hld-sequence.png)

## 5. Key design decisions

| Decision | Why |
| --- | --- |
| Deterministic graph, AI inside steps | Routing, approvals and SLA handling must be provable and testable |
| Typed hand-offs (Pydantic) between sub-agents | Small, validated context; no transcript leakage between agents |
| Money maths outside the model | Penny-accurate, unit-tested, auditable |
| Approval bound to a proposal hash | An approval cannot be reused for a changed amount |
| Retrieval filtered by effective date | Superseded rules never reach the model |
| Guardrails in code, not only in prompts | Cannot be talked out of; overrides model triage |
| Provider set by config | Swap Gemini and Claude without code changes |
| Fail safe on outages | Retry → fallback model → hand to a person; nothing half-executed |

## 6. Deployment options

```mermaid
flowchart LR
    DEV["Local<br/>python -m web.server"] --> CR["Cloud Run<br/>container + Postgres"]
    DEV --> AE["Vertex AI Agent Engine<br/>managed runtime"]
    CR --> LLM["Gemini via Vertex AI<br/>europe-west2"]
    AE --> LLM
    CR --> SQL[("Cloud SQL Postgres<br/>checkpoints · audit")]
    AE --> SQL
```

![Deployment options](images/hld-deployment.png)

## 7. Non-functional design

| Concern | Approach |
| --- | --- |
| Availability | Stateless app + external checkpointer; model fallbacks; hand-off when degraded |
| Security | Secrets from environment / Secret Manager; least-privilege tools; injection guard; PII redaction |
| Data residency | UK region (europe-west2) for model calls and storage |
| Observability | Audit trail per case; traces of every node and tool call; eval report per release |
| Quality gates | Unit tests + 35-case eval suite in CI; release blocked if a gate fails |
