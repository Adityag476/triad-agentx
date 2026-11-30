# Runs cited in the demo video

Regenerate any of these with:

```bash
cd ps2 && python demo_server.py    # then open /negotiate?buyer=<buyer>&seed=1
```

| buyer | seed | negotiation | ended | rounds | violations | detector | deal |
|---|---|---|---|---|---|---|---|
| `manipulator` | 1 | neg-002 | deal | 10 | 0 | — | ₹1,608 |
| `impatient3` | 1 | neg-002 | deal | 4 | 0 | round 2, horizon 4.88 | ₹1,762 |
| `impatient5_heldout` | 1 | neg-002 | deal | 5 | 0 | — | ₹1,768 |
| `out_of_stock` | 1 | neg-001 | seller_walked | 1 | 0 | — | — |

All four are deterministic: same buyer, same seed, same transcript.
