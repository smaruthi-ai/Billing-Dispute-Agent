# Billing Dispute Agent

![CI](../../actions/workflows/ci.yml/badge.svg)

A billing dispute specialist for a UK energy supplier, built with LangGraph and LangChain.
Code owns routing, guardrails, approvals and execution; LLM sub-agents own the reasoning.

## Documentation

| Document | Contents |
| --- | --- |
| [Product Requirements (PRD)](docs/PRD.md) | Problem, users, scope, requirements, approval rules, regulation, metrics, risks |
| [High-Level Design (HLD)](docs/HLD.md) | System context, component architecture, end-to-end flow, deployment |
| [Low-Level Design (LLD)](docs/LLD.md) | Modules, state machine, classes, data contracts, guardrails, RAG, retries, config, testing |
| [Evals, Guardrails and RAG](docs/EVALS_GUARDRAILS_RAG.md) | Six guardrail layers, date-aware policy retrieval, eval levels, gates and latest results |

![Component architecture](docs/images/hld-components.png)

### Web app

| Approval needed | Crisis hand-off | Eval suite |
| --- | --- | --- |
| ![Approval](docs/images/ui-approval.png) | ![Crisis](docs/images/ui-crisis-handoff.png) | ![Evals](docs/images/ui-evals.png) |

## Quick start

```bash
pip install -e ".[dev]"            # add ",llm" to run real models
python -m billing_dispute_agent    # demo: 3 cases
pytest -q                          # unit tests
python -m evals.run_evals          # eval suite; writes reports/, exits 1 if a gate fails
AGENT_MODE=llm ANTHROPIC_API_KEY=... python -m evals.run_evals   # same evals against real sub-agents
```

## Web app (open in Chrome)

macOS / Linux:
```bash
pip install -e ".[web,google]"
export AGENT_MODE=llm AGENT_PROVIDER=google
export GOOGLE_API_KEY=your-new-key          # never commit this
python -m web.server                        # then open http://localhost:8000 in Chrome
```

Windows PowerShell:
```powershell
pip install -e ".[web,google]"
$env:AGENT_MODE="llm"; $env:AGENT_PROVIDER="google"; $env:GOOGLE_API_KEY="your-new-key"
python -m web.server
```

Leave AGENT_MODE unset to try the UI in stub mode with no model calls.

### If Gemini returns 503 UNAVAILABLE (high demand)

Each model call retries with exponential backoff (2s, 4s, 8s, capped at 30s), then moves to the
fallback model(s). If every model fails, the case is handed to a person (`model_unavailable`) and
nothing is executed. Tune with:

```bash
export AGENT_MAX_RETRIES=3                              # retries per model
export AGENT_FALLBACK_MODELS=gemini-2.5-flash           # comma-separated, tried in order
```

## Running on Google (Gemini / Vertex AI)

```bash
# A) Gemini API key from Google AI Studio
pip install -e ".[google,dev]"
export AGENT_MODE=llm AGENT_PROVIDER=google GOOGLE_API_KEY=...
python -m evals.run_evals

# B) Gemini on Vertex AI (your GCP project, UK region)
gcloud auth application-default login
export AGENT_MODE=llm AGENT_PROVIDER=google GOOGLE_GENAI_USE_VERTEXAI=true
export GOOGLE_CLOUD_PROJECT=my-project GOOGLE_CLOUD_LOCATION=europe-west2
python -m evals.run_evals

# C) Deploy to Vertex AI Agent Engine (managed runtime)
pip install -e ".[gcp]"
export STAGING_BUCKET=gs://my-project-agent-staging
python -m deploy.deploy_agent_engine
```

Set `AGENT_MODEL` to any current Gemini model id (default `gemini-3.5-flash`).

## Layout

```
billing_dispute_agent/
  config.py                 Settings + approval limits (only place that reads env vars)
  models.py                 Pydantic hand-offs (TriageResult, Findings, ActionProposal, Verdict) + CaseState
  service.py                Composition root (create_service) + facade (DisputeService.start / resume)
  __main__.py               Demo
  adapters/accounts.py      Repository protocol + fixture adapter for billing / smart data
  services/calculations.py  Pure money maths: re-bill, back-billing cap
  tools/toolkit.py          LangChain tools built with injected dependencies; per-agent tool lists
  rag/retriever.py          Date-filtered hybrid retrieval (BM25 + pluggable dense scorer), citation ids
  rag/corpus/policies.json  Sample governed policy corpus with versions and effective dates
  guardrails/input_guards.py   Crisis, scope, injection, PII guards (chain of guards)
  guardrails/output_guards.py  Amount, promise, pressure, Ombudsman wording rules
  policy/approval_policy.py    Deterministic approval tiers
  agents/prompts.py         Sub-agent system prompts
  agents/runners.py         Strategy: LLMRunner (create_agent) vs StubRunner
  agents/stubs.py           Deterministic stand-ins with the same contracts
  graph/nodes.py            Node implementations (DI via constructor)
  graph/routing.py          Pure routing functions
  graph/builder.py          Builds and compiles the StateGraph
evals/                      cases.py, graders.py, run_evals.py
tests/                      Unit tests for calculations, policy, routing, guardrails, RAG
```

## Swapping in real systems

- Billing / meter data: implement `AccountRepository` over your APIs and pass it to `create_service(repo=...)`.
- Embeddings: pass a `dense` scorer to `PolicyRetriever` (e.g. pgvector or FAISS) for hybrid retrieval.
- Persistence: replace `MemorySaver` with a Postgres checkpointer in `graph/builder.py`.
