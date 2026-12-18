# Globe Watch Now video-maker (TikTok en YouTube Shorts)

Maakt van elk AI-concept van de scanner automatisch een korte verticale video (1080x1920), **in het Engels**,
in een rustige stijl zoals een nieuwsredactie die zelf monteert:

- **Beelden uit de bronnen zelf eerst**: de **video's en foto's uit de Telegram- en Bluesky-berichten** die de
  scanner vond (bv. beelden van een aanval die online rondgaan) en de **foto van het nieuwsartikel**. Elk fragment
  krijgt in beeld een duidelijke bronvermelding, bv. `Video: @kyivindependent_official / Telegram`, en
  `· unverified` als het kanaal geen betrouwbare bron is. Van een video wordt maximaal 15 seconden gebruikt,
  zonder het originele geluid.
- **Daarna andere echte beelden**, schermvullend, met een trage zoom en korte overgangen:
  - van **de gebeurtenis zelf**: bij aardbevingen de **USGS ShakeMap**; bij branden, stormen, overstromingen,
    vulkanen de **satellietfoto van die plek op die dag** (NASA); foto's van **Amerikaanse overheidsbronnen**
    (publiek domein); en foto's die **na het begin van de gebeurtenis** op **Wikimedia Commons** gezet zijn
    met een vrije licentie;
  - daarna **archieffoto's** van de plaats (Wikimedia Commons), met "File photo" in de bronvermelding.
- **Een kleine kaart** met de plaats op het eerste beeld (of de kaart schermvullend als er geen beeld is).
- **De kop** met een klein label erboven (bv. EARTHQUAKE · TURKEY), daarna **ondertitels per zin** in een rustig kader.
- **Klein logo** linksboven, de **fotocredit** eronder, de **bronnen** bij de laatste zin, een korte **eindkaart**.
- **Stem**: je **eigen stem** (inspreken in het keurscherm, klinkt het meest menselijk) of een **natuurlijke
  computerstem** (Kokoro). Het geluid wordt automatisch op het juiste volume voor TikTok en YouTube gezet.
- Optioneel **stille achtergrondmuziek** (zie de map `muziek`).
- **Geen** emoji, geen "BREAKING", geen schreeuwerige labels, geen woord-voor-woord-ondertitels: dat zijn de dingen
  die een video naar "AI" doen ruiken. Een label verschijnt alleen als het nieuws nog niet bevestigd is
  (UNCONFIRMED, DEVELOPING of DISPUTED).

