# World Reality Monitor

Een nieuwsscanner die **elke 10 minuten vanzelf draait** op GitHub (gratis) en een dashboard met een interactieve wereldkaart bijwerkt.

- **Scanner** (`scanner/`): WRM 0.3. Leest 17 gratis bronnen, groepeert koppen tot gebeurtenissen en geeft elke gebeurtenis een score voor het aantal onafhankelijke bronnen. Publiceert nooit iets.
- **Dashboard** (`site/`): één scherm als een controlekamer: links de lijst met gebeurtenissen (pijltjes ↑ ↓ om te bladeren, `/` om te zoeken), in het midden de wereldbol, rechts alle details met de knop Publish. Bovenaan een LIVE-balk met het nieuwste nieuws. Op een gsm wissel je onderaan tussen Lijst en Kaart. Donkere kaart (wereldbol of plat) waarop je kunt inzoomen tot straatniveau. Vanaf zoom 11 zie je de grenzen van gemeenten, steden en dorpen; vanaf zoom 13 ook deelgemeenten en wijken.
- **Automatisch** (`.github/workflows/scan.yml`): elke 10 minuten scannen, dashboard bouwen en online zetten via GitHub Pages.

## Openbare nieuwssite

- **Adres:** https://thagamersx.github.io/world-reality-monitor/news/ (zonder wachtwoord, voor iedereen). De site is in het Engels.
- Toont **alleen** de artikels in de map `artikels/`. De scanner schrijft daar nooit in: alleen jij, door een artikel goed te keuren.
- Goedkeuren: in het dashboard op **✅ Publish to news site…** klikken, nalezen op GitHub en op **Commit changes** klikken. De stappen staan in `artikels/README.md`.
- Foto's en video: bij het goedkeuren zoekt het dashboard een vrij bruikbare foto (en video) van de plaats op Wikimedia Commons, met maker en licentie. YouTube-video's kun je insluiten met `video:`.
- Beelden van de gebeurtenis zelf: staat er een Bluesky- of Telegram-bericht met foto of video van ter plaatse bij, dan zet de knop een regel `embed:` in het artikel. De site toont dat bericht met de officiële insluitcode van Bluesky of Telegram (niet gekopieerd). Vertrouw je het niet, wis dan die regel.
- Gebouwd door `tools/build_news.py` met de stijl en teksten in `news/` (naam, slogan en adres in `news/settings.json`).
- Klaar voor advertenties: vul later `adsense_client` (bv. `ca-pub-1234567890123456`) in `news/settings.json` in. Google AdSense vraagt wel een eigen domeinnaam en een toestemmingsmelding voor bezoekers uit de EU.
- Ook: RSS-feed (`feed.xml`), sitemap voor Google (`sitemap.xml`), deelknoppen en pagina's "Hoe wij werken" en "Privacy".

## Foto bij elke gebeurtenis (dashboard)

Elke kaart op het dashboard toont bovenaan een foto (code: `scanner/wrm_media.py` en `site/media.js`):
1. **Foto van de gebeurtenis** die een bron zelf bij haar bericht zette (RSS-foto, GDELT, Bluesky, Telegram) of de deelfoto (og:image) van het bronartikel. Foto's van ter plaatse (Telegram/Bluesky) eerst, met "not verified". Altijd met de naam van de bron en een link; we tonen ze rechtstreeks van hun server en kopiëren niets.
2. Anders een **vrije foto van de plaats** van Wikimedia Commons, met het label "File photo ..., not of this event".
3. Anders een gekleurd vlak met het icoon van het onderwerp.

Video's van ter plaatse (Telegram, Bluesky) staan als link onder de titel. Deze persfoto's zijn auteursrechtelijk beschermd: ze komen daarom **niet** op de openbare nieuwssite, alleen op je dashboard achter het wachtwoord.

## Vluchten volgen boven gesanctioneerde landen ("Flight watch")

Het dashboard toont opvallende vliegtuigen die **Iran** (en ook Venezuela, Cuba en Noord-Korea) in-, uit- of overvliegen. Code: `scanner/wrm_flights.py`, instellingen in `scanner/sources.json` (bron "Flight watch").

