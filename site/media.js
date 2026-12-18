"use strict";
/* Free photos and video from Wikimedia Commons, shared by the dashboard cards (app.js)
   and the publish button (publish.js). Only free licences (CC0, public domain, CC BY, CC BY-SA),
   always with maker and licence. These are photos of the PLACE, never of this event:
   they are always labelled "File photo" so nobody mistakes them for the event itself. */
(() => {
const COMMONS = "https://commons.wikimedia.org/w/api.php";
const FREE = /^(cc0|cc[ -]?zero|public domain|pd\b|pd-|cc[ -]by(-sa)?[ -]\d)/i;  // free licences, no NC/ND
const BOOST = 'boost-templates:"Featured_picture|400% Quality_image|300% Valued_image|200%"';  // best photos first
// No maps or logos, and no photos of earlier disasters or attacks that could be taken for this event.
const SKIP = /\b(map|locator|logo|flag|coat of arms|emblem|seal|diagram|chart|icon|signature|earthquake|tsunami|disaster|damage|ruins|war|attack|fire|flood|victim|protest)\b/i;

const one = s => String(s ?? "").replace(/\s+/g, " ").trim();
const stripTags = h => { const d = document.createElement("div"); d.innerHTML = h || ""; return one(d.textContent); };
const uploadUrl = u => String(u || "").split("?")[0].replace(/^https:\/\/thumb\.wikimedia\.org\//, "https://upload.wikimedia.org/");

function placeTerms(e) {
  const label = one(e.loc?.label || "");
  const terms = [];
  const after = label.match(/\bof (.+)$/i);           // "80 km E of Hachinohe, Japan" -> "Hachinohe, Japan"
  for (const t of [after ? after[1] : label, ...label.split(",").slice(1)]) {
    const c = one(t.split(",")[0]);
    if (c && !/^[-+]?\d/.test(c) && !terms.includes(c)) terms.push(c);
  }
  return terms.slice(0, 2);
}

// Wikimedia only serves thumbnails in standard widths (250, 330, 500, 960, 1280, ...).
async function commons(search, kind, width = 1280) {
  const q = new URLSearchParams({action: "query", format: "json", origin: "*", generator: "search", gsrnamespace: "6",
    gsrlimit: "12", gsrsearch: `${search} filetype:${kind} ${BOOST}`, prop: "imageinfo",
    iiprop: "url|extmetadata|size|mime", iiurlwidth: String(width)});
  const r = await fetch(`${COMMONS}?${q}`);
  if (!r.ok) return null;
  const pages = Object.values((await r.json()).query?.pages || {}).sort((a, b) => a.index - b.index);
  for (const p of pages) {
    const ii = p.imageinfo?.[0], m = ii?.extmetadata || {};
    const lic = one(m.LicenseShortName?.value);
    if (!ii || !FREE.test(lic) || SKIP.test(p.title)) continue;
    if (kind === "bitmap" && (ii.width < 900 || ii.width < ii.height)) continue;  // big enough and landscape
    const artist = stripTags(m.Artist?.value) || "unknown";
    return {url: kind === "bitmap" ? uploadUrl(ii.thumburl || ii.url) : ii.url, link: ii.descriptionurl,
            license: lic, artist, credit: `${kind === "bitmap" ? "Photo" : "Video"}: ${artist.slice(0, 80)}, ${lic}, via Wikimedia Commons`};
  }
  return null;
}

const placeQueries = t => [`"${t}" skyline OR cityscape OR panorama OR aerial OR landscape`, `"${t}"`];

/* Photo (and video) of the place, for a news article. */
async function findMedia(e) {
  const out = {};
  for (const t of placeTerms(e)) {
    // Photos of the place itself (skyline, landmarks), never photos of an earlier, different event.
    for (const qy of placeQueries(t)) {
      if (!out.image && (out.image = await commons(qy, "bitmap"))) out.image.caption = `File photo: ${t}`;
    }
    if (!out.video && (out.video = await commons(`"${t}"`, "video"))) out.video.credit = `File footage: ${t}. ${out.video.credit}`;
    if (out.image && out.video) break;
  }
  return out;
}

/* Smaller photo of the place for a dashboard card. Remembered per place for a week. */
const KEY = "wrm_place_photos_v1", WEEK = 7 * 864e5;
let mem;
try { mem = JSON.parse(localStorage.getItem(KEY) || "{}"); } catch { mem = {}; }
const pending = {};
function placePhoto(e) {
  const terms = placeTerms(e);
  if (!terms.length) return Promise.resolve(null);
  const k = terms.join("|").toLowerCase();
  const hit = mem[k];
  if (hit && Date.now() - hit.at < WEEK) return Promise.resolve(hit.photo);
  return pending[k] ||= (async () => {
    let photo = null;
    for (const t of terms) {
      for (const qy of placeQueries(t)) {
        photo = await commons(qy, "bitmap", 960).catch(() => null);
        if (photo) { photo.place = t; break; }
      }
      if (photo) break;
    }
    mem[k] = {at: Date.now(), photo};
    try { localStorage.setItem(KEY, JSON.stringify(mem)); } catch { /* storage full: fine */ }
    return photo;
  })();
}

window.WRMMedia = {placeTerms, commons, findMedia, placePhoto};
})();
