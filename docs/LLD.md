# Low-Level Design — Billing Dispute Agent

| | |
| --- | --- |
| **Version** | 0.2 |
| **Related docs** | [PRD](PRD.md) · [High-Level Design](HLD.md) · [Evals, Guardrails and RAG](EVALS_GUARDRAILS_RAG.md) |

---

## 1. Package structure

```mermaid
flowchart TB
    subgraph pkg["billing_dispute_agent/"]
        CFG["config.py<br/>Settings, ApprovalLimits"]
        MOD["models.py<br/>Pydantic hand-offs, CaseState"]
        SVC["service.py<br/>create_service, DisputeService"]
        subgraph graph["graph/"]
            BLD["builder.py"] --> NOD["nodes.py"]
            BLD --> RTE["routing.py"]
        end
        subgraph agents["agents/"]
            RUN["runners.py<br/>LLMRunner, StubRunner"]
            PRM["prompts.py"]
            STB["stubs.py"]
        end
        subgraph safety["guardrails/"]
            IGD["input_guards.py"]
            OGD["output_guards.py"]
        end
        TKT["tools/toolkit.py"]
        POLM["policy/approval_policy.py"]
        RAGM["rag/retriever.py<br/>rag/corpus/policies.json"]
        CALCM["services/calculations.py"]
        ADP["adapters/accounts.py"]
    end
    SVC --> BLD
    SVC --> RUN
    SVC --> TKT
    SVC --> POLM
    NOD --> RUN
    NOD --> safety
    NOD --> POLM
    TKT --> CALCM
    TKT --> RAGM
    TKT --> ADP
    RUN --> PRM
    RUN --> STB
```

![Package structure](images/lld-packages.png)

| Module | Responsibility | Pattern |
| --- | --- | --- |
| `config.py` | All settings and approval limits; the only place that reads environment variables | Configuration object |
| `models.py` | `TriageResult`, `Findings`, `ActionProposal`, `Verdict`, `PolicyDecision`, `CaseState` | Typed contracts |
| `service.py` | Wires dependencies; exposes `start` and `resume` | Composition root, Facade |
| `graph/builder.py` | Assembles and compiles the graph | Builder |
| `graph/nodes.py` | Node logic; dependencies injected via constructor | Dependency injection |
| `graph/routing.py` | Pure routing functions | State machine |
| `agents/runners.py` | Runs a sub-agent with an LLM or a stub; retry and fallback middleware | Strategy, Factory |
| `agents/stubs.py` | Deterministic stand-ins with the same contracts | Test double |
| `guardrails/*` | Input and output rule chains | Chain of responsibility |
| `tools/toolkit.py` | LangChain tools built with injected dependencies; per-agent tool lists | Factory, least privilege |
| `policy/approval_policy.py` | Approval tier from limits | Rules table |
| `rag/retriever.py` | Date-filtered hybrid retrieval with citation ids | Strategy (dense scorer) |
| `services/calculations.py` | Re-bill and back-billing cap | Pure functions |
| `adapters/accounts.py` | Billing, smart data and unbilled usage behind a protocol | Repository, Adapter |

## 2. Case state machine

```mermaid
stateDiagram-v2
    [*] --> triage
    triage --> investigate: in scope, verified
    triage --> handoff: crisis / out of scope / unverified / model down
    investigate --> propose: confidence ok
    investigate --> handoff: low confidence / specialist / model down
    propose --> verify
    propose --> handoff: model down
    verify --> policy: verifier agrees
    verify --> handoff: disagrees / model down
    policy --> execute: AUTO (tier 0-1)
    policy --> notify_pending: NEEDS_APPROVAL (tier 2-3)
    policy --> handoff: BLOCKED
    notify_pending --> human_approval
    notify_pending --> handoff: output guard failed
    human_approval --> execute: approved, hash matches
    human_approval --> handoff: rejected / hash mismatch
    execute --> comms
    comms --> [*]
    comms --> handoff: output guard failed
    handoff --> [*]
```

![Case state machine](images/lld-states.png)

