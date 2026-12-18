# Artikels voor de nieuwssite

Alles wat in deze map staat, verschijnt op de **openbare nieuwssite**:
https://thagamersx.github.io/world-reality-monitor/news/

De site is in het **Engels**: schrijf artikels dus ook in het Engels.

Niets anders komt daar terecht. De meldingen van de scanner blijven in het dashboard achter het wachtwoord.

## Een artikel goedkeuren (± 2 minuten)

1. Open het dashboard: https://thagamersx.github.io/world-reality-monitor/
2. Zoek de gebeurtenis en klik op **Write article for the news site**
3. GitHub opent met het artikel al ingevuld, meestal met een vrij bruikbare foto (en soms een video) van Wikimedia Commons. Lees het na en verbeter waar nodig.
   - Staat er nog *"Write the story here…"* of *"Then the details…"*? Vervang die zinnen door je eigen tekst. Anders wordt het artikel niet gepubliceerd.
   - Vul bij `summary:` één korte zin in. Die zie je onder de titel en in Google.
   - **Foto:** open de link bij `image_link:` om te zien of de foto past. Past hij niet? Maak de regels `image:` en `image_credit:` leeg, of zoek zelf een andere (zie hieronder).
   - **Video:** wil je een YouTube-video tonen? Zet de link achter `video:`, bv. `video: https://www.youtube.com/watch?v=...`.
4. Klik rechtsboven op de groene knop **Commit changes…** en daarna nog eens op **Commit changes**.
5. Na ongeveer 5 minuten staat het artikel online.

Is het tekstvak op GitHub leeg? Dan was het artikel te lang voor de link. Klik in het tekstvak en plak met **Ctrl+V**.

## Een artikel aanpassen of offline halen

- **Aanpassen:** klik hierboven op het bestand, dan op het potloodje (Edit), pas aan en klik op **Commit changes**.
- **Offline halen:** klik op het bestand, dan op de drie puntjes **…** rechtsboven en kies **Delete file**. Bevestig met **Commit changes**.

## Foto's en video's die we mogen gebruiken

- **Foto's:** zoek op https://commons.wikimedia.org (alles daar heeft een vrije licentie). Open de foto, klik op **Use this file / Dit bestand gebruiken** en neem de link en de naam van de maker over:
  - `image:` de link naar de foto (begint met `https://upload.wikimedia.org/`)
  - `image_credit:` bv. `Photo: Jan Peeters, CC BY-SA 4.0, via Wikimedia Commons` (verplicht, anders wordt de foto niet getoond)
  - `image_link:` de pagina van de foto op Commons
  - `image_caption:` bv. `File photo: Hachinohe harbour` (een archieffoto altijd zo noemen)
- **Video's:** een YouTube-link mag je insluiten (YouTube laat dat toe als de maker het niet uitzette). Video's van nieuwszenders zelf downloaden en opnieuw uploaden mag **niet**. Video's van Wikimedia Commons mogen wel (link eindigt op `.webm` of `.mp4`).
- Nooit foto's van Google Afbeeldingen, nieuwssites of sociale media overnemen: daar heb je geen toestemming voor.

## Zelf een artikel schrijven

Klik bovenaan deze map op **Add file > Create new file**. Geef het een naam zoals `2026-12-15-mijn-titel.md` en begin zo:

```
---
title: The title of the article
date: 2026-12-15 14:30
category: Geopolitics
summary: One sentence that says what it is about.
location: Brussels
author:
image:
image_credit:
video:
---
The text goes here, in your own words. An empty line starts a new paragraph.

## Sources

- Official: [Ministry of ...](https://www.example.com)
- Also reported by: [Newsroom](https://www.example.com)
```

Bij `author:` mag je je naam zetten. Leeg laten geeft "By Globe Watch Now staff".

Het laatste stuk **Sources** staat op de site ingeklapt onderaan het artikel. Zo leest het artikel als ons eigen verhaal, en kan wie wil toch nagaan waarop het steunt.

## Zo leest het als door een mens geschreven

- Eerste zin: wie, wat, waar, wanneer. Daarna de details. Korte alinea's.
- Schrijf "said", niet "stated", "noted" of "highlighted".
- Niet gebruiken: emoji's, gedachtestreepjes (—), vetgedrukte woorden in de tekst, opsommingen en tussentitels in een kort stuk.
- Typische AI-woorden schrappen: *amid, underscores, a stark reminder, pivotal, crucial, landscape, navigate, moreover, furthermore, in the wake of, remains to be seen*. De site waarschuwt bij het bouwen als ze er nog in staan.
- Niet eindigen met een samenvatting of een "les". Eindig met het laatste feit of wat er nu gebeurt.
- Titel in gewone zinsletters (alleen de eerste letter en namen met hoofdletter), zonder dubbelpunt.

## Controle vóór je publiceert

- **Eigen woorden.** Geen zinnen of koppen van andere sites overnemen. Schrijf niet *"volgens Reuters"*, maar wie het echt zegt: *"de politie zegt …"*, *"het ministerie meldt …"*.
- Minstens twee bronnen die elkaar niet kopiëren, of één officiële bron (cijfers, verklaringen, gerechtsstukken, beelden die je kan plaatsen en dateren).
- Feiten en claims apart: wat één partij zegt, schrijf je als *"X zegt …"*.
- **Vroege berichten** die nog niet bevestigd zijn, noem je zo: *"early reports, not confirmed"*.
- **Daders:** geen afkomst, overtuiging of motief van een dader of verdachte vermelden zolang politie, parket of rechter dat niet bevestigd hebben, ook al zeggen andere media het wel.
- **Cijfers die niet kloppen:** zegt een overheid bv. dat iedereen teruggestuurd is, maar tonen beelden of hulporganisaties iets anders? Zet beide naast elkaar onder *"Where the accounts differ"* en zeg dat ze niet overeenkomen.
- Dezelfde strengheid voor elke overheid, partij, redactie en account.
- Geen namen of beelden van slachtoffers, geen militaire posities.
