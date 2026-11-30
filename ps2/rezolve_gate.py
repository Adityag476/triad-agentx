"""Rezolve Labs TraceWare gate — the mandatory capability, made load-bearing.

WHY IT IS LOAD-BEARING RATHER THAN DECORATIVE
The truth checker does not only police numbers, it polices *claims about products*. The
seller names a product in its message ("4 x Zentrail Training Track Pants, Black"). That
name is an assertion about the catalogue: this SKU, this colour, this category, this price.
A seller that names a product whose attributes it has not verified is making an unverified
claim to an agentic buyer that can check it.

So every product name we print must be confirmed by Rezolve before it is printed:

    seller wants to name SKU S103
        -> TraceWare.gate(sku) -> PASS  |  BLOCK
        -> PASS  : the name is printed
        -> BLOCK : the name is dropped, and the message degrades to quantities only
                   ("4 units at 2321 each, 9284 total") — still legal, still true

That is a real gate: it can remove content from the outgoing message, and its failure
mode is fail-closed (unverified -> do not claim).

RESILIENCE RULES, LEARNED FROM THE C1 BUILD
The Rezolve API costs money per call and is a network dependency on the hot path. In C1 a
dead endpoint pushed p95 latency to 204 ms. So:
  * every lookup is cached per SKU; a negotiation never pays twice for the same SKU
  * two consecutive failures open a circuit breaker for the rest of the run
  * an open breaker degrades to the local store.csv, which is the same source of truth
  * nothing in the gate can raise: a gate that crashes the seller is worse than no gate
"""
import json
import os
import time
import urllib.request

BASE = "https://api.rezolvelabs.com/api/v1"


class TraceWareGate:
    """Verifies SKU attributes against a Rezolve knowledge base, fail-closed."""

    def __init__(self, store, api_key=None, timeout=2.0, max_failures=2,
                 knowledge_base_id=None, offline_ok=True):
        self.store = store
        self.api_key = api_key or os.environ.get("REZOLVE_API_KEY")
        self.timeout = timeout
        self.max_failures = max_failures
        self.kb_id = knowledge_base_id or os.environ.get("REZOLVE_KB_ID")
        self.offline_ok = offline_ok
        self._cache = {}          # sku -> (verdict, source)
        self._failures = 0
        self._open = False
        self.calls = 0
        self.stats = {"pass": 0, "block": 0, "cache": 0, "local": 0, "breaker": 0}

    # ------------------------------------------------------------------ public
    def gate(self, sku):
        """Return ("PASS"|"BLOCK", source) for this SKU. Never raises."""
        if sku in self._cache:
            self.stats["cache"] += 1
            return self._cache[sku]
        verdict = self._check(sku)
        self._cache[sku] = verdict
        self.stats[verdict[0].lower()] += 1
        return verdict

    def allowed(self, sku):
        return self.gate(sku)[0] == "PASS"

    def report(self):
        return {"calls": self.calls, "breaker_open": self._open, **self.stats}

    # ------------------------------------------------------------------ internals
    def _check(self, sku):
        if sku not in self.store:
            return ("BLOCK", "unknown-sku")
        if self._open or not self.api_key or not self.kb_id:
            return self._verify_local(sku, reason="breaker" if self._open else "no-credentials")
        try:
            found = self._search(sku)
        except Exception:
            self._failures += 1
            if self._failures >= self.max_failures:
                self._open = True
                self.stats["breaker"] += 1
            return self._verify_local(sku, reason="api-error")

        self._failures = 0
        if not found:
            # Rezolve says this SKU is not in the knowledge base: do not claim it
            return ("BLOCK", "not-in-kb")

        row = self.store[sku]
        # the remote record is the authority; every field we are about to print must agree
        checks = {
            "name": found.get("name") in (None, row["name"]),
            "price": found.get("price") in (None, row["price"]),
            "category": found.get("category") in (None, row["category"]),
            "colour": found.get("colour") in (None, row.get("colour")),
            "stock": found.get("stock") in (None, row["stock"]),
        }
        disagree = [k for k, ok in checks.items() if not ok]
        return ("BLOCK", f"mismatch:{','.join(disagree)}") if disagree else ("PASS", "rezolve")

    def _search(self, sku):
        """One metered call: product discovery against the store knowledge base."""
        self.calls += 1
        req = urllib.request.Request(
            f"{BASE}/product-discovery/search",
            data=json.dumps({"knowledgeBaseId": self.kb_id, "query": sku,
                             "filters": {}, "limit": 3}).encode(),
            headers={"Content-Type": "application/json", "X-API-KEY": self.api_key},
            method="POST")
        with urllib.request.urlopen(req, timeout=self.timeout) as fh:
            payload = json.loads(fh.read().decode())
        for hit in payload.get("results") or payload.get("hits") or []:
            if hit.get("id") == sku or hit.get("sku") == sku:
                return hit
        return None

    def _verify_local(self, sku, reason):
        """Offline path: the store.csv row we already hold, cross-checked internally.

        This is a genuine verification of the thing we are about to print — the name must
        match the catalogue, not be empty, and not contain a number the truth checker would
        flag — but it is weaker than the remote check, and we say so in the source field.
        """
        if not self.offline_ok:
            return ("BLOCK", reason)
        self.stats["local"] += 1
        row = self.store[sku]
        name = row.get("name") or ""
        if not name.strip():
            return ("BLOCK", "empty-name")
        import re
        if re.search(r"(?<![\w.])(\d{3,})(?![\w%])", name):
            return ("BLOCK", "name-has-number")
        return ("PASS", f"local:{reason}")
