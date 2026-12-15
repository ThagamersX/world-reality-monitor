# WRM video-maker (TikTok en YouTube Shorts)

Maakt van elk AI-concept van de scanner automatisch een korte verticale video (1080x1920):

- **Vlaamse computerstem** (Piper, stem `nl_BE-nathalie-medium`), draait op je eigen pc
- **Grote ondertitels** die meelopen met de stem
- **Kaart** die langzaam inzoomt op de plaats, met een rode stip en het land gemarkeerd
- **Status** bovenaan (bevestigd, deels bevestigd, gevoelig) en de **bronnen** onderaan

Alles is gratis en lokaal: geen account, geen sleutel, geen abonnement.

**Er wordt nooit iets geüpload.** Elke video wacht in `output\te_keuren` tot jij hem bekijkt.
Goedgekeurde video's upload je zelf; de titel, beschrijving en hashtags staan klaar om te kopiëren.

## Eenmalig installeren

1. Zorg dat de scanner al eens gedraaid heeft (`START_LOKAAL.bat`).
2. Open de map `video` en dubbelklik **`INSTALLEER.bat`**. Dat duurt een paar minuten (ongeveer 200 MB).
3. Je ziet op het einde: `[OK] Stem en ffmpeg werken.`

## Elke keer

1. Dubbelklik **`MAAK_VIDEOS.bat`**. Die maakt video's van de nieuwste AI-concepten (standaard max. 3 per keer)
   en opent daarna het **keurscherm** in je browser (http://127.0.0.1:8090, alleen op jouw pc).
2. Bekijk elke video. Klik **Goedkeuren** of **Afkeuren**.
3. Bij **Goedgekeurd** staat de tekst om te posten met knoppen **Kopieer**. Klik **Open map** om de video te vinden,
   en upload `video.mp4` zelf naar TikTok en YouTube.
4. Wil je later nog eens kijken zonder nieuwe video's te maken? Dubbelklik **`KEUR_VIDEOS.bat`**.

## Goed om te weten

- Alleen concepten **met een AI-videoscript** worden een video. Die schrijft de AI van de scanner (Ollama) enkel
  voor nieuws dat ze als bevestigd beoordeelt. Wil je ook video's van concepten zonder AI, typ dan in deze map:
  `python maak_videos.py --ook-sjablonen` (die lezen wel de originele, vaak Engelse, kop voor).
- Een video wordt maar één keer gemaakt per gebeurtenis. Opnieuw maken: `python maak_videos.py --opnieuw`.
- **Niveau 3 (gevoelig)** krijgt een rode label in de video en een waarschuwing in het keurscherm.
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

Per video: `video.mp4`, `voorbeeld.jpg` (miniatuur), `TE_POSTEN.txt` (titel, beschrijving, bronnen, controlelijst), `info.json`.

## Licenties

- Stem: [Piper](https://github.com/OHF-Voice/piper1-gpl) (GPL-3.0, wordt apart geïnstalleerd), stem `nl_BE-nathalie` (dataset CC0).
- Kaart: [Natural Earth](https://www.naturalearthdata.com) 1:110m (publiek domein), in `assets/world_110m.json`.
- Lettertype: [Inter](https://github.com/rsms/inter) (SIL Open Font License, zie `assets/fonts/OFL.txt`).
- ffmpeg via [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg).
