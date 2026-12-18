# Globe Watch Now video-maker (TikTok en YouTube Shorts)

Maakt van elk AI-concept van de scanner automatisch een korte verticale video (1080x1920), **in het Engels**:

- **Engelse computerstem** (Piper, Britse stem `en_GB-cori-high`), draait op je eigen pc
- **Engelse tekst**: de lokale AI (Ollama, dezelfde als in `START_LOKAAL.bat`) vertaalt het Nederlandse concept
  naar het Engels, zonder feiten toe te voegen. Draait Ollama niet, dan maakt hij een Engelse tekst uit de bronkop.
- **Grote ondertitels** die meelopen met de stem
- **Kaart** die langzaam inzoomt op de plaats, met een rode stip en het land gemarkeerd (begin en einde)
- **Echte foto's en videoclips** in het midden van de video, van **Wikimedia Commons**, alleen met een licentie
  die commercieel gebruik toelaat: publiek domein (ook NASA, NOAA, USGS), CC0 of CC BY. In beeld staat
  **FILE PHOTO** / **FILE FOOTAGE** en de maker + licentie; de credits staan ook in de beschrijving.
  Geen geschikt beeld gevonden? Dan blijft het de kaart.
- **Status** bovenaan (confirmed, partly confirmed, sensitive) en de **bronnen** onderaan
- **Huisstijl Globe Watch Now**: Orbit-logo en naam bovenaan, mint/koraal-kleuren, en op het einde een
  eindkaart met logo, @globewatchnow en "World news as it happens"

Alles is gratis: geen account, geen sleutel, geen abonnement.

**Er wordt nooit iets geüpload.** Elke video wacht in `output\te_keuren` tot jij hem bekijkt.
Goedgekeurde video's upload je zelf; de titel, beschrijving en hashtags staan klaar om te kopiëren.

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

- **Archiefbeelden, geen beelden van dit nieuws.** Wikimedia heeft zelden beelden van iets dat vandaag gebeurde.
  Daarom zoekt de video-maker beelden van de **plaats** en het **soort gebeurtenis** (bv. "Malatya earthquake",
  daarna "Malatya Turkey") en zet hij er FILE PHOTO bij. Kijk in het keurscherm of de foto past.
- Echte nieuwsbeelden van persbureaus (Reuters, AP, ...) of van TikTok/YouTube/X mag je **niet** zomaar gebruiken.
  Die worden dus nooit opgehaald.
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

Per video: `video.mp4`, `voorbeeld.jpg` (miniatuur), `TE_POSTEN.txt` (titel, beschrijving, bronnen, controlelijst), `info.json`.

## Licenties

- Stem: [Piper](https://github.com/OHF-Voice/piper1-gpl) (GPL-3.0, wordt apart geïnstalleerd), stem `en_GB-cori` (LibriVox-opnames, publiek domein).
  Andere Engelse Piper-stemmen zoals `en_US-ryan` en `en_US-hfc_male` zijn **niet-commercieel** (CC BY-NC-SA) en dus niet gebruikt.
- Beelden: [Wikimedia Commons](https://commons.wikimedia.org), per bestand de licentie van de maker (credits in de video en de beschrijving).
- Kaart: [Natural Earth](https://www.naturalearthdata.com) 1:110m (publiek domein), in `assets/world_110m.json`.
- Logo: Orbit-logo van Globe Watch Now (`assets/logo_600.png`, gemaakt uit `branding/globe-watch-now/logo.svg`).
- Lettertype: [Inter](https://github.com/rsms/inter) (SIL Open Font License, zie `assets/fonts/OFL.txt`).
- ffmpeg via [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg).
