"""
Composition root + Facade.

`create_service()` wires every dependency in one place (dependency injection).
`DisputeService` is the single entry point used by the API layer, the demo and the evals.
"""

from __future__ import annotations

from typing import Optional

from langgraph.types import Command

from .adapters.accounts import AccountRepository, FixtureAccountRepository
from .agents.runners import AgentRunner, LLMRunner, StubRunner
from .agents.stubs import STUBS
from .config import Settings, get_settings
from .graph.builder import build_graph
from .graph.nodes import DisputeNodes
from .models import CaseState
from .policy.approval_policy import ApprovalPolicy
from .rag import PolicyRetriever, load_corpus
from .tools.toolkit import build_toolkit


class DisputeService:
    def __init__(self, graph):
        self.graph = graph

    def start(self, case: dict) -> CaseState:
        """Runs a case until it finishes or pauses for human approval."""
        cfg = {"configurable": {"thread_id": case["case_id"]}}
        state = self.graph.invoke({"audit": [], "messages_sent": [], **case}, cfg)
        if "__interrupt__" in state:
            req = state["__interrupt__"][0].value
            return {**state, "outcome": "awaiting_approval", "pending_approval": req}
        return state

    def resume(self, case_id: str, approved: bool, approver: str, proposal_hash: str) -> CaseState:
        """Called by the reviewer UI. The hash must match the proposal the reviewer saw."""
        cfg = {"configurable": {"thread_id": case_id}}
        return self.graph.invoke(Command(resume={"approved": approved, "approver": approver,
                                                 "proposal_hash": proposal_hash}), cfg)


def create_service(settings: Optional[Settings] = None, repo: Optional[AccountRepository] = None,
                   runner: Optional[AgentRunner] = None, retriever: Optional[PolicyRetriever] = None) -> DisputeService:
    settings = settings or get_settings()
    repo = repo or FixtureAccountRepository()
    retriever = retriever or PolicyRetriever(load_corpus())
    runner = runner or (LLMRunner(settings) if settings.agent_mode == "llm" else StubRunner(STUBS))
    nodes = DisputeNodes(runner, build_toolkit(repo, retriever, settings), ApprovalPolicy(settings.limits))
    return DisputeService(build_graph(nodes))
