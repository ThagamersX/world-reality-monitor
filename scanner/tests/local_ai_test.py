r"""Tests the FREE local AI mode with a fake Ollama server (no Ollama needed).
Use: python tests\local_ai_test.py"""
import json, sys, tempfile, threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP)); sys.path.insert(0, str(Path(__file__).resolve().parent))
import wrm_ai
from ai_test import REPORT, ARTICLE, ev  # noqa: E402 (runs the paid-mode tests too)

seen = []
class Fake(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        seen.append(body)
        if body["model"] == "no-think-model" and "think" in body:
            self.send_response(400); self.end_headers(); self.wfile.write(b'{"error":"does not support thinking"}'); return
        out = REPORT if "oordeel" in body["format"]["properties"] else ARTICLE
        data = json.dumps({"message": {"role": "assistant", "content": json.dumps(out)}, "done": True}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(data)
    def log_message(self, *a): pass
srv = HTTPServer(("127.0.0.1", 0), Fake); threading.Thread(target=srv.serve_forever, daemon=True).start()

state = Path(tempfile.mkdtemp())
env = {"WRM_AI_ENABLED": "1", "WRM_AI_PLAN": "lokaal", "WRM_OLLAMA_MODEL": "test-model",
       "WRM_OLLAMA_URL": f"http://127.0.0.1:{srv.server_port}/api/chat"}
events = [ev("Taiwan quake", ["https://127.0.0.1:1/a", "https://127.0.0.1:1/b"])]
r = wrm_ai.run_ai(events, state, datetime(2026, 12, 15, tzinfo=timezone.utc), env=env)
assert "gratis met test-model" in r["result"], r
assert events[0]["ai"]["oordeel"] == "bevestigd" and events[0]["ai"]["article"]["titel"]
assert seen[0]["model"] == "test-model" and seen[0]["stream"] is False and seen[0]["format"]["type"] == "object"
assert "You can NOT search" in seen[0]["messages"][0]["content"]
print("OK local Ollama mode:", r["result"])

# A model without thinking support (like llama3.1) rejects "think": retried without it
env2 = dict(env, WRM_OLLAMA_MODEL="no-think-model")
events = [ev("Quake two", ["https://127.0.0.1:1/e", "https://127.0.0.1:1/f"])]
r = wrm_ai.run_ai(events, Path(tempfile.mkdtemp()), env=env2)
assert events[0]["ai"]["article"], r
print("OK model without thinking support works:", r["result"])

# Ollama not running -> scan continues, friendly message
env["WRM_OLLAMA_URL"] = "http://127.0.0.1:9/api/chat"
r = wrm_ai.run_ai([ev("Other", ["https://127.0.0.1:1/c", "https://127.0.0.1:1/d"])], Path(tempfile.mkdtemp()), env=env)
print("OK Ollama down handled:", r["result"])
