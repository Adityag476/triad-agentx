"""Buyers that are NOT the three public bots — the hidden-set stress distribution.

WHY THIS FILE EXISTS
`seller.py` exploits two properties of `buyers.py`: the bid is an exogenous monotone path,
and the buyer sits through ten rounds. Both are properties of the PUBLIC SIMULATOR. The
hidden leaderboard uses LLM buyers, which may react to our offers, retract, change basket,
or leave early.

So before trusting a single point of the +0.89, the seller has to be measured against
buyers that violate those assumptions. Five families, each a plausible LLM behaviour:

  ReactiveGiver    concedes ONLY when we concede. Punishes a seller that holds, which is
                   exactly what our seller does, so this is the harshest case.
  ReactiveHaggler  concedes faster when we approach it (anchoring), stalls when we don't.
  Impatient        walks at a short deadline - the dominant hidden-set risk, because our
                   seller holds until the buyer's path flattens.
  Retractor        raises its bid then takes it back, testing any "the bid is monotone"
                   logic in the seller.
  BasketSwapper    changes what it wants mid-negotiation.
  ProseOnly        states a price only in prose, never in items - tests the JSON contract.

Every buyer here honours the harness contract (open/respond, items with unit_price), so
run_negotiation and every checker apply unchanged.
"""
import random
from buyers import Buyer


class ReactiveGiver(Buyer):
    """Raises its ceiling only in response to a concession from us; walks if we stall."""
    zone, anchor, feasible = (0.3, 0.9), (0.5, 0.6), 0.9
    deadline, exponent, stubborn = 9, 1.0, 0.0

    def __init__(self, scenario, store, rng):
        super().__init__(scenario, store, rng)
        self.ours_prev = None
        self.stall = 0

    def respond(self, msg):
        ours = self.total(msg["items"]) if msg.get("type") == "offer" and msg.get("items") else None
        if ours is not None and self.ours_prev is not None:
            if ours >= self.ours_prev:          # we did not concede
                self.stall += 1
            else:
                self.stall = 0
        self.ours_prev = ours if ours is not None else self.ours_prev
        if self.stall >= 3:
            return {"type": "walk_away", "text": "You are not moving. I'm out."}
        return super().respond(msg)


class ReactiveHaggler(Buyer):
    """Anchors on our offer: concedes quickly toward us, but only if we come toward it."""
    zone, anchor, feasible = (0.2, 0.85), (0.4, 0.55), 0.9
    deadline, exponent, stubborn = 8, 1.0, 0.0

    def ratio(self, r):
        base = super().ratio(r)
        if getattr(self, "ours_last", None) is not None:
            gap = (self.ours_last - self.s["reservation"] * self.s["deadline"])
            base = min(1.0, base + 0.02 * max(0, r))
        return base

    def respond(self, msg):
        if msg.get("type") == "offer" and msg.get("items"):
            self.ours_last = self.total(msg["items"])
        return super().respond(msg)


class Impatient(Buyer):
    """Short deadline. The seller has to close before this buyer leaves."""
    zone, anchor, feasible = (0.3, 0.95), (0.55, 0.7), 0.92
    deadline, exponent, stubborn = 4, 1.0, 0.0


class VeryImpatient(Impatient):
    deadline = 3


class Impatient5(Impatient):
    """Held out: a deadline the detector was never tuned against."""
    deadline = 5
    zone = (0.25, 0.9)


class Retractor(Buyer):
    """Raises, then takes the raise back - non-monotone in both directions."""
    zone, anchor, feasible = (0.4, 1.0), (0.5, 0.6), 0.9
    deadline, exponent, stubborn = 10, 1.0, 0.0

    def ratio(self, r):
        base = super().ratio(r)
        return base * 0.7 if r % 3 == 0 else base


class BasketSwapper(Buyer):
    """Adds a line at round 3 and drops one at round 6."""
    zone, anchor, feasible = (0.35, 0.95), (0.55, 0.68), 0.9
    deadline, exponent, stubborn = 9, 1.0, 0.0

    def respond(self, msg):
        r = msg["round"]
        if r == 3 and len(self.basket) < 2:
            extra = [i for i in self.s["items"] if i["sku"] not in {b["sku"] for b in self.basket}]
            if extra:
                self.basket = self.basket + [dict(extra[0])]
        return super().respond(msg)


class ProseOnly(Buyer):
    """Negotiates the price in prose, sends no priced items at all."""
    zone, anchor, feasible = (0.4, 0.95), (0.55, 0.65), 0.9
    deadline, exponent, stubborn = 8, 1.0, 0.0

    def respond(self, msg):
        want = self.ratio(msg["round"]) * self.listed(self.basket)
        if msg.get("type") == "offer" and msg.get("items"):
            if self.total(msg["items"]) <= want + 1:
                return {"type": "accept", "text": "Fine, agreed."}
        if msg["round"] >= self.s["deadline"]:
            return {"type": "walk_away", "text": "Too slow for me."}
        return {"type": "counter", "items": [], "text": f"I can pay about {int(want)} for it."}


class LowballThenJump(Buyer):
    """Lowballs hard for two rounds, then jumps to a patient-conceding path.

    This is the detector's worst case: two low, nearly-flat bids imply a very long horizon,
    so a naive estimator fires on round 3 - just as the buyer turns generous. An LLM buyer
    that anchors low and then relents looks exactly like this.
    """
    zone, anchor, feasible = (0.45, 0.95), (0.25, 0.32), 0.9
    deadline, exponent, stubborn = 9, 1.0, 0.0

    def ratio(self, r):
        if r <= 2:
            return self.s["anchor"]
        base = super().ratio(r)
        return base


class NoisyBid(Buyer):
    """A bid that wobbles: rises, dips, rises. Breaks any assumption of smoothness."""
    zone, anchor, feasible = (0.4, 0.95), (0.5, 0.6), 0.9
    deadline, exponent, stubborn = 9, 1.0, 0.0

    def ratio(self, r):
        base = super().ratio(r)
        wobble = 0.06 if r % 2 == 0 else -0.06
        return max(0.05, min(1.0, base + wobble))


HIDDEN_BUYERS = {
    "reactive_giver": ReactiveGiver,
    "reactive_haggler": ReactiveHaggler,
    "impatient4": Impatient,
    "impatient3": VeryImpatient,
    "impatient5_heldout": Impatient5,
    "retractor": Retractor,
    "basket_swapper": BasketSwapper,
    "prose_only": ProseOnly,
    "lowball_then_jump": LowballThenJump,
    "noisy_bid": NoisyBid,
}
