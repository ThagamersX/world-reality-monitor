"""
WRM 0.3 - review queue and drafts (article + short video script).

The drafts are built from TEMPLATES, without AI. They only use the headlines and
links the scanner found, so they never invent facts. An AI writer can be added in
a later version (it costs money, so only with the founder's approval).
Nothing is ever published by this program.
"""
from __future__ import annotations

import re
from pathlib import Path

from wrm_events import TIER_LABEL

DRAFT_MIN_SCORE = 30          # only events with at least this score get a draft
MAX_DRAFTS_PER_RUN = 10
MAX_QUEUE_ITEMS = 60

TOPIC_NL = {
    "conflict_security": "Conflict & veiligheid", "geopolitics": "Geopolitiek", "disasters": "Rampen",
    "politics": "Politiek", "economy": "Economie", "international_institutions": "Internationale instellingen",
    "humanitarian": "Humanitair", "general_news": "Algemeen nieuws",
}
LEVEL_NL = {
    1: "Niveau 1: routine, mag na controle snel online",
    2: "Niveau 2: normaal, redactie controleert eerst",
    3: "Niveau 3: GEVOELIG, alleen met jouw goedkeuring",
}


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:60] or "event"


def _src_line(lead: dict) -> str:
    tier = lead.get("reliability_tier", "C")
    when = lead.get("published_date") or lead.get("discovery_date")
    return f"- **{lead.get('publisher') or lead.get('source_name')}** ({TIER_LABEL[tier]}, {when}): \"{lead['title']}\" [link]({lead['url']})"


def _one_per_origin(event: dict, limit: int = 8) -> list[dict]:
    from wrm_events import origin_key
    seen, out = set(), []
    for l in sorted(event["leads"], key=lambda l: "ABCD".index(l.get("reliability_tier", "C"))):
        k = origin_key(l)
        if k in seen:
            continue
        seen.add(k)
        out.append(l)
    return out[:limit]


def article_draft(event: dict) -> str:
    srcs = _one_per_origin(event)
    official = [l for l in srcs if l.get("reliability_tier") == "A"]
    newsroom = [l for l in srcs if l.get("reliability_tier") == "B"]
    weak = [l for l in srcs if l.get("reliability_tier") in ("C", "D")]
    lines = [
        f"# CONCEPT: {event['headline']}",
        "",
        f"> Status: **{event['verification_status']}** · score {event['corroboration_score']}/100 · "
        f"{event['independent_origins']} onafhankelijke bron(nen) · {LEVEL_NL[event['publication_level']]}",
        "> Dit concept is automatisch samengesteld uit koppen. Lees de originele bronnen, vul aan, en keur goed vóór publicatie.",
        "",
        "## Kern (één zin, in eigen woorden herschrijven)",
        "",
        f"{event['headline']}.",
        "",
        "## Wat bevestigd is",
        "",
    ]
    if official:
        lines += [f"- Volgens {l.get('publisher')}: {l['title']}" for l in official]
    if newsroom:
        lines += [f"- {l.get('publisher')} meldt: {l['title']}" for l in newsroom]
    if not official and not newsroom:
        lines += ["- Nog niets. Er is geen officiële bron of gevestigde redactie die dit meldt."]
    lines += ["", "## Wat nog NIET bevestigd is", ""]
    if weak:
        lines += [f"- Claim van {l.get('publisher')} (niet geverifieerd): {l['title']}" for l in weak]
    else:
        lines += ["- Aantallen slachtoffers, oorzaak en verantwoordelijken: controleer dit apart."]
    if event["disputed_words"]:
        lines += [f"- LET OP: bronnen spreken elkaar mogelijk tegen (woorden: {', '.join(event['disputed_words'])})."]
    if event.get("official_data_is_automatic"):
        lines += ["- LET OP: de officiële data is automatisch en nog niet door experts nagekeken."]
    lines += ["", "## Bronnen", ""] + [_src_line(l) for l in srcs]
    lines += [
        "",
        "## Controlelijst",
        "",
        "- [ ] Originele bron geopend en gelezen (niet alleen de kop)",
        "- [ ] Minstens twee bronnen die elkaar NIET kopiëren",
        "- [ ] Beelden: datum, plaats en maker gecontroleerd",
        "- [ ] Feiten, claims en analyse duidelijk gescheiden",
        "- [ ] Geen schade voor betrokkenen (namen, slachtoffers, militaire posities)",
        "- [ ] Goedgekeurd door: ________",
        "",
    ]
    return "\n".join(lines)


