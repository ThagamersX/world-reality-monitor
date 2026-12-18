"""House style clean-up for drafts written by a language model.

Machine-written news has a few habits that readers spot at once: emoji, em dashes everywhere,
"Moreover," at the start of a sentence, bold text in the middle of a story, and a stock set of
words ("amid", "underscores", "a stark reminder"). The writer prompt already forbids them; this
module removes what slips through, mechanically and without changing any fact.

    polish_text(text)      -> cleaned text
    polish_article(dict)   -> the AI article with every text field cleaned
    find_tells(text)       -> stock phrases still in a text (shown as a warning, never auto-replaced,
                              because swapping words can change the meaning)
"""
from __future__ import annotations

import re

_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D]+")
# A dash used as punctuation between words (not a hyphen, not a number range like 2020-2024).
_DASH = re.compile(r"(?<=\S)(?:[ \t]*[\u2014\u2015][ \t]*|[ \t]+[\u2013-]{1,2}[ \t]+)(?=\S)")
_OPENERS = re.compile(r"(^|(?<=[.!?]\s)|(?<=\n))(?:Moreover|Furthermore|Additionally|Notably|Importantly|Indeed|"
                      r"In conclusion|Overall|Ultimately|Meanwhile, it is worth noting that|It is worth noting that|"
                      r"It is important to note that|In a significant development)\s*,?\s+([a-z])", re.M)
_BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_HASHTAGS = re.compile(r"(?:\s+#\w+)+\s*$")

# Words and phrases that mark text as machine-written. Kept short on purpose: only the ones
# a wire editor would strike out anyway.
TELLS = (
    "amid", "amidst", "underscore", "underscores", "underscoring", "highlighting", "a stark reminder",
    "sent shockwaves", "pivotal", "crucial", "unprecedented", "landscape", "navigate", "navigating", "delve",
    "tapestry", "testament to", "bustling", "nestled", "in the wake of", "it is worth noting", "notably",
    "furthermore", "moreover", "additionally", "in conclusion", "as the situation unfolds",
    "remains to be seen", "only time will tell", "raises questions", "escalating tensions", "growing concerns",
    "serves as", "marks a significant", "a significant development", "in a significant",
)
_TELL_RE = re.compile(r"\b(" + "|".join(re.escape(t) for t in TELLS) + r")\b", re.I)


def _cap(m: re.Match) -> str:
    return m.group(1) + m.group(2).upper()


def polish_text(text: str) -> str:
    if not text:
        return text
    t = _EMOJI.sub("", text)
    t = _BOLD.sub(lambda m: m.group(1) or m.group(2), t)
    t = _DASH.sub(", ", t)
    t = _OPENERS.sub(_cap, t)
    t = re.sub(r",\s*,", ",", t)
    t = re.sub(r",\s*([.;:!?])", r"\1", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"!+", ".", t)
    return "\n".join(line.rstrip() for line in t.splitlines()).strip()


def polish_title(text: str) -> str:
    t = polish_text(text or "")
    t = _HASHTAGS.sub("", t)
    return t.rstrip(". ").strip()


def polish_article(article: dict | None) -> dict | None:
    if not article:
        return article
    a = dict(article)
    for k in ("titel", "youtube_titel"):
        if isinstance(a.get(k), str):
            a[k] = polish_title(a[k])
    for k in ("intro", "artikel", "youtube_beschrijving", "tiktok_tekst"):
        if isinstance(a.get(k), str):
            a[k] = polish_text(a[k])
    for k in ("tegenstrijdig", "nog_niet_bekend"):
        if isinstance(a.get(k), list):
            a[k] = [polish_text(x) for x in a[k] if isinstance(x, str)]
    if isinstance(a.get("videoscript"), list):
        a["videoscript"] = [dict(s, tekst=polish_text(s.get("tekst", ""))) if isinstance(s, dict) else s
                            for s in a["videoscript"]]
    return a


def find_tells(text: str) -> list[str]:
    found = []
    for m in _TELL_RE.finditer(text or ""):
        w = m.group(1).lower()
        if w not in found:
            found.append(w)
    if re.search(r"[\u2014]", text or ""):
        found.append("em dash")
    if _EMOJI.search(text or ""):
        found.append("emoji")
    return found
