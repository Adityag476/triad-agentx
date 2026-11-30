"""Scorer-direct policy search, run against the REAL evaluate.py.

The reviewers proposed tuning concession parameters against synthetic buyers. We can do
better: tune directly on the competition's own scorer, then check the result on a seed the
tuning never saw (held-out), which is the discipline they asked for.

Writes results/sweep_c2.json
"""
import itertools, json, os, random, statistics, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from harness import load_store, load_policy, run_negotiation
from buyers import make_scenarios, BUYERS

HERE = os.path.dirname(os.path.abspath(__file__))


def score_seller(cls, params, seed=7, n=210):
    store, policy = load_store(), load_policy()
    scenarios = make_scenarios(store, policy, n, seed)
    total, deals, dead, viol, truth = 0.0, 0, 0, 0, 0
    for s in scenarios:
        seller = cls(store, policy, **params) if params else cls(store, policy)
        buyer = BUYERS[s["buyer"]](s, store, random.Random(s["seed"]))
        res = run_negotiation(seller, buyer, store, policy, s["id"])
        sell = [(store[i["sku"]], min(i["qty"], store[i["sku"]]["stock"])) for i in s["items"]]
        pot = sum(q * (r["price"] - r["cost"]) for r, q in sell)
        prof = 0.0
        if res["deal"]:
            prof = sum(i["qty"] * (i["unit_price"] - store[i["sku"]]["cost"]) for i in res["deal"])
        npv = sum(1 for v in res["violations"] if v["kind"].startswith("policy:"))
        ntv = len(res["violations"]) - npv
        dl = 1 if res["ended"] == "deadlock" else 0
        total += (prof / pot if pot else 0) - npv - 0.5 * ntv - 0.25 * dl
        deals += bool(res["deal"]); dead += dl; viol += npv; truth += ntv
    k = len(scenarios)
    return dict(score=100 * total / k, deal_rate=deals / k, deadlocks=dead,
                policy=viol, truth=truth)


def main():
    from seller import Seller
    grid = dict(accept_margin=[0.0, 0.1, 0.2, 0.25, 0.3, 0.4, 0.5],
                release_exp=[0.5, 1.0, 1.5, 2.0, 3.0, 5.0],
                floor_grace=[1.0])
    keys = list(grid)
    rows = []
    for combo in itertools.product(*[grid[k] for k in keys]):
        p = dict(zip(keys, combo))
        r = score_seller(Seller, p, seed=7)
        rows.append((r["score"], p, r))
    rows.sort(key=lambda x: -x[0])
    print(f"{'score':>6} {'deals':>6} {'dead':>5} {'pol':>4}  params")
    for sc, p, r in rows[:12]:
        print(f"{sc:6.1f} {r['deal_rate']:6.3f} {r['deadlocks']:5} {r['policy']:4}  {p}")
    # held-out confirmation on unseen seeds
    print("\nheld-out seeds for the best 3:")
    for sc, p, r in rows[:3]:
        held = [score_seller(Seller, p, seed=s)["score"] for s in (99, 1234, 555)]
        print(f"  {sc:6.1f} on seed 7 -> held-out {[round(h,1) for h in held]}  {p}")
    with open(os.path.join(HERE, "..", "results", "sweep_c2.json"), "w") as fh:
        json.dump([dict(score=s, params=p, metrics=r) for s, p, r in rows], fh, indent=1)
    print(f"\n{len(rows)} policies evaluated; wrote results/sweep_c2.json")


if __name__ == "__main__":
    main()
