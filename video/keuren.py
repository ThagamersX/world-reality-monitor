#!/usr/bin/env python3
"""
WRM video's keuren: a small page on YOUR pc only (http://127.0.0.1:8090).

Watch each video, then click Goedkeuren or Afkeuren. Approved videos move to
output/goedgekeurd with the text to post. This program never uploads anything:
you upload the approved videos yourself to TikTok / YouTube.
"""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import sys
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

HERE = Path(__file__).resolve().parent
OUT = HERE / "output"
STATES = {"te_keuren": "Te keuren", "goedgekeurd": "Goedgekeurd", "afgekeurd": "Afgekeurd"}
MOVES = {"goedkeuren": "goedgekeurd", "afkeuren": "afgekeurd", "terug": "te_keuren"}
FILES = {"video.mp4": "video/mp4", "voorbeeld.jpg": "image/jpeg", "TE_POSTEN.txt": "text/plain; charset=utf-8"}
HOST, PORT = "127.0.0.1", 8090


def folders(state: str) -> list[Path]:
    d = OUT / state
    if not d.is_dir():
        return []
    return sorted((p for p in d.iterdir() if (p / "info.json").exists()), reverse=True)


def find(state: str, name: str) -> Path | None:
    """Only folders that really exist in that list (no tricks with ../ in the name)."""
    return next((p for p in folders(state) if p.name == name), None)


