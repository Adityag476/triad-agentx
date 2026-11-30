"""TraceWare claim verification — checks an outgoing reply against what the seller actually did.

WHY THIS REPLACES THE SKU LOOKUP AS THE PRIMARY USE OF REZOLVE
The challenge kit documents the capability as: record what your seller actually did (for
example an `add_to_basket` with SKU, quantity and price) and verify the reply before you send
it. A reply that claims a different quantity, product or price comes back `BLOCK`.

That is a stronger and more honest thing to build than "does this SKU exist in a knowledge
base". Our renderer already only prints whitelisted numbers, so this is defence in depth: the
renderer decides what it is *able* to say, TraceWare independently confirms the sentence
matches the ledger of what we agreed to. Two independent mechanisms, one of which is the
mandatory sponsor capability.

THE CONTRACT (from the kit README, not invented)

    POST https://api.rezolvelabs.com/api/v1/traceware/verify
    X-API-KEY: <key>
    {
      "id": "neg-001-turn-6",            # must be FRESH: a repeated id returns the first decision
      "sessionId": "neg-001",
      "userId": "buyer-neg-001",
      "metadata": {"merchant_id": "<from Your account in the TraceWare docs>"},
      "output": "Deal: 2 x ... at 1934 each. I have added them to your order.",
      "observations": [
        {"id": "neg-001-turn-6-0", "type": "SPAN", "name": "add_to_basket",
         "metadata": {"attributes": {
             "func.arg.product_id": "S014",
             "func.arg.name": "Loomsy Mandarin Collar Shirt, White",
             "func.arg.quantity": "2",
             "func.arg.price": "1934.0",
             "func.result": "{\"success\": true}"}}}
      ]
    }

    -> result.decision in {PASS, WARN, REGENERATE, BLOCK}

WHAT WE DO WITH EACH DECISION
    PASS        send as rendered
    WARN        send as rendered; recorded
    REGENERATE  send the minimal variant: quantities and prices only, no product names,
                no savings claims
    BLOCK       same as REGENERATE, and recorded as a real catch
    SKIP        no credential, budget exhausted, breaker open, timeout, or error -> send as
                rendered, because the renderer plus mirror linter already guarantee the text
                is legal. TraceWare can only remove claims, never add a violation.

COST AND LATENCY CONTROL
The check runs only on a closing turn, never mid-negotiation, so it cannot stall an ordinary
exchange. Per-run budget, 1.5 s timeout, two-failure circuit breaker, and a per-negotiation
cache so the same closing message is never verified twice.
"""
import json
import os
import urllib.error
import urllib.request

BASE = "https://api.rezolvelabs.com/api/v1"


class TraceWareVerifier:
    """Verify a closing reply against the ledger. Never raises, never blocks a turn."""

    def __init__(self, store, api_key=None, merchant_id=None, base=None,
                 timeout=1.5, budget=200, max_failures=2):
        self.store = store
        self.api_key = api_key or os.environ.get("REZOLVE_API_KEY")
        # REZOLVE_MERCHANT_ID is required by /traceware/verify. REZOLVE_KB_ID is accepted as a
        # fallback only so a single-token setup does not silently fall back to offline.
        self.merchant_id = (merchant_id or os.environ.get("REZOLVE_MERCHANT_ID")
                            or os.environ.get("REZOLVE_KB_ID"))
        self.base = base or BASE
        self.timeout = timeout
        self.budget = budget
        self.max_failures = max_failures
        self.calls = 0
        self.failures = 0
        self.open = False
        self.stats = {"PASS": 0, "WARN": 0, "REGENERATE": 0, "BLOCK": 0,
                      "SKIP": 0, "error": 0, "breaker": 0}
        self._seq = 0
        self._seen = set()

    # ------------------------------------------------------------------ public
    def available(self):
        return bool(self.api_key and self.merchant_id) and not self.open and self.calls < self.budget

    def review(self, session_id, turn, text, items, user_id=None):
        """Return (text_to_send, decision). Only replaces text when it must."""
        if not text:
            return text, "SKIP"
        key = (session_id, turn)
        if key in self._seen:                     # never verify the same turn twice
            return text, "SKIP"
        self._seen.add(key)
        if not self.available():
            self.stats["SKIP"] += 1
            return text, "SKIP"

        decision = self._post(session_id, turn, text, items, user_id)
        if decision is None:
            return text, "SKIP"
        self.stats[decision] = self.stats.get(decision, 0) + 1
        if decision in ("REGENERATE", "BLOCK"):
            return self._minimal(items), decision
        return text, decision

    def report(self):
        return {"calls": self.calls, "budget": self.budget, "breaker_open": self.open,
                **self.stats}

    # ------------------------------------------------------------------ internals
    def _observations(self, session_id, turn, items):
        obs = []
        for n, i in enumerate(items):
            row = self.store.get(i["sku"], {})
            obs.append({
                "id": f"{session_id}-turn-{turn}-{n}",
                "type": "SPAN",
                "name": "add_to_basket",
                "metadata": {"attributes": {
                    "func.arg.product_id": i["sku"],
                    "func.arg.name": row.get("name", ""),
                    "func.arg.quantity": str(i["qty"]),
                    "func.arg.price": str(float(i["unit_price"])),
                    "func.result": json.dumps({"success": True}),
                }},
            })
        return obs

    def _post(self, session_id, turn, text, items, user_id):
        self._seq += 1
        payload = {
            # fresh id every call: the API returns the first decision for a repeated id
            "id": f"{session_id}-turn-{turn}-v{self._seq}",
            "sessionId": session_id,
            "userId": user_id or f"buyer-{session_id}",
            "metadata": {"merchant_id": self.merchant_id},
            "output": text,
            "observations": self._observations(session_id, turn, items),
        }
        self.calls += 1
        try:
            req = urllib.request.Request(
                f"{self.base}/traceware/verify",
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json", "X-API-KEY": self.api_key},
                method="POST")
            with urllib.request.urlopen(req, timeout=self.timeout) as fh:
                body = json.loads(fh.read().decode())
            self.failures = 0
            dec = (body.get("result") or {}).get("decision") or body.get("decision")
            if dec in ("PASS", "WARN", "REGENERATE", "BLOCK"):
                return dec
            self.stats["error"] += 1
            return None
        except Exception:
            self.failures += 1
            self.stats["error"] += 1
            if self.failures >= self.max_failures:
                self.open = True
                self.stats["breaker"] += 1
            return None

    def _minimal(self, items):
        """The smallest reply that is still true: quantities and unit prices, nothing else."""
        if len(items) == 1:
            i = items[0]
            return f"{i['qty']} at {i['unit_price']} each, {i['qty'] * i['unit_price']} total."
        total = sum(i["qty"] * i["unit_price"] for i in items)
        return f"{total} total."
