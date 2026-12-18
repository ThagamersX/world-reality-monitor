"use strict";
/* World Reality Monitor dashboard. Reads data.json (public-safe) or data.enc.json (password). */
(() => {
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const safeUrl = u => /^https?:\/\//i.test(u || "") ? u : "#";
const PW_KEY = "wrm_pw";
const MAP_STYLE = "https://tiles.openfreemap.org/styles/dark";

const COLORS = {mint:"#3ee6c4", blue:"#7cb8ff", amber:"#ffc24b", gray:"#c3ccd3", coral:"#ff5d4d"};
function klass(e) {
  if (e.status === "flight") return "blue";
  if (e.status === "disputed" || e.level === 3) return "coral";
  if (e.status === "confirmed" || e.status === "official") return "mint";
  if (e.status === "multiple") return "blue";
  if (e.status === "partial") return "amber";
  return "gray";
}
const BADGE = {coral:"hot", mint:"ok", blue:"blu", amber:"amb", gray:""};
const CAT_ICON = {war:"⚔️", politics:"🏛️", diplomacy:"🤝", economy:"📊", markets:"📈", energy:"⚡", disaster:"🌋",
  accident:"🚨", crime:"🚔", humanitarian:"🆘", health:"🩺", climate:"🌍", science:"🔬", other:"•"};

const fmtTime = iso => {
  if (!iso) return "";
  const d = new Date(iso);
  return isNaN(d) ? "" : d.toLocaleString("en-GB", {day:"numeric", month:"short", hour:"2-digit", minute:"2-digit"});
};
const ago = iso => {
  const m = Math.round((Date.now() - new Date(iso)) / 60000);
  if (!isFinite(m)) return "";
  if (m < 60) return `${Math.max(m, 0)} min ago`;
  if (m < 48 * 60) return `${Math.round(m / 60)} h ago`;
  return `${Math.round(m / 1440)} days ago`;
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
  if (!r.ok) { $("#lock").hidden = false; $("#lockform").innerHTML = "<h2>No data yet</h2><p class='small'>The first scan has not finished. Please try again later.</p>"; return; }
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

/* ---------- state + filters ---------- */
let DATA, map, SEL = null;
const mobile = () => matchMedia("(max-width:1000px)").matches;
const F = {cats: new Set(), status: "all", q: "", unclear: false};
const STATUS_FILTERS = [
  ["all", "All", () => true],
  ["conf", "Confirmed / official", e => e.status === "confirmed" || e.status === "official"],
  ["multi", "2+ sources", e => e.origins >= 2],
  ["signal", "Early signals (1 source)", e => e.origins < 2 && e.status !== "official"],
  ["sens", "Sensitive (level 3)", e => e.level === 3],
  ["new", "New", e => e.is_new],
];

function baseList() { return DATA.events.filter(e => F.unclear || !e.unclear); }
function matches(e, ignoreCats = false) {
  if (!STATUS_FILTERS.find(x => x[0] === F.status)[2](e)) return false;
  if (!ignoreCats && F.cats.size && !e.categories.some(c => F.cats.has(c))) return false;
  if (F.q) {
    const hay = [e.title, e.original_headline, e.status_label, e.loc?.label, ...(e.origin_names || []),
      ...e.categories.map(c => DATA.categories[c]), ...e.leads.map(l => l.title)].join(" ").toLowerCase();
    if (!hay.includes(F.q)) return false;
  }
  return true;
}
const visible = () => baseList().filter(e => matches(e));

function rerender() { renderChips(); renderEvents(); updateMap(); }

/* ---------- rendering ---------- */
function start(data) {
  DATA = data;
  document.dispatchEvent(new CustomEvent("wrm:data", {detail: data}));  // site/publish.js
  $("#app").hidden = false;
  const snap = $("#snap");
  snap.textContent = `Last scan: ${fmtTime(data.scanned_at)} (${ago(data.scanned_at)})`;
  if (Date.now() - new Date(data.scanned_at) > 3 * 3600e3) snap.classList.add("old");
  $("#modenote").textContent = data.mode === "public-safe"
    ? `Public version: only events with an official source or 2+ independent sources, without sensitive topics. ${data.hidden} reports are hidden.`
    : data.mode === "local" ? "Local dashboard on this PC. Refreshes every 2 minutes." : "";
  if (data.mode === "local") setTimeout(() => location.reload(), 120000);
  const nUnclear = data.events.filter(e => e.unclear).length;
  $("#unclearlbl").textContent = `Show unclear items (${nUnclear})`;
  $("#showunclear").onchange = ev => { F.unclear = ev.target.checked; rerender(); };
  $("#q").oninput = ev => { F.q = ev.target.value.trim().toLowerCase(); rerender(); };
  $("#searchbox").hidden = false;
  $("#srcbtn").hidden = false;
  $("#srcbtn").onclick = () => $("#sources").showModal();
  $("#tabs").hidden = false;
  $("#tabs").onclick = ev => { const b = ev.target.closest("[data-tab]"); if (b) setTab(b.dataset.tab); };
  $("#detclose").onclick = () => document.body.classList.remove("sel-open");
  document.addEventListener("keydown", onKey);
  // A source photo that no longer loads: show the place photo instead.
  $("#detail").addEventListener("error", ev => {
    const fig = ev.target.closest?.("figure.evimg");
    if (!fig || ev.target.tagName !== "IMG" || fig.dataset.place) return;
    const e = DATA.events.find(x => x.id === fig.dataset.ph);
    if (e) { fig.outerHTML = placeholder(e); hydratePhotos(); }
  }, true);
  $("#detail").onclick = ev => {
    const b = ev.target.closest("[data-map]"); if (!b) return;
    const e = DATA.events.find(x => x.id === b.dataset.map);
    if (e) { if (mobile()) { document.body.classList.remove("sel-open"); setTab("map"); } flyTo(e); }
  };
  renderFigs(); renderTicker(); rerender(); renderSources(); initMap();
  const first = visible()[0];
  if (first && !mobile()) select(first.id, {fly: false});
}

/* ---------- selection: list row, map dot and detail panel stay in step ---------- */
function select(id, {fly = true, scroll = true, open = true} = {}) {
  const e = DATA.events.find(x => x.id === id); if (!e) return;
  SEL = id;
  for (const r of document.querySelectorAll("#rows .erow")) r.setAttribute("aria-selected", r.dataset.id === id);
  const row = document.querySelector(`#rows .erow[data-id="${CSS.escape(id)}"]`);
  if (row && scroll) row.scrollIntoView({block: "nearest"});
  $("#detail").innerHTML = card(e);
  $("#det").scrollTop = 0;
  hydratePhotos();
  markMap();
  if (fly && e.loc && map && !(mobile() && document.body.dataset.tab !== "map")) flyTo(e);
  if (open && mobile()) document.body.classList.add("sel-open");
}
function flyTo(e) {
  if (!map || !e.loc) return;
  map.flyTo({center: pos(e), zoom: Math.max(map.getZoom(), e.loc.exact ? 5.5 : 4), speed: 1.3});
  openPopup(e);
}
function setTab(t) {
  document.body.dataset.tab = t;
  for (const b of document.querySelectorAll("#tabs [data-tab]")) b.setAttribute("aria-pressed", b.dataset.tab === t);
  if (t === "map" && map) requestAnimationFrame(() => map.resize());
}
function onKey(ev) {
  if (ev.target.closest?.("input, textarea, select") || ev.metaKey || ev.ctrlKey || ev.altKey) {
    if (ev.key === "Escape" && ev.target.id === "q") ev.target.blur();
    return;
  }
  if (ev.key === "/") { ev.preventDefault(); $("#q").focus(); return; }
  if (!["ArrowDown", "ArrowUp", "j", "k"].includes(ev.key)) return;
  const ids = [...document.querySelectorAll("#rows .erow")].map(r => r.dataset.id);
  if (!ids.length) return;
  ev.preventDefault();
  const i = ids.indexOf(SEL), down = ev.key === "ArrowDown" || ev.key === "j";
  select(ids[i < 0 ? 0 : Math.max(0, Math.min(ids.length - 1, i + (down ? 1 : -1)))], {open: false});
}

/* ---------- breaking ticker: new and strong events, newest first ---------- */
function renderTicker() {
  const pick = baseList().filter(e => e.is_new || e.origins >= 2 || e.status === "official")
    .sort((a, b) => (b.is_new - a.is_new) || new Date(b.last_seen) - new Date(a.last_seen)).slice(0, 12);
  if (!pick.length) { $("#ticker").hidden = true; return; }
  const items = pick.map(e => `<button data-t="${esc(e.id)}"><i>${esc(ago(e.last_seen).replace(" ago", ""))}</i>${esc(e.title)}</button>`).join("");
  $("#ticker").innerHTML = `<b>● LIVE</b><div class="tw"><div class="tt" style="--dur:${Math.max(30, pick.length * 7)}s">${items}${items}</div></div>`;
  $("#ticker").hidden = false;
  $("#ticker").onclick = ev => {
    const b = ev.target.closest("[data-t]"); if (!b) return;
    if (!visible().some(e => e.id === b.dataset.t)) clearFilters();
    select(b.dataset.t);
  };
}
function clearFilters() {
  F.cats.clear(); F.status = "all"; F.q = ""; $("#q").value = ""; rerender();
}

function renderFigs() {
  const ev = baseList(), src = DATA.sources;
  const figs = [
    [ev.length, "events", ""],
    [ev.filter(e => e.origins >= 2).length, "2+ sources", ""],
    [ev.filter(e => e.is_new).length, "new", ""],
    [ev.filter(e => e.level === 3).length, "level 3", "hot"],
    [`${src.filter(s => String(s.result).startsWith("ok")).length}/${src.length}`, "sources ok", ""],
  ];
  $("#figs").innerHTML = figs.map(([n, l, c]) => `<div title="${esc(l)}"><b class="${c}">${esc(n)}</b><span>${esc(l)}</span></div>`).join("");
}

function renderChips() {
  // Topic chips with live counts (counts respect status/search, not the topic selection itself).
  const pool = baseList().filter(e => matches(e, true));
  const counts = {};
  pool.forEach(e => e.categories.forEach(c => counts[c] = (counts[c] || 0) + 1));
  const cats = Object.keys(DATA.categories).filter(c => counts[c] || F.cats.has(c));
  $("#catchips").innerHTML = `<button data-c="" aria-pressed="${F.cats.size === 0}">All topics</button>` +
    cats.map(c => `<button data-c="${esc(c)}" aria-pressed="${F.cats.has(c)}">${CAT_ICON[c] || ""} ${esc(DATA.categories[c])} <small>${counts[c] || 0}</small></button>`).join("");
  $("#catchips").onclick = ev => {
    const b = ev.target.closest("button"); if (!b) return;
    const c = b.dataset.c;
    if (!c) F.cats.clear(); else F.cats.has(c) ? F.cats.delete(c) : F.cats.add(c);
    rerender();
  };
  $("#statchips").innerHTML = STATUS_FILTERS.map(([k, l]) => `<button data-s="${k}" aria-pressed="${k === F.status}">${esc(l)}</button>`).join("");
  $("#statchips").onclick = ev => { const b = ev.target.closest("button"); if (!b) return; F.status = b.dataset.s; rerender(); };
}

const VERDICT = {bevestigd: ["Confirmed", "ok"], grotendeels_bevestigd: ["Mostly confirmed", "ok"],
  onbevestigd: ["Unconfirmed", "amb"], betwist: ["Disputed", "hot"], waarschijnlijk_onjuist: ["Probably false", "hot"]};
const CLAIM = {bevestigd: "✅", claim_van_partij: "🗣️", onbevestigd: "❓", betwist: "⚠️"};
function aiBlock(e) {
  const a = e.ai; if (!a) return "";
  const [label, cls] = VERDICT[a.oordeel] || [a.oordeel, ""];
  const claims = (a.claims || []).map(c => `<li>${CLAIM[c.status] || ""} ${esc(c.claim)}</li>`).join("");
  const todo = (a.nog_te_controleren || []).map(x => `<li>☐ ${esc(x)}</li>`).join("");
  const warn = [...(a.kopie_van_persbureau ? ["Most sources repeat one wire agency story."] : []), ...(a.waarschuwingen || [])]
    .map(w => `<li>⚠️ ${esc(w)}</li>`).join("");
  const conflicts = (a.tegenstrijdigheden || []).map(t => `<li>↔️ <b>${esc(t.door)}:</b> ${esc(t.claim)} <i>But:</i> ${esc(t.ander_bewijs)}</li>`).join("");
  const art = a.article;
  const script = art ? (art.videoscript || []).map(s => `<li><b>${esc(s.tijd)}</b> ${esc(s.tekst)} <span class="src">${esc(s.beeld)}</span></li>`).join("") : "";
  const artHtml = art ? `<details><summary>🤖 AI draft: article and video script</summary>
      <p class="small">Draft, not published. Review and approve first.</p>
      <h4>${esc(art.titel)}</h4><p><b>${esc(art.intro)}</b></p>
      <div style="white-space:pre-wrap">${esc(art.artikel)}</div>
      ${(art.tegenstrijdig || []).length ? `<p><b>Where the accounts differ:</b></p><ul>${art.tegenstrijdig.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
      ${(art.nog_niet_bekend || []).length ? `<p><b>Not yet known:</b></p><ul>${art.nog_niet_bekend.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
      <p><b>Video script</b></p><ul class="leads">${script}</ul>
      <p><b>YouTube:</b> ${esc(art.youtube_titel)}</p><div class="small" style="white-space:pre-wrap">${esc(art.youtube_beschrijving)}</div>
      <p><b>TikTok:</b> ${esc(art.tiktok_tekst)} ${esc((art.hashtags || []).join(" "))}</p>
    </details>` : "";
  return `<details><summary>🤖 AI verification: <span class="badge ${cls}">${esc(label)}</span> ${esc(a.zekerheid)}% sure</summary>
      <p>${esc(a.samenvatting)}</p><ul>${claims}${warn}</ul>
      ${conflicts ? `<p><b>Does not match other evidence (show both sides):</b></p><ul>${conflicts}</ul>` : ""}
      ${todo ? `<p><b>Still to check:</b></p><ul>${todo}</ul>` : ""}
      <p class="small">${esc(a.model || "")} · ${esc(fmtTime(a.checked_at))} · a tool, not a final verdict</p>
    </details>${artHtml}`;
}

/* ---------- a photo on every card ---------- */
// 1. A photo the source attached to its report (shown from the source's own server, with its name).
// 2. Otherwise a free photo of the place from Wikimedia Commons, clearly marked "File photo".
// 3. Otherwise a coloured tile with the topic icon.
function photo(e) {
  const m = e.media;
  if (m?.image) {
    const who = esc(m.credit || "the source");
    const cap = m.scene ? `📷 From the scene (not verified) · © ${who} ↗` : `📷 Photo from the report · © ${who} ↗`;
    return `<figure class="evimg" data-ph="${esc(e.id)}"><a href="${esc(safeUrl(m.link || m.image))}" target="_blank" rel="noopener noreferrer">
      <img src="${esc(m.image)}" alt="${esc(m.alt || "")}" loading="lazy" referrerpolicy="no-referrer"></a>
      <figcaption>${cap}</figcaption></figure>`;
  }
  return placeholder(e);
}
function placeholder(e) {
  const icon = CAT_ICON[e.categories[0]] || "🌍";
  return `<figure class="evimg ph" data-ph="${esc(e.id)}" data-place="1"><div class="phbox">${icon}</div>
    <figcaption>${e.loc ? "Looking for a photo of the place…" : "No photo yet"}</figcaption></figure>`;
}
async function fillPlace(fig) {
  const e = DATA.events.find(x => x.id === fig.dataset.ph);
  if (!e?.loc || !window.WRMMedia) { fig.querySelector("figcaption").textContent = "No photo yet"; return; }
  const p = await window.WRMMedia.placePhoto(e).catch(() => null);
  if (!fig.isConnected) return;
  if (!p) { fig.querySelector("figcaption").textContent = "No photo yet"; return; }
  fig.classList.remove("ph");
  fig.innerHTML = `<a href="${esc(safeUrl(p.link))}" target="_blank" rel="noopener noreferrer"><img src="${esc(p.url)}" alt="${esc(p.place)}" loading="lazy"></a>
    <figcaption>🗂️ File photo of ${esc(p.place)}, not of this event · ${esc(p.credit)}</figcaption>`;
}
const photoWatch = "IntersectionObserver" in window ? new IntersectionObserver(entries => {
  for (const en of entries) if (en.isIntersecting) { photoWatch.unobserve(en.target); fillPlace(en.target); }
}, {rootMargin: "400px"}) : null;
function hydratePhotos() {
  for (const fig of document.querySelectorAll("#detail figure[data-place]:not([data-watch])")) {
    fig.dataset.watch = "1";
    photoWatch ? photoWatch.observe(fig) : fillPlace(fig);
  }
}
function videoLinks(e) {
  const v = e.videos || [];
  if (!v.length) return "";
  return `<p class="vids">▶ Video from the scene (unverified): ${v.map(x =>
    `<a href="${esc(safeUrl(x.url))}" target="_blank" rel="noopener noreferrer">${esc(x.credit)}</a>`).join(" · ")}</p>`;
}

/* ---------- flight watch (scanner/wrm_flights.py): facts first, speculation clearly apart ---------- */
function flightBlock(e) {
  const f = e.flight; if (!f) return "";
  const lp = f.last_position || {};
  const alt = lp.alt === "ground" ? "on the ground" : (lp.alt != null ? `${Number(lp.alt).toLocaleString("en-GB")} ft` : "height unknown");
  const speed = lp.speed_kt != null ? ` · ${Math.round(lp.speed_kt)} kt` : "";
  const dd = (k, v) => v ? `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>` : "";
  const s = f.speculation || {};
  return `<div class="flight"><b>Flight watch: measured data</b>
    <dl>${dd("Aircraft", [f.type_name || f.type, f.kind].filter(Boolean).join(" · "))}
      ${dd("Registration", f.reg ? `${f.reg}${f.reg_country ? ` (${f.reg_country})` : ""}` : (f.reg_country ? `registered in ${f.reg_country}` : ""))}
      ${dd("Callsign", f.callsign)}${dd("Operator", f.operator)}${dd("Transponder", (f.hex || "").toUpperCase())}
      ${dd("What happened", f.phase_text)}
      ${dd("Last signal", `${fmtTime(f.last_seen)} · ${alt}${speed}`)}
      ${f.recon && f.hours_in_area ? dd("Time in the area", `about ${Math.max(1, Math.round(f.hours_in_area))} h`) : ""}
      ${f.days_7d > 1 ? dd("Days seen here", `${f.days_7d} of the last 7 days`) : (f.visits_30d > 1 ? dd("Earlier visits", `${f.visits_30d} times in 30 days`) : "")}</dl>
    ${(f.reasons || []).length ? `<p class="small">Why it stands out: ${esc(f.reasons.join("; "))}.</p>` : ""}
    ${f.track_url ? `<a href="${esc(safeUrl(f.track_url))}" target="_blank" rel="noopener noreferrer">Open the full track on adsb.lol</a>` : ""}
    <div class="spec"><b>${esc(s.label || "Speculation, not verified")}</b><p>${esc(s.text)}</p>
      ${(f.related_news || []).length ? `<p class="small">In the news at the same time (this does not mean the flight is connected):</p><ul>${f.related_news.map(n =>
        `<li><a href="${esc(safeUrl(n.url))}" target="_blank" rel="noopener noreferrer">${esc(n.title)}</a> <span class="src">${esc(n.publisher)}${n.sources > 1 ? ` and ${n.sources - 1} more` : ""}</span></li>`).join("")}</ul>` : ""}
      ${(s.other_explanations || []).length ? `<p class="small">Other possible explanations: ${esc(s.other_explanations.join("; "))}.</p>` : ""}
      ${(s.checks || []).length ? `<details><summary>How to check it</summary><ul>${s.checks.map(c => `<li>${esc(c)}</li>`).join("")}</ul></details>` : ""}
    </div>
    <p class="small">${esc(f.coverage_note || "")} Data: ${esc(f.data_credit || "adsb.lol")}.</p>
  </div>`;
}

function card(e) {
  const k = klass(e);
  const tags = e.categories.map(c => `<span class="tag">${CAT_ICON[c] || ""} ${esc(DATA.categories[c] || c)}</span>`).join("");
  const warn = e.level === 3 ? `<span class="badge hot">Level 3: needs approval${e.sensitive.length ? " (" + esc(e.sensitive.join(", ")) + ")" : ""}</span>` : "";
  const unclear = e.unclear ? `<span class="badge amb">Unclear</span>` : "";
  const leads = e.leads.map(l => `<li><time>${esc(fmtTime(l.published_date || l.first_seen_by_wrm))}</time>
      <div><a href="${esc(safeUrl(l.url))}" target="_blank" rel="noopener noreferrer">${esc(l.title)}</a>
      <span class="src">${esc(l.publisher || l.source_name || "")} · tier ${esc(l.reliability_tier || "?")}</span></div></li>`).join("");
  const orig = e.original_headline && e.original_headline !== e.title
    ? `<p class="orig">Original headline: “${esc(e.original_headline)}”</p>` : "";
  return `<article class="ev" id="${esc(e.id)}">
    ${photo(e)}
    <div class="row">${e.is_new ? `<span class="badge new">NEW</span>` : ""}<span class="badge ${BADGE[k]}" title="${esc(e.status_explain)}">${esc(e.status_label)}</span>${warn}${unclear}</div>
    <div class="tags">${tags}</div>
    <h3>${esc(e.title)}</h3>
    ${videoLinks(e)}
    ${e.flash && e.is_new ? `<p class="small">Flash (post after checking): ${esc(e.flash)}</p>` : ""}
    <div class="know"><b>What we know</b><p>${esc(e.summary)}</p><p class="small">${esc(e.status_explain)}</p>${orig}</div>
    ${flightBlock(e)}
    <div><div class="row" style="justify-content:space-between"><span>Score ${esc(e.score)}/100</span><span>${e.loc ? `📍 ${esc(e.loc.label)}${e.loc.exact ? "" : " (estimated)"} · ` : ""}${esc(ago(e.last_seen))}</span></div>
    <div class="bar"><i style="width:${Math.max(0, Math.min(100, +e.score || 0))}%"></i></div></div>
    ${e.loc ? `<button class="go" data-map="${esc(e.id)}">Show on map →</button>` : ""}
    ${aiBlock(e)}
    <details><summary>${e.leads.length} report${e.leads.length === 1 ? "" : "s"} with links</summary><ul class="leads">${leads}</ul></details>
  </article>`;
}

// One compact line in the list. The full event opens in the detail panel.
const CAT_COLOR = {flights: COLORS.blue, war: COLORS.coral, disaster: COLORS.coral, accident: COLORS.coral, crime: COLORS.coral, humanitarian: COLORS.coral,
  politics: COLORS.blue, diplomacy: COLORS.blue, economy: COLORS.amber, markets: COLORS.amber, energy: COLORS.amber};
function row(e) {
  const k = klass(e), c0 = e.categories[0];
  const th = e.media?.image
    ? `<img src="${esc(e.media.image)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">`
    : (CAT_ICON[c0] || "🌍");
  return `<button class="erow" role="option" data-id="${esc(e.id)}" aria-selected="${e.id === SEL}" style="--c:${CAT_COLOR[c0] || COLORS.mint};--s:${Math.max(0, Math.min(100, +e.score || 0)) / 100}">
    <span class="th">${th}</span>
    <span><span class="m">${e.is_new ? `<span class="badge new">NEW</span>` : ""}<span class="badge ${BADGE[k]}">${esc(e.status_label)}</span>${e.level === 3 ? `<span class="badge hot">L3</span>` : ""}<span>${esc(ago(e.last_seen))}</span></span>
    <h3>${esc(e.title)}</h3>
    <span class="m"><span class="cat">${esc(DATA.categories[c0] || c0 || "")}</span>${e.loc ? `<span>· ${esc(e.loc.label.split(",")[0])}</span>` : ""}<span>· ${esc(e.origins ?? e.leads.length)} src</span></span></span>
    <span class="sbar"></span></button>`;
}

function renderEvents() {
  const list = visible();
  $("#rows").innerHTML = list.slice(0, 300).map(row).join("");
  $("#count").textContent = `${list.length} event${list.length === 1 ? "" : "s"}${list.length > 300 ? " (strongest 300)" : ""}`;
  $("#none").hidden = list.length > 0;
  $("#rows").onclick = ev => { const b = ev.target.closest(".erow"); if (b) select(b.dataset.id, {scroll: false}); };
}

function renderSources() {
  $("#srctable tbody").innerHTML = DATA.sources.map(s => {
    const ok = String(s.result).startsWith("ok");
    const txt = ok ? "ok" : /niet ingesteld/.test(s.result) ? "not configured" : /429|blokkeert/.test(s.result) ? "blocked (rate limit)" : "failed";
    return `<tr><td>${esc(s.name)}</td><td class="${ok ? "good" : "bad"}" title="${esc(s.result)}">${esc(txt)}</td><td class="num">${esc(s.count)}</td></tr>`;
  }).join("");
}

/* ---------- map ---------- */
const positions = new Map(), stack = {};
function pos(e) {
  if (positions.has(e.id)) return positions.get(e.id);
  let {lat, lon} = e.loc;
  if (!e.loc.exact) {
    // Spread guessed locations that share a point (e.g. one country) in a small spiral.
    const k = `${lat},${lon}`, n = (stack[k] = (stack[k] || 0) + 1) - 1;
    if (n > 0) { const a = n * 2.4, r = 0.35 * Math.sqrt(n); lat += r * Math.sin(a); lon += r * Math.cos(a); }
  }
  const p = [lon, lat];
  positions.set(e.id, p);
  return p;
}

function geojson() {
  return {type: "FeatureCollection", features: visible().filter(e => e.loc).map(e => ({
    type: "Feature", geometry: {type: "Point", coordinates: pos(e)},
    properties: {id: e.id, color: COLORS[klass(e)], r: 5 + (e.score || 0) / 12, exact: e.loc.exact ? 1 : 0},
  }))};
}
// Flight watch: the track of each visible flight as a line.
function tracks() {
  return {type: "FeatureCollection", features: visible().filter(e => (e.flight?.path || []).length > 1).map(e => ({
    type: "Feature", geometry: {type: "LineString", coordinates: e.flight.path}, properties: {id: e.id},
  }))};
}
function updateMap() {
  const s = map?.getSource("wrm-events"); if (s) s.setData(geojson());
  const t = map?.getSource("wrm-tracks"); if (t) t.setData(tracks());
}
function markMap() { if (map?.getLayer("wrm-sel")) map.setFilter("wrm-sel", ["==", ["get", "id"], SEL || ""]); }

let popup;
function openPopup(e) {
  if (!map) return;
  popup?.remove();
  const html = `<b>${esc(e.title)}</b><span>${esc(e.status_label)} · score ${esc(e.score)} · ${esc(ago(e.last_seen))}</span>
    <span>${e.categories.map(c => esc(DATA.categories[c] || c)).join(" · ")}</span>
    ${e.level === 3 ? "<span style='color:#ff9a8f'>Sensitive: needs approval</span>" : ""}`;
  popup = new maplibregl.Popup({offset: 12, maxWidth: "280px", closeOnClick: false}).setLngLat(pos(e)).setHTML(html).addTo(map);
}

const FLY = [
  ["World", [10, 25], 1.4], ["Europe", [12, 50], 3.4], ["Belgium", [4.47, 50.64], 7.2],
  ["Middle East", [42, 30], 4], ["Ukraine", [32, 48.6], 5], ["Asia", [105, 28], 2.8],
  ["Americas", [-85, 25], 2.4], ["Africa", [20, 3], 2.8],
];

// Our own colours on top of the dark base map, so the globe stands out from the page.
const RECOLOR = {
  background: {"background-color": "#16252e"},
  water: {"fill-color": "#0c3a5e"},
};

function initMap() {
  if (!window.maplibregl) { $("#map").innerHTML = "<p class='small' style='padding:20px'>The map could not load.</p>"; return; }
  let globe = true;
  map = new maplibregl.Map({container: "map", style: MAP_STYLE, center: [10, 25], zoom: 1.4, maxZoom: 19, attributionControl: {compact: true}});
  map.addControl(new maplibregl.NavigationControl({visualizePitch: true}), "top-right");
  map.addControl(new maplibregl.FullscreenControl(), "top-right");
  map.addControl(new maplibregl.ScaleControl({unit: "metric"}), "bottom-right");
  if ("ResizeObserver" in window) new ResizeObserver(() => map.resize()).observe($("#map-section"));

  $("#fly").innerHTML = FLY.map(([l], i) => `<button data-i="${i}">${esc(l)}</button>`).join("");
  $("#fly").onclick = ev => { const b = ev.target.closest("button"); if (!b) return; const [, c, z] = FLY[b.dataset.i]; map.flyTo({center: c, zoom: z, speed: 1.4}); };
  $("#projbtn").onclick = () => {
    globe = !globe;
    map.setProjection({type: globe ? "globe" : "mercator"});
    $("#map").classList.toggle("flat", !globe);
    $("#projbtn").textContent = globe ? "Flat map" : "Globe";
  };

  map.on("style.load", () => {
    map.setProjection({type: "globe"});
    for (const [id, paint] of Object.entries(RECOLOR)) {
      if (map.getLayer(id)) for (const [p, v] of Object.entries(paint)) { try { map.setPaintProperty(id, p, v); } catch {} }
    }
    try { map.setSky({"sky-color": "#0a1630", "horizon-color": "#3ee6c4", "atmosphere-blend": ["interpolate", ["linear"], ["zoom"], 0, 1, 5, 0.6, 8, 0]}); } catch {}
    const style = map.getStyle();
    const firstSymbol = style.layers.find(l => l.type === "symbol")?.id;
    const srcId = style.sources.openmaptiles ? "openmaptiles" : Object.keys(style.sources).find(k => style.sources[k].type === "vector");
    if (srcId) {
      const notSea = ["!=", ["get", "maritime"], 1];
      const lvl = (...v) => ["all", ["in", ["get", "admin_level"], ["literal", v]], notSea];
      map.addLayer({id: "wrm-adm2", type: "line", source: srcId, "source-layer": "boundary",
        filter: lvl(2), paint: {"line-color": "#9fd8ff", "line-opacity": 0.55, "line-width": ["interpolate", ["linear"], ["zoom"], 1, 0.6, 8, 1.6]}}, firstSymbol);
      map.addLayer({id: "wrm-adm4", type: "line", source: srcId, "source-layer": "boundary", minzoom: 3,
        filter: lvl(3, 4), paint: {"line-color": "#7cb8ff", "line-opacity": 0.45, "line-width": ["interpolate", ["linear"], ["zoom"], 3, 0.6, 10, 1.6], "line-dasharray": [3, 2]}}, firstSymbol);
      map.addLayer({id: "wrm-adm6", type: "line", source: srcId, "source-layer": "boundary", minzoom: 7,
        filter: lvl(5, 6), paint: {"line-color": "#7cb8ff", "line-opacity": 0.35, "line-width": 1, "line-dasharray": [2, 2]}}, firstSymbol);
      // Municipalities: cities, towns and villages (OSM admin_level 7-8, in the tiles from zoom 12)
      map.addLayer({id: "wrm-adm8", type: "line", source: srcId, "source-layer": "boundary", minzoom: 10,
        filter: lvl(7, 8), paint: {"line-color": "#3ee6c4", "line-opacity": ["interpolate", ["linear"], ["zoom"], 10, 0.35, 13, 0.8], "line-width": ["interpolate", ["linear"], ["zoom"], 10, 0.8, 16, 2.2]}}, firstSymbol);
      // Sub-municipal (boroughs, former municipalities; admin_level 9-10, from zoom 13)
      map.addLayer({id: "wrm-adm10", type: "line", source: srcId, "source-layer": "boundary", minzoom: 12,
        filter: lvl(9, 10), paint: {"line-color": "#ffc24b", "line-opacity": 0.55, "line-width": 1, "line-dasharray": [1.5, 1.5]}}, firstSymbol);
    }
    map.addSource("wrm-tracks", {type: "geojson", data: tracks()});
    map.addLayer({id: "wrm-track", type: "line", source: "wrm-tracks", layout: {"line-cap": "round", "line-join": "round"},
      paint: {"line-color": COLORS.blue, "line-width": 2, "line-opacity": 0.75, "line-dasharray": [2, 1.5]}});
    map.addSource("wrm-events", {type: "geojson", data: geojson()});
    map.addLayer({id: "wrm-glow", type: "circle", source: "wrm-events", paint: {
      "circle-radius": ["*", ["get", "r"], 2.4], "circle-color": ["get", "color"], "circle-opacity": 0.18, "circle-blur": 0.8}});
    map.addLayer({id: "wrm-dot", type: "circle", source: "wrm-events", paint: {
      "circle-radius": ["get", "r"], "circle-color": ["get", "color"],
      "circle-opacity": ["case", ["==", ["get", "exact"], 1], 0.95, 0.2],
      "circle-stroke-color": ["case", ["==", ["get", "exact"], 1], "#ffffff", ["get", "color"]],
      "circle-stroke-width": ["case", ["==", ["get", "exact"], 1], 1, 2]}});
    map.addLayer({id: "wrm-sel", type: "circle", source: "wrm-events", filter: ["==", ["get", "id"], SEL || ""], paint: {
      "circle-radius": ["+", ["get", "r"], 7], "circle-color": "rgba(0,0,0,0)", "circle-stroke-color": "#ffffff", "circle-stroke-width": 2}});
    map.on("click", "wrm-dot", ev => {
      const id = ev.features[0].properties.id;
      if (!visible().some(e => e.id === id)) return;
      select(id, {fly: false});
      openPopup(DATA.events.find(x => x.id === id));
    });
    map.on("mouseenter", "wrm-dot", () => map.getCanvas().style.cursor = "pointer");
    map.on("mouseleave", "wrm-dot", () => map.getCanvas().style.cursor = "");
  });
}

load().catch(err => { console.error(err); $("#lock").hidden = false; $("#lockform").innerHTML = "<h2>Something went wrong</h2><p class='small'>Please reload the page.</p>"; });
})();
