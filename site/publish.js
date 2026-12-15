"use strict";
/* "Publiceren op nieuwssite" button on every event card of the (password) dashboard.
   Clicking it opens GitHub with a new article file in the folder artikels/, already filled in.
   Nothing is public until the founder reads it on GitHub and presses "Commit changes".
   The public news site (tools/build_news.py) only ever reads that folder. */
(() => {
const REPO = (() => {
  const host = location.hostname.match(/^([^.]+)\.github\.io$/);
  const seg = location.pathname.split("/").filter(Boolean)[0];
  return host && seg ? `${host[1]}/${seg}` : "thagamersx/world-reality-monitor";
})();
// The public site is in English.
const TOPIC = {conflict_security: "Conflict & Security", geopolitics: "Geopolitics", disasters: "Disasters",
  politics: "Politics", economy: "Economy", international_institutions: "International", humanitarian: "Humanitarian",
  general_news: "World"};
const COMMONS = "https://commons.wikimedia.org/w/api.php";
const FREE = /^(cc0|cc[ -]?zero|public domain|pd\b|pd-|cc[ -]by(-sa)?[ -]\d)/i;  // free licences, no NC/ND
const BOOST = 'boost-templates:"Featured_picture|400% Quality_image|300% Valued_image|200%"';  // best photos first
const SKIP = /\b(map|locator|logo|flag|coat of arms|emblem|seal|diagram|chart|icon|signature|earthquake|tsunami|disaster|damage|ruins|war|attack|fire|flood|victim|protest)\b/i;
const MAX_URL = 7000;  // longer GitHub links can fail: then the text goes via the clipboard only

let DATA = null;
document.addEventListener("wrm:data", ev => {
  DATA = ev.detail;
  if (DATA.mode === "public-safe") return;  // only the private dashboard may publish
  const evs = document.getElementById("evs");
  new MutationObserver(addButtons).observe(evs, {childList: true});
  addButtons();
  evs.addEventListener("click", onClick);
});

function addButtons() {
  for (const card of document.querySelectorAll("#evs article.ev:not([data-pub])")) {
    card.dataset.pub = "1";
    const e = DATA.events.find(x => x.id === card.id);
    if (!e) continue;
    const b = document.createElement("button");
    b.className = "pub";
    b.dataset.pub = e.id;
    b.textContent = e.level === 3 ? "⚠️ Sensitive: publish anyway…" : "✅ Publish to news site…";
    card.appendChild(b);
  }
}

const one = s => String(s ?? "").replace(/\s+/g, " ").trim();
const pad = n => String(n).padStart(2, "0");

function slug(s) {
  return one(s).toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60) || "artikel";
}

function uniqueSources(e) {
  const seen = new Set(), out = [];
  for (const l of [...e.leads].sort((a, b) => "ABCD".indexOf(a.reliability_tier || "C") - "ABCD".indexOf(b.reliability_tier || "C"))) {
    const name = one(l.publisher || l.source_name);
    if (!name || seen.has(name) || !/^https?:\/\//.test(l.url || "")) continue;
    seen.add(name); out.push(l);
  }
  return out.slice(0, 8);
}

// Small "How we verified" note at the bottom. The news site shows it folded, so the article
// itself reads as our own reporting. Primary sources (official data, statements) come first.
function verifiedNote(e, srcs, now) {
  const link = (name, url) => `[${one(name).replace(/[\[\]]/g, "")}](${url})`;
  const seen = new Set(), primary = [], checked = [];
  const add = (list, name, url) => {
    const key = one(name).toLowerCase();
    if (!key || seen.has(key) || !/^https?:\/\//.test(url || "")) return;
    seen.add(key); list.push(link(name, url));
  };
  for (const b of e.ai?.bronnen || []) {
    if (b.soort === "officieel") add(primary, b.naam, b.url);
    else if (["nieuwsredactie", "persbureau"].includes(b.soort)) add(checked, b.naam, b.url);
  }
  for (const l of srcs) {
    if (l.reliability_tier === "A") add(primary, l.publisher || l.source_name, l.url);
    else if (l.reliability_tier === "B") add(checked, l.publisher || l.source_name, l.url);
  }
  const day = `${MONTHS[now.getUTCMonth()]} ${now.getUTCDate()}, ${now.getUTCFullYear()}`;
  const out = ["## How we verified", "",
               `Written by Globe Watch Now in our own words. Checked on ${day} against primary sources and independent reporting.`, ""];
  if (primary.length) out.push(`- Primary sources: ${primary.slice(0, 5).join(", ")}`);
  if (checked.length) out.push(`- Checked against: ${checked.slice(0, 5).join(", ")}`);
  if (!primary.length && !checked.length) out.push(`- Early reports only: ${srcs.slice(0, 4).map(l => link(l.publisher || l.source_name, l.url)).join(", ") || "none"}. In doubt? Do not publish.`);
  return [...out, ""];
}
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

function articleMarkdown(e, media) {
  const now = new Date();
  const art = e.ai && e.ai.article;
  const srcs = uniqueSources(e);
  const head = [
    "---",
    `title: ${one(art?.titel || e.headline)}`,
    `date: ${now.getUTCFullYear()}-${pad(now.getUTCMonth() + 1)}-${pad(now.getUTCDate())} ${pad(now.getUTCHours())}:${pad(now.getUTCMinutes())}`,
    `category: ${TOPIC[e.topic] || "World"}`,
    e.loc?.label ? `location: ${one(e.loc.label)}` : null,
    `summary: ${one(art?.intro || "")}`,
    ...(media.image ? [`image: ${media.image.url}`, `image_credit: ${media.image.credit}`,
                       `image_link: ${media.image.link}`, `image_caption: ${media.image.caption}`] : ["image: ", "image_credit: "]),
    ...(media.video ? [`video: ${media.video.url}`, `video_credit: ${media.video.credit}`] : ["video: "]),
    "---", "",
  ].filter(x => x !== null);
  let body;
  if (art?.artikel) {
    body = [art.artikel.trim(), ""];
    if ((art.tegenstrijdig || []).length) body.push("## Where the accounts differ", "", ...art.tegenstrijdig.map(x => `- ${one(x)}`), "");
    if ((art.nog_niet_bekend || []).length) body.push("## What is not yet known", "", ...art.nog_niet_bekend.map(x => `- ${one(x)}`), "");
  } else {
    // Our own words only: the outlets' headlines stay in the dashboard, not in the article.
    body = ["Write two or three sentences here in your own words about what happened.", "",
            "## What we know", "", "- Write the confirmed facts here in your own words. Do not copy headlines.", "",
            "## What is not confirmed", "", "- Early claims, numbers that do not match, anything officials have not confirmed. Delete this section if there is nothing.", ""];
  }
  body.push(...verifiedNote(e, srcs, now));
  return {text: head.join("\n") + body.join("\n"),
          file: `${now.getUTCFullYear()}-${pad(now.getUTCMonth() + 1)}-${pad(now.getUTCDate())}-${slug(art?.titel || e.headline)}.md`};
}

async function onClick(ev) {
  const b = ev.target.closest("button.pub");
  if (!b) return;
  const e = DATA.events.find(x => x.id === b.dataset.pub);
  if (!e) return;
  // Open the tab now (a tab opened after waiting is blocked), fill in its address when the article is ready.
  const w = window.open("about:blank", "_blank");
  if (w) { w.opener = null; w.document.title = "Preparing article…"; }
  toast("Looking for a free-to-use photo and video…");
  const media = await findMedia(e).catch(() => ({}));
  const {text, file} = articleMarkdown(e, media);
  let copied = false;
  try { await navigator.clipboard.writeText(text); copied = true; } catch { /* not allowed: fine if the link carries the text */ }
  let url = `https://github.com/${REPO}/new/main/artikels?filename=${encodeURIComponent(file)}&value=${encodeURIComponent(text)}`;
  const tooLong = url.length > MAX_URL;
  if (tooLong) url = `https://github.com/${REPO}/new/main/artikels?filename=${encodeURIComponent(file)}`;
  if (w) w.location.href = url; else window.open(url, "_blank", "noopener");
  toast(tooLong && copied
    ? "GitHub is open. The article is long: click in the empty text box and paste (Ctrl+V). Read it through and click the green “Commit changes” button."
    : `GitHub is open with the article${media.image ? " and a photo" : ""}${media.video ? " and a video" : ""}. Check that the photo fits, read it through and click the green “Commit changes” button. It will be on the news site within about 5 minutes.`);
}

/* ---------- free photos and video from Wikimedia Commons ---------- */
function placeTerms(e) {
  const label = one(e.loc?.label || "");
  const terms = [];
  const after = label.match(/\bof (.+)$/i);           // "80 km E of Hachinohe, Japan" -> "Hachinohe, Japan"
  for (const t of [after ? after[1] : label, ...label.split(",").slice(1)]) {
    const c = one(t.split(",")[0]);
    if (c && !/^\d/.test(c) && !terms.includes(c)) terms.push(c);
  }
  return terms.slice(0, 2);
}
const stripTags = h => { const d = document.createElement("div"); d.innerHTML = h || ""; return one(d.textContent); };
const uploadUrl = u => String(u || "").split("?")[0].replace(/^https:\/\/thumb\.wikimedia\.org\//, "https://upload.wikimedia.org/");

async function commons(search, kind) {
  const q = new URLSearchParams({action: "query", format: "json", origin: "*", generator: "search", gsrnamespace: "6",
    gsrlimit: "12", gsrsearch: `${search} filetype:${kind} ${BOOST}`, prop: "imageinfo",
    iiprop: "url|extmetadata|size|mime", iiurlwidth: "1280"});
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

async function findMedia(e) {
  const out = {};
  for (const t of placeTerms(e)) {
    // Photos of the place itself (skyline, landmarks), never photos of an earlier, different event.
    for (const qy of [`"${t}" skyline OR cityscape OR panorama OR aerial OR landscape`, `"${t}"`]) {
      if (!out.image && (out.image = await commons(qy, "bitmap"))) out.image.caption = `File photo: ${t}`;
    }
    if (!out.video && (out.video = await commons(`"${t}"`, "video"))) out.video.credit = `File footage: ${t}. ${out.video.credit}`;
    if (out.image && out.video) break;
  }
  return out;
}

function toast(msg) {
  let t = document.getElementById("pubtoast");
  if (!t) {
    t = document.createElement("div");
    t.id = "pubtoast";
    t.setAttribute("role", "status");
    document.body.appendChild(t);
  }
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(t._h);
  t._h = setTimeout(() => { t.hidden = true; }, 12000);
}
})();
