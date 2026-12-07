"""Adapter over Laya (https://github.com/NandhaKishorM/laya, PyPI 'laya', Apache-2.0).

VERIFIED (POST-HOC, 2026-12-07, one install): laya 0.5.12 from the pinned client requirements in a throwaway venv, model
"convaiinnovations/laya-multilingual" (pinned revision e4e9ddf2... in laya.PINNED_REVISIONS) loaded with
laya.Agent(model_id) and laya.Agent.predict(text, questions) called on all 227 benchmark utterances without error.
Verified output shape: out["answers"][q]["choice"] and ["probabilities"] (dict option -> p). The "abstain" key was not
observed in this run; the adapter reads it with .get, so its absence means "not abstained". No adapter code change was
needed. Verified means the call shape works on this host (CPU); it says nothing about accuracy (see
data/nl_bench_laya.json). Duration is NOT asked of the model; it always comes from the deterministic parser.
"""
from .duration import parse_duration
from .interface import ParsedIntent

VERIFIED = True
ACTION_CRITERIA = {
    "boost": "the user wants a call or game to get network priority or run smoother",
    "stop": "the user wants to stop or cancel a priority that is running",
    "extend": "the user wants an existing priority to last longer",
    "deprioritize": "the user wants a device's downloads or traffic slowed down",
    "none": "the text is not a request to change network priority",
}
CLASS_CRITERIA = {"call": "voice or video calls, meetings", "gaming": "online games", "streaming": "video streaming",
                  "bulk": "downloads, uploads, backups", "other": "anything else"}


class LayaParser:
    name = "laya"

    def __init__(self, agent=None):
        self._agent = agent

    @property
    def agent(self):
        if self._agent is None:
            import laya                                # imported lazily: the gateway and the rule parser never need it
            self._agent = laya.Agent("convaiinnovations/laya-multilingual")
        return self._agent

    @staticmethod
    def _answer(out, q):
        a = out["answers"][q]
        probs = a.get("probabilities") or {}
        top = a.get("choice")
        p = float(probs.get(top, 0.0)) if top is not None else 0.0
        return top, (0.0 if a.get("abstain") else p)

    def parse(self, text, labels=()):
        labels = [l for l in labels if l]
        targets = {"self": "the user's own device (no other device is named)"}
        targets.update({l: f"the device named {l}" for l in labels})
        questions = {
            "action": {"type": "choice", "instructions": "What does the user want?", "criteria": ACTION_CRITERIA},
            "cls": {"type": "choice", "instructions": "Which kind of traffic is meant?", "criteria": CLASS_CRITERIA},
            "target": {"type": "choice", "instructions": "Which device is meant?", "criteria": targets},
        }
        out = self.agent.predict(text, questions)
        action, pa = self._answer(out, "action")
        cls, pc = self._answer(out, "cls")
        target, pt = self._answer(out, "target")
        if action in (None, "none"):
            return ParsedIntent(parser=self.name, confidence=pa, notes=["model: not a priority request"])
        confidences = [pa, pt] + ([pc] if action != "stop" else [])
        return ParsedIntent(action=action, cls=cls, duration_s=parse_duration(text), target=target or "self",
                            confidence=round(min(confidences), 3), parser=self.name)