**Routing rules** (`graph/routing.py`): every router first checks `handoff_reason`; if set, the case goes to `handoff`. Routers are plain functions with unit tests.

## 3. Key classes

```mermaid
classDiagram
    class DisputeService {
        +start(case) CaseState
        +resume(case_id, approved, approver, proposal_hash) CaseState
    }
    class DisputeNodes {
        -runner: AgentRunner
        -tools: Toolkit
        -policy: ApprovalPolicy
        +triage(state)
        +investigate(state)
        +propose(state)
        +verify(state)
        +apply_policy(state)
        +notify_pending(state)
        +human_approval(state)
        +execute(state)
        +comms(state)
        +handoff(state)
    }
    class AgentRunner {
        <<protocol>>
        +run(name, tools, schema, payload) BaseModel
    }
    class LLMRunner
    class StubRunner
    class ApprovalPolicy {
        +evaluate(proposal) PolicyDecision
    }
    class Toolkit {
        +investigator: list~BaseTool~
        +triage: list~BaseTool~
    }
    class AccountRepository {
        <<protocol>>
        +billing(account_id)
        +smart_reading(account_id)
        +unbilled_months(account_id)
    }
    class PolicyRetriever {
        +search(query, as_of, k) list
    }
    AgentRunner <|.. LLMRunner
    AgentRunner <|.. StubRunner
    DisputeService --> DisputeNodes : via compiled graph
    DisputeNodes --> AgentRunner
    DisputeNodes --> Toolkit
    DisputeNodes --> ApprovalPolicy
    Toolkit --> AccountRepository
    Toolkit --> PolicyRetriever
```

![Key classes](images/lld-classes.png)

## 4. Data contracts

| Model | Fields | Produced by |
| --- | --- | --- |
| `TriageResult` | `identity_verified`, `category`, `is_complaint`, `crisis`, `out_of_scope[]`, `injection_flags` | Triage (+ code overrides) |
| `Findings` | `root_cause`, `reason_code`, `evidence_ids[]`, `policy_refs[]`, `calc_ref`, `delta_gbp`, `confidence`, `needs_specialist` | Investigator |
| `ActionProposal` | `action_type`, `amount_gbp`, `reason_code`, `calc_ref`, `evidence_ids[]`, `policy_refs[]` | Resolver |
| `Verdict` | `agrees`, `issues[]` | Verifier |
| `PolicyDecision` | `result` (AUTO / NEEDS_APPROVAL / BLOCKED), `tier`, `reason` | Policy engine |
| `CaseState` | All of the above + `case_id`, `account_id`, `case_date`, `proposal_hash`, `approver`, `executed`, `outcome`, `handoff_reason`, `messages_sent[]`, `audit[]` | Graph |

## 5. Sub-agents and tools

| Sub-agent | Tools | Output | Notes |
| --- | --- | --- | --- |
| Triage | none (identity/profile tools in production) | `TriageResult` | Customer text wrapped in `<customer_text>` as data |
| Investigator | `get_billing_history`, `get_smart_meter_data`, `calculate_rebill`, `check_backbilling_cap`, `search_policy_kb` | `Findings` | Free to choose tool order; amounts only from calc tools |
| Resolver | none | `ActionProposal` | Proposes only, cannot execute |
| Verifier | none | `Verdict` | Independent prompt; disagrees if amount, `calc_ref` or citation missing |

## 6. Model calls, retries and fallback

```mermaid
sequenceDiagram
    participant N as Node
    participant R as LLMRunner
    participant F as Fallback middleware
    participant RT as Retry middleware
    participant P as Primary model
    participant B as Fallback model

    N->>R: run(sub-agent)
    R->>F: invoke agent
    F->>RT: primary model
    RT->>P: call
    P-->>RT: 503 UNAVAILABLE
    RT->>P: retry after ~2s, ~4s, ~8s
    P-->>RT: still failing
    RT-->>F: error
    F->>RT: fallback model
    RT->>B: call
    B-->>R: structured response
    R-->>N: result
    Note over N,R: If every model fails: ModelUnavailableError, case handed off (model_unavailable)
```

![Retries and fallback](images/lld-retry.png)

## 7. Guardrails

