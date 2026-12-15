"use strict";
/* World Reality Monitor dashboard. Reads data.json (public-safe) or data.enc.json (password). */
(() => {
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const safeUrl = u => /^https?:\/\//i.test(u || "") ? u : "#";
const PW_KEY = "wrm_pw";
const MAP_STYLE = "https://tiles.openfreemap.org/styles/dark";

const COLORS = {mint:"#3ee6c4", blue:"#7cb8ff", amber:"#ffc24b", gray:"#9aa7b0", coral:"#ff5d4d"};
function klass(e) {
  const s = e.status || "";
  if (s.startsWith("BETWIST") || e.level === 3) return "coral";
  if (s.startsWith("BEVESTIGD") || s.startsWith("OFFICI")) return "mint";
  if (s.startsWith("MEERDERE")) return "blue";
  if (s.startsWith("DEELS")) return "amber";
  return "gray";
}
const BADGE = {coral:"hot", mint:"ok", blue:"blu", amber:"amb", gray:""};

const fmtTime = iso => {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return "";
  return d.toLocaleString("nl-BE", {day:"numeric", month:"short", hour:"2-digit", minute:"2-digit"});
};
const ago = iso => {
  const m = Math.round((Date.now() - new Date(iso)) / 60000);
  if (!isFinite(m)) return "";
  if (m < 60) return `${m} min geleden`;
  if (m < 48 * 60) return `${Math.round(m / 60)} u geleden`;
  return `${Math.round(m / 1440)} dagen geleden`;
};

/* ---------- data loading + decryption ---------- */
const b64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
async function decrypt(env, password) {
  const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(password), "PBKDF2", false, ["deriveKey"]);
  const key = await crypto.subtle.deriveKey({name:"PBKDF2", hash:"SHA-256", salt:b64(env.salt), iterations:env.iter},
    base, {name:"AES-GCM", length:256}, false, ["decrypt"]);
  const plain = await crypto.subtle.decrypt({name:"AES-GCM", iv:b64(env.iv)}, key, b64(env.ct));
  return JSON.parse(new TextDecoder().decode(plain));
}

async function load() {
  const bust = "?t=" + Date.now();
  let r = await fetch("data.json" + bust);
  if (r.ok) return start(await r.json());
  r = await fetch("data.enc.json" + bust);
  if (!r.ok) { $("#lock").hidden = false; $("#lockform").innerHTML = "<h2>Nog geen gegevens</h2><p class='small'>De eerste scan is nog niet klaar. Probeer het later opnieuw.</p>"; return; }
  const env = await r.json();
  const saved = localStorage.getItem(PW_KEY);
  if (saved) {
    try { return start(await decrypt(env, saved)); } catch { localStorage.removeItem(PW_KEY); }
  }
  $("#lock").hidden = false;
  $("#pw").focus();
  $("#lockform").addEventListener("submit", async ev => {
    ev.preventDefault();
    const pw = $("#pw").value;
    try {
      const data = await decrypt(env, pw);
      if ($("#remember").checked) localStorage.setItem(PW_KEY, pw);
      $("#lock").hidden = true;
      start(data);
    } catch { $("#pwerr").hidden = false; }
  });
}

/* ---------- rendering ---------- */
let DATA, map, filter = "all", query = "";

function start(data) {
  DATA = data;
  $("#app").hidden = false;
  const snap = $("#snap");
  snap.textContent = `Laatste scan: ${fmtTime(data.scanned_at)} (${ago(data.scanned_at)})`;
  if (Date.now() - new Date(data.scanned_at) > 3 * 3600e3) snap.classList.add("old");
  $("#modenote").textContent = data.mode === "public-safe"
    ? `Openbare versie: alleen gebeurtenissen met een officiële bron of 2+ onafhankelijke bronnen, zonder gevoelige onderwerpen. ${data.hidden} meldingen zijn verborgen.`
    : data.mode === "local" ? "Lokaal dashboard op deze pc. Ververst elke 2 minuten." : "";
  if (data.mode === "local") setTimeout(() => location.reload(), 120000);
  renderFigs(); renderChips(); renderEvents(); renderSources(); initMap();
}

function renderFigs() {
  const ev = DATA.events, src = DATA.sources;
  const figs = [
    [ev.length, "gebeurtenissen"],
    [ev.filter(e => e.origins >= 2).length, "met 2+ bronnen"],
    [ev.filter(e => /^(BEVESTIGD|OFFICI)/.test(e.status)).length, "officieel / bevestigd"],
    [ev.filter(e => e.is_new).length, "nieuw sinds vorige scan"],
    [`${src.filter(s => s.result === "ok").length}/${src.length}`, "bronnen werkten"],
  ];
  $("#figs").innerHTML = figs.map(([n, l]) => `<div><b>${esc(n)}</b><span>${esc(l)}</span></div>`).join("");
}

const FILTERS = [
  ["all", "Alles", () => true],
  ["conf", "Bevestigd / officieel", e => /^(BEVESTIGD|OFFICI)/.test(e.status)],
  ["multi", "2+ bronnen", e => e.origins >= 2],
  ["signal", "Vroege signalen (1 bron)", e => e.origins < 2 && !/^OFFICI/.test(e.status)],
  ["sens", "Gevoelig (niveau 3)", e => e.level === 3],
  ["new", "🆕 Nieuw", e => e.is_new],
];
function renderChips() {
  $("#chips").innerHTML = FILTERS.map(([k, l]) => `<button data-f="${k}" aria-pressed="${k === filter}">${esc(l)}</button>`).join("");
  $("#chips").onclick = ev => {
    const b = ev.target.closest("button"); if (!b) return;
    filter = b.dataset.f; renderChips(); renderEvents(); updateMap();
  };
  $("#q").oninput = ev => { query = ev.target.value.trim().toLowerCase(); renderEvents(); updateMap(); };
}

function visible() {
  const f = FILTERS.find(x => x[0] === filter)[2];
  return DATA.events.filter(e => f(e) && (!query ||
    [e.headline, e.status, e.loc?.label, ...(e.origin_names || []), ...e.leads.map(l => l.title)].join(" ").toLowerCase().includes(query)));
}

const VERDICT = {bevestigd: ["Bevestigd", "ok"], grotendeels_bevestigd: ["Grotendeels bevestigd", "ok"],
  onbevestigd: ["Onbevestigd", "amb"], betwist: ["Betwist", "hot"], waarschijnlijk_onjuist: ["Waarschijnlijk onjuist", "hot"]};
const CLAIM = {bevestigd: "✅", claim_van_partij: "🗣️", onbevestigd: "❓", betwist: "⚠️"};
function aiBlock(e) {
  const a = e.ai; if (!a) return "";
  const [label, cls] = VERDICT[a.oordeel] || [a.oordeel, ""];
  const claims = (a.claims || []).map(c => `<li>${CLAIM[c.status] || ""} ${esc(c.claim)}</li>`).join("");
  const todo = (a.nog_te_controleren || []).map(x => `<li>☐ ${esc(x)}</li>`).join("");
  const warn = [...(a.kopie_van_persbureau ? ["De meeste bronnen herhalen één persbureaubericht."] : []), ...(a.waarschuwingen || [])]
    .map(w => `<li>⚠️ ${esc(w)}</li>`).join("");
  const art = a.article;
  const script = art ? (art.videoscript || []).map(s => `<li><b>${esc(s.tijd)}</b> ${esc(s.tekst)} <span class="src">${esc(s.beeld)}</span></li>`).join("") : "";
  const artHtml = art ? `<details><summary>🤖 AI-concept: artikel en videoscript</summary>
      <p class="small">Concept, nog niet gepubliceerd. Eerst nalezen en goedkeuren.</p>
      <h4>${esc(art.titel)}</h4><p><b>${esc(art.intro)}</b></p>
      <div style="white-space:pre-wrap">${esc(art.artikel)}</div>
      ${(art.nog_niet_bekend || []).length ? `<p><b>Nog niet bekend:</b></p><ul>${art.nog_niet_bekend.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
      <p><b>Videoscript</b></p><ul class="leads">${script}</ul>
      <p><b>YouTube:</b> ${esc(art.youtube_titel)}</p><div class="small" style="white-space:pre-wrap">${esc(art.youtube_beschrijving)}</div>
      <p><b>TikTok:</b> ${esc(art.tiktok_tekst)} ${esc((art.hashtags || []).join(" "))}</p>
    </details>` : "";
  return `<details><summary>🤖 AI-verificatie: <span class="badge ${cls}">${esc(label)}</span> ${esc(a.zekerheid)}% zeker</summary>
      <p>${esc(a.samenvatting)}</p><ul>${claims}${warn}</ul>
      ${todo ? `<p><b>Nog te controleren:</b></p><ul>${todo}</ul>` : ""}
      <p class="small">${esc(a.model || "")} · ${esc(fmtTime(a.checked_at))} · hulpmiddel, geen eindoordeel</p>
    </details>${artHtml}`;
}

function card(e) {
  const k = klass(e);
  const lead = e.lead_minutes != null && e.origins > 1 ? ` · ${e.lead_minutes} min vóór de rest` : "";
  const warn = e.level === 3 ? `<span class="badge hot">Niveau 3: eerst goedkeuren${e.sensitive.length ? " (" + esc(e.sensitive.join(", ")) + ")" : ""}</span>` : "";
  const disp = e.disputed.length ? `<span class="badge hot">Betwist: ${esc(e.disputed.join(", "))}</span>` : "";
  const auto = e.auto_official ? `<span class="badge amb">Automatische meting, voorlopig</span>` : "";
  const leads = e.leads.map(l => `<li><time>${esc(fmtTime(l.published_date || l.first_seen_by_wrm))}</time>
      <div><a href="${esc(safeUrl(l.url))}" target="_blank" rel="noopener noreferrer">${esc(l.title)}</a>
      <span class="src">${esc(l.publisher || l.source_name || "")} · niveau ${esc(l.reliability_tier || "?")}</span></div></li>`).join("");
  return `<article class="ev" id="${esc(e.id)}">
    <div class="row">${e.is_new ? "<span>🆕</span>" : ""}<span class="badge ${BADGE[k]}">${esc(e.status)}</span>${warn}${disp}${auto}</div>
    <h3>${esc(e.headline)}</h3>
    ${e.flash && e.is_new ? `<p class="small">Flits (na controle): ${esc(e.flash)}</p>` : ""}
    <div><div class="row" style="justify-content:space-between"><span>Score ${esc(e.score)}/100 · ${esc(e.origins)} onafhankelijke bron${e.origins === 1 ? "" : "nen"}</span><span>${esc(ago(e.last_seen))}</span></div>
    <div class="bar"><i style="width:${Math.max(0, Math.min(100, +e.score || 0))}%"></i></div></div>
    <div class="row"><span>Eerst: <b style="color:var(--ink)">${esc(e.first_source || "?")}</b>${esc(lead)}</span>
      ${e.loc ? `<span>📍 ${esc(e.loc.label || "")}${e.loc.exact ? "" : " (geschat)"}</span>` : ""}</div>
    ${e.loc ? `<button class="go" data-map="${esc(e.id)}">Toon op kaart →</button>` : ""}
    ${aiBlock(e)}
    <details><summary>${e.leads.length} bericht${e.leads.length === 1 ? "" : "en"} bekijken</summary><ul class="leads">${leads}</ul></details>
  </article>`;
}

function renderEvents() {
  const list = visible();
  $("#evs").innerHTML = list.map(card).join("");
  $("#none").hidden = list.length > 0;
  $("#evs").onclick = ev => {
    const b = ev.target.closest("[data-map]"); if (!b) return;
    const e = DATA.events.find(x => x.id === b.dataset.map);
    if (e && map) { $("#kaart").scrollIntoView(); map.flyTo({center: pos(e), zoom: e.loc.exact ? 7 : 4.5, speed: 1.4}); openPopup(e); }
  };
}

function renderSources() {
  $("#srctable tbody").innerHTML = DATA.sources.map(s => `<tr><td>${esc(s.name)}</td>
    <td class="${String(s.result).startsWith("ok") ? "good" : "bad"}">${esc(s.result)}</td><td class="num">${esc(s.count)}</td></tr>`).join("");
}

/* ---------- map ---------- */
const positions = new Map();
function pos(e) {
  if (positions.has(e.id)) return positions.get(e.id);
  let {lat, lon} = e.loc;
  if (!e.loc.exact) {
    // Spread guessed locations that share a point (e.g. one country) in a small spiral.
    const keyPt = `${lat},${lon}`;
    const n = (pos.count[keyPt] = (pos.count[keyPt] || 0) + 1) - 1;
    if (n > 0) { const a = n * 2.4, r = 0.35 * Math.sqrt(n); lat += r * Math.sin(a); lon += r * Math.cos(a); }
  }
  const p = [lon, lat];
  positions.set(e.id, p);
  return p;
}
pos.count = {};

function geojson() {
  return {type: "FeatureCollection", features: visible().filter(e => e.loc).map(e => ({
    type: "Feature", geometry: {type: "Point", coordinates: pos(e)},
    properties: {id: e.id, color: COLORS[klass(e)], r: 5 + (e.score || 0) / 12, exact: e.loc.exact ? 1 : 0, isnew: e.is_new ? 1 : 0},
  }))};
}
function updateMap() { const s = map?.getSource("wrm-events"); if (s) s.setData(geojson()); }

let popup;
function openPopup(e) {
  if (!map) return;
  popup?.remove();
  const html = `<b>${esc(e.headline)}</b><span>${esc(e.status)}</span><span>Score ${esc(e.score)} · ${esc(e.origins)} bron(nen) · ${esc(ago(e.last_seen))}</span>
    ${e.level === 3 ? "<span style='color:#ff9a8f'>Gevoelig: eerst goedkeuren</span>" : ""}<button data-card="${esc(e.id)}">Naar gebeurtenis →</button>`;
  popup = new maplibregl.Popup({offset: 12, maxWidth: "300px"}).setLngLat(pos(e)).setHTML(html).addTo(map);
  popup.getElement().addEventListener("click", ev => {
    const b = ev.target.closest("[data-card]"); if (!b) return;
    if (filter !== "all" || query) { filter = "all"; query = ""; $("#q").value = ""; renderChips(); renderEvents(); updateMap(); }
    const el = document.getElementById(b.dataset.card);
    document.querySelectorAll(".ev.hl").forEach(x => x.classList.remove("hl"));
    el?.classList.add("hl"); el?.scrollIntoView({block: "center"});
  });
}

const FLY = [
  ["Wereld", [10, 25], 1.4], ["Europa", [12, 50], 3.4], ["België", [4.47, 50.64], 7.2],
  ["Midden-Oosten", [42, 30], 4], ["Oekraïne", [32, 48.6], 5], ["Azië", [105, 28], 2.8],
  ["Amerika", [-85, 25], 2.4], ["Afrika", [20, 3], 2.8],
];

function initMap() {
  if (!window.maplibregl) { $("#map").innerHTML = "<p class='small' style='padding:20px'>Kaart kon niet laden.</p>"; return; }
  let globe = true;
  map = new maplibregl.Map({container: "map", style: MAP_STYLE, center: [10, 25], zoom: 1.4, maxZoom: 19, attributionControl: {compact: true}});
  map.addControl(new maplibregl.NavigationControl({visualizePitch: true}), "top-right");
  map.addControl(new maplibregl.FullscreenControl(), "top-right");
  map.addControl(new maplibregl.ScaleControl({unit: "metric"}), "bottom-right");

  $("#fly").innerHTML = FLY.map(([l], i) => `<button data-i="${i}">${esc(l)}</button>`).join("");
  $("#fly").onclick = ev => { const b = ev.target.closest("button"); if (!b) return; const [, c, z] = FLY[b.dataset.i]; map.flyTo({center: c, zoom: z, speed: 1.4}); };
  $("#projbtn").onclick = () => {
    globe = !globe;
    map.setProjection({type: globe ? "globe" : "mercator"});
    $("#projbtn").textContent = globe ? "Platte kaart" : "Wereldbol";
  };

  map.on("style.load", () => {
    map.setProjection({type: "globe"});
    try { map.setSky({"atmosphere-blend": ["interpolate", ["linear"], ["zoom"], 0, 0.8, 5, 0.3, 7, 0]}); } catch {}
    const firstSymbol = map.getStyle().layers.find(l => l.type === "symbol")?.id;
    const srcId = Object.keys(map.getStyle().sources).find(k => map.getStyle().sources[k].type === "vector");
    if (srcId) {
      const notSea = ["!=", ["get", "maritime"], 1];
      const lvl = (...v) => ["all", ["in", ["get", "admin_level"], ["literal", v]], notSea];
      // Provinces / states
      map.addLayer({id: "wrm-adm4", type: "line", source: srcId, "source-layer": "boundary", minzoom: 3,
        filter: lvl(3, 4), paint: {"line-color": "#7cb8ff", "line-opacity": 0.45, "line-width": ["interpolate", ["linear"], ["zoom"], 3, 0.6, 10, 1.6], "line-dasharray": [3, 2]}}, firstSymbol);
      // Districts / arrondissementen
      map.addLayer({id: "wrm-adm6", type: "line", source: srcId, "source-layer": "boundary", minzoom: 7,
        filter: lvl(5, 6), paint: {"line-color": "#7cb8ff", "line-opacity": 0.35, "line-width": 1, "line-dasharray": [2, 2]}}, firstSymbol);
      // Municipalities: cities, towns and villages (OSM admin_level 7-8, in the tiles from zoom 12)
      map.addLayer({id: "wrm-adm8", type: "line", source: srcId, "source-layer": "boundary", minzoom: 10,
        filter: lvl(7, 8), paint: {"line-color": "#3ee6c4", "line-opacity": ["interpolate", ["linear"], ["zoom"], 10, 0.35, 13, 0.75], "line-width": ["interpolate", ["linear"], ["zoom"], 10, 0.8, 16, 2.2]}}, firstSymbol);
      // Sub-municipal (deelgemeenten, wijken; admin_level 9-10, from zoom 13)
      map.addLayer({id: "wrm-adm10", type: "line", source: srcId, "source-layer": "boundary", minzoom: 12,
        filter: lvl(9, 10), paint: {"line-color": "#ffc24b", "line-opacity": 0.55, "line-width": 1, "line-dasharray": [1.5, 1.5]}}, firstSymbol);
    }
    map.addSource("wrm-events", {type: "geojson", data: geojson()});
    map.addLayer({id: "wrm-glow", type: "circle", source: "wrm-events", paint: {
      "circle-radius": ["*", ["get", "r"], 2.4], "circle-color": ["get", "color"], "circle-opacity": 0.16, "circle-blur": 0.8}});
    map.addLayer({id: "wrm-dot", type: "circle", source: "wrm-events", paint: {
      "circle-radius": ["get", "r"], "circle-color": ["get", "color"],
      "circle-opacity": ["case", ["==", ["get", "exact"], 1], 0.9, 0.18],
      "circle-stroke-color": ["get", "color"], "circle-stroke-width": ["case", ["==", ["get", "exact"], 1], 1, 2]}});
    map.on("click", "wrm-dot", ev => {
      const e = DATA.events.find(x => x.id === ev.features[0].properties.id);
      if (e) openPopup(e);
    });
    map.on("mouseenter", "wrm-dot", () => map.getCanvas().style.cursor = "pointer");
    map.on("mouseleave", "wrm-dot", () => map.getCanvas().style.cursor = "");
  });
}

load().catch(err => { console.error(err); $("#lock").hidden = false; $("#lockform").innerHTML = "<h2>Er ging iets mis</h2><p class='small'>Herlaad de pagina.</p>"; });
})();
