"""Deterministic keyword and regex baseline for the natural-language front end (English, Hindi, Hinglish).

It implements the same Parser interface as the Laya adapter, so the two are compared on the same utterances.
"""
import re

from .duration import parse_duration
from .interface import ParsedIntent

ACTION_PATTERNS = {
    "deprioritize": r"\b(slow|slower|slow down|throttle|deprioriti[sz]e|lower priority|dheema|dhima|dheeme|kam karo|kam kar do)\b|धीमा|धीमे|कम करो|धीरे",
    "stop": r"\b(stop|cancel|remove|end|turn off|disable|no more|mat do|mat dena|mat karo|band kar\w*|hata\w*|nahi chahiye|bandh)\b|मत दो|मत करो|बंद|हटा|रोक",
    "extend": r"\b(extend|longer|more time|add time|badha\w*|aur do|aur time|thoda aur)\b|बढ़ा|और समय|थोड़ा और",
    "boost": r"\b(boost|prioriti[sz]e|priority|smooth|faster|improve|prefer|zyada do|zyada|rakho|rakhna|smooth rakho)\b|प्राथमिकता|ज़्यादा दो|ज्यादा दो|स्मूद",
}
PRECEDENCE = ("deprioritize", "stop", "extend", "boost")
CLASS_PATTERNS = {
    "call": r"\b(calls?|meetings?|zoom|teams|meet|conference|voip|whatsapp call)\b|कॉल|मीटिंग",
    "gaming": r"\b(gam(e|es|ing|er)|pubg|valorant|fortnite|xbox|playstation|ps5)\b|गेम|गेमिंग",
    "streaming": r"\b(netflix|stream\w*|youtube|movies?|shows?|tv)\b|नेटफ्लिक्स|यूट्यूब",
    "bulk": r"\b(downloads?|uploads?|backups?|torrents?|updates?|sync)\b|डाउनलोड|अपलोड|बैकअप",
}
SELF = r"\b(my|mine|me|meri|mera|mere|main|mujhe)\b|मेरी|मेरा|मेरे|मुझे"
SYNONYMS = [
    ("kids", ["kids", "kid", "children", "child", "bachche", "bachchon", "bacche", "बच्चे", "बच्चों", "बच्चो"]),
    ("tv", ["tv", "television", "टीवी"]),
    ("phone", ["phone", "mobile", "फोन", "मोबाइल"]),
    ("laptop", ["laptop", "लैपटॉप"]),
]
GROUP_WORDS = {w: g for g, words in SYNONYMS for w in words}


def _target(text, labels):
    low = text.lower()
    for label in labels:                                           # an exact friendly name wins
        if label and label.lower() in low:
            return label
    named = None
    for word in re.findall(r"[\wऀ-ॿ]+", low):
        group = GROUP_WORDS.get(word)
        if group:
            named = (group, word)
            for label in labels:
                ll = (label or "").lower()
                if any(w in ll for w in dict(SYNONYMS)[group]):
                    return label
    if named:
        return "unmatched:" + named[1]
    return "self"


class RulesParser:
    name = "rules"

    def parse(self, text, labels=()):
        t = text.strip()
        low = t.lower()
        hits = [a for a in PRECEDENCE if re.search(ACTION_PATTERNS[a], low if a != "boost" else low)]
        if not hits:
            return ParsedIntent(parser=self.name, notes=["no action keyword"])
        action = hits[0]
        extra = [a for a in hits[1:] if a != "boost"]                 # "priority" is a noun in "priority mat do"
        cls = next((c for c, pat in CLASS_PATTERNS.items() if re.search(pat, low)), None)
        if action == "deprioritize" and cls is None:
            cls = "bulk"
        conf = 0.9 - 0.25 * len(extra)
        if cls is None and action in ("boost", "extend"):
            conf -= 0.2
        if action == "boost" and cls is None:
            cls = "call"
        duration = parse_duration(t)
        target = _target(t, [l for l in labels if l])
        if re.search(r"\b(everyone|everybody|all devices|sabko|sab)\b|सबको|सभी", low) or re.search(r"\b(forever|always|permanent\w*)\b", low):
            conf = min(conf, 0.3)                                      # outside what a temporary per-device intent can express
        return ParsedIntent(action=action, cls=cls, duration_s=duration, target=target,
                            confidence=round(max(conf, 0.0), 2), parser=self.name,
                            notes=[f"matched {hits}"])