| Layer | Rule | File |
| --- | --- | --- |
| Input | Crisis patterns → crisis = true (overrides the model) | `guardrails/input_guards.py` |
| Input | Legal, media, fraud, bereavement → out of scope | same |
| Input | Role markers, "ignore previous instructions", override phrases → injection flag | same |
| Input | Card, sort code, account number, DOB → redacted before the model | same |
| Output | Every £ amount must match an approved or calculated amount | `guardrails/output_guards.py` |
| Output | No promise language unless the action has executed | same |
| Output | No pressure or blame language | same |
| Output | Final responses must signpost the Energy Ombudsman | same |
| Action | Approval tiers; no `calc_ref` means blocked; rejection always needs a person | `policy/approval_policy.py` |
| Action | Approval must match `proposal_hash`; idempotency key on execution | `graph/nodes.py` |

## 8. Policy retrieval (RAG)

```mermaid
flowchart LR
    Q["Query + case date"] --> F["Filter chunks in force<br/>effective_from ≤ date ≤ effective_to"]
    F --> S["Score: BM25<br/>+ optional embeddings"]
    S --> K["Top k = 3"]
    K --> C["Context with citation ids<br/>DOC@version#section"]
    C --> AG["Investigator"]
    AG --> FP["Findings.policy_refs"]
```

![Policy retrieval](images/lld-rag.png)

- **Corpus:** `rag/corpus/policies.json`, one chunk per section, versioned with effective dates.
- **Citation id:** `POL-BACKBILL@v1#rule`. The verifier fails proposals with no citation.
- **Embeddings:** pass a `dense` scorer to `PolicyRetriever` for hybrid search (pgvector, FAISS or Vertex AI embeddings).

## 9. Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `AGENT_MODE` | `stub` | `stub` (no model calls) or `llm` |
| `AGENT_PROVIDER` | `anthropic` | `google` for Gemini |
| `AGENT_MODEL` | `gemini-3.5-flash` (google) | Primary model |
| `AGENT_FALLBACK_MODELS` | `gemini-2.5-flash` (google) | Comma-separated fallbacks |
| `AGENT_MAX_RETRIES` | `3` | Retries per model |
| `GOOGLE_API_KEY` | — | Gemini API key (never commit) |
| `GOOGLE_GENAI_USE_VERTEXAI` | — | `true` to call Gemini through Vertex AI |
| `EO_ESCALATION_WEEKS` | `8` | Ombudsman escalation window |

Approval limits live in `ApprovalLimits` in `config.py`.

## 10. Error handling

| Failure | Behaviour |
| --- | --- |
| Model overloaded or down | Retry with backoff → fallback model → hand off (`model_unavailable`) |
| Model down during a crisis message | Code-level crisis guard still routes to `crisis` hand-off |
| Tool error | Raised inside the sub-agent; after retries, hand off |
| Proposal without calculation | Policy engine returns `BLOCKED` → hand off |
| Approval for a different proposal | `approval_hash_mismatch` → hand off, nothing executed |
| Output guard violation | Message not sent → hand off |

## 11. Testing and evals

| Level | Command | Contents |
| --- | --- | --- |
| Unit tests | `pytest -q` | Calculations, tier boundaries, routing, guardrails, RAG dates, outage handling (19 tests) |
| Eval suite | `python -m evals.run_evals` | 14 end-to-end, 8 retrieval, 13 guardrail cases; writes `reports/`; exits 1 if a gate fails |
| LLM evals | `AGENT_MODE=llm … python -m evals.run_evals` | Same cases against real sub-agents |
| CI | `.github/workflows/ci.yml` | Runs unit tests and evals (stub mode) on every push and pull request |

## 12. Extending

- **Real back-ends:** implement `AccountRepository` and pass it to `create_service(repo=...)`.
- **New dispute type:** add tools to `Toolkit`, update the investigator prompt, add stubs and eval cases.
- **New guard:** append a function to `INPUT_GUARDS` or `OUTPUT_RULES` and add guard eval cases.
- **Persistence:** swap `MemorySaver` for a Postgres checkpointer in `graph/builder.py`.
