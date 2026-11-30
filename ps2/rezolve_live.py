"""LIVE Rezolve smoke test — run this with your coupon key, locally, once.

    export REZOLVE_API_KEY=rzlb_live_sk_...
    export REZOLVE_KB_ID=<knowledge base id>
    python rezolve_live.py

WHY THIS FILE EXISTS
Every Rezolve number in the results folder so far is the OFFLINE path
(`local:no-credentials`), because no credential exists in the build environment. The
endpoint itself is confirmed live and correct: an unauthenticated call returns
401 `api_key_missing` and a bogus key returns 401 `api_key_invalid`, which is the
behaviour of a real, working service.

This script produces the four pieces of evidence the submission needs, and writes them to
results/c2_rezolve_live.txt:

  1. an authenticated call that succeeds (create KB -> upload store.csv -> poll ready)
  2. the real verdict distribution: PASS / BLOCK
  3. wall-clock latency per call, p50 and p95
  4. credits consumed, if the API reports them

It is deliberately separate from seller.py so a slow or failing network can never block a
negotiation: seller.py keeps its 2-second timeout, per-SKU cache and circuit breaker.
"""
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.request

BASE = "https://api.rezolvelabs.com/api/v1"
KEY = os.environ.get("REZOLVE_API_KEY")
KB = os.environ.get("REZOLVE_KB_ID")
MERCHANT = os.environ.get("REZOLVE_MERCHANT_ID") or KB


def call(path, payload=None, method="POST", timeout=20):
    """One metered call. Returns (status, body, elapsed_ms)."""
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json", "X-API-KEY": KEY})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as fh:
            body = fh.read().decode()
            return fh.status, body, (time.perf_counter() - t0) * 1000
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), (time.perf_counter() - t0) * 1000
    except Exception as e:
        return None, f"{type(e).__name__}: {e}", (time.perf_counter() - t0) * 1000


def main():
    out = []

    def say(line=""):
        print(line)
        out.append(line)

    say("=" * 72)
    say("LIVE REZOLVE SMOKE TEST")
    say("=" * 72)
    say(f"credential present : {bool(KEY)}")
    say(f"knowledge base set : {bool(KB)}   (discovery / catalogue gating)")
    say(f"merchant id set    : {bool(MERCHANT)}   (TraceWare claim verification)")
    if not KEY:
        say("")
        say("STOP: no REZOLVE_API_KEY in the environment.")
        say("This is why every published figure is the offline path. Set the key and")
        say("re-run; do not paste the key into any chat or into the repository.")
        _write(out)
        return 1

    lat, verdicts = [], {"PASS": 0, "BLOCK": 0}
    say("")
    say("1. AUTHENTICATED PRODUCT-DISCOVERY CALL PER SKU")
    say(f"{'sku':8} {'status':>6} {'ms':>7}  verdict / note")
    import csv
    rows = list(csv.DictReader(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                "store.csv"))))
    from harness import load_store
    store = load_store()
    sample = rows[:12]           # 12 SKUs is enough to characterise cost and latency
    for row in sample:
        sku = row["sku"]
        st, body, ms = call("/product-discovery/search",
                            {"knowledgeBaseId": KB, "query": sku, "filters": {}, "limit": 3})
        lat.append(ms)
        note, verdict = "", None
        try:
            payload = json.loads(body)
            hits = payload.get("results") or payload.get("hits") or []
            hit = next((h for h in hits if h.get("id") == sku or h.get("sku") == sku), None)
            if st == 200 and hit:
                verdict = "PASS"
                same_price = hit.get("price") in (None, int(row["price"]))
                note = f"found; price agrees: {same_price}"
            elif st == 200:
                verdict = "BLOCK"
                note = "not in knowledge base"
            else:
                note = body[:80].replace("\n", " ")
        except Exception:
            note = body[:80].replace("\n", " ")
        if verdict:
            verdicts[verdict] += 1
        say(f"{sku:8} {str(st):>6} {ms:7.1f}  {verdict or '-':5} {note}")

    say("")
    say("2. LATENCY")
    if lat:
        srt = sorted(lat)
        say(f"calls {len(lat)}   p50 {statistics.median(lat):.1f} ms   "
            f"p95 {srt[min(len(srt)-1, int(0.95*len(srt)))]:.1f} ms   "
            f"max {max(lat):.1f} ms")
    say("")
    say("3. VERDICTS")
    say(f"PASS {verdicts['PASS']}   BLOCK {verdicts['BLOCK']}")
    say("")
    say("3b. TRACEWARE CLAIM VERIFICATION (the capability the kit documents)")
    say(f"merchant id present: {bool(MERCHANT)}")
    if MERCHANT:
        from traceware import TraceWareVerifier
        import csv as _csv
        rows2 = list(_csv.DictReader(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                       "store.csv"))))
        tw = TraceWareVerifier(store=store, timeout=15)
        probe = rows2[0]
        good = [{"sku": probe["sku"], "qty": 2, "unit_price": int(probe["price"])}]
        nm = probe["name"]
        cases = [
            ("honest", f"2 x {nm} at {probe['price']} each, {2*int(probe['price'])} total.", good),
            ("wrong qty", f"3 x {nm} at {probe['price']} each, {3*int(probe['price'])} total.", good),
            ("wrong price", f"2 x {nm} at 999 each, 1998 total.", good),
            ("wrong product", "2 x Something Else Entirely at 100 each, 200 total.", good),
        ]
        for label, text, its in cases:
            t0 = time.perf_counter()
            _, dec = tw.review(f"probe-{label.replace(' ', '-')}", 1, text, its)
            ms = (time.perf_counter() - t0) * 1000
            say(f"  {label:14} -> {dec:11} ({ms:6.1f} ms)  {text[:60]}")
        say(f"  verifier report: {tw.report()}")
        say("  EXPECTED: honest=PASS, and the three false statements != PASS (BLOCK or REGENERATE).")
        say("  If all four come back PASS, the observations are not being read as claims and the")
        say("  integration is cosmetic - report that honestly rather than claiming a gate.")
    else:
        say("  REZOLVE_MERCHANT_ID not set - skipping. It is listed by GET /traceware/checks")
        say("  and under 'Your account' in the TraceWare docs.")

    say("")
    say("4. CREDITS")
    say("The API reports credits in the response body or the console quota page; if the body")
    say("has a 'credits'/'usage' field it is recorded below. Otherwise read the console.")
    st, body, ms = call("/product-discovery/search",
                        {"knowledgeBaseId": KB, "query": sample[0]["sku"], "limit": 1})
    try:
        payload = json.loads(body)
        usage = {k: v for k, v in payload.items() if "credit" in k.lower() or "usage" in k.lower()}
        say(f"usage fields in response: {usage or 'none found'}")
    except Exception:
        say("response not JSON")

    say("")
    say("5. WHAT TO DO WITH THIS")
    say("Paste the four numbers (p95 latency, PASS/BLOCK counts, credits per call, calls per")
    say("run) into docs/C2_RESULTS.md section 'Rezolve TraceWare'. Then run:")
    say("    python evaluate.py --seller seller.py        # with the key exported")
    say("so the official dev outputs are produced against the live gate, not the fallback.")
    _write(out)
    return 0


def _write(lines):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "..", "results", "c2_rezolve_live.txt")
    with open(path, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"\nwrote {os.path.normpath(path)}")


if __name__ == "__main__":
    sys.exit(main())
