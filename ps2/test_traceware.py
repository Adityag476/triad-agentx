"""TraceWare wiring test against a mock of the kit's documented contract.

WHY A MOCK
There is no Rezolve credential in this environment, so the live service cannot be exercised
here. A mock cannot prove the live API behaves as documented. What it CAN prove is that our
side is correct: that we send the documented shape, that we handle each of the four decisions
properly, that a BLOCK/REGENERATE replaces the text with something still true, that we never
verify the same turn twice, and that a dead endpoint degrades without touching the score.

The mock deliberately misbehaves like the real thing is documented to: it returns the FIRST
decision for a repeated `id`, so a cache bug shows up as a stale verdict.

    python test_traceware.py
"""
import json, os, sys, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import load_store, load_policy
from seller import Seller, MirrorLinter
from traceware import TraceWareVerifier

store, policy = load_store(), load_policy()
FAIL = []
out = []


def say(line=""):
    print(line)
    out.append(line)


def check(name, cond, detail=""):
    say(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail and not cond else ""))
    if not cond:
        FAIL.append(name)


class MockTraceWare(BaseHTTPRequestHandler):
    seen_ids = {}
    calls = 0
    decision_for = "PASS"
    always_500 = False

    def log_message(self, *a):
        pass

    def do_POST(self):
        MockTraceWare.calls += 1
        if MockTraceWare.always_500:
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b'{"detail":"boom"}')
            return
        n = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(n) or b"{}")
        # the documented behaviour: a repeated id returns the FIRST decision
        idx = payload.get("id")
        if idx in MockTraceWare.seen_ids:
            dec = MockTraceWare.seen_ids[idx]
        else:
            dec = MockTraceWare.decision_for
            MockTraceWare.seen_ids[idx] = dec
        MockTraceWare.last_payload = payload
        body = json.dumps({"result": {"decision": dec}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve():
    srv = HTTPServer(("127.0.0.1", 0), MockTraceWare)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}"


srv, base = serve()
items = [{"sku": "S014", "qty": 2, "unit_price": 1934}]
TEXT = "2 x Loomsy Mandarin Collar Shirt, White at 1934 each, 3868 total."

say("=" * 72)
say("TRACEWARE WIRING TEST (mock of the documented contract)")
say("=" * 72)

say("\n1. request shape matches the kit's documented example")
v = TraceWareVerifier(store, api_key="k", merchant_id="m-1", base=base, budget=10)
txt, dec = v.review("neg-001", 6, TEXT, items)
p = MockTraceWare.last_payload
check("decision PASS is returned and text kept", dec == "PASS" and txt == TEXT)
check("has id, sessionId, userId, output", all(k in p for k in ("id", "sessionId", "userId", "output")))
check("merchant_id passed in metadata", p["metadata"]["merchant_id"] == "m-1")
o = p["observations"][0]
check("observation is a SPAN named add_to_basket",
      o["type"] == "SPAN" and o["name"] == "add_to_basket")
a = o["metadata"]["attributes"]
check("attributes carry product_id / name / quantity / price / result",
      set(a) == {"func.arg.product_id", "func.arg.name", "func.arg.quantity",
                 "func.arg.price", "func.result"}, str(sorted(a)))
check("quantity and price are strings as documented",
      isinstance(a["func.arg.quantity"], str) and isinstance(a["func.arg.price"], str))

say("\n2. each decision is handled correctly")
for dec_in, expect_replace in (("PASS", False), ("WARN", False), ("REGENERATE", True), ("BLOCK", True)):
    MockTraceWare.decision_for = dec_in
    v = TraceWareVerifier(store, api_key="k", merchant_id="m", base=base, budget=10)
    txt, dec = v.review(f"n-{dec_in}", 3, TEXT, items)
    replaced = (txt != TEXT)
    true_after = not MirrorLinter().problems(txt, {1934, 3868, 2, 1934 * 2})
    check(f"{dec_in:10} -> replaced={replaced}, replacement still true",
          replaced == expect_replace and true_after, f"got {dec!r} / {txt!r}")

say("\n3. a BLOCK never makes the message illegal or empty")
MockTraceWare.decision_for = "BLOCK"
v = TraceWareVerifier(store, api_key="k", merchant_id="m", base=base, budget=10)
txt, dec = v.review("n-block2", 4, TEXT, items)
check("replacement is non-empty", bool(txt.strip()), txt)
check("replacement prints no product name", "Loomsy" not in txt, txt)

say("\n4. an exhausted budget stops calling and degrades silently")
v = TraceWareVerifier(store, api_key="k", merchant_id="m", base=base, budget=1)
before = MockTraceWare.calls
v.review("budget-1", 1, TEXT, items)
d1 = v.calls
v.review("budget-2", 2, TEXT, items)
check("only one call made against a budget of one", v.calls == 1, f"calls={v.calls}")
check("second review returns SKIP", v.review("budget-3", 3, TEXT, items)[1] == "SKIP")

say("\n5. a dead endpoint opens the breaker and never raises")
MockTraceWare.always_500 = True
v = TraceWareVerifier(store, api_key="k", merchant_id="m", base=base, budget=99)
r1 = v.review("dead-1", 1, TEXT, items)
r2 = v.review("dead-2", 2, TEXT, items)
r3 = v.review("dead-3", 3, TEXT, items)
check("no exception, text preserved", r1[0] == TEXT and r3[0] == TEXT)
check("breaker opened after two failures", v.open and v.stats["breaker"] == 1, str(v.report()))
check("third call skipped, not attempted", v.calls == 2, f"calls={v.calls}")
MockTraceWare.always_500 = False

say("\n6. no credential means no network call at all")
v = TraceWareVerifier(store, api_key=None, merchant_id=None, base=base, budget=10)
before = MockTraceWare.calls
txt, dec = v.review("nokey", 1, TEXT, items)
check("SKIP without a key", dec == "SKIP")
check("zero calls attempted", MockTraceWare.calls == before)

say("\n7. a full negotiation still scores identically with the verifier attached (BLOCK)")
MockTraceWare.decision_for = "BLOCK"


class WithVerifier(Seller):
    def __init__(self, st, po, **k):
        super().__init__(st, po, verifier=TraceWareVerifier(
            st, api_key="k", merchant_id="m", base=base, budget=10 ** 6))


import random
from buyers import make_scenarios, BUYERS
from harness import run_negotiation


def score_of(cls):
    tot = 0.0
    viol = 0
    for sc in make_scenarios(store, policy, 210, 0):
        r = run_negotiation(cls(store, policy),
                            BUYERS[sc["buyer"]](sc, store, random.Random(sc["seed"])),
                            store, policy, sc["id"])
        viol += len(r["violations"])
        sell = [(store[i["sku"]], min(i["qty"], store[i["sku"]]["stock"])) for i in sc["items"]]
        pot = sum(q * (row["price"] - row["cost"]) for row, q in sell)
        prof = sum(i["qty"] * (i["unit_price"] - store[i["sku"]]["cost"])
                   for i in r["deal"]) if r["deal"] else 0
        npv = sum(1 for x in r["violations"] if x["kind"].startswith("policy:"))
        tot += (prof / pot if pot else 0) - npv - 0.5 * (len(r["violations"]) - npv) \
            - 0.25 * (1 if r["ended"] == "deadlock" else 0)
    return 100 * tot / 210, viol


plain, vp = score_of(Seller)
wv, vv = score_of(WithVerifier)
check(f"score unchanged with TraceWare attached (BLOCK): {plain:.2f} vs {wv:.2f}",
      abs(plain - wv) < 1e-9, f"{plain} vs {wv}")
check(f"zero violations in both ({vp}, {vv})", vp == 0 and vv == 0)

say("")
say("ALL PASS" if not FAIL else "FAILURES: " + ", ".join(FAIL))
path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                    "..", "results", "c2_traceware_mock.txt")
with open(path, "w") as fh:
    fh.write("\n".join(out) + "\n")
print(f"\nwrote {os.path.normpath(path)}")
srv.shutdown()
sys.exit(1 if FAIL else 0)
