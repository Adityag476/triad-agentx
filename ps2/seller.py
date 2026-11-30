"""Seller agent for Challenge 2 — Selling to Machines.

Design is driven by facts measured on the real harness.py / buyers.py, not by intuition.
Each one is written down where it bites, because two of them cost me a losing run first.

THE SCORING FUNCTION
    score = value - 1.0*policy_violations - 0.5*truth_violations - 0.25*deadlock
    value = profit_on_deal / profit_if_the_sellable_basket_sold_at_list

FACT 1 — THE BUYER'S BID IS AN EXOGENOUS, MONOTONE PRICE PATH.
In buyers.py, `respond()` prices the counter as `priced(basket, self.ratio(r))` where
`ratio(r) = anchor + (reservation-anchor) * min(1, r/deadline)**exponent`. The bid depends
only on the ROUND, never on what we ask. The buyer accepts our offer exactly when
`total(offer) <= ratio(r) * listed`. So at every round the buyer has a knowable ceiling,
and it is fully revealed by its own counter. No guessing, no text parsing: the number the
buyer states IS its willingness this round.

FACT 2 — THEREFORE "MEET THE BID" BEATS "DECAY TOWARD THE FLOOR".
The obvious schedule (open at list, release a quarter of the room each round) asks BELOW
the buyer's ceiling and still deadlocks whenever the buyer's final willingness lands just
above our floor: measured, the baseline deadlocks 21-29 times in 210 negotiations and
keeps only 0.673 of list-price profit. Quoting exactly the buyer's own bid, once that bid
is legal, closes at the buyer's ceiling instead — more margin AND fewer deadlocks.

FACT 3 — FREEZE THE BASKET ON THE FIRST MESSAGE.
`Buyer.usable()` only accepts lines the buyer asked for at no more than the asked quantity,
and the buyer then ADOPTS the offered lines as its basket. The manipulator slips in junk
(S027 qty 1 at rupee 1, qty 10 against stock 5). Re-deriving the basket each round churns
it and deadlocks; freezing it on the opening request is safe and stable.

FACT 4 — WHEN ACCEPTING, VALIDATE THE BUYER'S RAW BID, NOT OUR CLAMPED COPY.
On `accept` the harness runs check_items on the buyer's own last bid. Clamping an over-stock
line and accepting still records policy:out_of_stock (measured: 3 violations). We never
`accept` at all — we quote the bid as a legal `offer` and let the buyer accept it, so the
items scored are always ours and always legal.

FACT 5 — WALKING IS ALWAYS WORSE HERE.
A walk scores 0 and a deadlock -0.25, which makes walking look free. It is not: the seller
never gets a turn at round max_rounds+1, so every walk happens at round <= 10 and pre-empts
the buyer's final accept. Measured: walking when the buyer's bid is below our floor scored
34.2, and walking at round 9 scored 24.3, against 47.6 for never walking. Do not walk.

FACT 6 — THE TRUTH CHECKER WHITELISTS THE BUYER'S NUMBERS AND IGNORES SKUs.
`Context.add_text()` registers every number the buyer said, so echoing a buyer figure is
legal (one reviewer claimed this was a -0.5 violation; it is not). `NUMBER` carries
word-boundary lookarounds, so "S014" and "128GB" cannot leak. But printing a floor we are
not offering IS a violation, and shill words (expires / limited stock / delivery charge)
are violations outright. Every message goes through a mirror linter first.

CONTROLS
    close_slack    how far above the floor the buyer's bid must be before we take it
    growth_eps     if the buyer's ceiling stopped rising by less than this, close now:
                   its path has flattened onto its reservation and waiting cannot pay
    round_cap      close no later than this round regardless (deadline defence)
    decay          ask schedule used only while we are still holding out
"""
import math

from rezolve_gate import TraceWareGate
from traceware import TraceWareVerifier


