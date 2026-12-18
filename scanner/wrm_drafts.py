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
    "flight_watch": "Vluchten (gesanctioneerde landen)",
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
        "## Core (one sentence, rewrite in your own words)",
        "",
        f"{event['headline']}.",
        "",
        "## What is confirmed",
        "",
    ]
    if official:
        lines += [f"- According to {l.get('publisher')}: {l['title']}" for l in official]
    if newsroom:
        lines += [f"- {l.get('publisher')} reports: {l['title']}" for l in newsroom]
    if not official and not newsroom:
        lines += ["- Nothing yet. No official source or established newsroom reports this."]
    lines += ["", "## What is NOT yet confirmed", ""]
    if weak:
        lines += [f"- Claim by {l.get('publisher')} (unverified): {l['title']}" for l in weak]
    else:
        lines += ["- Casualty numbers, cause and responsibility: check separately."]
    if event["disputed_words"]:
        lines += [f"- LET OP: bronnen spreken elkaar mogelijk tegen (woorden: {', '.join(event['disputed_words'])})."]
    if event.get("official_data_is_automatic"):
        lines += ["- LET OP: de officiële data is automatisch en nog niet door experts nagekeken."]
    lines += ["", "## Sources", ""] + [_src_line(l) for l in srcs]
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
    names = ", ".join(l.get("publisher") or "" for l in srcs if l.get("reliability_tier") in ("A", "B")) or "no major source yet"
    confirmed = event["verification_status"].startswith(("BEVESTIGD", "MEERDERE"))
    caveat = ("Several independent sources confirm this." if confirmed
              else "This is NOT confirmed yet. We are following it.")
    return "\n".join([
        f"# VIDEOSCRIPT (30 à 45 sec, TikTok / YouTube Shorts): {event['headline']}",
        "",
        f"> {LEVEL_NL[event['publication_level']]}. Status: {event['verification_status']}.",
        "",
        "| Time | Visual (suggestion) | Voice-over |",
        "|---|---|---|",
        f"| 0-3 s | Map of the region + title on screen | \"{event['headline']}\" |",
        f"| 3-15 s | Source headline on screen | \"Reported by {names}.\" |",
        f"| 15-30 s | Timeline with time ({event['first_seen']} UTC) | \"{caveat}\" |",
        "| 30-40 s | WRM logo | \"Follow World Reality Monitor for verified updates.\" |",
        "",
        "Regels: geen beelden van slachtoffers, geen niet-geverifieerde video's, bronnen in de beschrijving zetten.",
        "",
    ])


VERDICT_NL = {
    "bevestigd": "BEVESTIGD", "grotendeels_bevestigd": "GROTENDEELS BEVESTIGD", "onbevestigd": "ONBEVESTIGD",
    "betwist": "BETWIST", "waarschijnlijk_onjuist": "WAARSCHIJNLIJK ONJUIST",
}
CLAIM_NL = {"bevestigd": "✅ bevestigd", "claim_van_partij": "🗣️ claim van een partij",
            "onbevestigd": "❓ onbevestigd", "betwist": "⚠️ betwist"}


def ai_report_md(ai: dict) -> list[str]:
    lines = [
        "## AI-verificatie",
        "",
        f"> Oordeel: **{VERDICT_NL.get(ai.get('oordeel'), ai.get('oordeel'))}** · zekerheid {ai.get('zekerheid')}% · "
        f"model {ai.get('model', '?')} · {ai.get('checked_at', '')}",
        "> Dit is een hulpmiddel, geen eindoordeel. Open de bronnen zelf.",
        "",
        ai.get("samenvatting", ""),
        "",
    ]
    lines += [f"- {CLAIM_NL.get(c.get('status'), c.get('status'))}: {c.get('claim')}" for c in ai.get("claims", [])]
    if ai.get("kopie_van_persbureau"):
        lines += ["- LET OP: de meeste bronnen herhalen één persbureaubericht."]
    if ai.get("gevoelig"):
        lines += [f"- GEVOELIG: {ai.get('gevoelig_reden', '')}"]
    lines += [f"- Waarschuwing: {w}" for w in ai.get("waarschuwingen", [])]
    if ai.get("tegenstrijdigheden"):
        lines += ["", "**Klopt niet met ander bewijs (beide kanten tonen):**", ""] + [
            f"- {t.get('door')} zegt: {t.get('claim')} · Maar: {t.get('ander_bewijs')}" for t in ai["tegenstrijdigheden"]]
    if ai.get("nog_te_controleren"):
        lines += ["", "**Nog te controleren:**", ""] + [f"- [ ] {x}" for x in ai["nog_te_controleren"]]
    if ai.get("bronnen"):
        lines += ["", "**Bronnen volgens de AI:**", ""] + [
            f"- {b.get('naam')} ({b.get('soort')}): {b.get('url')}" for b in ai["bronnen"]]
    return lines + [""]


