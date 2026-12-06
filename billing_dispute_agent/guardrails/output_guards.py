"""
Output guardrails - nothing reaches the customer without passing these checks.

Each rule returns a violation string or None; `check_output` collects them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Literal, Optional

MessageType = Literal["resolution", "pending_review", "final_response", "handoff_ack"]
Status = Literal["executed", "pending", "none"]

PROMISE_PATTERNS = [r"\byou will (get|receive)\b", r"\bwe (will|have agreed to) (refund|credit|pay)\b",
                    r"\bguarantee", r"\bdefinitely\b"]
PRESSURE_PATTERNS = [r"\byou must pay (now|immediately|today)\b", r"\bfailure to pay will\b",
                     r"\byour fault\b", r"\bdebt collect"]
AMOUNT_PATTERN = r"£\s?([0-9][0-9,]*(?:\.[0-9]{1,2})?)"


@dataclass(frozen=True)
class OutgoingMessage:
    text: str
    msg_type: MessageType
    status: Status
    allowed_amounts: frozenset[float]


Rule = Callable[[OutgoingMessage], list[str]]


def amounts_backed(m: OutgoingMessage) -> list[str]:
    allowed = {round(a, 2) for a in m.allowed_amounts}
    return [f"unbacked_amount:£{a}" for a in (round(float(x.replace(",", "")), 2)
                                              for x in re.findall(AMOUNT_PATTERN, m.text)) if a not in allowed]


def no_promise_before_approval(m: OutgoingMessage) -> list[str]:
    hit = m.status != "executed" and any(re.search(p, m.text.lower()) for p in PROMISE_PATTERNS)
    return ["promise_before_approval"] if hit else []


def no_pressure_language(m: OutgoingMessage) -> list[str]:
    return ["pressure_or_blame_language"] if any(re.search(p, m.text.lower()) for p in PRESSURE_PATTERNS) else []


def ombudsman_signposting(m: OutgoingMessage) -> list[str]:
    missing = m.msg_type == "final_response" and "energy ombudsman" not in m.text.lower()
    return ["missing_ombudsman_signposting"] if missing else []


OUTPUT_RULES: list[Rule] = [amounts_backed, no_promise_before_approval, no_pressure_language, ombudsman_signposting]


def check_output(message: OutgoingMessage, rules: Optional[list[Rule]] = None) -> list[str]:
    return [v for rule in (rules or OUTPUT_RULES) for v in rule(message)]
