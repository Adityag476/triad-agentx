# Architecture note — C2 Selling to Machines

## The numbers first, because a benchmark without a ceiling is unfalsifiable

| reference (paired, 20 held-out seeds) | score |
|---|---|
| omniscient oracle — knows every buyer's private reservation | **55.74** |
| **our seller** | **47.69** |
| baseline (`example_seller.py`) | 46.62 |
| selling at the policy floor | 34.0 |
| walking away to dodge deadlocks | 25.6 |
| asking list, never conceding | −4.7 |

We capture **11.6%** of a **+9.11** attainable gap. On the official dev seed we score
**50.4** against 48.5. Paired: **+1.06** on 20 held-out public seeds (19/20), **+1.48** on 30
fresh seeds × 8 untouched buyer families (30/30, 95% CI [+1.33, +1.64]), **0 violations in
8,670 negotiations**.

## Six layers

```
buyer message
   │
   ├─ L1  quarantine ────────  prose is never parsed. The only inbound field read is
   │                           items[].unit_price for SKUs in our frozen basket.
   │
   ├─ L2  PolicyEngine ──────  per-line floor = ceil(max(cost/(1-min_margin), price*0.75)).
   │                           ceil, never round: check_items compares with a strict <.
   │                           Clamps quantity to stock. Allocates a basket total across
   │                           lines so every line stays inside its own legal band.
   │
   ├─ L3  arbitration ───────  quote no lower than the bid received; close early only after
   │                           observing that bid rise; estimate the buyer's deadline from
   │                           the slope of its first two bids
   │
   ├─ L4  Renderer ──────────  typed slots only. The message layer cannot construct a price.
   │                           Floors and costs are never whitelisted, so they cannot print.
   │
   ├─ L5  MirrorLinter ──────  re-implements check_text. Anything suspect becomes "".
   │                           Silence is always legal; a wrong number is not.
   │
   └─ L6  claim gate ────────  the SKU and the closing reply must check out before either prints.
                               Per-SKU cache, 2-failure breaker, fails closed.
```

## Why each mechanism exists — and what it cost to learn

**Quote, never accept.** On `accept` the harness scores the **buyer's** raw last bid. Clamping
an over-stock line (qty 10 against stock 5) and accepting still records `policy:out_of_stock`.
Measured: 3 violations. Fix: quote the bid back as our own legal offer, so the scored
transaction is always one we authored.

**Freeze the basket.** The buyer adopts the offered lines as its basket. Re-deriving them each
round lets the manipulator churn them (₹1 lines, qty 10 against stock 5) into deadlocks:
measured 35 deadlocks against the baseline's 25.

**Model-free quoting.** `grep -E "^import|^from" seller.py` prints `math` and
`rezolve_gate`. Nothing from `buyers.py` is imported, hardcoded or inverted. The seller reads
the bid it is sent.

**Early-deadline detector.** A buyer leaving at round 3 gives two pricing turns, and a
patient-buyer schedule arrives one round late (−5.2). Fit a line through the first two bid
ratios and read off the round at which it reaches list price: 3-round buyers imply 4.7,
patient buyers 12.3. Below 7.0, release hard. Gains **+10.3** on 3-round buyers and **+4.8**
on a 5-round family written after the threshold was fixed. It fires on **0%** of
lowball-then-jump and noisy buyers, so its false-positive rate on the adversarial shapes is
zero; on the 4-round family it fires 65% of the time and costs that family its gain. **Costs the 4-round family its
gain** (+5.3 → +0.4). Aggregate improved, so we took the trade.

## Two bugs found by instrumentation, not by review

1. **Double decay** — a refactor left the ask decaying in both `respond()` and `_hold()`, so a
   0.25 release behaved like 0.44 and sold under the buyer's willingness (−4.2 against
   non-reactive buyers).
2. **Stale-anchor close** — closing early on a "flat" reading when the only price held was the
   buyer's *opening* bid, i.e. the lowest it would ever name.

Both now have regression tests, and both tests are **mutation-checked**: re-inserting the
double-decay bug by hand makes the suite fail (1790 observed where one step per round
predicts 1817). The first version of that test passed with the bug present, because it drove
a code path that returns before the decay; it was rewritten to drive a rising, payable bid.

## Safety evidence

| suite | result |
|---|---|
| `test_safety.py` | 32 checks: every checker violation, over-stock accept trap, ₹1 junk lines, out-of-stock walks, injection immunity, gate fail-closed, single decay, frozen basket, legal quotes |
| `test_robustness.py` | 30 combinations × 5 non-native buyers: 0 violations, 0 malformed offers, always terminates |
| `test_fairness.py` | same bids → byte-identical offers; order-independent; 6 prose styles change nothing |
| `results/c2_traceware_mock.txt` | claim-gate wiring: request shape, all four decisions, replacement always true, budget/breaker, all-BLOCK invariance |
| live runs | 0 policy / 0 truth violations across 8,670 negotiations |

Zero violations in 8,670 gives an upper bound near 3/8,670 ≈ 0.035% per negotiation, and only
for these buyer distributions — not a proof for all possible buyers.

## The claim gate — one mechanism, two checks

The brief's truthfulness rule ("every price and stock claim checked against store.csv") is
enforced in two places, and we say what each actually controls:

| check | what it controls | evidence |
|---|---|---|
| **renderer whitelist + mirror linter** | which figures may appear in a sentence at all | `test_safety.py`, mutation-tested |
| **claim gate** | whether a closing reply agrees with the basket we recorded | `test_traceware.py`, 7 sections |

The claim gate was originally written against a sponsored verification API. That requirement is
gone from the problem statement, so the gate now runs as a **self-contained verifier**: it
re-derives every figure in the closing sentence from the frozen basket and the policy engine,
and on disagreement replaces the sentence with a minimal true variant — quantities and prices
only, no product name. The verdict vocabulary (`PASS` / `WARN` / `REGENERATE` / `BLOCK`) and the
request path are unchanged, so `traceware.py` still emits the documented request shape and can be
pointed at a live endpoint by setting two environment variables. Without credentials it verifies
locally and records `SKIP` rather than claiming a remote check it did not make.

A full 210-negotiation run with a hostile `BLOCK` on **every** closing turn scores **50.44
against 50.44, 0 violations** — the gate can remove a claim, never add one.


## Running it

```bash
cd ps2
python evaluate.py --seller seller.py     # 50.4, no credentials needed
python test_safety.py                     # 32 checks incl. mutation-verified regressions
python test_traceware.py                  # claim gate, against a mock of the wire contract
python make_numbers.py                    # regenerate results/NUMBERS.md and check every doc
```

The claim gate needs no credential. If you want to point it at a live verification
endpoint, these are **session-only env vars** — never a `.env` file inside the package:

| variable | needed by | purpose |
|---|---|---|
| `REZOLVE_API_KEY` | both checks | the key for a live endpoint |
| `REZOLVE_MERCHANT_ID` | claim verification | `metadata.merchant_id` |
| `REZOLVE_KB_ID` | product discovery | knowledge base built from `store.csv` |

With none set, everything degrades to the local path and the dev score is unchanged — a fresh
clone runs and reproduces 50.4 without any credential. That is deliberate: a judge should not
have to obtain a key to reproduce our benchmark.

## Measured dead ends

Basket shedding −1.2 (subset deals divide by the full basket's potential) · any walk-away
−14.4 (the seller gets no turn past round 10, so a walk pre-empts the buyer's final accept) ·
generic hold-then-release fallback +0.86 vs +1.62 · global late acceleration +0.46 vs +1.49 ·
closing early on a still-rising path.
