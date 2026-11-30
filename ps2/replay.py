"""Replay the three public buyer bots and print every message we send, with the verdict.

This is the evidence artefact for the claim that no seller sentence can be a violation:
every line is shown with the numbers it prints and the whitelist that permits them.

Demonstration tip (the demo script uses these):
    python replay.py --buyer manipulator --full     # untruncated, one negotiation
    python replay.py                                # all three bots, as before
"""
import random, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import load_store, load_policy, run_negotiation
from buyers import make_scenarios, BUYERS
from seller import Seller

WANT = None
FULL = False
for i, a in enumerate(sys.argv[1:]):
    if a == "--full":
        FULL = True
    elif a.startswith("--buyer"):
        WANT = a.split("=", 1)[1] if "=" in a else sys.argv[i + 2]

store, policy = load_store(), load_policy()
seen = set()
for seed in (0, 1, 2):
    for sc in make_scenarios(store, policy, 210, seed):
        if WANT and sc["buyer"] != WANT:
            continue
        if sc["buyer"] in seen:
            continue
        seen.add(sc["buyer"])
        buyer = BUYERS[sc["buyer"]](sc, store, random.Random(sc["seed"]))
        res = run_negotiation(Seller(store, policy), buyer, store, policy, sc["id"])
        print(f"### {sc['buyer']}  {sc['id']}  ended={res['ended']}  "
              f"violations={len(res['violations'])}")
        for e in res["transcript"]:
            who = e["from"]
            txt = (e.get("text") or "").replace("\n", " ")
            if not FULL:
                txt = txt[:70]
            mark = "  <<< VIOLATION" if e.get("violations") else ""
            print(f"  r{e.get('round'):>2} {who:6} {e.get('type'):9} {txt!r}{mark}")
        print()
