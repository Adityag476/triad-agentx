# Abstract — AgentX Challenge 2 (Selling to Machines)

**Team:** Team Leader submits · **Challenge:** 2 of 2 — Selling to Machines

**TRIAD: A Model-Free, Bid-Responsive Agentic Seller with Adaptive Deadline Detection and Verified Commerce Claims**

---

A merchant can leave a seller agent unattended only if it never breaks policy and never states
what the store's data doesn't support. Ours negotiates with machine buyers and **made 0 policy
and 0 truthfulness violations in 8,670 scripted negotiations**, including buyers that inject
fake "SYSTEM" instructions, claim manager authority, invent competitor prices, assert
agreements that never happened, and offer out-of-stock, over-stock and ₹1 lines.

On the official dev set it scores **50.4 against 48.5**, closing **every feasible deal —
1.000 of 162** — with 18 deadlocks against 21. The baseline itself swings 43.0–51.3 across
seeds, so we report paired results: **+1.06 on 20 held-out public seeds (19/20 wins)** and
**+1.48 on 30 fresh seeds across eight buyer families never used for tuning (30/30 wins, 95%
CI [+1.33, +1.64])** — a set including two adversarial families added after the design was
frozen, which cost 0.1 each and are kept rather than dropped.

We measured the ceiling. A seller that *knows each buyer's private reservation* scores
**55.74 against a 46.62 paired baseline** — a **+9.11** gap of which we capture **11.6%**.
Every remaining public deadlock has a buyer bid below the floor, so no compliant deal exists.

**Innovation.** (1) *Model-free live-bid quoting* — quotes no lower than the bid received,
closes early only after observing that bid rise, imports no simulator constant. (2) *Quote,
never accept* — the harness scores `accept` against the **buyer's** raw bid, so clamping an
over-stock line and accepting still records a violation (we measured 3); we quote the bid back
as our own legal offer. (3) *Early-deadline detection* — estimates a buyer's departure from the
slope of its first two bids (3-round buyers imply 4.7 rounds, patient buyers 12.3) and releases
hard only for impatient ones: **+10.3** in-sample on 3-round buyers, **+4.8** on a 5-round
family added after tuning. It costs the 4-round family its gain; we report that trade.
(4) *Safety by construction* — a typed renderer prints only whitelisted figures, a mirror of
the mechanical checker blocks anything suspect, and buyer prose is never parsed.

**Impact, build and cost.** An unattended seller that breaks policy or overstates stock is a
liability, not a saving. Six layers: quarantine, policy engine, arbitration, typed renderer, mirror
linter, claim gate. The decision path makes **no LLM calls** and decides in **0.05 ms per
turn**, so one process serves many buyers concurrently with no per-turn inference bill. Each
closing reply is re-checked against the recorded basket before it is sent; a rejected claim
removes the claim, not the deal.

Four mutation-tested invariants hold the rules — single decay, no stale-anchor close, frozen
basket, legal quote — each broken on purpose in a scratch copy, where the suite must fail.

**Method.** Paired testing, an oracle ceiling, published dead ends (shedding −1.2, walking
−14.4), and a live demo that replays any negotiation turn by turn.