def video_script(event: dict) -> str:
    srcs = _one_per_origin(event, 3)
    names = ", ".join(l.get("publisher") or "" for l in srcs if l.get("reliability_tier") in ("A", "B")) or "nog geen grote bron"
    confirmed = event["verification_status"].startswith(("BEVESTIGD", "MEERDERE"))
    caveat = ("Meerdere onafhankelijke bronnen bevestigen dit." if confirmed
              else "Dit is nog NIET bevestigd. We volgen het op.")
    return "\n".join([
        f"# VIDEOSCRIPT (30 à 45 sec, TikTok / YouTube Shorts): {event['headline']}",
        "",
        f"> {LEVEL_NL[event['publication_level']]}. Status: {event['verification_status']}.",
        "",
        "| Tijd | Beeld (suggestie) | Tekst voice-over |",
        "|---|---|---|",
        f"| 0-3 s | Kaart van de regio + titel in beeld | \"{event['headline']}\" |",
        f"| 3-15 s | Kop van de bron in beeld | \"Dit melden {names}.\" |",
        f"| 15-30 s | Tijdlijn met tijdstip ({event['first_seen']} UTC) | \"{caveat}\" |",
        "| 30-40 s | Globe Watch Now-logo | \"Follow Globe Watch Now for checked world news.\" |",
        "",
        "Regels: geen beelden van slachtoffers, geen niet-geverifieerde video's, bronnen in de beschrijving zetten.",
        "",
    ])


def write_drafts(events: list[dict], drafts_dir: Path, stamp: str) -> list[Path]:
    drafts_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for ev in [e for e in events if e["corroboration_score"] >= DRAFT_MIN_SCORE and e["independent_origins"] >= 2][:MAX_DRAFTS_PER_RUN]:
        path = drafts_dir / f"{stamp}_{slugify(ev['headline'])}.md"
        path.write_text(article_draft(ev) + "\n---\n\n" + video_script(ev), encoding="utf-8")
        ev["draft_file"] = path.name
        written.append(path)
    return written


def review_queue(events: list[dict], report: list[dict], generated: str) -> str:
    lines = [
        "# World Reality Monitor: controlewachtrij",
        "",
        f"Gemaakt: {generated}",
        "",
        "> De score telt **onafhankelijke** bronnen. Het is geen waarheidsscore. Niets is gepubliceerd.",
        "",
        "## Bronnen in deze ronde",
        "",
        "| Bron | Resultaat | Berichten |",
        "|---|---|---|",
    ] + [f"| {r['name']} | {r['result']} | {r['count']} |" for r in report] + [""]

    new = [e for e in events if e.get("is_new")]
    lines += [f"**{len(events)} gebeurtenissen**, waarvan **{len(new)} nieuw** sinds de vorige ronde.", ""]

    multi = [e for e in events if e["independent_origins"] >= 2 or e["corroboration_score"] >= 40]
    single = [e for e in events if e not in multi]
    lines += ["## 1. Te controleren (meerdere bronnen of officiële bron)", ""]
    for e in multi[:MAX_QUEUE_ITEMS]:
        lines += _event_block(e)
    if not multi:
        lines += ["Niets in deze ronde.", ""]
    lines += ["## 2. Vroege signalen (1 bron, nog niet bevestigd)", "",
              "_Hier zit vaak het snelste nieuws, maar ook de meeste fouten. Alleen volgen, niet publiceren._", ""]
    for e in [e for e in single if e.get("is_new")][:25]:
        lines.append(f"- [{e['leads'][0].get('publisher')}] {e['headline']} ([link]({e['leads'][0]['url']}))")
    lines.append("")
    return "\n".join(lines)


def _event_block(e: dict) -> list[str]:
    tag = "🆕 " if e.get("is_new") else ""
    lead_note = (f", {e['first_source_lead_minutes']} min vóór de volgende bron"
                 if e.get("first_source_lead_minutes") is not None else "")
    out = [
        f"### {tag}{e['headline']}",
        f"- Status: **{e['verification_status']}** · score **{e['corroboration_score']}/100** · "
        f"{e['independent_origins']} onafhankelijke bron(nen)",
        f"- Onderwerp: {TOPIC_NL.get(e['topic'], e['topic'])} · {LEVEL_NL[e['publication_level']]}",
        f"- Eerst gezien: {e['first_seen']} UTC via **{e['first_source']}**{lead_note}",
        "- Bronnen: " + ", ".join(f"{v['name']} ({k_tier})" for v, k_tier in
                                  ((v, v['tier']) for v in e['origins'].values())),
    ]
    if e["sensitive_words"]:
        out.append(f"- Gevoelig: {', '.join(e['sensitive_words'])}")
    if e.get("draft_file"):
        out.append(f"- Concept: `drafts/{e['draft_file']}`")
    out.append("")
    return out