def read_info(p: Path) -> dict:
    try:
        return json.loads((p / "info.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def move(state: str, name: str, action: str) -> str:
    src = find(state, name)
    target = MOVES.get(action)
    if not src or not target or target == state:
        return "Niet gevonden."
    if (src / ".bezig").exists():
        return "Even wachten: deze video wordt nog opnieuw gemaakt."
    dest_dir = OUT / target
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / name
    if dest.exists():
        shutil.rmtree(dest)
    shutil.move(str(src), str(dest))
    info = read_info(dest)
    info["status"] = target
    info[f"{target}_op"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    (dest / "info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"goedgekeurd": "Goedgekeurd. Upload hem nu zelf (tekst staat klaar).",
            "afgekeurd": "Afgekeurd.", "te_keuren": "Teruggezet."}[target]


CSS = """
body{background:#05080c;color:#e5ecf5;font-family:Segoe UI,Arial,sans-serif;margin:0;padding:20px}
h1{font-size:22px;margin:0 0 6px} .sub{color:#9fb0c8;margin:0 0 16px}
nav a{color:#cbd5e1;margin-right:16px;text-decoration:none;padding:6px 12px;border-radius:8px;background:#1e293b}
nav a.on{background:#3ee6c4;color:#05080c}
.grid{display:flex;flex-wrap:wrap;gap:22px;margin-top:20px}
.card{background:#111a2e;border:1px solid #23314d;border-radius:14px;padding:14px;width:360px}
video{width:100%;border-radius:10px;background:#000;aspect-ratio:9/16}
h2{font-size:17px;margin:10px 0 4px} .meta{color:#9fb0c8;font-size:13px}
.warn{background:#7f1d1d;color:#fff;padding:6px 10px;border-radius:8px;font-size:13px;margin-top:8px}
button{border:0;border-radius:10px;padding:10px 14px;font-size:15px;cursor:pointer;margin:8px 6px 0 0;color:#fff}
.ok{background:#3ee6c4;color:#05080c}.no{background:#dc2626}.grey{background:#475569}
details{margin-top:8px;font-size:14px} pre{white-space:pre-wrap;background:#05080c;padding:8px;border-radius:8px}
.msg{background:#14532d;padding:10px 14px;border-radius:10px;margin-bottom:10px}
.copy{background:#334155;font-size:13px;padding:6px 10px}
a{color:#93c5fd} .tag{font-size:11px;background:#1e293b;border-radius:6px;padding:2px 6px;color:#cbd5e1}
.busy{background:#134e4a;padding:6px 10px;border-radius:8px;font-size:13px;margin-top:8px}
.rec{background:#0f1a24;border-radius:10px;padding:8px 10px} .script li{margin:4px 0}
"""

JS = """
function cp(id){navigator.clipboard.writeText(document.getElementById(id).innerText);}
let rec=null, chunks=[], blob=null, target=null;
async function recStart(btn, lijst, map){
  target={lijst, map, box: btn.closest('details')};
  try{ const s=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true}});
    chunks=[]; rec=new MediaRecorder(s); rec.ondataavailable=e=>chunks.push(e.data);
    rec.onstop=()=>{ s.getTracks().forEach(t=>t.stop()); blob=new Blob(chunks,{type:rec.mimeType||'audio/webm'});
      const a=target.box.querySelector('.preview'); a.src=URL.createObjectURL(blob); a.style.display='block';
      target.box.querySelector('.grey').style.display='inline-block'; };
    rec.start(); btn.textContent='Opname loopt...'; btn.disabled=true;
  }catch(e){ alert('Geen microfoon gevonden of geen toestemming: '+e); }
}
function recStop(){ if(rec&&rec.state==='recording'){ rec.stop();
  const b=target.box.querySelector('.ok'); b.textContent='Opnieuw opnemen'; b.disabled=false; } }
async function recSend(btn){
  if(!blob) return; btn.disabled=true; btn.textContent='Bezig met uploaden...';
  const r=await fetch('/opname?lijst='+encodeURIComponent(target.lijst)+'&map='+encodeURIComponent(target.map),
                      {method:'POST', body:blob, headers:{'Content-Type':'application/octet-stream'}});
  location.href='/?lijst='+target.lijst+'&melding='+encodeURIComponent(await r.text());
}
"""


def page(state: str, msg: str = "") -> str:
    tabs = " ".join(f'<a class="{"on" if s == state else ""}" href="/?lijst={s}">{t} ({len(folders(s))})</a>'
                    for s, t in STATES.items())
    cards = []
    any_busy = False
    for i, p in enumerate(folders(state)):
        info = read_info(p)
        n = quote(p.name)
        e = html.escape
        level3 = '<div class="warn">NIVEAU 3 - GEVOELIG: lees de bronnen zelf voor je goedkeurt.</div>' \
            if info.get("level") == 3 else ""
        kind = "" if info.get("kind") == "ai" else '<div class="warn">Sjabloon zonder AI: leest de originele kop.</div>'
        buttons = {
            "te_keuren": ("<button class=ok name=actie value=goedkeuren>Goedkeuren</button>"
                          "<button class=no name=actie value=afkeuren>Afkeuren</button>"),
            "goedgekeurd": ("<button class=grey name=actie value=terug>Terug naar te keuren</button>"
                            + ("<button class=grey name=actie value=open>Open map</button>" if os.name == "nt" else "")),
            "afgekeurd": "<button class=grey name=actie value=terug>Terug naar te keuren</button>",
        }[state]
        srcs = "".join(f'<li><a href="{e(s.get("url", ""))}" target="_blank" rel="noopener">'
                       f'{e(s.get("name", ""))}</a></li>' for s in info.get("sources", []))
        imgs = "".join(f'<li><a href="{e(m.get("page", ""))}" target="_blank" rel="noopener">{e(m.get("credit", ""))}</a>'
                       f' <span class=tag>{TAGS.get(m.get("label"), "archief")}</span></li>'
                       for m in info.get("media", [])) or "<li>Geen gevonden: de video gebruikt de kaart.</li>"
        not_used = "".join(f'<li><a href="{e(x.get("image", ""))}" target="_blank" rel="noopener">foto</a> uit '
                           f'<a href="{e(x.get("page", ""))}" target="_blank" rel="noopener">{e(x.get("publisher", ""))}</a></li>'
                           for x in info.get("not_used_photos", []))
        not_used_html = (f"<p><b>Foto's in de bronnen die we NIET mogen gebruiken</b> (auteursrecht van de krant of het "
                         f"persbureau; alleen met hun toestemming):</p><ul>{not_used}</ul>") if not_used else ""
        tags = " ".join(h if h.startswith("#") else f"#{h}" for h in info.get("hashtags", []))
        if any(m.get("label") == "source" for m in info.get("media", [])):
            level3 += ('<div class=warn>Bevat beelden uit de bronnen. Bekijk ze helemaal: geen doden, gewonden of '
                       'herkenbare slachtoffers, en klopt het beeld wel bij dit nieuws (niet oud of van elders)? '
                       'De bronvermelding staat in beeld, maar is geen toestemming van de maker.</div>')
        busy = (p / ".bezig").exists()
        err = info.get("opname_fout")
        script = "".join(f"<li>{e(l)}</li>" for l in info.get("lines", []))
        record = "" if state != "te_keuren" else f"""
 <details class=rec><summary>Zelf inspreken (klinkt het meest menselijk)</summary>
  <p class=meta>Lees deze zinnen rustig voor, met een kleine pauze na elke zin. Gebruik een headset of hou je gsm/microfoon dichtbij, in een stille kamer.</p>
  <ol class=script>{script}</ol>
  <button class=ok type=button onclick="recStart(this, '{state}', '{e(p.name)}')">Start opname</button>
  <button class=no type=button onclick="recStop()">Stop</button>
  <audio controls class=preview style="display:none;width:100%;margin-top:8px"></audio>
  <button class=grey type=button style="display:none" onclick="recSend(this)">Gebruik deze opname</button>
 </details>"""
        add_link = "" if state != "te_keuren" else f"""
 <details class=rec><summary>Beeld toevoegen (link van X, Telegram of Bluesky)</summary>
  <p class=meta>Plak de link van een post met een video of foto van DIT nieuws. Die komt vooraan in de video,
  met de naam van de maker in beeld. Controleer zelf of het beeld echt van deze gebeurtenis is.</p>
  <form method=post action="/actie"><input type=hidden name=lijst value="{state}"><input type=hidden name=map value="{e(p.name)}">
  <input type=hidden name=actie value=beeld><input name=link type=url required placeholder="https://x.com/.../status/..." style="width:100%;padding:8px;margin-bottom:8px">
  <button class=ok type=submit>Toevoegen en video opnieuw maken</button></form>
 </details>"""
        status_line = ('<div class=busy>Bezig met je stem in de video te zetten...</div>' if busy else
                       (f'<div class=warn>Mislukt: {e(err)}</div>' if err else ""))
        cards.append(f"""
<div class=card>
 <video controls preload=metadata poster="/bestand/{state}/{n}/voorbeeld.jpg?v={int((p / 'video.mp4').stat().st_mtime) if (p / 'video.mp4').exists() else 0}" src="/bestand/{state}/{n}/video.mp4?v={int((p / 'video.mp4').stat().st_mtime) if (p / 'video.mp4').exists() else 0}"></video>
 <h2>{e(info.get('title', p.name))}</h2>
 <div class=meta>{e(str(info.get('seconds', '?')))} s · stem: {e(info.get('voice', '?'))} · {e(info.get('verification_status') or '')} · gemaakt {e(info.get('made_at', ''))}</div>
 {level3}{kind}{status_line}
 <form method=post action="/actie">
  <input type=hidden name=lijst value="{state}"><input type=hidden name=map value="{e(p.name)}">
  {buttons}
 </form>{record}
 {add_link}
 <details {'open' if state == 'goedgekeurd' else ''}><summary>Tekst om te posten, bronnen en beelden</summary>
  <p><b>YouTube-titel</b> <button class=copy onclick="cp('yt{i}')">Kopieer</button></p><pre id=yt{i}>{e(info.get('youtube_title', '')[:95])}</pre>
  <p><b>Beschrijving</b> <button class=copy onclick="cp('ds{i}')">Kopieer</button></p><pre id=ds{i}>{e(info.get('description', ''))}</pre>
  <p><b>TikTok</b> <button class=copy onclick="cp('tt{i}')">Kopieer</button></p><pre id=tt{i}>{e(info.get('tiktok', ''))} {e(tags)}</pre>
  <p><b>Bronnen</b></p><ul>{srcs}</ul>
  <p><b>Beelden in de video</b></p><ul>{imgs}</ul>
  {not_used_html}
  <p><a href="/bestand/{state}/{n}/TE_POSTEN.txt" target="_blank">Alles + controlelijst (TE_POSTEN.txt)</a></p>
 </details>
</div>""")
        any_busy = any_busy or busy
    body = "".join(cards) or "<p>Niets in deze lijst.</p>"
    msg_html = f'<div class=msg>{html.escape(msg)}</div>' if msg else ""
    return f"""<!doctype html><html lang=nl><head><meta charset=utf-8><title>Globe Watch Now: video's keuren</title>
{'<meta http-equiv="refresh" content="5">' if any_busy else ''}<style>{CSS}</style><script>{JS}</script></head><body>
<h1>Globe Watch <span style="color:#3ee6c4">Now</span>: video's keuren</h1>
<p class=sub>Niets gaat vanzelf online. Goedgekeurde video's upload je zelf naar TikTok en YouTube.</p>
{msg_html}<nav>{tabs}</nav><div class=grid>{body}</div></body></html>"""


MAX_RECORDING = 40 * 1024 * 1024
TAGS = {"source": "uit de bron (auteursrecht bij de maker)", "event": "van de gebeurtenis, vrij te gebruiken"}


LINK_OK = re.compile(r"^https://(?:(?:www\.|mobile\.)?(?:x|twitter)\.com/\w+/status/\d+"
                     r"|t\.me/\w+/\d+|bsky\.app/profile/[^/\s]+/post/\w+)[^\s<>\"']*$")


def _with_recording(folder: Path) -> None:
    import maak_videos
    maak_videos.rerender_with_recording(folder, folder / "eigen_stem_opname.webm")


def _with_link(url: str):
    def run(folder: Path) -> None:
        import maak_videos
        if not maak_videos.rerender_with_link(folder, url):
            raise RuntimeError("geen bruikbare video of foto gevonden in die link (of hij staat er al in)")
    return run


def start_rerender(folder: Path, job=_with_recording) -> None:
    """Redraws the video in the background (the page refreshes until it is done)."""
    import threading
    (folder / ".bezig").write_text("1", encoding="utf-8")

    def work():
        info_path = folder / "info.json"
        try:
            job(folder)
            info = read_info(folder)
            info.pop("opname_fout", None)
        except Exception as exc:  # noqa: BLE001
            info = read_info(folder)
            info["opname_fout"] = f"{type(exc).__name__}: {exc}"[:200]
        finally:
            info_path.write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
            (folder / ".bezig").unlink(missing_ok=True)

    threading.Thread(target=work, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep the window quiet
        pass

    def _local_only(self) -> bool:
        """Blocks requests from other websites (only this page may press the buttons)."""
        ok_hosts = {f"{HOST}:{PORT}", f"localhost:{PORT}"}
        if self.headers.get("Host") not in ok_hosts:
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin in {f"http://{h}" for h in ok_hosts}

    def _send(self, code: int, body: bytes, ctype: str = "text/html; charset=utf-8", extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        if not self._local_only():
            return self._send(403, b"Alleen op deze pc.")
        u = urlparse(self.path)
        if u.path == "/":
            q = parse_qs(u.query)
            state = q.get("lijst", ["te_keuren"])[0]
            state = state if state in STATES else "te_keuren"
            return self._send(200, page(state, q.get("melding", [""])[0]).encode("utf-8"))
        parts = [unquote(x) for x in u.path.split("/") if x]   # (query ?v=... only busts the browser cache)
        if len(parts) == 4 and parts[0] == "bestand" and parts[1] in STATES and parts[3] in FILES:
            folder = find(parts[1], parts[2])
            if folder and (folder / parts[3]).exists():
                return self._file(folder / parts[3], FILES[parts[3]])
        self._send(404, b"Niet gevonden.")

    do_HEAD = do_GET

    def _file(self, path: Path, ctype: str):
        size = path.stat().st_size
        start, end = 0, size - 1
        rng = self.headers.get("Range", "")
        if rng.startswith("bytes="):  # lets the video player jump around
            a, _, b = rng[6:].partition("-")
            try:
                start = int(a) if a else max(0, size - int(b))
                end = min(int(b), size - 1) if a and b else end
            except ValueError:
                start, end = 0, size - 1
        if start > end or start >= size:
            return self._send(416, b"", extra={"Content-Range": f"bytes */{size}"})
        with path.open("rb") as f:
            f.seek(start)
            data = f.read(end - start + 1)
        extra = {"Accept-Ranges": "bytes"}
        if rng:
            extra["Content-Range"] = f"bytes {start}-{end}/{size}"
        self._send(206 if rng else 200, data, ctype, extra)

    def do_POST(self):  # noqa: N802
        if not self._local_only():
            return self._send(403, b"Alleen op deze pc.")
        n = int(self.headers.get("Content-Length") or 0)
        u = urlparse(self.path)
        if u.path == "/opname":
            q = parse_qs(u.query)
            folder = find("te_keuren", q.get("map", [""])[0])
            if not folder or n <= 0 or n > MAX_RECORDING:
                self.rfile.read(min(n, MAX_RECORDING))
                return self._send(400, "Opname niet ontvangen.".encode(), "text/plain; charset=utf-8")
            if (folder / ".bezig").exists():
                return self._send(409, "Deze video wordt al opnieuw gemaakt.".encode(), "text/plain; charset=utf-8")
            (folder / "eigen_stem_opname.webm").write_bytes(self.rfile.read(n))
            start_rerender(folder)
            return self._send(200, "Opname ontvangen. De video wordt opnieuw gemaakt met jouw stem (duurt ongeveer "
                                   "een minuut).".encode(), "text/plain; charset=utf-8")
        form = parse_qs(self.rfile.read(min(n, 10000)).decode("utf-8", "replace"))
        state = form.get("lijst", [""])[0]
        name = form.get("map", [""])[0]
        action = form.get("actie", [""])[0]
        if state not in STATES:
            return self._send(400, b"Foute aanvraag.")
        if action == "beeld":
            folder = find(state, name) if state == "te_keuren" else None
            link = form.get("link", [""])[0].strip()
            if not folder or not LINK_OK.match(link):
                msg = "Die link kan ik niet gebruiken. Plak een link naar een post op X, Telegram (t.me) of Bluesky."
            elif (folder / ".bezig").exists():
                msg = "Deze video wordt al opnieuw gemaakt. Even wachten."
            else:
                start_rerender(folder, _with_link(link))
                msg = "Beeld wordt opgehaald en de video opnieuw gemaakt (duurt ongeveer een minuut)."
        elif action == "open":
            folder = find(state, name)
            if folder and os.name == "nt":
                os.startfile(str(folder))  # noqa: S606 - opens Windows Explorer on that folder
            msg = "Map geopend in Verkenner."
        else:
            msg = move(state, name, action)
        self.send_response(303)
        self.send_header("Location", f"/?lijst={state}&melding={quote(msg)}")
        self.end_headers()


def main() -> int:
    for s in STATES:
        (OUT / s).mkdir(parents=True, exist_ok=True)
    try:
        server = ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError:
        print(f"[INFO] Het keurscherm draait al. Open http://{HOST}:{PORT}")
        webbrowser.open(f"http://{HOST}:{PORT}")
        return 0
    url = f"http://{HOST}:{PORT}"
    print(f"[OK] Keurscherm: {url}  (sluit dit venster om te stoppen)")
    if "--geen-browser" not in sys.argv:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
