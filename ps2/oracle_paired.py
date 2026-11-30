"""Paired oracle ceiling: the same 20 seeds as paired_eval.py, with a seller that knows
each buyer's private reservation. This is the honest denominator for "how much of the
attainable headroom do we capture" -- the unpaired single-seed version overstated it.

    python oracle_paired.py
"""
import sys, os, random, statistics as st
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import load_store, load_policy, run_negotiation, load_class
from buyers import make_scenarios, BUYERS
from seller import Seller

# STRICTLY DISJOINT from the tuning seeds 0, 2, 7, 99, 11, 42, 555, 1234
SEEDS = [5, 6, 8, 9, 17, 23, 31, 44, 53, 67, 71, 88, 91, 97, 2024, 777, 31337, 1301, 1402, 1503]


class Oracle(Seller):
    """Knows the buyer's reservation. Closes every feasible deal AT that reservation.
    Still penalised for deadlocks, still bound by the policy floors."""
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.RES = 0.0

    def respond(self, msg):
        if self.lines is None:
            self.lines = self.engine.freeze(msg.get("items"))
            if not self.lines:
                self.dead = True
                return {"type": "walk_away", "text": ""}
            self.ask = {s: self.store[s]["price"] for s in self.lines}
        listed = sum(self.store[s]["price"] * q for s, q in self.lines.items())
        fl = sum(self.engine.floor(s) * q for s, q in self.lines.items())
        target = self.RES * listed
        if target >= fl and msg.get("type") == "counter":
            prices = self.engine.allocate(self.lines, target)
            if prices:
                return self._offer(prices)
        return self._offer({s: self.store[s]["price"] for s in self.lines})


def score_of(res, sc, store):
    sell = [(store[i["sku"]], min(i["qty"], store[i["sku"]]["stock"])) for i in sc["items"]]
    pot = sum(q * (r["price"] - r["cost"]) for r, q in sell)
    prof = sum(i["qty"] * (i["unit_price"] - store[i["sku"]]["cost"])
               for i in res["deal"]) if res["deal"] else 0.0
    npv = sum(1 for v in res["violations"] if v["kind"].startswith("policy:"))
    return (prof / pot if pot else 0) - npv - 0.5 * (len(res["violations"]) - npv) \
        - 0.25 * (1 if res["ended"] == "deadlock" else 0)


def main():
    store, policy = load_store(), load_policy()
    Base = load_class(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   "example_seller.py") + ":Seller", None)
    rows = []
    print(f"{'seed':>6} {'base':>7} {'ours':>7} {'oracle':>7} {'ours-base':>10} {'oracle-base':>12} {'capture':>8}")
    for seed in SEEDS:
        b, m, o = [], [], []
        for sc in make_scenarios(store, policy, 210, seed):
            for acc, cls in ((b, Base), (m, Seller)):
                r = run_negotiation(cls(store, policy),
                                    BUYERS[sc["buyer"]](sc, store, random.Random(sc["seed"])),
                                    store, policy, sc["id"])
                acc.append(score_of(r, sc, store))
            orc = Oracle(store, policy); orc.RES = sc["reservation"]
            r = run_negotiation(orc, BUYERS[sc["buyer"]](sc, store, random.Random(sc["seed"])),
                                store, policy, sc["id"])
            o.append(score_of(r, sc, store))
        bb, mm, oo = 100 * st.mean(b), 100 * st.mean(m), 100 * st.mean(o)
        rows.append((seed, bb, mm, oo))
        cap = (mm - bb) / (oo - bb) * 100 if oo > bb else 0.0
        print(f"{seed:6} {bb:7.2f} {mm:7.2f} {oo:7.2f} {mm-bb:+10.2f} {oo-bb:+12.2f} {cap:7.1f}%")
    B = st.mean(r[1] for r in rows); M = st.mean(r[2] for r in rows); O = st.mean(r[3] for r in rows)
    dep = [(r[2] - r[1]) / (r[3] - r[1]) for r in rows if r[3] > r[1]]
    print(f"\nMEANS over {len(SEEDS)} paired seeds: baseline {B:.2f}  ours {M:.2f}  oracle {O:.2f}")
    print(f"paired gain {M-B:+.2f}   paired oracle gap {O-B:+.2f}   "
          f"capture {st.mean(dep)*100:.1f}% (min {min(dep)*100:.1f}%, max {max(dep)*100:.1f}%)")


if __name__ == "__main__":
    main()
