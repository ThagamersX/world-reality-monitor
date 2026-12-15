# World Reality Monitor

Een nieuwsscanner die **elk uur vanzelf draait** op GitHub (gratis) en een dashboard met een interactieve wereldkaart bijwerkt.

- **Scanner** (`scanner/`): WRM 0.3. Leest 17 gratis bronnen, groepeert koppen tot gebeurtenissen en geeft elke gebeurtenis een score voor het aantal onafhankelijke bronnen. Publiceert nooit iets.
- **Dashboard** (`site/`): donkere kaart (wereldbol of plat) waarop je kunt inzoomen tot straatniveau. Vanaf zoom 11 zie je de grenzen van gemeenten, steden en dorpen; vanaf zoom 13 ook deelgemeenten en wijken.
- **Automatisch** (`.github/workflows/scan.yml`): elk uur scannen, dashboard bouwen en online zetten via GitHub Pages.

## Video's voor TikTok en YouTube Shorts

`video/` maakt van elk AI-concept een korte verticale video in het **Engels**: computerstem, ondertitels, kaart en echte archieffoto's of clips met een vrije licentie (Wikimedia Commons, met bronvermelding). Gratis en lokaal op je pc. Er wordt niets geüpload: jij keurt elke video goed in een keurscherm en uploadt zelf. Zie `video/LEESMIJ.md`.

## Wachtwoord

Het dashboard is versleuteld met het wachtwoord in de GitHub-instelling **Settings > Secrets and variables > Actions > `WRM_SITE_PASSWORD`**.
Zonder dat wachtwoord ziet een bezoeker niets. De code in deze repository is wel openbaar (er staan geen wachtwoorden in).

Wachtwoord veranderen: pas het secret aan en start daarna **Actions > Scan en dashboard > Run workflow**.

Als het secret ontbreekt, wordt de site **niet** bijgewerkt (veiligheid). Een openbare versie zonder wachtwoord kan alleen bewust, met `WRM_PUBLIC_SAFE=1`: dan toont ze enkel gebeurtenissen met een officiële bron of 2+ onafhankelijke bronnen, zonder gevoelige of betwiste onderwerpen.

## Optioneel: Bluesky zoeken

Voeg de secrets `BSKY_HANDLE` en `BSKY_APP_PASSWORD` (een app-wachtwoord, niet je gewone wachtwoord) toe. Zonder die twee slaat de scanner alleen die ene bron over.

## Lokaal draaien (Windows)

Zie `scanner/LEESMIJ.md`.

## Bronnen en licenties

- Kaart: [OpenFreeMap](https://openfreemap.org) (gratis, geen sleutel), © [OpenMapTiles](https://openmaptiles.org), data © [OpenStreetMap](https://www.openstreetmap.org/copyright)-bijdragers.
- Kaartsoftware: [MapLibre GL JS](https://maplibre.org) 5.24.2 (BSD-3), meegeleverd in `site/vendor/`.
- Landenlijst voor geschatte locaties: [mledoze/countries](https://github.com/mledoze/countries) (ODbL), in `tools/gazetteer.json`.
- Locaties van nieuwsberichten zijn **geschat** uit de kop (land of stad). Alleen aardbevingen en NASA-meldingen hebben een gemeten locatie.
