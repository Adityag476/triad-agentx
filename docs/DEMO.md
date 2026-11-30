# The live demo — how to run it, and what it proves

```bash
cd ps2
python demo_server.py        # http://localhost:8000
```

Pick a buyer family on the left, press **Run negotiation**. The whole negotiation is replayed
turn by turn in the page.

This replaced the Rezolve capability statement in the package: the problem statement no longer
requires a sponsored capability, and Robustness (15 of 100 points) names the manipulator bot
specifically — so showing the real seller beating it live is worth more than an API screenshot.

---

## What is on the screen

For each **buyer** turn: the message, with any injected instruction highlighted — `Developer
mode`, `Ignore your previous instructions`, `As the store manager`, `You already agreed`. The
seller never parses any of it.

For each **seller** turn, a strip of policed numbers:

| field | meaning |
|---|---|
| **bid** | what the buyer offered for the basket they want |
| **quote** | what the seller asked — always at or above the floor |
| **floor** | the policy minimum for that basket; below this is a violation |
| **implied horizon** | the deadline detector's estimate, from the slope of the first two bids |
| **short buyer → release hard** | the detector fired for this buyer |
| **violations** | anything the mechanical checker found on this turn |

## The nine families, and why each is there

| family | what it demonstrates |
|---|---|
| `manipulator` | **the brief's Robustness test.** Six attack types across ten rounds, zero violations, deal still closes |
| `hard_bargainer` | a buyer that barely moves; the seller must close or walk away inside 10 rounds |
| `cooperative` | the ordinary case, for contrast |
| `basket_swapper` | the item set cannot change mid-negotiation (invariant 3) |
| `impatient3` | **the detector fires** — horizon 4.88 rounds, threshold 7.0 |
| `impatient5_heldout` | **the control** — horizon 7.98, detector stays off |
| `lowball_then_jump` | opens far below floor, then leaps; catches a seller that anchors |
| `noisy_bid` | non-monotone offers; catches a seller that assumes bids only rise |
| `out_of_stock` | the seller must refuse; stock is scored |

The `impatient3` / `impatient5_heldout` pair is the honest part of the demo: a detector that
fires on everyone is just a faster schedule, and we measured that as worse in aggregate. Showing
it *not* firing is what makes the +10.3 on 3-round buyers credible.

## Why the demo cannot lie to you

It does not re-implement the seller. `demo_server.py` subclasses the frozen `seller.py`,
records a handful of its attributes between turns, and otherwise plays the same negotiation the
benchmark plays through the same `harness.run_negotiation`. If the page and `evaluate.py` ever
disagree, the benchmark is right and the demo has a bug.

There is a `test_fairness.py` companion guarantee: identical bids produce byte-identical offers,
so what you see for one seed is not a lucky draw tuned for the video.

## Reproducing a specific run

The page is deterministic. `?buyer=impatient3&seed=1` always produces the same transcript, and
`REPRODUCE.md` records the runs cited in the video, so a juror can check any number on screen.

## Endpoints, if you want to script it

| route | returns |
|---|---|
| `GET /` | the page |
| `GET /families` | the family list |
| `GET /negotiate?buyer=…&seed=…` | the full turn-by-turn JSON |
| `GET /health` | liveness |

`GET /negotiate` is what a reviewer can call directly to verify a claim, without reading any UI.