def ai_article_md(event: dict) -> str:
    ai, art = event["ai"], event["ai"]["article"]
    lines = [
        f"# AI-CONCEPT: {art.get('titel', event['headline'])}",
        "",
        f"> {LEVEL_NL[event['publication_level']]}. Geschreven door {art.get('model', 'AI')} op basis van de verificatie hieronder.",
        "> Lees na, controleer de bronnen en keur goed vóór publicatie. Er is niets gepubliceerd.",
        "",
        f"**{art.get('intro', '')}**",
        "",
        art.get("artikel", ""),
        "",
    ] + (["### Waar de lezingen niet overeenkomen", ""] + [f"- {x}" for x in art["tegenstrijdig"]] + [""]
         if art.get("tegenstrijdig") else []) + [
        "### Nog niet bekend",
        "",
    ] + [f"- {x}" for x in art.get("nog_niet_bekend", [])] + [
        "",
        "---",
        "",
        "# VIDEOSCRIPT (TikTok / YouTube Shorts)",
        "",
        "| Tijd | Beeld | Voice-over |",
        "|---|---|---|",
    ] + [f"| {s.get('tijd', '')} | {s.get('beeld', '')} | {s.get('tekst', '')} |" for s in art.get("videoscript", [])] + [
        "",
        f"**YouTube-titel:** {art.get('youtube_titel', '')}",
        "",
        f"**YouTube-beschrijving:**\n\n{art.get('youtube_beschrijving', '')}",
        "",
        f"**TikTok-tekst:** {art.get('tiktok_tekst', '')}",
        "",
        "**Hashtags:** " + " ".join(art.get("hashtags", [])),
        "",
        "---",
        "",
    ] + ai_report_md(ai)
    return "\n".join(lines)


def write_drafts(events: list[dict], drafts_dir: Path, stamp: str) -> list[Path]:
    drafts_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for ev in events:  # AI-written drafts first (they are always written, even if old)
        if (ev.get("ai") or {}).get("article"):
            path = drafts_dir / f"AI_{slugify(ev['headline'])}.md"
            path.write_text(ai_article_md(ev), encoding="utf-8")
            ev["draft_file"] = path.name
            written.append(path)
    for ev in [e for e in events if e["corroboration_score"] >= DRAFT_MIN_SCORE and e["independent_origins"] >= 2
               and not e.get("draft_file")][:MAX_DRAFTS_PER_RUN]:
        path = drafts_dir / f"{stamp}_{slugify(ev['headline'])}.md"
        ai_part = ("\n---\n\n" + "\n".join(ai_report_md(ev["ai"]))) if ev.get("ai") else ""
        path.write_text(article_draft(ev) + "\n---\n\n" + video_script(ev) + ai_part, encoding="utf-8")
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

    flashes = [e for e in events if e.get("is_new") and e.get("flash_text")]
    lines += ["## ⚡ Flitsen: nieuw sinds de vorige ronde, met bronvermelding", "",
              "_Klaar om snel te posten nadat je de bron hebt geopend. Niveau 3 = eerst goedkeuren._", ""]
    for e in flashes[:40]:
        tag = "🔴 niveau 3 · " if e["publication_level"] == 3 else ""
        lines.append(f"- {tag}{e['flash_text']} ([bron]({e.get('flash_url') or e['leads'][0]['url']}))")
    if not flashes:
        lines.append("Geen nieuwe flitsen.")
    lines.append("")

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
    ai = e.get("ai")
    if ai:
        out.append(f"- 🤖 AI-oordeel: **{VERDICT_NL.get(ai.get('oordeel'), ai.get('oordeel'))}** "
                   f"({ai.get('zekerheid')}% zeker): {ai.get('samenvatting', '')}")
        if ai.get("article"):
            out.append("- 🤖 AI-concept klaar (artikel + videoscript)")
    fl = e.get("flight")
    if fl:
        out.append(f"- Vlucht: {fl['phase_text']} · waarom opvallend: {'; '.join(fl.get('reasons', []))} · "
                   f"[spoor op adsb.lol]({fl.get('track_url', '')})")
        out.append(f"- SPECULATIE, niet bevestigd: {fl['speculation']['text']}")
        for n in fl.get("related_news", []):
            out.append(f"- Nieuws in dezelfde periode (niet per se verbonden): [{n['title']}]({n['url']})")
    if e["sensitive_words"]:
        out.append(f"- Gevoelig: {', '.join(e['sensitive_words'])}")
    if e.get("draft_file"):
        out.append(f"- Concept: `drafts/{e['draft_file']}`")
    out.append("")
    return out