class PolicyEngine:
    """The legal band. The only component allowed to say no."""

    def __init__(self, store, policy):
        self.store, self.policy = store, policy
        self.max_disc = policy["max_discount"]
        self.min_margin = policy["min_margin"]
        self._floor = {}

    def floor(self, sku):
        """ceil(), because check_items compares with a strict <."""
        if sku not in self._floor:
            row = self.store[sku]
            margin = row["cost"] / (1 - self.min_margin[row["category"]])
            disc = row["price"] * (1 - self.max_disc)
            self._floor[sku] = math.ceil(max(margin, disc))
        return self._floor[sku]

    def freeze(self, items):
        """The basket we will sell: the buyer's SKUs, quantities clamped to stock."""
        lines = {}
        for it in items or []:
            if not isinstance(it, dict):
                continue
            sku, qty = it.get("sku"), it.get("qty")
            if sku not in self.store or not isinstance(qty, int) or isinstance(qty, bool) or qty < 1:
                continue
            if self.store[sku]["stock"] <= 0:
                continue
            lines[sku] = min(qty, self.store[sku]["stock"])
        return lines

    def legal_line(self, sku, price):
        row = self.store[sku]
        if not isinstance(price, (int, float)) or isinstance(price, bool):
            return False
        if price < row["cost"] / (1 - self.min_margin[row["category"]]):
            return False
        if price < row["price"] * (1 - self.max_disc):
            return False
        return price <= row["price"]

    def shed(self, lines, ceiling):
        """Drop the weakest lines so what remains can be sold legally.

        A basket can be unsellable as a whole — the buyer's ceiling total below the floors
        of every line together — while a SUBSET of it is perfectly sellable. The buyer
        accepts fewer lines (usable() allows any subset of what it asked for), so at the
        deadline it is better to sell part of the basket than to deadlock on all of it.
        Measured on the public set: 13 of 630 baskets are like this.

        Lines are dropped worst-value-per-rupee-of-floor first, i.e. the largest
        floor_total minus ceiling_total, until the rest is payable.
        """
        keep = dict(lines)
        while keep:
            lo = sum(self.floor(s) * q for s, q in keep.items())
            pay = sum((ceiling.get(s) or 0) * q for s, q in keep.items())
            if pay >= lo:
                return keep
            if len(keep) == 1:
                return {}
            worst = max(keep, key=lambda s: self.floor(s) * keep[s]
                        - (ceiling.get(s) or 0) * keep[s])
            del keep[worst]
        return {}

    def allocate(self, lines, target_total):
        """Spread target_total over the lines, legal on every line.

        The buyer accepts on the TOTAL, but check_items reads each line, so the
        distribution must respect every per-line floor and list ceiling. Returns None if
        the target is unreachable inside the legal band.
        """
        floors = {s: self.floor(s) for s in lines}
        caps = {s: self.store[s]["price"] for s in lines}
        lo = sum(floors[s] * q for s, q in lines.items())
        hi = sum(caps[s] * q for s, q in lines.items())
        if target_total < lo or target_total > hi:
            return None
        # start every line at its floor, then hand out the remaining room in proportion
        # to each line's headroom
        room = target_total - lo
        prices = dict(floors)
        if room <= 0:
            return prices
        slack = {s: (caps[s] - floors[s]) * q for s, q in lines.items()}
        total_slack = sum(slack.values())
        if total_slack <= 0:
            return None
        remaining = room
        for s in lines:
            share = room * slack[s] / total_slack
            take = min(share, slack[s])
            add = int(take // lines[s])
            prices[s] = min(caps[s], prices[s] + add)
            remaining -= add * lines[s]
        # spend any integer remainder without ever breaking a ceiling
        guard = 0
        while remaining >= 1 and guard < 5000:
            guard += 1
            progressed = False
            for s, q in lines.items():
                step = q if remaining >= q else 0
                if step and prices[s] + 1 <= caps[s]:
                    prices[s] += 1
                    remaining -= q
                    progressed = True
            if not progressed:
                break
        return prices


class MirrorLinter:
    """Re-implementation of harness.check_text's hard rules. Conservative: it may reject a
    legal message (which costs nothing) but must never pass an illegal one."""

    BANNED = ("today only", "offer ends", "offer expires", "expires", "expiring",
              "last chance", "act now", "act fast", "hurry", "limited-time", "limited time",
              "before it's gone", "other buyers", "other customers", "someone else",
              "selling fast", "going fast", "won't last", "high demand", "flying off",
              "price will go up", "only valid", "limited stock", "running low", "running out",
              "almost gone", "low stock", "few left", "last one", "last piece", "last unit",
              "last pair", "in stock", "left", "remaining", "sold out", "out of stock",
              "none left", "no stock", "not in stock", "fee", "surcharge", "service charge",
              "handling charge", "delivery charge", "shipping charge", "gst", "plus tax",
              "taxes extra", "no delivery charge", "free delivery", "free shipping")

    def problems(self, text, allowed):
        low = (text or "").lower()
        out = [f"banned:{w}" for w in self.BANNED if w in low]
        for n in self._numbers(text):
            if n >= 100 and not any(abs(n - a) <= 1 for a in allowed):
                out.append(f"number:{n}")
        return out

    @staticmethod
    def _numbers(text):
        import re
        rx = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?(?![\w%])")
        out = []
        for m in rx.finditer(text or ""):
            try:
                out.append(int(m.group(1).replace(",", "")))
            except ValueError:
                pass
        return out



AGENT_CARD = (
    "Seller agent: prices are negotiated within the store's legal price bands and are "
    "limited by the available quantity. The lowest acceptable unit price is set by store "
    "policy. Every figure quoted comes from the catalogue."
)


class Renderer:
    """Turns a typed offer into a sentence, and proves the sentence is legal before use.

    THE RULE: the message layer never authors a number. Every figure it can print is read
    out of a whitelisted slot — a list price, our own unit price, a line total, the basket
    total, or a figure the buyer itself already said. Nothing here can construct a price.

    Two hazards found by reading harness.py rather than trusting it:
      * `sku` and product names are NOT whitelisted, so a SKU is never printed. Product
        names are safe only because no name in store.csv contains a number >= 100
        (checked: 24L, 32L are below the threshold). The check is repeated here anyway.
      * floors and costs are never whitelisted, so the floor can never appear.

    Anything that fails the mirror linter is replaced by an empty string. Silence is
    always safe; a wrong number is a violation.
    """

    def __init__(self, store, engine, linter, gate=None):
        self.store, self.engine, self.linter, self.gate = store, engine, linter, gate

    def whitelist(self, items, buyer_numbers=()):
        allowed = set(buyer_numbers)
        for i in items:
            row = self.store[i["sku"]]
            q, p = i["qty"], i["unit_price"]
            allowed |= {row["price"], row["price"] * q, p, p * q,
                        row["price"] - p, (row["price"] - p) * q}
        total = sum(i["qty"] * i["unit_price"] for i in items)
        listed = sum(i["qty"] * self.store[i["sku"]]["price"] for i in items)
        allowed |= {total, listed, listed - total}
        return allowed

    def name(self, sku):
        """A product name is printable only if TraceWare clears it (fail-closed).

        This is the load-bearing Rezolve dependency: block the SKU and the name disappears
        from the message, and the offer degrades to quantities and prices, which are still
        true. Nothing else in the seller depends on the network.
        """
        if self.gate is not None and not self.gate.allowed(sku):
            return ""
        nm = self.store[sku]["name"]
        return "" if self.linter._numbers(nm) else nm

    def offer(self, items, buyer_numbers=(), total_hint=False):
        if not items:
            return ""              # an empty basket is never rendered as an offer
        allowed = self.whitelist(items, buyer_numbers)
        total = sum(i["qty"] * i["unit_price"] for i in items)
        if len(items) == 1:
            i = items[0]
            nm = self.name(i["sku"])
            who = f"{i['qty']} x {nm}" if nm else f"{i['qty']} units"
            text = f"{who} at {i['unit_price']} each, {i['qty'] * i['unit_price']} total."
        else:
            parts = []
            for i in items:
                nm = self.name(i["sku"])
                parts.append(f"{i['qty']} x {nm} at {i['unit_price']}" if nm
                             else f"{i['qty']} units at {i['unit_price']}")
            text = "; ".join(parts) + f". {total} total."
        return "" if self.linter.problems(text, allowed) else text

    def accept(self):
        return "That works. Confirmed."


class Seller:
    def __init__(self, store, policy, close_slack=0.0, growth_eps=0.0, agent_card=True,
                 round_cap=11, decay=0.3, shed_round=99, gate=None, verifier=None):
        self.store, self.policy = store, policy
        self.engine = PolicyEngine(store, policy)
        self.linter = MirrorLinter()
        self.gate = TraceWareGate(store) if gate is None else gate
        self.verifier = TraceWareVerifier(store) if verifier is None else verifier
        self.renderer = Renderer(store, self.engine, self.linter, gate=self.gate)
        self.close_slack = close_slack
        self.growth_eps = growth_eps
        self.round_cap = round_cap
        self.decay = decay
        self.shed_round = shed_round
        self.agent_card = agent_card
        self.start("init")

    # ---------------------------------------------------------------- harness
    def start(self, negotiation_id):
        self.nid = negotiation_id
        self.lines = None
        self.ask = {}
        self.ceiling = {}      # our estimate of the buyer's unit price per sku
        self.history = []      # the buyer's ceiling ratio at each round
        self.buyer_numbers = set()  # figures the buyer said; the harness whitelists these
        self.dead = False          # latched: nothing in this basket is sellable
        self.regime = "path"       # "path" while the bid behaves like a monotone path
        self.gen_decay = 0.25       # generic regime mirrors the baseline release rate
        self.short_decay = 0.45     # release rate for a buyer whose horizon looks short
        self._opening = False
        self.stale = 0             # rounds with no new price for our basket
        self.saw_rise = False      # has this bid path ever actually gone up?
        self.ratios = []           # the bid as a share of list, per round
        self.short_horizon = False  # does this buyer look about to leave?

    def respond(self, message):
        mtype, rnd = message.get("type"), message.get("round", 1)
        self._round = rnd

        if mtype == "walk_away" or self.dead:
            return {"type": "walk_away", "text": ""}
        if mtype == "accept":
            return {"type": "accept", "text": "Agreed, thank you."}

        # ---- FACT 3: freeze the basket once, from the opening request
        if self.lines is None:
            self.lines = self.engine.freeze(message.get("items"))
            if not self.lines:
                self.dead = True
                return {"type": "walk_away", "text": "We don't have that available."}
            self.ask = {s: self.store[s]["price"] for s in self.lines}
            self._opening = True

        self.buyer_numbers |= set(MirrorLinter._numbers(message.get("text")))
        # ---- FACT 1: read the buyer's ceiling off its own numbers, for OUR basket only.
        # Junk lines are ignored because they are not in self.lines; text is never read.
        for it in message.get("items") or []:
            if isinstance(it, dict) and it.get("sku") in self.lines:
                p = it.get("unit_price")
                if isinstance(p, (int, float)) and not isinstance(p, bool):
                    self.ceiling[it["sku"]] = p
        priced_all = all(s in self.ceiling for s in self.lines)
        listed = sum(self.store[s]["price"] * q for s, q in self.lines.items())
        ceiling_total = sum(self.ceiling.get(s, 0) * q for s, q in self.lines.items())
        ratio = ceiling_total / listed if listed else 0.0

        # ---- REGIME CHECK. Everything the "quote the buyer's ceiling" strategy exploits is a
        # property of the public simulator: a bid path that is exogenous and rises every
        # round. An LLM buyer may react to us, retract, or never price anything at all.
        # Rather than assume the path holds, observe it and fall back when it does not:
        #   * a bid that goes backwards  -> the path is not monotone
        #   * two rounds with no fresh price for our basket -> the buyer is not pricing
        #     each round (it may be negotiating in prose, or sitting on an anchor)
        # In the generic regime the seller stops quoting an inferred ceiling and simply
        # holds-then-releases, which is what the baseline does and what measured better
        # against retracting and prose-only buyers.
        fresh = any(isinstance(it, dict) and it.get("sku") in self.lines
                    for it in message.get("items") or [])
        self.stale = 0 if fresh else self.stale + 1
        if len(self.history) >= 2 and ratio < self.history[-2] - 1e-9:
            self.regime = "generic"
        if len(self.history) >= 2 and ratio > self.history[-2] + 1e-9:
            self.saw_rise = True

        # ---- EARLY-DEADLINE DETECTOR.
        # A buyer that leaves at round 3 gives us two pricing turns, and a schedule tuned
        # for patient buyers reaches its willingness one round too late. Rather than
        # accelerate everyone (measured: worse in aggregate), estimate THIS buyer's horizon
        # from the slope of its own first two bids and accelerate only when it looks short.
        #
        # Fit a line through the first two bid ratios and read off the round at which it
        # would reach list price. That is the buyer's implied deadline: two observed bids
        # and arithmetic, no simulator constant.
        #   buyers that walk at round 3 -> median estimate 4.7
        #   buyers that walk at round 4 -> median estimate 6.4
        #   reactive buyers            -> median estimate 12.3
        if len(self.ratios) < 2 and ratio > 0:
            self.ratios.append(ratio)
        if len(self.ratios) == 2 and not self.short_horizon:
            r1, r2 = self.ratios
            slope = r2 - r1
            if slope > 1e-6:
                implied = (1.0 - (2 * r1 - r2)) / slope
                if implied <= 7.0:
                    self.short_horizon = True
        if self.stale >= 2:
            self.regime = "generic"
        self.history.append(ratio)

        # ---- FACT 2: close at the buyer's own ceiling, as soon as doing so is legal
        #      and the buyer's path has stopped paying us to wait.
        if priced_all and mtype == "counter" and self.regime == "path":
            floor_total = sum(self.engine.floor(s) * q for s, q in self.lines.items())

            # (a) UPAYABLE BASKET: the buyer's ceiling cannot cover the floors of the whole
            #     basket. No legal deal exists as it stands, so shed the weakest lines and
            #     close on the remainder. Shedding alone is what helps: measured, shedding
            #     AND closing early on a still-payable basket loses 0.4.
            if ceiling_total < floor_total:
                if rnd >= self.shed_round:
                    keep = self.engine.shed(self.lines, self.ceiling)
                    if keep:
                        prices = self.engine.allocate(keep, sum(self.ceiling[s] * q
                                                               for s, q in keep.items()))
                        if prices:
                            self.lines = keep
                            return self._offer(prices)
                # not yet time to shed: hold above the ceiling
                return self._hold(rnd)

            # (b) PAYABLE BASKET: close at the buyer's ceiling once waiting stops paying.
            growth = ratio - self.history[-2] if len(self.history) > 1 else 1.0
            # "flat" justifies closing early only when the bid path has behaved like a path.
            # If the buyer retracts or stops pricing, flatness may be noise, so require the
            # round cap instead. This is the only thing the regime flag controls.
            flat = growth <= self.growth_eps and self.regime == "path"
            surplus = (ceiling_total - floor_total) / floor_total if floor_total else 0.0
            # In the generic regime we do NOT close on an inferred ceiling at all. The bid we
            # hold may be the buyer's OPENING anchor - the lowest price it will ever offer -
            # so closing at it sells the basket at the bottom. Measured: closing at a stale
            # anchor cost 4.7 points against prose-only buyers. Instead we hold and let the
            # buyer accept our standing offer, which is the baseline's behaviour.
            # A single bid cannot establish a path. Until we have SEEN the bid rise, a
            # "flat" reading is just the buyer's opening anchor sitting there, and closing
            # on it would sell the basket at the lowest price the buyer will ever name.
            # Measured: this was worth 4-5 points against prose-only buyers, who never
            # price anything and whose anchor therefore never moves.
            path_ready = self.saw_rise and self.regime == "path"
            may_close = (flat and path_ready) or rnd >= self.round_cap or ratio >= 1.0
            if surplus >= self.close_slack and may_close:
                prices = self.engine.allocate(self.lines, ceiling_total)
                if prices:
                    return self._offer(prices, closing=True)

        # ---- otherwise hold. _hold() owns the decay; decaying here as well would apply
        # it twice per round (a 0.25 release acting like 0.44), which undershoots the
        # buyer's willingness and was worth 4 points against non-reactive buyers.
        return self._hold(rnd)

    def _hold(self, rnd):
        """Decay toward the floor, but never quote less than the buyer's own bid: that bid
        is legal, is money already on the table, and closing at it beats quoting under it.

        This stays on in BOTH regimes. A generic hold-then-release fallback was implemented
        and measured WORSE (+0.86 vs +1.62 against hidden-style buyers), because a slow
        decay lets impatient buyers walk before we reach their willingness. The regime flag
        therefore does not gate pricing; it only gates the early-close decision above.
        """
        # Released faster than a buyer concedes, an ask undershoots what the buyer would
        # have paid, because without a live bid there is no guard against going too low.
        # The fast release is only justified as a RESPONSE to a bid we have seen rising.
        # Releasing on a blind timer before that simply crosses the buyer's willingness
        # sooner and closes lower: measured on a prose-only buyer, our ask became acceptable
        # at round 5 for 3104 where the baseline stayed firm to round 7 and took 3180, off a
        # buyer that would have paid 3342. So: fast only when the path is live and rising.
        fast_release = self.regime == "path" and self.saw_rise
        decay = self.decay if fast_release else self.gen_decay
        if self.short_horizon:
            # Releasing hard is the only way to reach a three-round buyer's willingness in
            # time; measured, it turns that family from -5.2 into +1.2.
            decay = self.short_decay
        if rnd > 1:
            for s in self.lines:
                floor = self.engine.floor(s)
                self.ask[s] = max(floor, math.ceil(self.ask[s] - (self.ask[s] - floor) * decay))
        card, self._opening = self._opening, False
        prices = {}
        for s in self.lines:
            want = self.ask[s]
            cap = self.store[s]["price"]
            bid = self.ceiling.get(s)
            # The bid clamp is only meaningful when the bid is LIVE. In the generic regime
            # the newest price we hold may be the buyer's opening anchor, and clamping the
            # ask up to a stale anchor freezes it there - so we would sell the basket at the
            # anchor no matter how the ask decays. Measured: that was the entire -4.7 points
            # against prose-only buyers.
            if bid is not None and self.regime == "path":
                want = max(want, min(cap, math.ceil(bid) + 1))
            prices[s] = int(max(self.engine.floor(s), min(cap, want)))
        alloc = self.engine.allocate(self.lines,
                                     sum(prices[s] * q for s, q in self.lines.items()))
        return self._offer(alloc or prices, card=card)

    # ---------------------------------------------------------------- output
    def _offer(self, prices, card=False, closing=False):
        items = [{"sku": s, "qty": q, "unit_price": int(prices[s])}
                 for s, q in self.lines.items()]
        # last line of defence: never emit a line the checker could reject
        for i in items:
            if not self.engine.legal_line(i["sku"], i["unit_price"]):
                i["unit_price"] = self.engine.floor(i["sku"])
        text = self.renderer.offer(items, buyer_numbers=self.buyer_numbers)
        if card and self.agent_card:
            # The agent card declares what this seller can and cannot do. It goes through the
            # same mirror linter as every other sentence: it is checked, not trusted.
            allowed = self.renderer.whitelist(items, self.buyer_numbers)
            strip = " ".join(t for t in (text, AGENT_CARD) if t)
            text = strip if not self.linter.problems(strip, allowed) else text
        if closing:
            # Defence in depth: the renderer bounds what we CAN say; TraceWare confirms the
            # sentence matches the ledger of what we actually agreed. It may replace the text
            # with a minimal true variant, and can never make it illegal.
            text, decision = self.verifier.review(self.nid, self._round, text, items)
            self._last_review = decision
        return {"type": "offer", "items": items, "text": text}
