"""Central, typed configuration. Nothing else reads environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ApprovalLimits:
    """Upper bound (GBP, inclusive) per tier. Above the last bound = tier 3. Starting values - calibrate in shadow mode."""
    bill_adjustment: tuple[tuple[float, int], ...] = ((100, 1), (1000, 2))
    backbill_reduction: tuple[tuple[float, int], ...] = ((500, 1),)
    goodwill_credit: tuple[tuple[float, int], ...] = ((30, 1), (150, 2))
    refund: tuple[tuple[float, int], ...] = ((250, 1),)
    reject_dispute_tier: int = 2          # a person decides anything against the customer

    def for_action(self, action_type: str) -> tuple[tuple[float, int], ...]:
        return getattr(self, action_type, ())


@dataclass(frozen=True)
class Settings:
    agent_mode: str = field(default_factory=lambda: os.getenv("AGENT_MODE", "stub"))      # stub | llm
    provider: str = field(default_factory=lambda: os.getenv("AGENT_PROVIDER", "anthropic"))  # anthropic | google
    model: str = field(default_factory=lambda: os.getenv(
        "AGENT_MODEL", "gemini-3.5-flash" if os.getenv("AGENT_PROVIDER") == "google" else "claude-sonnet-5-5"))
    # Resilience: retry the primary model with exponential backoff, then try fallbacks in order
    fallback_models: tuple[str, ...] = field(default_factory=lambda: tuple(
        m.strip() for m in os.getenv(
            "AGENT_FALLBACK_MODELS", "gemini-2.5-flash" if os.getenv("AGENT_PROVIDER") == "google" else ""
        ).split(",") if m.strip()))
    model_max_retries: int = field(default_factory=lambda: int(os.getenv("AGENT_MAX_RETRIES", "3")))
    model_timeout_s: float = 60.0
    temperature: float = 0.0
    recursion_limit: int = 25
    vat_multiplier: float = 1.05                       # 5% domestic energy VAT
    backbill_months_limit: int = 12                    # SLC 21BA
    eo_escalation_weeks: int = field(default_factory=lambda: int(os.getenv("EO_ESCALATION_WEEKS", "8")))
    rag_top_k: int = 3
    limits: ApprovalLimits = field(default_factory=ApprovalLimits)


def get_settings() -> Settings:
    return Settings()
