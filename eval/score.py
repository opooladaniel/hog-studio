"""Score the scene AI on short passages with known answers: python eval/score.py heldout.json --planner good"""
import argparse
import json
import time
from pathlib import Path

from hogstudio import director, scenes
from hogstudio.library import home

p = argparse.ArgumentParser()
p.add_argument("file")
p.add_argument("--planner", choices=["good", "small", "words"], default="good")
a = p.parse_args()
tests = json.loads((Path(__file__).parent / a.file).read_text(encoding="utf-8"))
ai = None if a.planner == "words" else director.Director(home())
if ai:
    ai.load(a.planner, lambda text, part: None)
right, began = dict(place=0, time=0, weather=0, people=0), time.time()
for t in tests:
    lines = [dict(start=0, end=1, text="Title", para=-1)] + [dict(start=i * 4 + 1, end=i * 4 + 4, text=x, para=i) for i, x in enumerate(t["text"].split("\n"))]
    if ai:
        found = max(ai.plan(lines, {}, title="A story")[0], key=lambda s: s["place"] in t["place"])
        found["people"] = len(found["people"])
    else:
        found = scenes.plan(lines, 30)[0]
    ok = dict(place=found["place"] in t["place"], time=found["time"] in t["time"], weather=found["weather"] in t["weather"], people=t["people"][0] <= found["people"] <= t["people"][1])
    for k in ok:
        right[k] += ok[k]
    print(t["id"], found.get("where", ""), found["place"], "" if all(ok.values()) else f"wrong: {[k for k in ok if not ok[k]]}", flush=True)
print(a.planner, right, "of", len(tests), f"in {time.time() - began:.0f} s")
if ai:
    ai.stop()
