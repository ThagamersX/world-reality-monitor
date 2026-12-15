# World Reality Monitor

Een nieuwsscanner die **elk uur vanzelf draait** op GitHub (gratis) en een dashboard met een interactieve wereldkaart bijwerkt.

- **Scanner** (`scanner/`): WRM 0.3. Leest 17 gratis bronnen, groepeert koppen tot gebeurtenissen en geeft elke gebeurtenis een score voor het aantal onafhankelijke bronnen. Publiceert nooit iets.
- **Dashboard** (`site/`): donkere kaart (wereldbol of plat) waarop je kunt inzoomen tot straatniveau. Vanaf zoom 11 zie je de grenzen van gemeenten, steden en dorpen; vanaf zoom 13 ook deelgemeenten en wijken.
- **Automatisch** (`.github/workflows/scan.yml`): elk uur scannen, dashboard bouwen en online zetten via GitHub Pages.

## Wachtwoord

Het dashboard is versleuteld met het wachtwoord in de GitHub-instelling **Settings > Secrets and variables > Actions > `WRM_SITE_PASSWORD`**.
Zonder dat wachtwoord ziet een bezoeker niets. De code in deze repository is wel openbaar (er staan geen wachtwoorden in).

Wachtwoord veranderen: pas het secret aan en start daarna **Actions > Scan en dashboard > Run workflow**.

Als het secret ontbreekt, wordt de site **niet** bijgewerkt (veiligheid). Een openbare versie zonder wachtwoord kan alleen bewust, met `WRM_PUBLIC_SAFE=1`: dan toont ze enkel gebeurtenissen met een officiële bron of 2+ onafhankelijke bronnen, zonder gevoelige of betwiste onderwerpen.

## AI-verificatie en AI-schrijver (Claude) — staat standaard UIT

Wat het doet (code: `scanner/wrm_ai.py`):
1. **Verifiëren:** voor nieuwe gebeurtenissen met 2+ onafhankelijke bronnen zoekt Claude op het web (max. 3 zoekopdrachten), splitst het verhaal in claims en geeft elke claim een status (bevestigd, claim van een partij, onbevestigd, betwist). Het markeert persbureau-kopieën en gevoelige onderwerpen.
2. **Schrijven:** alleen als het oordeel *bevestigd* of *grotendeels bevestigd* is, schrijft Claude een Nederlands conceptartikel, een videoscript van 30 à 45 seconden, een YouTube-titel en -beschrijving en een TikTok-tekst. Alleen met de feiten uit het verificatierapport.
3. Alles verschijnt op het dashboard (achter het wachtwoord) en in `output/drafts/`. **Er wordt niets gepubliceerd.** De AI kan een gebeurtenis alleen strenger maken (niveau 3), nooit losser.

### Plannen en geschatte kosten per maand

| Plan (`WRM_AI_PLAN`) | Verifiëren | Schrijven | Max. per dag | Schatting per maand |
|---|---|---|---|---|
| `zuinig` | Claude Haiku 5.5 | Claude Sonnet 5.5 | 10 checks, 3 artikels | ca. $17 |
| `gebalanceerd` | Claude Sonnet 5.5 | Claude Sonnet 5.5 | 6 checks, 3 artikels | ca. $37 |
| `beste` | Claude Opus 5.5 | Claude Opus 5.5 | 6 checks, 3 artikels | ca. $69 |

Schatting bij volle daglimieten, met ca. 60.000 tokens in en 3.000 uit per check (inclusief zoekresultaten) en 3 zoekopdrachten ($0,01 per stuk), en 6.000 in en 4.000 uit per artikel. Prijzen: [Claude-prijslijst](https://platform.claude.com/docs/en/about-claude/pricing), opgezocht op 15 december 2026. De echte kosten kunnen 50% hoger of lager uitvallen; meet ze de eerste week.

**Harde rem:** `WRM_AI_MONTHLY_BUDGET_USD` (standaard 40). Bij dat bedrag stopt de AI tot de volgende maand. Zet daarnaast in de Claude Console een uitgavelimiet.

### Aanzetten (alleen na akkoord over de kosten)

1. Maak een account op [platform.claude.com](https://platform.claude.com), koop tegoed (minimum $5) en maak een API-sleutel. Zet onder *Limits* een maandlimiet.
2. GitHub: **Settings > Secrets and variables > Actions**:
   - tab *Secrets*: `ANTHROPIC_API_KEY` = je sleutel
   - tab *Variables*: `WRM_AI_PLAN` = `zuinig`, `gebalanceerd` of `beste`; `WRM_AI_MONTHLY_BUDGET_USD` = bv. `40`; en als laatste `WRM_AI_ENABLED` = `1`
3. Uitzetten: zet `WRM_AI_ENABLED` op `0`. Eerdere AI-resultaten blijven zichtbaar.

In de brontabel van het dashboard staat de regel **AI-verificatie (Claude)** met het aantal checks en het bedrag van deze maand.

## Optioneel: Bluesky zoeken

Voeg de secrets `BSKY_HANDLE` en `BSKY_APP_PASSWORD` (een app-wachtwoord, niet je gewone wachtwoord) toe. Zonder die twee slaat de scanner alleen die ene bron over.

## Lokaal draaien (Windows)

Zie `scanner/LEESMIJ.md`.

## Bronnen en licenties

- Kaart: [OpenFreeMap](https://openfreemap.org) (gratis, geen sleutel), © [OpenMapTiles](https://openmaptiles.org), data © [OpenStreetMap](https://www.openstreetmap.org/copyright)-bijdragers.
- Kaartsoftware: [MapLibre GL JS](https://maplibre.org) 5.24.2 (BSD-3), meegeleverd in `site/vendor/`.
- Landenlijst voor geschatte locaties: [mledoze/countries](https://github.com/mledoze/countries) (ODbL), in `tools/gazetteer.json`.
- Locaties van nieuwsberichten zijn **geschat** uit de kop (land of stad). Alleen aardbevingen en NASA-meldingen hebben een gemeten locatie.
