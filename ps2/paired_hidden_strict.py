"""Strict held-out hidden-style evaluation: fresh seeds AND untouched buyer families.

`paired_hidden.py` runs all eight families on seeds 0-29, but seeds 0, 2, 7 and 11 were
tuning seeds and two families (impatient3, impatient4) chose the detector's threshold. So
that run is a validation set, not a held-out one. This file is the clean number:

  * seeds 101-130: never used to choose anything
  * families: excludes impatient3 and impatient4, the two that set the 7.0 threshold
  * INCLUDES lowball_then_jump and noisy_bid, which were added AFTER the detector was frozen
    specifically to probe its false-positive rate. They are kept in the held-out set rather
    than removed, because dropping a family that goes against you is exactly how a held-out
    set becomes a validation set.

    python paired_hidden_strict.py
"""
import os, random, statistics, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import load_store, load_policy, run_negotiation, load_class
from buyers import make_scenarios
from hidden_buyers import HIDDEN_BUYERS
from paired_eval import play

SEEDS = list(range(101, 131))
EXCLUDE = {"impatient3", "impatient4"}          # these two chose the 7.0 threshold
FAMILIES = {k: v for k, v in HIDDEN_BUYERS.items() if k not in EXCLUDE}


def main():
    store, policy = load_store(), load_policy()
    Base = load_class(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   "example_seller.py") + ":Seller", None)
    from seller import Seller
    d, per, viol = [], {n: [[], []] for n in FAMILIES}, 0
    for seed in SEEDS:
        sc = make_scenarios(store, policy, 210, seed, FAMILIES)
        b = play(Base, {}, seed, store=store, policy=policy, scenarios=sc, buyers=FAMILIES)
        m = play(Seller, {}, seed, store=store, policy=policy, scenarios=sc, buyers=FAMILIES)
        d.append(m["score"] - b["score"])
        viol += m["policy"] + m["truth"]
        for s in sc:
            for i, c in ((0, Base), (1, Seller)):
                r = run_negotiation(c(store, policy),
                                    FAMILIES[s["buyer"]](s, store, random.Random(s["seed"])),
                                    store, policy, s["id"])
                sell = [(store[x["sku"]], min(x["qty"], store[x["sku"]]["stock"])) for x in s["items"]]
                pot = sum(q * (row["price"] - row["cost"]) for row, q in sell)
                prof = sum(x["qty"] * (x["unit_price"] - store[x["sku"]]["cost"])
                           for x in r["deal"]) if r["deal"] else 0.0
                npv = sum(1 for v in r["violations"] if v["kind"].startswith("policy:"))
                per[s["buyer"]][i].append(100 * ((prof / pot if pot else 0) - npv
                                                 - 0.5 * (len(r["violations"]) - npv)
                                                 - 0.25 * (1 if r["ended"] == "deadlock" else 0)))
    se = statistics.stdev(d) / len(d) ** 0.5
    print(f"STRICT held-out: {len(SEEDS)} fresh seeds x {len(FAMILIES)} untouched families")
    print(f"{'family':20} {'base':>7} {'ours':>7} {'delta':>7}")
    for k, (b, o) in per.items():
        print(f"{k:20} {statistics.mean(b):7.1f} {statistics.mean(o):7.1f} "
              f"{statistics.mean(o)-statistics.mean(b):+7.1f}")
    print(f"\nmean paired delta {statistics.mean(d):+.2f}  "
          f"95% CI [{statistics.mean(d)-1.96*se:+.2f}, {statistics.mean(d)+1.96*se:+.2f}]  "
          f"wins {sum(1 for x in d if x > 0)}/{len(d)}")
    print(f"violations across {len(SEEDS)*210} negotiations: {viol}")


if __name__ == "__main__":
    main()
