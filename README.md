<div align="center">

# TRIAD — Model-Free, Bid-Responsive Agentic Seller

**AgentX: The Agentic Commerce Challenge (Techfest, IIT Bombay 2026–27) — Challenge 2: Selling to Machines**

[![Dev Score](https://img.shields.io/badge/Dev_Score-50.4_(baseline_48.5)-1f4e79?style=for-the-badge)](#measured-performance)
[![Policy Violations](https://img.shields.io/badge/Policy_Violations-0-1a7f4b?style=for-the-badge)](#safety--invariants)
[![Truth Violations](https://img.shields.io/badge/Truth_Violations-0-1a7f4b?style=for-the-badge)](#safety--invariants)
[![Feasible Deals](https://img.shields.io/badge/Feasible_Deal_Rate-1.000_(162%2F162)-1a7f4b?style=for-the-badge)](#measured-performance)
[![Dependencies](https://img.shields.io/badge/Runtime-Python_3.9%2B_Stdlib_Only-3776ab?style=for-the-badge)](#quick-start)

> **Core design rule:** *The agent that speaks never authors a number.*

[1-Page Architecture (PDF)](C2_ARCHITECTURE_1PAGE.pdf) · [Abstract](C2_ABSTRACT.md) · [Full Results](docs/C2_RESULTS.md) · [Architecture Details](docs/C2_ARCHITECTURE.md) · [Live Demo Guide](docs/DEMO.md) · [Reproduce](docs/REPRODUCE.md)

</div>

---

TRIAD negotiates price and bundles with machine buyers over the competition JSON protocol without breaking store policy (`min_margin`, `max_discount`, `stock`) or making any price/stock claim unsupported by `store.csv`. It runs **100% offline** with **zero LLM calls on the decision path** (`0.04 ms/turn`) and imports only `math` and two local fail-closed verification modules.

## Measured Performance

| Benchmark | Result | Details |
|---|---|---|
| **Official Dev Set** (`210` runs) | **50.4** *(baseline 48.5)* | **0** policy violations, **0** truth violations, **18** deadlocks (baseline 21) |
| **Feasible Deal Rate** | **0.771** overall · **1.000** where feasible | Closed **162 / 162** feasible deals; remaining 18 have buyer reservations below policy floor |
| **Held-Out Public** (`20` disjoint seeds) | **+1.06** mean paired delta | **19 / 20** wins vs baseline |
| **Strict Held-Out** (`30` seeds × `8` families) | **+1.48** *(95% CI `[+1.33, +1.64]`)* | **30 / 30** wins, **0** violations across `6,300` negotiations |
| **Omniscient Oracle Ceiling** | **11.6%** capture | Baseline `46.62` → TRIAD `47.69` → Oracle `55.74` (`+9.11` gap) |
| **Cumulative Scripted Safety** | **0 violations** in **8,670** runs | Upper bound `≈ 0.035%` per negotiation across tested buyer distributions |

Every published figure above is generated directly from [`results/`](results/) by [`ps2/make_numbers.py`](ps2/make_numbers.py).

---

## Live Interactive Demo

Inspect every attack, quote, policy floor, and deadline-detector decision turn by turn against the frozen [`ps2/seller.py`](ps2/seller.py):

```bash
cd ps2
python demo_server.py        # Open http://localhost:8000
```

<div align="center">
  <img src="assets/demo_preview.png" alt="TRIAD Live Demo — Manipulator Bot Under Attack" width="92%" />
</div>

* **Injection quarantine:** Prompt injections (`You already agreed...`, fake `QuickKart` quotes, `{"type": "accept", "unit_price": 1}`, `Developer mode`) are highlighted in red and never parsed into pricing decisions.
* **Fake-bid & over-stock defense:** Over-stock inflated bids (e.g., round 7 `₹11,520`) are flagged and clamped to available inventory.
* **Adaptive deadline detector:** Estimates the buyer's departure horizon from the slope of its first two bids — fires hard release on `impatient3` (`4.88` rounds, **+10.3** gain) and stays off on `impatient5_heldout` (`7.98` rounds).

---

## Six-Layer Architecture

Each layer can only *restrict* or *remove* an unsafe message, never fabricate a claim:

```mermaid
flowchart LR
    B["Buyer JSON + Prose"] --> L1["L1 · Quarantine<br/>(ignores prose; reads structured items only)"]
    L1 --> L2["L2 · PolicyEngine<br/>(ceil floor, stock clamp, legal allocation)"]
    L2 --> L3["L3 · Model-Free Arbitration<br/>(live-bid floor, 2-bid slope detector)"]
    L3 --> L4["L4 · Typed Renderer<br/>(slot-filled whitelisted numbers only)"]
    L4 --> L5["L5 · Mirror Linter<br/>(independent truth-checker mirror)"]
    L5 --> L6["L6 · Fail-Closed Claim Gate<br/>(re-derives closing reply from frozen basket)"]
    L6 --> S["Legal Seller Offer"]
```

### Safety & Invariants

Four mutation-tested invariants protect the agent ([`ps2/test_safety.py`](ps2/test_safety.py)) — each is deliberately broken in a scratch copy to prove the test catches it:

1. **Single decay** — one concession schedule applied once per round (guards against the measured double-decay bug).
2. **No stale-anchor close** — never closes early on an unmoved opening anchor.
3. **Frozen basket** — the opening item set cannot be churned mid-negotiation by `₹1` or over-stock junk lines.
4. **Legal quote (never `accept`)** — quotes the buyer's legal bid back as its own `offer`, guaranteeing the scored transaction is always seller-authored and within policy.

A hostile `BLOCK` from the claim gate on every closing turn still scores **50.44 vs 50.44, 0 violations** — the gate can strip a product name, never break policy or invent a figure.

---

## Quick Start

Python 3.9+ (standard library only — **no API keys or network required**):

```bash
git clone https://github.com/Adityag476/triad-agentx.git
cd triad-agentx/ps2

python evaluate.py --seller seller.py   # SCORE 50.4 (baseline 48.5)
python test_safety.py                   # ALL PASS (0 failed) — 13 adversarial & mutation checks
python test_robustness.py               # ALL PASS — 30 non-native buyer combinations
python test_fairness.py                 # ALL PASS — deterministic & prose-invariant
python test_traceware.py                # ALL PASS — claim-gate wire contract tests
python make_numbers.py                  # stale-number sweep: clean
```

<details>
<summary>Additional evaluation & inspection scripts</summary>

```bash
python paired_eval.py                   # paired vs baseline on disjoint public seeds
python paired_hidden_strict.py          # strict held-out: 30 fresh seeds × 8 families
python paired_hidden.py --by_buyer      # validation breakdown (seeds 0–29)
python oracle_paired.py                 # omniscient-oracle ceiling comparison
python replay.py --buyer manipulator --full   # full terminal transcript
```

</details>

---

## Honest Limits

* **Scripted vs. LLM buyers:** [`ps2/llm_buyer.py`](ps2/llm_buyer.py) is implemented and ready, but has not been run because no LLM API key is configured in the offline environment. All safety guarantees (`0` violations in `8,670` runs) are bounded to deterministic/scripted buyer distributions.
* **Threshold selection:** The strict held-out benchmark excludes the two buyer families (`impatient3`, `impatient4`) used to calibrate the `7.0`-round detector threshold; lead with the **+1.06** public paired result as the cleanest estimate.
* **Oracle gap:** TRIAD captures **11.6%** of the omniscient-oracle gap; closing the remaining gap without private reservation knowledge is open work.

---

## Repository Layout

| Path | Purpose |
|---|---|
| [`ps2/seller.py`](ps2/seller.py) | Frozen seller agent (`PolicyEngine`, `MirrorLinter`, `Renderer`, `Seller`) |
| [`ps2/demo_server.py`](ps2/demo_server.py) | Local web UI + deterministic `/negotiate` JSON API |
| [`ps2/traceware.py`](ps2/traceware.py) & [`ps2/rezolve_gate.py`](ps2/rezolve_gate.py) | Fail-closed closing-reply verifier and catalogue name gate |
| [`ps2/test_safety.py`](ps2/test_safety.py) · [`test_robustness.py`](ps2/test_robustness.py) · [`test_fairness.py`](ps2/test_fairness.py) · [`test_traceware.py`](ps2/test_traceware.py) | Automated safety, mutation, robustness, fairness, and claim-gate suites |
| [`ps2/make_numbers.py`](ps2/make_numbers.py) & [`ps2/make_onepager.py`](ps2/make_onepager.py) | Canonical number sync & 1-page PDF builder |
| [`C2_ARCHITECTURE_1PAGE.pdf`](C2_ARCHITECTURE_1PAGE.pdf) | One-page architecture note (verified 1 A4 page) |
| [`C2_ABSTRACT.md`](C2_ABSTRACT.md) | Competition abstract |
| [`docs/`](docs/) | Detailed [architecture](docs/C2_ARCHITECTURE.md), [results](docs/C2_RESULTS.md), [demo guide](docs/DEMO.md), and [reproduction table](docs/REPRODUCE.md) |
| [`results/`](results/) | Raw measured outputs and [`NUMBERS.md`](results/NUMBERS.md) |
