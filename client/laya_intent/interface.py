"""The one interface both parsers implement: the rule baseline and the Laya adapter."""
from dataclasses import dataclass, field
from typing import Optional, Protocol, Sequence

ACTIONS = ("boost", "stop", "extend", "deprioritize")
CLASSES = ("call", "gaming", "streaming", "bulk", "other")


@dataclass
class ParsedIntent:
    action: str = "none"                  # one of ACTIONS, or "none" when the text is not a priority request
    cls: Optional[str] = None
    duration_s: Optional[int] = None      # always from the deterministic duration parser
    target: Optional[str] = "self"        # "self", a friendly label, or "unmatched:<word>"
    confidence: float = 0.0
    parser: str = ""
    notes: list = field(default_factory=list)


class Parser(Protocol):
    name: str

    def parse(self, text: str, labels: Sequence[str]) -> ParsedIntent: ...
