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
const TOPIC = {conflict_security: "Conflict en veiligheid", geopolitics: "Geopolitiek", disasters: "Rampen",
  politics: "Politiek", economy: "Economie", international_institutions: "Internationale instellingen",
  humanitarian: "Humanitair", general_news: "Wereld"};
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
    b.textContent = e.level === 3 ? "⚠️ Gevoelig: toch publiceren…" : "✅ Publiceren op nieuwssite…";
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

function articleMarkdown(e) {
  const now = new Date();
  const art = e.ai && e.ai.article;
  const srcs = uniqueSources(e);
  const strong = srcs.filter(l => ["A", "B"].includes(l.reliability_tier));
  const head = [
    "---",
    `titel: ${one(art?.titel || e.headline)}`,
    `datum: ${now.getUTCFullYear()}-${pad(now.getUTCMonth() + 1)}-${pad(now.getUTCDate())} ${pad(now.getUTCHours())}:${pad(now.getUTCMinutes())}`,
    `categorie: ${TOPIC[e.topic] || "Wereld"}`,
    e.loc?.label ? `locatie: ${one(e.loc.label)}` : null,
    `samenvatting: ${one(art?.intro || "")}`,
    "---", "",
  ].filter(x => x !== null);
  let body;
  if (art?.artikel) {
    body = [art.artikel.trim(), ""];
    if ((art.nog_niet_bekend || []).length) body.push("## Wat nog niet bekend is", "", ...art.nog_niet_bekend.map(x => `- ${one(x)}`), "");
  } else {
    body = ["Schrijf hier in je eigen woorden wat er gebeurd is (twee of drie zinnen).", "", "## Wat we weten", ""];
    body.push(...(strong.length ? strong.map(l => `- ${one(l.publisher)} meldt: "${one(l.title)}"`)
                                : ["- Nog geen officiële bron of grote redactie. Twijfel? Niet publiceren."]), "");
  }
  // Public sources list: official sources and newsrooms only (no unverified social posts).
  body.push("## Bronnen", "", ...(strong.length ? strong : srcs).map(l => `- [${one(l.publisher || l.source_name)}: ${one(l.title).replace(/[\[\]]/g, "")}](${l.url})`), "");
  return {text: head.join("\n") + body.join("\n"),
          file: `${now.getUTCFullYear()}-${pad(now.getUTCMonth() + 1)}-${pad(now.getUTCDate())}-${slug(art?.titel || e.headline)}.md`};
}

async function onClick(ev) {
  const b = ev.target.closest("button.pub");
  if (!b) return;
  const e = DATA.events.find(x => x.id === b.dataset.pub);
  if (!e) return;
  const {text, file} = articleMarkdown(e);
  let copied = false;
  try { await navigator.clipboard.writeText(text); copied = true; } catch { /* not allowed: fine if the link carries the text */ }
  let url = `https://github.com/${REPO}/new/main/artikels?filename=${encodeURIComponent(file)}&value=${encodeURIComponent(text)}`;
  const tooLong = url.length > MAX_URL;
  if (tooLong) url = `https://github.com/${REPO}/new/main/artikels?filename=${encodeURIComponent(file)}`;
  window.open(url, "_blank", "noopener");
  toast(tooLong && copied
    ? "GitHub is open. Het artikel is lang: klik in het lege tekstvak en plak (Ctrl+V). Lees na en klik op de groene knop “Commit changes”."
    : "GitHub is open met het artikel. Lees na, pas aan waar nodig en klik op de groene knop “Commit changes”. Binnen ±5 minuten staat het op de nieuwssite.");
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