**Let op, auteursrecht.** Een bronvermelding is geen toestemming. Beelden uit de bronnen gebruiken steunt op de
uitzondering voor nieuwsverslaggeving en citaten. De maker kan toch een claim indienen of de video laten
blokkeren; persbureaus zoals Getty, AP, Reuters en AFP doen dat het vaakst. Je kiest dit zelf (keuze van 18 dec
2026). Uitzetten kan in `VIDEOS_AUTOMATISCH.bat`: `set WRM_BRONBEELDEN=0` (alle bronbeelden uit) of
`set WRM_NIEUWSFOTOS=0` (alleen de foto's van nieuwssites uit, die het vaakst geclaimd worden).
Het keurscherm waarschuwt bij elke video met bronbeelden: kijk of het beeld echt bij dit nieuws hoort en
geen doden of gewonden toont (TikTok en YouTube verwijderen zulke video's).

Alles is gratis: geen account, geen sleutel, geen abonnement. **Er wordt nooit iets geüpload.**

## Zelf inspreken (aanrader)

Klik in het keurscherm bij een video op **Zelf inspreken**. Je ziet de zinnen. Klik **Start opname**, lees ze
rustig voor met een kleine pauze na elke zin, klik **Stop**, luister, en klik **Gebruik deze opname**.
Na ongeveer een minuut staat de video er opnieuw, met jouw stem en de ondertitels op jouw tempo.
Tip: een headset of oortjes met microfoon in een stille kamer klinkt het best.

## Beelden van X en zelf een link toevoegen

- Noemt een bron een post op X (Twitter), dan haalt de video-maker die video of foto op via FxTwitter
  (gratis, geen X-account nodig). Bovenaan in beeld staat dan `Video: @naam / X`, en de eerste seconden
  verschijnt een kaartje met de post (naam, @naam en de eerste woorden), zoals nieuwskanalen dat doen.
- Zelf iets gevonden? Klik in het keurscherm op **Beeld toevoegen**, plak de link van de post op X,
  Telegram of Bluesky en klik op de knop. Het beeld komt vooraan en de video wordt opnieuw gemaakt
  (je stem blijft dezelfde).
- Video's op X worden vaak hergebruikt van oudere gebeurtenissen. Kijk altijd of het beeld echt bij dit nieuws hoort.

## Analyse (gemarkeerd)

Na de feiten zegt de stem 1 of 2 zinnen eigen analyse: wat dit zou kunnen betekenen. De stem begint met
"Our analysis, not confirmed" en in beeld staat een geel label **ANALYSIS · NOT CONFIRMED**. De AI op je
eigen pc schrijft ze; zinnen zonder "could/may/might/if" en zinnen over doden, schuld of complotten worden
automatisch weggegooid. Wil je geen analyse? Zet `set WRM_ANALYSE=0` in VIDEOS_AUTOMATISCH.bat.

## Eenmalig installeren

1. Zorg dat de scanner al eens gedraaid heeft (`START_LOKAAL.bat`).
2. Open de map `video` en dubbelklik **`INSTALLEER.bat`**. Dat duurt een paar minuten (ongeveer 200 MB).
3. Je ziet op het einde: `[OK] Stem en ffmpeg werken.`

## Automatisch (aanrader)

1. Start zoals altijd **`START_LOKAAL.bat`** (die maakt de AI-concepten).
2. Dubbelklik daarnaast **`video\VIDEOS_AUTOMATISCH.bat`**. Die kijkt elke 10 minuten of er nieuwe concepten zijn
   en maakt er video's van (max. 3 per keer). Het keurscherm staat open op http://127.0.0.1:8090.
3. Kijk af en toe in het keurscherm en keur goed of af. Laat beide vensters open.

## Met de hand

1. Dubbelklik **`MAAK_VIDEOS.bat`**. Die maakt video's van de nieuwste AI-concepten (standaard max. 3 per keer)
   en opent daarna het **keurscherm** in je browser (http://127.0.0.1:8090, alleen op jouw pc).
2. Bekijk elke video. Klik **Goedkeuren** of **Afkeuren**.
3. Bij **Goedgekeurd** staat de tekst om te posten met knoppen **Kopieer**. Klik **Open map** om de video te vinden,
   en upload `video.mp4` zelf naar TikTok en YouTube.
4. Wil je later nog eens kijken zonder nieuwe video's te maken? Dubbelklik **`KEUR_VIDEOS.bat`**.

## Goed om te weten

- In het keurscherm zie je per beeld of het **van de gebeurtenis** is of **archief**. Kijk of het past.
- Foto's met naamsvermelding-gelijk-delen (CC BY-SA) worden standaard overgeslagen. Wil je die toch:
  `python maak_videos.py --ook-cc-by-sa`. Alleen de kaart: `python maak_videos.py --geen-beelden`.

- Alleen concepten **met een AI-videoscript** worden een video. Die schrijft de AI van de scanner (Ollama) enkel
  voor nieuws dat ze als bevestigd beoordeelt. Wil je ook video's van concepten zonder AI, typ dan in deze map:
  `python maak_videos.py --ook-sjablonen` (die lezen de originele kop van de bron voor).
- Een video wordt maar één keer gemaakt per gebeurtenis. Opnieuw maken: `python maak_videos.py --opnieuw`.
- **Niveau 3 (gevoelig)** krijgt een rood label SENSITIVE in de video en een waarschuwing in het keurscherm.
- Een video van 30 seconden maken duurt ongeveer een halve minuut tot een minuut.
- Bij het uploaden: zet het label voor **AI-/synthetische inhoud** aan (de stem is een computerstem).
  Dat staat ook in de controlelijst in `TE_POSTEN.txt`.
- Werkt alles zonder stem? Test met `python maak_videos.py --test` (maakt stille video's).
- Testen voor ontwikkelaars: `python tests\video_test.py`.

## Mappen

| Map | Wat |
|---|---|
| `output\te_keuren` | nieuwe video's, wachten op jou |
| `output\goedgekeurd` | klaar om zelf te uploaden |
| `output\afgekeurd` | niet gebruiken (kan terug) |
| `stemmen` | de gedownloade stem |
| `cache` | gedownloade foto's en clips (mag je wissen) |
| `muziek` | optioneel: je eigen rechtenvrije achtergrondmuziek |

Per video: `video.mp4`, `voorbeeld.jpg` (miniatuur), `TE_POSTEN.txt` (titel, beschrijving, bronnen, controlelijst), `info.json`.

## Licenties

- Stem: [Kokoro](https://github.com/thewh1teagle/kokoro-onnx) (model Kokoro-82M, Apache-2.0), standaardstem `af_heart`.
  Andere stem: zet bv. `set WRM_VOICE=am_michael` (man, Amerikaans) of `bm_george` (man, Brits) in `VIDEOS_AUTOMATISCH.bat`.
- Reservestem: [Piper](https://github.com/OHF-Voice/piper1-gpl) (GPL-3.0, wordt apart geïnstalleerd), stem `en_GB-cori` (LibriVox-opnames, publiek domein).
  Andere Engelse Piper-stemmen zoals `en_US-ryan` en `en_US-hfc_male` zijn **niet-commercieel** (CC BY-NC-SA) en dus niet gebruikt.
- Satellietbeelden: [NASA GIBS / Worldview](https://worldview.earthdata.nasa.gov) (publiek domein).
- ShakeMaps: [USGS](https://earthquake.usgs.gov) (publiek domein).
- Beelden: [Wikimedia Commons](https://commons.wikimedia.org), per bestand de licentie van de maker (credits in de video en de beschrijving).
- Kaart: [Natural Earth](https://www.naturalearthdata.com) 1:110m (publiek domein), in `assets/world_110m.json`.
- Logo: Orbit-logo van Globe Watch Now (`assets/logo_600.png`, gemaakt uit `branding/globe-watch-now/logo.svg`).
- Lettertype: [Inter](https://github.com/rsms/inter) (SIL Open Font License, zie `assets/fonts/OFL.txt`).
- ffmpeg via [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg).