- **Bron:** gratis posities van vliegtuigtransponders (ADS-B), opgevangen door vrijwilligers: [adsb.lol](https://adsb.lol) (open licentie ODbL, mag ook commercieel met bronvermelding). Valt die uit, dan [airplanes.live](https://airplanes.live) (alleen niet-commercieel). Geen account of sleutel nodig.
- **Wat telt als opvallend:** een toestel dat in Rusland, Wit-Rusland, China of Noord-Korea geregistreerd is, een militair toestel, of een zwaar vracht- of transporttoestel (Il-76, An-124, Y-20, C-17 ...). Gewone buitenlandse passagiersvliegtuigen die alleen overvliegen worden overgeslagen; die tellen pas als ze dalen of landen.
- **Per vlucht één kaart** met wat gemeten is (toestel, registratie, roepnaam, geland op welke luchthaven, ingevlogen, uitgevlogen of signaal kwijt) en het spoor als stippellijn op de kaart. Daaronder, apart in een geel kader: **SPECULATION, not verified**, een mogelijke uitleg (bv. bevoorrading tijdens de blokkade) mét andere gewone verklaringen en hoe je het kunt nagaan.
- **Altijd niveau 3:** een vlucht komt nooit vanzelf op de nieuwssite of in een openbare versie.
- **Eerlijk gezegd:** de data toont waar een vliegtuig vloog, niet wat het vervoerde of waarom. Boven Iran staan weinig ontvangers en militaire toestellen zetten hun transponder vaak uit: veel vluchten zie je dus nooit. Het registratieland komt uit het transpondernummer en zegt waar een toestel ingeschreven is, niet wie ermee vliegt.
- **Kaliningrad en spionagevliegtuigen:** rond Kaliningrad kijkt hij anders. Hij volgt verkenningstoestellen (RC-135, P-8 Poseidon, Global Hawk, AWACS, E-7 ...) die binnen 150 km van Kaliningrad vliegen, ook boven internationaal water, en Russische militaire vluchten naar Kaliningrad. Hij meet hoe lang een toestel in de buurt rondcirkelt en op hoeveel van de laatste 7 dagen het er was. De speculatie zegt dan bv. "houdt waarschijnlijk Russische militaire activiteit in de gaten", maar ook dat zulke patrouilles al jaren gewoon zijn.
- **Gekoppeld aan nieuws:** bij elke vlucht staan tot 3 nieuwsberichten over dezelfde plaats uit dezelfde scan (bv. "Rusland verplaatst troepen naar Kaliningrad"), met de opmerking dat dat niet betekent dat de vlucht ermee te maken heeft. Welke woorden tellen, staat per land in `news_keywords` (`Iran+blockade` = beide woorden).
- **Aanpassen:** in `scanner/sources.json` een land aan- of uitzetten (`"enabled"`), de achtergrondzin `"context"` bijwerken als de situatie verandert (staat in de speculatietekst), of Syrië aanzetten. Een nieuw land toevoegen kan met `tools/make_flight_zones.py`.
- **Test zonder internet:** `python scanner/tests/flights_test.py scanner`.

## Wachtwoord

Het dashboard is versleuteld met het wachtwoord in de GitHub-instelling **Settings > Secrets and variables > Actions > `WRM_SITE_PASSWORD`**.
Zonder dat wachtwoord ziet een bezoeker niets. De code in deze repository is wel openbaar (er staan geen wachtwoorden in).

Wachtwoord veranderen: pas het secret aan en start daarna **Actions > Scan en dashboard > Run workflow**.

Als het secret ontbreekt, wordt de site **niet** bijgewerkt (veiligheid). Een openbare versie zonder wachtwoord kan alleen bewust, met `WRM_PUBLIC_SAFE=1`: dan toont ze enkel gebeurtenissen met een officiële bron of 2+ onafhankelijke bronnen, zonder gevoelige of betwiste onderwerpen.

## Gratis op je eigen pc (scan elke 2 minuten + lokale AI)

Alles draait op je eigen pc en internet. Het kost niets, behalve stroom. De pc moet wel aan blijven.

**Eén keer instellen**
1. Installeer **Ollama** van [ollama.com](https://ollama.com) (gratis) en start de app.
2. Open PowerShell en download een AI-model dat bij je pc past:

   | Je pc | Commando |
   |---|---|
   | Geen grafische kaart of tot 8 GB videogeheugen | `ollama pull qwen3.5:4b` |
   | Grafische kaart met 12 GB | `ollama pull qwen3.5:9b` |
   | 16 GB | `ollama pull gemma4:12b` |
   | 24 GB of meer | `ollama pull qwen3.5:27b` |

   Kies je een ander model dan `qwen3.5:4b`, pas dan in `START_LOKAAL.bat` de regel `set WRM_OLLAMA_MODEL=...` aan.
3. Pak de hele map uit (niet alleen `scanner`), bijvoorbeeld in `C:\WRM\world-reality-monitor`.

**Starten:** dubbelklik op **`START_LOKAAL.bat`**. Hij scant elke 2 minuten en opent je dashboard op `http://127.0.0.1:8080`. Dat dashboard is alleen op je eigen pc te zien. Stoppen: sluit de vensters.

**Eerlijk gezegd**
- Het lokale model kan niet op het web zoeken. Het controleert de artikels die de scanner vond (hij downloadt hun tekst). Het is minder grondig dan de betaalde Claude.
- Zonder grafische kaart is het traag: een controle kan enkele minuten duren. Daarom doet hij hoogstens 4 controles per ronde, de belangrijkste eerst.
- X/Twitter kan niet gratis: lezen via de officiële weg kost geld per bericht, en automatisch X-pagina's uitlezen is tegen hun regels.

## AI-verificatie en AI-schrijver (Claude) — staat standaard UIT

Wat het doet (code: `scanner/wrm_ai.py`):
1. **Verifiëren:** voor nieuwe gebeurtenissen met 2+ onafhankelijke bronnen zoekt Claude op het web (max. 3 zoekopdrachten), splitst het verhaal in claims en geeft elke claim een status (bevestigd, claim van een partij, onbevestigd, betwist). Het markeert persbureau-kopieën en gevoelige onderwerpen.
2. **Schrijven:** alleen als het oordeel *bevestigd* of *grotendeels bevestigd* is, schrijft Claude een Nederlands conceptartikel, een videoscript van 30 à 45 seconden, een YouTube-titel en -beschrijving en een TikTok-tekst. Alleen met de feiten uit het verificatierapport.
3. Alles verschijnt op het dashboard (achter het wachtwoord) en in `output/drafts/`. **Er wordt niets gepubliceerd.** De AI kan een gebeurtenis alleen strenger maken (niveau 3), nooit losser.

### Plannen en geschatte kosten per maand

| Plan (`WRM_AI_PLAN`) | Verifiëren | Schrijven | Max. per dag | Schatting per maand | Standaard budgetstop |
|---|---|---|---|---|---|
| `snel` | Claude Haiku 5.5 | Claude Sonnet 5.5 | 40 checks, 10 artikels | ca. $45 | $50 |
| `breed` | Claude Haiku 5.5 | Claude Sonnet 5.5 | 80 checks, 20 artikels | ca. $90 | $100 |
| `kwaliteit` | Claude Sonnet 5.5 | Claude Sonnet 5.5 | 15 checks, 10 artikels | ca. $65 | $70 |

Schatting bij volle daglimieten: per check 2 zoekopdrachten ($0,01 per stuk) en ca. 30.000 tokens in en 2.500 uit (Haiku ca. $0,025, Sonnet ca. $0,11); per artikel ca. 6.000 in en 4.000 uit (Sonnet ca. $0,05). Prijzen: [Claude-prijslijst](https://platform.claude.com/docs/en/about-claude/pricing), opgezocht op 15 december 2026. De echte kosten kunnen 50% hoger of lager uitvallen; meet ze de eerste week. Daglimieten aanpassen kan met de variabelen `WRM_AI_CHECKS_PER_DAY` en `WRM_AI_ARTICLES_PER_DAY`.

Gecontroleerd worden: nieuwe gebeurtenissen met 2+ onafhankelijke bronnen of met een officiële bron, de belangrijkste eerst.

**Harde rem:** `WRM_AI_MONTHLY_BUDGET_USD` (standaard per plan, zie tabel). Bij dat bedrag stopt de AI tot de volgende maand. Zet daarnaast in de Claude Console een uitgavelimiet.

### Snelheid

- Alle bronnen worden tegelijk gelezen. GDELT (traag en streng) maar om de 15 minuten, NASA om de 30.
- **Flitsen (gratis):** elke nieuwe gebeurtenis van een officiële bron of gevestigde redactie krijgt meteen een kant-en-klare regel met bronvermelding ("⚡ Reuters meldt: ..."), in de controlewachtrij en op het dashboard.
- GitHub draait de scan elke 10 minuten, maar GitHub kan geplande runs vertragen of overslaan. Voor echte snelheid (elke 2 minuten): `python main.py --loop 2` op een kleine server (bv. Hetzner, ca. €6 per maand).
- X/Twitter zit er niet in: lezen kost per bericht. Zie de kostenraming.

### Aanzetten (alleen na akkoord over de kosten)

1. Maak een account op [platform.claude.com](https://platform.claude.com), koop tegoed (minimum $5) en maak een API-sleutel. Zet onder *Limits* een maandlimiet.
2. GitHub: **Settings > Secrets and variables > Actions**:
   - tab *Secrets*: `ANTHROPIC_API_KEY` = je sleutel
   - tab *Variables*: `WRM_AI_PLAN` = `snel`, `breed` of `kwaliteit`; optioneel `WRM_AI_MONTHLY_BUDGET_USD`; en als laatste `WRM_AI_ENABLED` = `1`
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
- Vluchtposities: [adsb.lol](https://adsb.lol) (ODbL), reserve [airplanes.live](https://airplanes.live) (niet-commercieel). Landsgrenzen voor de vluchtwacht: [Natural Earth](https://www.naturalearthdata.com) (publiek domein), in `scanner/flight_zones.json`.
- Locaties van nieuwsberichten zijn **geschat** uit de kop (land of stad). Alleen aardbevingen en NASA-meldingen hebben een gemeten locatie.
