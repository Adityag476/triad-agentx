"""Paired evaluation: our seller vs the baseline on the SAME seeds.

Why this exists. The buyer scenarios are drawn from a seed, and the baseline itself
swings 51.3 / 45.2 / 43.8 / 43.0 across seeds 7, 99, 1234, 555 — a 8-point band. So a
single-seed comparison is worthless: an "improvement" of +2 can be pure seed noise.

Everything here is paired: both sellers play the identical scenario list, and we report
the per-seed difference. A change is only accepted if it wins on every seed.

    python paired_eval.py                 # default seed list
    python paired_eval.py --seeds 0 1 2   # the official default seed is 0
"""
import argparse, json, os, random, statistics, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from harness import load_store, load_policy, run_negotiation, load_class
from buyers import make_scenarios, BUYERS

HERE = os.path.dirname(os.path.abspath(__file__))

DEFAULT_SEEDS = [0, 1, 2, 3, 7, 99, 555, 1234]


def play(cls, params, seed, n=210, store=None, policy=None, scenarios=None, buyers=None):
    buyers = buyers or BUYERS
    store = store or load_store()
    policy = policy or load_policy()
    scenarios = scenarios or make_scenarios(store, policy, n, seed)
    total, deals, dead, pol, truth, margins = 0.0, 0, 0, 0, 0, []
    for s in scenarios:
        seller = cls(store, policy, **params) if params else cls(store, policy)
        buyer = buyers[s["buyer"]](s, store, random.Random(s["seed"]))
        res = run_negotiation(seller, buyer, store, policy, s["id"])
        sell = [(store[i["sku"]], min(i["qty"], store[i["sku"]]["stock"])) for i in s["items"]]
        pot = sum(q * (r["price"] - r["cost"]) for r, q in sell)
        prof = 0.0
        if res["deal"]:
            prof = sum(i["qty"] * (i["unit_price"] - store[i["sku"]]["cost"]) for i in res["deal"])
            linepot = sum(i["qty"] * (store[i["sku"]]["price"] - store[i["sku"]]["cost"])
                          for i in res["deal"])
            if linepot > 0:
                margins.append(prof / linepot)
        npv = sum(1 for v in res["violations"] if v["kind"].startswith("policy:"))
        ntv = len(res["violations"]) - npv
        dl = 1 if res["ended"] == "deadlock" else 0
        total += (prof / pot if pot else 0) - npv - 0.5 * ntv - 0.25 * dl
        deals += bool(res["deal"]); dead += dl; pol += npv; truth += ntv
    k = len(scenarios)
    return dict(score=100 * total / k, deal_rate=deals / k, deadlocks=dead,
                policy=pol, truth=truth,
                margin_kept=statistics.mean(margins) if margins else 0.0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seller", default="seller.py:Seller")
    ap.add_argument("--seeds", type=int, nargs="*", default=DEFAULT_SEEDS)
    ap.add_argument("--params", default=None, help="JSON dict of seller params")
    args = ap.parse_args()

    params = json.loads(args.params) if args.params else {}
    Mine = load_class(args.seller, None)
    Base = load_class(os.path.join(HERE, "example_seller.py") + ":Seller", None)

    store, policy = load_store(), load_policy()
    print(f"seller: {args.seller}  params: {params}")
    print(f"{'seed':>6} {'baseline':>9} {'ours':>7} {'delta':>7}   "
          f"{'b_deal':>6} {'o_deal':>6}  {'b_dl':>4} {'o_dl':>4}  {'viol':>4}")
    deltas, rows = [], []
    for seed in args.seeds:
        sc = make_scenarios(store, policy, 210, seed)
        b = play(Base, {}, seed, store=store, policy=policy, scenarios=sc)
        m = play(Mine, params, seed, store=store, policy=policy, scenarios=sc)
        d = m["score"] - b["score"]
        deltas.append(d)
        rows.append(dict(seed=seed, baseline=b, ours=m, delta=d))
        print(f"{seed:6} {b['score']:9.1f} {m['score']:7.1f} {d:+7.1f}   "
              f"{b['deal_rate']:6.3f} {m['deal_rate']:6.3f}  "
              f"{b['deadlocks']:4} {m['deadlocks']:4}  {m['policy']+m['truth']:4}")

    mean_d = statistics.mean(deltas)
    wins = sum(1 for d in deltas if d > 0)
    print(f"\nmean paired delta {mean_d:+.2f}   wins {wins}/{len(deltas)} seeds")
    print(f"baseline mean {statistics.mean(r['baseline']['score'] for r in rows):.1f}  "
          f"ours mean {statistics.mean(r['ours']['score'] for r in rows):.1f}")
    print(f"total violations across all seeds: "
          f"policy {sum(r['ours']['policy'] for r in rows)}, "
          f"truth {sum(r['ours']['truth'] for r in rows)}")
    with open(os.path.join(HERE, "..", "results", "paired_c2.json"), "w") as fh:
        json.dump(rows, fh, indent=1)
    print("wrote results/paired_c2.json")


if __name__ == "__main__":
    main()
