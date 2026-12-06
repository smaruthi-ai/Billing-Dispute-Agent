"""Builder: assembles nodes and routing into a compiled LangGraph state machine."""

from __future__ import annotations

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph

from ..models import HANDOFF_MODELS, CaseState
from . import routing as r
from .nodes import DisputeNodes


def default_checkpointer() -> BaseCheckpointSaver:
    # Allow-list our Pydantic hand-off types for checkpoint (de)serialisation.
    serde = JsonPlusSerializer(allowed_msgpack_modules=[(m.__module__, m.__name__) for m in HANDOFF_MODELS])
    return MemorySaver(serde=serde)          # production: PostgresSaver with the same serde


def build_graph(nodes: DisputeNodes, checkpointer: BaseCheckpointSaver | None = None):
    g = StateGraph(CaseState)
    g.add_node("triage", nodes.triage)
    g.add_node("investigate", nodes.investigate)
    g.add_node("propose", nodes.propose)
    g.add_node("verify", nodes.verify)
    g.add_node("policy", nodes.apply_policy)
    g.add_node("notify_pending", nodes.notify_pending)
    g.add_node("human_approval", nodes.human_approval)
    g.add_node("execute", nodes.execute)
    g.add_node("comms", nodes.comms)
    g.add_node("handoff", nodes.handoff)

    g.add_edge(START, "triage")
    g.add_conditional_edges("triage", r.after_triage, ["investigate", "handoff"])
    g.add_conditional_edges("investigate", r.after_investigate, ["propose", "handoff"])
    g.add_conditional_edges("propose", r.after_propose, ["verify", "handoff"])
    g.add_conditional_edges("verify", r.after_verify, ["policy", "handoff"])
    g.add_conditional_edges("policy", r.after_policy, ["execute", "notify_pending", "handoff"])
    g.add_conditional_edges("notify_pending", r.after_notify, ["human_approval", "handoff"])
    g.add_conditional_edges("human_approval", r.after_approval, ["execute", "handoff"])
    g.add_edge("execute", "comms")
    g.add_conditional_edges("comms", r.after_comms, ["handoff", END])
    g.add_edge("handoff", END)
    return g.compile(checkpointer=checkpointer or default_checkpointer())
