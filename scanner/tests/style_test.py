r"""Tests the house-style clean-up of AI drafts. Use: python tests\style_test.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from wrm_style import polish_text, polish_title, polish_article, find_tells

t = polish_text("Moreover, the quake \u2014 which struck at 14:30 \u2014 cut roads!! \U0001F30B **Officials** said 2020-2024.\n\n- item one\n- item two")
assert t == "The quake, which struck at 14:30, cut roads. Officials said 2020-2024.\n\n- item one\n- item two", t
assert polish_title("Strong quake hits Taiwan. #taiwan #news") == "Strong quake hits Taiwan"
a = polish_article({"titel": "X \U0001F525", "artikel": "A \u2014 B", "tegenstrijdig": ["C \u2014 D"], "videoscript": [{"tekst": "E!"}]})
assert a["titel"] == "X" and a["artikel"] == "A, B" and a["tegenstrijdig"] == ["C, D"] and a["videoscript"][0]["tekst"] == "E."
assert find_tells("Talks resumed amid tension \u2014 it underscores risks") == ["amid", "underscores", "em dash"]
assert find_tells("Police said two people were hurt.") == []
print("style_test: all ok")
