# World Reality Monitor 0.3

Versie 0.3 doet vier dingen, elke keer dat je hem start:

1. **Zoeken.** Hij leest 17 gratis bronnen: nieuwssites (BBC, Al Jazeera, DW, France 24), Google Nieuws, officiële data (USGS, EMSC, GDACS, NASA, tsunami-waarschuwingen, VN), Bluesky, Telegram en Mastodon.
2. **Groeperen.** Koppen over hetzelfde voorval worden één "gebeurtenis". Aardbevingen worden gekoppeld op plaats, tijd en kracht.
3. **Score geven.** Elke gebeurtenis krijgt een score van 0 tot 100: hoeveel **onafhankelijke** bronnen melden dit, en hoe betrouwbaar zijn ze? Dat is geen waarheidsscore. Tien sites die hetzelfde persbericht overnemen, blijven één bron.
4. **Concepten maken.** Voor gebeurtenissen met minstens 2 onafhankelijke bronnen maakt hij een conceptartikel en een videoscript (TikTok/Shorts) van 30 à 45 seconden.

**Hij publiceert nooit iets.** Alles komt in een controlewachtrij die jij nakijkt.

## Gratis op je pc met lokale AI

Zie **README.md** in de hoofdmap, deel "Gratis op je eigen pc". Kort: installeer Ollama, download een model en dubbelklik op `START_LOKAAL.bat` in de hoofdmap.

## Starten (Windows)

1. Pak de ZIP uit in `C:\WRM\world_reality_monitor_v0_3`.
2. Dubbelklik op **`start_eenmalig.bat`** voor één ronde, of op **`start_elke_10_min.bat`** om hem te laten doorlopen (stoppen: venster sluiten of Ctrl+C).
3. Open `output\LAATSTE_controlewachtrij.md` (bijvoorbeeld in Kladblok of VS Code).
4. Concepten staan in `output\drafts\`.

Of in PowerShell: `cd C:\WRM\world_reality_monitor_v0_3` en dan `python main.py` (of `python main.py --loop 10`).

## Wat je in de controlewachtrij ziet

- **Deel 1, te controleren:** gebeurtenissen met 2 of meer bronnen of een officiële bron, de sterkste bovenaan. 🆕 = nieuw sinds de vorige ronde.
- **Deel 2, vroege signalen:** iets wat maar één bron meldt. Hier zit vaak het snelste nieuws, maar ook de meeste fouten. Volgen, niet publiceren.
- Per gebeurtenis: status, score, welke bron het **eerst** had (en hoeveel minuten vóór de rest), en of het **gevoelig** is (niveau 3 = altijd jouw goedkeuring).

### De statussen

| Status | Betekenis |
|---|---|
| BEVESTIGD (officieel + onafhankelijk) | Officiële bron én een tweede onafhankelijke bron |
| OFFICIËLE BRON | Alleen een officiële bron (bv. USGS). Kan automatisch en voorlopig zijn |
| MEERDERE ONAFHANKELIJKE BRONNEN | Minstens 2 gevestigde redacties |
| DEELS BEVESTIGD | 2+ bronnen, maar zwakke (onbekende sites, sociale media) |
| ONBEVESTIGD (1 bron) / SOCIAAL-MEDIASIGNAAL | Nog niet bevestigd |
| BETWIST | Woorden als "ontkent", "fake", "misleading" duiken op. Extra voorzichtig |

### Betrouwbaarheid van bronnen (in `sources.json`)

A = officiële of primaire data · B = gevestigde nieuwsredactie · C = onbekend · D = sociale media of partijdig.
Artikels via Google Nieuws of GDELT van een bekende redactie (lijst `known_newsrooms`) tellen als B.

## Bluesky zoeken (optioneel, gratis)

Zoeken over heel Bluesky werkt alleen met een (gratis) account. Zonder account slaat hij die bron over; de nieuwsaccounts op Bluesky werken wel zonder.

1. Maak een Bluesky-account, ga naar **Instellingen > Privacy en beveiliging > App-wachtwoorden** en maak een app-wachtwoord (gebruik **niet** je gewone wachtwoord).
2. In PowerShell (één keer):
   `setx BSKY_HANDLE "jouwnaam.bsky.social"`
   `setx BSKY_APP_PASSWORD "xxxx-xxxx-xxxx-xxxx"`
3. Sluit PowerShell en open opnieuw.

## Bronnen aan- of uitzetten

Open `sources.json` in Kladblok en zet `"enabled": true` op `false`. Telegram-kanalen en Bluesky-accounts voeg je toe in de lijst `channels` of `accounts`.

## Niet in deze versie

- **X/Twitter:** kost geld (betalen per gelezen bericht). Pas na jouw akkoord.
- **Reddit:** Reddit heeft zijn openbare RSS-feeds op 13 november 2026 stopgezet en sluit de openbare API in maart 2027. Niet meer bruikbaar zonder betaald contract.
- **AI-verificatie en AI-schrijver:** zit erin (`wrm_ai.py`), maar staat uit tot je het aanzet. Lokaal aanzetten: `pip install anthropic`, en zet `ANTHROPIC_API_KEY`, `WRM_AI_PLAN` en `WRM_AI_ENABLED=1` met `setx`. Uitleg en kosten: README.md in de hoofdmap.
- **Automatisch publiceren:** bewust niet. Eerst moet de pijplijn een paar weken bewijzen dat hij klopt.

## Bekende beperkingen

- Groeperen gebeurt op woorden in koppen. Koppen in verschillende talen (bv. Russische Telegram-berichten) worden niet aan Engelse koppen gekoppeld.
- Groeperen is bewust voorzichtig: liever twee aparte gebeurtenissen dan twee verschillende voorvallen samenvoegen.
- Veel sites nemen dezelfde tekst van Reuters of AP over. Dat herkent hij nog niet, dus de score kan te hoog uitvallen.
- Bluesky-handles en Telegram-kanalen moeten bij de eerste echte run bevestigd worden (een fout geeft gewoon 0 berichten).
- Voorwaarden van bronnen zijn nog niet allemaal nagekeken. Gebruik alles voorlopig alleen intern (kop + link).
