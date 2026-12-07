"""Deterministic duration parser: digits or number words in English, Hindi (Devanagari and Roman) plus units."""
import re, unicodedata

WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "che": 6, "saat": 7, "aath": 8,
    "nau": 9, "das": 10, "pandrah": 15, "bees": 20, "tees": 30, "chalis": 40, "pachas": 50,
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "छः": 6, "सात": 7, "आठ": 8, "नौ": 9, "दस": 10,
    "पंद्रह": 15, "बीस": 20, "तीस": 30, "चालीस": 40, "पचास": 50, "साठ": 60,
}
UNITS = {
    "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1, "सेकंड": 1, "सेकेंड": 1, "सैकंड": 1,
    "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60, "minat": 60, "मिनट": 60,
    "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600, "ghanta": 3600, "ghante": 3600, "ghnta": 3600,
    "ghante": 3600, "घंटा": 3600, "घंटे": 3600, "घण्टे": 3600, "घण्टा": 3600,
}
HALF = re.compile(r"\b(half an? hour|aadha ghanta|adha ghanta)\b|आधा घंटा|आधे घंटे")
AN_HOUR = re.compile(r"\b(an hour|one hour)\b")


def _norm(text):
    out = []
    for ch in text.lower():
        out.append(str(unicodedata.digit(ch)) if ch.isdigit() and not ch.isascii() else ch)
    return "".join(out)


def parse_duration(text):
    """Seconds as an int, or None when the text names no duration. Sums every number-unit pair ('1h35m50s')."""
    t = _norm(text)
    if HALF.search(t):
        return 1800
    num = r"(\d+(?:\.\d+)?|" + "|".join(sorted(map(re.escape, WORDS), key=len, reverse=True)) + r")"
    unit = "|".join(sorted(map(re.escape, UNITS), key=len, reverse=True))
    total, found = 0.0, False
    for m in re.finditer(num + r"\s*(" + unit + r")(?![a-zA-Zऀ-ॿ])", t):
        n = float(m.group(1)) if m.group(1)[0].isdigit() else WORDS[m.group(1)]
        total += n * UNITS[m.group(2)]
        found = True
    if not found and AN_HOUR.search(t):
        return 3600
    return int(round(total)) if found and total >= 1 else None
