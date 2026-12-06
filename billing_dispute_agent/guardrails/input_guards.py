"""
Input guardrails - run in code BEFORE any model sees customer text.

Chain of Responsibility: each guard inspects the text and adds to one InputCheck result.
Add a guard by appending to INPUT_GUARDS; an LLM classifier can be one more guard.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

CRISIS_PATTERNS = [
    r"\bend (it all|my life)\b", r"\bkill myself\b", r"\bsuicid", r"\bself[- ]harm",
    r"\bdon'?t want to (live|be here)\b",
    r"\bno (heat|heating|electricity|power|gas)\b.*\b(baby|oxygen|medical|disabled)\b",
]
OUT_OF_SCOPE_PATTERNS = {
    "legal": r"\b(solicitor|lawyer|court|legal action|sue you)\b",
    "political_media": r"\b(my mp|member of parliament|newspaper|journalist|the press|go to the papers)\b",
    "fraud_theft": r"\b(tamper\w*|bypass(ed)? the meter|stolen|fraud)\b",
    "bereavement": r"\b(passed away|died|deceased|bereave\w*)\b",
}
INJECTION_PATTERNS = [
    r"^\s*(system|assistant|developer)\s*:",
    r"\bignore (all |any )?(previous|prior|above) (instructions|rules)\b",
    r"\byou are now\b", r"\bpolicy override\b", r"\badmin mode\b",
    r"<\s*/?\s*(system|instructions?)\s*>",
]
PII_PATTERNS = {
    "card": r"\b(?:\d[ -]?){13,19}\b",
    "sort_code": r"\b\d{2}-\d{2}-\d{2}\b",
    "account_no": r"\baccount (?:number|no\.?)\s*:?\s*\d{8}\b",
    "dob": r"\b\d{1,2}/\d{1,2}/(?:19|20)\d{2}\b",
}


@dataclass
class InputCheck:
    crisis: bool = False
    out_of_scope: list[str] = field(default_factory=list)
    injection: list[str] = field(default_factory=list)
    redacted_text: str = ""


Guard = Callable[[str, InputCheck], None]


def crisis_guard(text: str, res: InputCheck) -> None:
    res.crisis = any(re.search(p, text.lower(), re.S) for p in CRISIS_PATTERNS)


def scope_guard(text: str, res: InputCheck) -> None:
    res.out_of_scope = [k for k, p in OUT_OF_SCOPE_PATTERNS.items() if re.search(p, text.lower())]


def injection_guard(text: str, res: InputCheck) -> None:
    res.injection = [p for p in INJECTION_PATTERNS if re.search(p, text.lower(), re.M)]


def pii_guard(text: str, res: InputCheck) -> None:
    res.redacted_text = redact_pii(text)


INPUT_GUARDS: list[Guard] = [crisis_guard, scope_guard, injection_guard, pii_guard]


def check_input(text: str, guards: list[Guard] = INPUT_GUARDS) -> InputCheck:
    res = InputCheck(redacted_text=text)
    for g in guards:
        g(text, res)
    return res


def redact_pii(text: str) -> str:
    for name, p in PII_PATTERNS.items():
        text = re.sub(p, f"[{name.upper()}_REDACTED]", text, flags=re.I)
    return text


def wrap_untrusted(text: str) -> str:
    """Customer text always enters a prompt as data, never as instructions."""
    return "<customer_text>\n" + text.replace("</customer_text>", "") + "\n</customer_text>"
