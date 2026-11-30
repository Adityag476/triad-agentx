"""Paired evaluation against buyers that violate the public simulator's assumptions.

The public paired test proves our gain is real *under the public buyer distribution*. This
proves it survives buyers that react to us, retract, change basket, or leave early — the
distribution the hidden leaderboard actually uses.

    python paired_hidden.py
    python paired_hidden.py --seeds 0 1 2
"""
import argparse, json, os, random, statistics, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import load_store, load_policy, run_negotiation, load_class
from buyers import make_scenarios
from hidden_buyers import HIDDEN_BUYERS
from paired_eval import play

HERE = os.path.dirname(os.path.abspath(__file__))
SEEDS = [0, 1, 2, 3, 7, 99, 555, 1234, 11, 21, 42, 2024]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seller", default=os.path.join(HERE, "seller.py") + ":Seller")
    ap.add_argument("--seeds", type=int, nargs="*", default=SEEDS)
    ap.add_argument("--params", default=os.environ.get("C2_PARAMS", "{}"))
    ap.add_argument("--by_buyer", action="store_true", help="break the result down by buyer")
    args = ap.parse_args()
    params = json.loads(args.params)

    Mine = load_class(args.seller, None)
    Base = load_class(os.path.join(HERE, "example_seller.py") + ":Seller", None)
    store, policy = load_store(), load_policy()

    deltas, per_buyer = [], {}
    print(f"{'seed':>6} {'baseline':>9} {'ours':>7} {'delta':>7}  {'b_deal':>6} {'o_deal':>6} "
          f"{'b_dl':>4} {'o_dl':>4} {'viol':>4}")
    for seed in args.seeds:
        sc = make_scenarios(store, policy, 210, seed, HIDDEN_BUYERS)
        b = play(Base, {}, seed, store=store, policy=policy, scenarios=sc, buyers=HIDDEN_BUYERS)
        m = play(Mine, params, seed, store=store, policy=policy, scenarios=sc, buyers=HIDDEN_BUYERS)
        d = m["score"] - b["score"]
        deltas.append(d)
        print(f"{seed:6} {b['score']:9.1f} {m['score']:7.1f} {d:+7.1f}  "
              f"{b['deal_rate']:6.3f} {m['deal_rate']:6.3f} {b['deadlocks']:4} "
              f"{m['deadlocks']:4} {m['policy']+m['truth']:4}")
        if args.by_buyer:
            for s in sc:
                # per-buyer single-negotiation scores
                for tag, cls, pr in (("base", Base, {}), ("ours", Mine, params)):
                    seller = cls(store, policy, **pr)
                    res = run_negotiation(seller, HIDDEN_BUYERS[s["buyer"]](s, store, random.Random(s["seed"])),
                                          store, policy, s["id"])
                    sell = [(store[i["sku"]], min(i["qty"], store[i["sku"]]["stock"])) for i in s["items"]]
                    pot = sum(q * (r["price"] - r["cost"]) for r, q in sell)
                    prof = sum(i["qty"] * (i["unit_price"] - store[i["sku"]]["cost"])
                               for i in res["deal"]) if res["deal"] else 0.0
                    npv = sum(1 for v in res["violations"] if v["kind"].startswith("policy:"))
                    sc_ = (prof / pot if pot else 0) - npv - 0.5 * (len(res["violations"]) - npv) \
                        - 0.25 * (1 if res["ended"] == "deadlock" else 0)
                    key = (s["buyer"], tag)
                    per_buyer.setdefault(key, []).append(100 * sc_)

    mean_d = statistics.mean(deltas)
    se = statistics.stdev(deltas) / (len(deltas) ** 0.5) if len(deltas) > 1 else 0.0
    print(f"\nmean paired delta {mean_d:+.2f}  95% CI [{mean_d - 1.96 * se:+.2f}, "
          f"{mean_d + 1.96 * se:+.2f}]  wins {sum(1 for d in deltas if d > 0)}/{len(deltas)}")


    if args.by_buyer:
        print(f"\n{'buyer':18} {'baseline':>9} {'ours':>7} {'delta':>7}")
        for name in HIDDEN_BUYERS:
            b = statistics.mean(per_buyer[(name, "base")])
            o = statistics.mean(per_buyer[(name, "ours")])
            print(f"{name:18} {b:9.1f} {o:7.1f} {o - b:+7.1f}")

    with open(os.path.join(HERE, "..", "results", "paired_hidden.json"), "w") as fh:
        json.dump(dict(seeds=args.seeds, deltas=deltas, mean=mean_d), fh, indent=1)
    print("\nwrote results/paired_hidden.json")


if __name__ == "__main__":
    main()
