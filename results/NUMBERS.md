# Canonical numbers

Generated from `results/` by `ps2/make_numbers.py`.
Every document quotes these; nothing is typed by hand.

| dev score | **50.4** (baseline 48.5) |
| deal rate | **0.771** (1.000 where a compliant deal exists) |
| deadlocks (dev) | **18** (baseline 21) |
| held-out public | **+1.06**, wins **19/20** |
| strict held-out | **+1.48**, 95% CI [+1.33, +1.64], wins **30/30** |
| oracle capture | **11.6%** of a +9.11 gap (baseline 46.62 → ours 47.69 → oracle 55.74) |
| abstract | **495 words** |

| family | baseline | ours | delta |
|---|---|---|---|
| reactive_giver | 46.8 | **48.0** | +1.2 |
| reactive_haggler | 55.3 | **57.9** | +2.6 |
| impatient5_heldout | 50.9 | **55.8** | +4.8 |
| retractor | 49.9 | **50.6** | +0.7 |
| basket_swapper | 48.2 | **50.9** | +2.7 |
| prose_only | 57.5 | **57.5** | +0.0 |
| lowball_then_jump | 49.7 | **49.6** | -0.1 |
| noisy_bid | 52.0 | **51.8** | -0.1 |

<!-- AUTONUM-VALIDATION: seeds 0-29, the TUNING seed set — not held out -->
| family (validation seeds) | baseline | ours | delta |
|---|---|---|---|
| reactive_giver | 49.0 | **50.1** | +1.1 |
| reactive_haggler | 56.2 | **58.9** | +2.7 |
| impatient4 | 49.3 | **49.8** | +0.4 |
| impatient3 | 42.7 | **53.0** | +10.3 |
| impatient5_heldout | 49.4 | **54.2** | +4.9 |
| retractor | 48.8 | **49.6** | +0.8 |
| basket_swapper | 48.0 | **50.9** | +2.9 |
| prose_only | 58.2 | **58.2** | -0.0 |
<!-- /AUTONUM-VALIDATION -->
