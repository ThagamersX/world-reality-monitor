r"""Tests the AI step with a FAKE Claude client (no API key, no cost).
Use: python tests\ai_test.py"""
import json, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS
APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP))
import wrm_ai, wrm_drafts

REPORT = {"samenvatting": "Een aardbeving met kracht 6,3 trof Hualien.", "oordeel": "bevestigd", "zekerheid": 90,
          "claims": [{"claim": "Kracht 6,3", "status": "bevestigd", "bronnen": ["https://usgs/1"]},
                     {"claim": "Gebouwen beschadigd", "status": "onbevestigd", "bronnen": []}],
          "bronnen": [{"naam": "USGS", "url": "https://usgs/1", "soort": "officieel"}],
          "kopie_van_persbureau": False, "gevoelig": False, "gevoelig_reden": "", "aanbevolen_niveau": 2,
          "nog_te_controleren": ["Aantal gewonden"], "waarschuwingen": [],
          "tegenstrijdigheden": [{"claim": "Iedereen is geëvacueerd", "door": "Gemeente", "ander_bewijs": "Beelden tonen bewoners",
                                  "bronnen": []}]}
ARTICLE = {"titel": "Zware aardbeving in Taiwan", "intro": "Kern.", "artikel": "Tekst volgens USGS.",
           "tegenstrijdig": ["Gemeente zegt dat iedereen weg is, beelden tonen bewoners."], "nog_niet_bekend": ["Gewonden"], "videoscript": [{"tijd": "0-3 s", "beeld": "Kaart", "tekst": "Aardbeving"}],
           "youtube_titel": "T", "youtube_beschrijving": "B", "tiktok_tekst": "X", "hashtags": ["#taiwan"]}

class FakeMessages:
    def __init__(self): self.calls = []
    def create(self, **kw):
        self.calls.append(kw)
        usage = NS(input_tokens=40000, output_tokens=3000, cache_read_input_tokens=0, cache_creation_input_tokens=0,
                   server_tool_use=NS(web_search_requests=2 if "tools" in kw else 0))
        if "tools" in kw:
            assert kw["tools"][0]["type"] == "web_search_20260318"
            if len([c for c in self.calls if "tools" in c]) == 1:   # first call pauses
                return NS(model=kw["model"], stop_reason="pause_turn", usage=usage, content=[NS(type="text", text="...")])
            rep = dict(REPORT, gevoelig=("Sudan" in kw["messages"][0]["content"]))
            if "Sudan" in kw["messages"][0]["content"]:
                rep["oordeel"] = "grotendeels_bevestigd"
            return NS(model=kw["model"], stop_reason="tool_use", usage=usage,
                      content=[NS(type="tool_use", name="rapport_indienen", input=rep)])
        assert kw["output_config"]["format"]["type"] == "json_schema"
        return NS(model=kw["model"], stop_reason="end_turn", usage=usage, content=[NS(type="text", text=json.dumps(ARTICLE))])
fake = NS(beta=NS(messages=FakeMessages()))

def ev(head, urls, origins=2, level=2):
    return {"headline": head, "independent_origins": origins, "publication_level": level, "first_seen": "",
            "verification_status": "MEERDERE", "corroboration_score": 50, "topic": "disasters", "origins": {},
            "sensitive_words": [], "disputed_words": [], "first_source": "x", "first_source_lead_minutes": None,
            "leads": [{"title": head, "url": u, "publisher": "P", "reliability_tier": "B"} for u in urls]}

state = Path(tempfile.mkdtemp())
now = datetime(2026, 12, 15, 12, tzinfo=timezone.utc)
ENV = {"WRM_AI_ENABLED": "1", "WRM_AI_PLAN": "snel", "ANTHROPIC_API_KEY": "x", "WRM_AI_MONTHLY_BUDGET_USD": "40"}

# 1. Off by default
events = [ev("Taiwan quake", ["https://usgs/1", "https://bbc/1"])]
r = wrm_ai.run_ai(events, state, now, fake, env={})
assert r["result"].startswith("uit"), r; assert not fake.beta.messages.calls
r = wrm_ai.run_ai(events, state, now, fake, env={"WRM_AI_ENABLED": "1", "ANTHROPIC_API_KEY": "x"})
assert "WRM_AI_PLAN" in r["result"], r
print("OK off unless enabled + plan + key")

# 2. On: verifies 2+ source events, writes article, sensitive -> level 3, single-source skipped
events = [ev("Taiwan quake", ["https://usgs/1", "https://bbc/1"]),
          ev("Sudan drone attack", ["https://aj/2", "https://un/1"]),
          ev("Rumour", ["https://tg/1"], origins=1)]
r = wrm_ai.run_ai(events, state, now, fake, env=ENV)
print(r["result"])
assert events[0]["ai"]["oordeel"] == "bevestigd" and events[0]["ai"]["article"]["titel"]
assert events[1]["publication_level"] == 3, "AI flagged sensitive -> level 3"
assert "ai" not in events[2]
calls = fake.beta.messages.calls
assert all(c["model"] == "claude-haiku-5-5" and "fallbacks" not in c or c["model"] == "claude-sonnet-5-5" and c["fallbacks"] == "default" for c in calls)
assert "ANTHROPIC" not in json.dumps([c.get("system", "") for c in calls])
usage = json.loads((state / "ai_usage.json").read_text())
assert usage["days"]["2026-12-15"] == {"verifications": 2, "articles": 2}, usage
print("OK verify + write, spent $", usage["spent_usd"])

# 3. Next run: cached, no new calls; level never lowered
n = len(calls)
events2 = [ev("Taiwan quake", ["https://usgs/1", "https://new/9"]), ev("Sudan drone attack", ["https://aj/2"], level=2)]
wrm_ai.run_ai(events2, state, now, fake, env=ENV)
assert len(fake.beta.messages.calls) == n and events2[0]["ai"]["article"] and events2[1]["publication_level"] == 3
print("OK cache reused, no extra cost")

# 4. Budget stop
(state / "ai_cache.json").unlink()
usage["spent_usd"] = 39.95; (state / "ai_usage.json").write_text(json.dumps(usage))
r = wrm_ai.run_ai([ev("Other", ["https://o/1", "https://o/2"])], state, now, fake, env=ENV)
assert "maandbudget" in r["result"] and len(fake.beta.messages.calls) == n, r
print("OK budget cap stops calls:", r["result"])

# 5. Drafts and queue render
d = Path(tempfile.mkdtemp())
for e in events: e.setdefault("is_new", True); e["origins"] = {"p": {"name": "P", "tier": "B"}}
files = wrm_drafts.write_drafts(events, d, "x")
txt = (d / "AI_taiwan-quake.md").read_text()
assert "AI-CONCEPT" in txt and "VIDEOSCRIPT" in txt and "AI-verificatie" in txt
assert "niet overeenkomen" in txt and "Klopt niet met ander bewijs" in txt
# Prompts carry the neutral editorial rules (perpetrator, conflicts, own words)
for c in fake.beta.messages.calls:
    assert "officially confirmed" in c["system"] and "does not match other evidence" in c["system"]
assert any("our own words" in c["system"] for c in fake.beta.messages.calls)
for schema in (wrm_ai.VERIFY_TOOL["input_schema"], wrm_ai.WRITE_SCHEMA):
    assert sorted(schema["required"]) == sorted(schema["properties"]), "strict schema: all fields required"
q = wrm_drafts.review_queue(events, [], "now")
assert "AI-oordeel" in q
print("OK drafts + review queue")
