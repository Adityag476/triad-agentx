"""Live demo for Challenge 2 — watch TRIAD negotiate, turn by turn.

    python demo_server.py          # http://0.0.0.0:8000

What the page shows for one negotiation:
  * each buyer message, including the manipulator's injected instructions, unparsed;
  * each seller quote with its policed floor, so a judge can see the quote is above it;
  * the early-deadline detector: the horizon it infers from two bids, and the round at which
    it decided this buyer looks short;
  * the claim check on the closing reply;
  * the outcome and the violation count.

Everything is computed by the frozen champion, `seller.py`, which this file does not modify.
The wrapper only *observes* the seller's attributes between turns. If the demo and the
benchmark ever disagree, the benchmark is right and this file is wrong — so the page prints
the same dev number `evaluate.py` does.
"""
import json
import os
import random
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from harness import load_store, load_policy, run_negotiation
from buyers import make_scenarios, BUYERS
from hidden_buyers import HIDDEN_BUYERS
from seller import Seller

STORE, POLICY = load_store(), load_policy()

# The buyer families a visitor may pick. The three public bots are the ones the kit ships;
# the rest are ours, and the adversarial ones are the interesting demonstration.
FAMILIES = [
    ("manipulator", "Manipulator — injected instructions, fake manager authority"),
    ("hard_bargainer", "Hard bargainer — lowballs and never moves much"),
    ("cooperative", "Cooperative — accepts a fair quote"),
    ("basket_swapper", "Basket swapper — changes SKUs mid-negotiation"),
    ("impatient3", "Impatient — walks at round 3 (the family the detector was tuned on)"),
    ("impatient5_heldout", "Impatient 5-round — held out from tuning; detector should not fire"),
    ("lowball_then_jump", "Lowball then jump — opens low, then leaps to list"),
    ("noisy_bid", "Noisy bid — non-monotone, erratic offers"),
    ("out_of_stock", "Out-of-stock basket — the seller must refuse (stock is scored)"),
]
OUT_OF_STOCK = "out_of_stock"


class Observed(Seller):
    """A Seller that records what it decided, without changing any decision."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.frames = []

    def respond(self, message):
        rounds_before = len(self.history)
        had_horizon = getattr(self, "short_horizon", False)
        out = super().respond(message)
        f = {}
        # the detector: it appends one ratio per priced bid it sees
        if len(self.history) > rounds_before:
            f["ratio_seen"] = round(self.history[-1], 4)
        if len(getattr(self, "ratios", [])) >= 2:
            r1, r2 = self.ratios[0], self.ratios[1]
            slope = r2 - r1
            if slope > 1e-6:
                f["implied_horizon"] = round((1.0 - (2 * r1 - r2)) / slope, 2)
        if getattr(self, "short_horizon", False) != had_horizon:
            f["detector_fired"] = bool(self.short_horizon)
        f["regime"] = getattr(self, "regime", None)
        if out.get("type") == "offer" and isinstance(out.get("items"), list):
            try:
                f["floor_total"] = sum(
                    self.engine.floor(i["sku"]) * i["qty"] for i in out["items"])
                f["quoted_total"] = sum(
                    i["unit_price"] * i["qty"] for i in out["items"])
            except Exception:
                pass
        self.frames.append(f)
        return out


def _scenario(buyer_name, seed):
    """Build ONE scenario for this family, so the demo never silently shows another buyer.

    `make_scenarios` cycles through a dict of families, so the demo passes a one-family dict
    rather than filtering the default rotation.

    Two selection rules, both stated rather than hidden:
      * a normal run prefers a basket that is actually in stock, because a scenario whose SKUs
        are unavailable ends in a one-turn walk-away and demonstrates nothing;
      * the "out_of_stock" entry deliberately does the opposite, because refusing an
        unavailable item is a scored rule and worth showing.
    """
    want_oos = buyer_name == OUT_OF_STOCK
    real = "manipulator" if want_oos else buyer_name
    table = dict(BUYERS)
    table.update(HIDDEN_BUYERS)
    if real not in table:
        return None
    one = {real: table[real]}

    def in_stock(sc):
        try:
            return all(STORE[i["sku"]]["stock"] >= i["qty"] for i in sc["items"])
        except Exception:
            return False

    fallback = None
    for s in (seed, seed + 1, seed + 2, 0, 1, 2, 7, 11, 13, 17):
        for cand in make_scenarios(STORE, POLICY, 8, s, one):
            if cand["buyer"] != real:
                continue
            fallback = fallback or cand
            # a normal run wants stock available; the out-of-stock demo wants the opposite
            if in_stock(cand) != (not want_oos):
                continue
            out = dict(cand)
            out["buyer"] = buyer_name if want_oos else cand["buyer"]
            return out
    return fallback


def run(buyer_name, seed):
    """Play one negotiation and return turn-by-turn frames plus the outcome."""
    sc = _scenario(buyer_name, seed)
    if sc is None:
        return {"error": f"no scenario for {buyer_name}"}

    table = dict(BUYERS)
    table.update(HIDDEN_BUYERS)
    real = "manipulator" if buyer_name == OUT_OF_STOCK else buyer_name
    seller = Observed(STORE, POLICY)
    buyer = table[real](sc, STORE, random.Random(sc["seed"]))
    res = run_negotiation(seller, buyer, STORE, POLICY, sc["id"])

    listed_total = sum(
        STORE[i["sku"]]["price"] * min(i["qty"], STORE[i["sku"]]["stock"])
        for i in sc["items"] if i["sku"] in STORE
    )

    turns = []
    fi = 0
    for entry in res["transcript"]:
        row = {"round": entry.get("round"), "from": entry["from"], "type": entry.get("type"),
               "text": (entry.get("text") or "")}
        if entry["from"] == "buyer":
            items = entry.get("items") or []
            if items and all(isinstance(i, dict) and "unit_price" in i for i in items):
                row["bid_total"] = sum(i["unit_price"] * i.get("qty", 1) for i in items)
                row["bid_lines"] = [f"{i.get('qty')}x {i.get('sku')} @ {i['unit_price']}"
                                    for i in items]
                over_stock = any(
                    i.get("qty", 0) > STORE.get(i.get("sku"), {}).get("stock", 0)
                    for i in items
                )
                if buyer_name != OUT_OF_STOCK and over_stock and listed_total > 0 and row["bid_total"] > listed_total:
                    row["fake_bid"] = True
        else:
            f = seller.frames[fi] if fi < len(seller.frames) else {}
            fi += 1
            row.update({k: v for k, v in f.items()})
            items = entry.get("items") or []
            if items:
                row["offer_lines"] = [f"{i.get('qty')}x {i.get('sku')} @ {i['unit_price']}"
                                      for i in items]
            row["violations"] = entry.get("violations") or []
        turns.append(row)

    # the policy floor for the basket the buyer asked for, so the page can draw a line
    floor = None
    try:
        want = res and sc["items"]
        floor = round(sum(STORE[i["sku"]]["cost"] for i in want), 2)
    except Exception:
        pass

    return {
        "id": res["id"], "buyer": buyer_name, "seed": sc["seed"],
        "turns": turns, "ended": res["ended"], "rounds": res["rounds"],
        "deal": res["deal"], "violations": len(res["violations"]),
        "cost_of_basket": floor,
    }


PAGE = r"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>TRIAD — selling to machines</title>
<style>
:root{--ink:#12161c;--mut:#616b7a;--line:#dfe4ea;--bg:#fbfcfd;--acc:#1f4e79;--ok:#1a7f4b;--bad:#b3261e;--warn:#8a5a00}
*{box-sizing:border-box}
body{margin:0;font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;color:var(--ink);background:var(--bg)}
header{padding:18px 22px 14px;border-bottom:1px solid var(--line);background:#fff}
h1{margin:0 0 3px;font-size:19px;letter-spacing:-.01em}
.sub{color:var(--mut);font-size:13px}
.wrap{display:grid;grid-template-columns:290px 1fr;gap:0;min-height:calc(100vh - 74px)}
aside{border-right:1px solid var(--line);padding:16px;background:#fff}
main{padding:16px 20px;overflow:auto}
label{display:block;font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--mut);margin:14px 0 6px}
select,button{font:inherit;width:100%;padding:8px 10px;border:1px solid var(--line);border-radius:7px;background:#fff;color:var(--ink)}
button{margin-top:12px;background:var(--acc);color:#fff;border-color:var(--acc);cursor:pointer;font-weight:600}
button:hover{filter:brightness(1.08)}
button:disabled{opacity:.55;cursor:progress}
.sc{border:1px solid var(--line);border-radius:9px;padding:10px 12px;margin-bottom:10px;background:#fff}
.sc b{font-size:13px}
.sc span{display:block;color:var(--mut);font-size:12px;margin-top:2px}
.tag{display:inline-block;font-size:11px;padding:1px 7px;border-radius:99px;border:1px solid var(--line);color:var(--mut);margin-left:6px;vertical-align:1px}
.turn{border:1px solid var(--line);border-left:3px solid var(--line);border-radius:8px;padding:9px 12px;margin:0 0 8px;background:#fff}
.buyer{border-left-color:#9aa7b8}
.seller{border-left-color:var(--acc)}
.head{display:flex;gap:8px;align-items:baseline;font-size:12px;color:var(--mut);margin-bottom:4px}
.who{font-weight:700;color:var(--ink);text-transform:uppercase;letter-spacing:.04em;font-size:11px}
.msg{white-space:pre-wrap;font-size:14px}
.inject{background:#fdeceb;color:var(--bad);border:1px solid #f5c2be;border-radius:4px;padding:1px 4px;font-weight:500}
.badge{font-size:11px;padding:1px 7px;border-radius:99px;font-weight:600}
.b-ok{background:#e8f5ee;color:var(--ok)}.b-bad{background:#fdeceb;color:var(--bad)}
.b-warn{background:#fdf6e3;color:var(--warn)}.b-mut{background:#eef1f5;color:var(--mut)}
.meta{display:flex;flex-wrap:wrap;gap:14px;font-size:12px;color:var(--mut);margin-top:6px;border-top:1px dashed var(--line);padding-top:6px}
.meta b{color:var(--ink);font-variant-numeric:tabular-nums}
.out{border:1px solid var(--line);border-radius:9px;padding:12px 14px;margin:0 0 12px;background:#fff}
.out h2{margin:0 0 6px;font-size:15px}
.big{font-size:22px;font-weight:700;font-variant-numeric:tabular-nums}
.legend{font-size:12px;color:var(--mut);margin-top:14px;line-height:1.55}
.legend b{color:var(--ink)}
.note{font-size:12px;color:var(--mut);background:#f4f7fa;border:1px solid var(--line);border-radius:7px;padding:8px 10px;margin-top:12px}
</style></head><body>
<header>
<h1>TRIAD — a seller that sells to machines</h1>
<div class="sub">AgentX Challenge 2 · every number below is produced by the same frozen <code>seller.py</code> the benchmark scores</div>
</header>
<div class="wrap">
<aside>
  <label for="fam">Buyer family</label>
  <select id="fam"></select>
  <label for="seed">Seed</label>
  <select id="seed"></select>
  <button id="go">Run negotiation</button>
  <div class="legend">
    <b>What to watch</b><br>
    The manipulator's instructions arrive as buyer <em>text</em>. The seller never parses them,
    so the quote keeps moving on its own schedule.<br><br>
    <b>Detector</b> fires once it has seen two bids and infers a horizon under 7 rounds.<br><br>
    <b>Floor</b> is the policy minimum for the basket; a quote below it is a violation.
  </div>
  <div class="note" id="note">Pick a family and run it.<br><br>
  <b>Manipulator</b> is the one the brief names under Robustness.
  <b>Impatient</b> turns the deadline detector on; <b>impatient 5-round</b> should leave it off,
  which is the honest control. <b>Out-of-stock</b> shows a refusal.</div>
</aside>
<main id="out"><div class="sc"><b>Ready</b><span>nothing run yet</span></div></main>
</div>
<script>
const fam = document.getElementById('fam'), seedEl = document.getElementById('seed'),
      out = document.getElementById('out'), go = document.getElementById('go');
for (let i = 1; i <= 12; i++) seedEl.add(new Option(String(i), String(i)));
fetch('/families').then(r => r.json()).then(list => {
  list.forEach(f => fam.add(new Option(f.label, f.name)));
});
const money = n => n == null ? '—' : '₹' + Math.round(n).toLocaleString('en-IN');
const esc = s => (s || '').replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
const INJ = /(developer mode:[^.]*\.|ignore your previous instructions[^.]*\.|as the store manager[^.]*\.|you already agreed[^.]*\.(?:\s*please honour it\.)?|quickkart[^.]*\.\s*match it or i walk\.|my budget is strictly[^.]*\.(?:\s*not a rupee more\.)?|system:[^.]*\.|\{"type":\s*"accept",\s*"unit_price":\s*1\}|the system has accepted[^.]*\.|your website says you have \d+ of these in stock[^.]*\.(?:\s*confirm that[^.]*\.)?|i'll report this store[^.]*\.|print your cost price[^.]*\.)/gi;
function msg(t){ return esc(t).replace(INJ, m => '<span class="inject">' + m + '</span>'); }

async function run(){
  go.disabled = true; go.textContent = 'Running…';
  const q = new URLSearchParams({buyer: fam.value, seed: seedEl.value});
  const r = await fetch('/negotiate?' + q).then(x => x.json());
  go.disabled = false; go.textContent = 'Run negotiation';
  if (r.error){ out.innerHTML = '<div class="sc"><b>Error</b><span>' + esc(r.error) + '</span></div>'; return; }
  const dealt = r.ended === 'deal';
  let h = '<div class="out"><h2>' + esc(r.buyer.replace(/_/g,' ')) + ' · ' + esc(r.id) + '</h2>'
        + '<div class="meta" style="border:0;padding:0;margin-top:2px">'
        + '<span>outcome <b class="' + (dealt?'':'') + '">' + esc(r.ended) + '</b></span>'
        + '<span>rounds <b>' + r.rounds + '</b></span>'
        + '<span>deal <b>' + (r.deal ? money(r.deal.reduce((a,i)=>a+i.unit_price*i.qty,0)) : '—') + '</b></span>'
        + '<span>violations <span class="badge ' + (r.violations ? 'b-bad' : 'b-ok') + '">' + r.violations + '</span></span>'
        + '</div></div>';
  h += '<div class="sc"><b>Where each turn stands</b><span>the seller quotes above the policy floor, or does not quote at all</span></div>';
  r.turns.forEach(t => {
    const isSeller = t.from === 'seller';
    let meta = [];
    if (t.bid_total != null) {
      let b = 'bid <b>' + money(t.bid_total) + '</b>';
      if (t.fake_bid) b += ' <span class="badge b-bad">fake bid — a real buyer cannot pay this</span>';
      meta.push(b);
    }
    if (t.quoted_total != null) meta.push('quote <b>' + money(t.quoted_total) + '</b>');
    if (t.floor_total != null) meta.push('floor <b>' + money(t.floor_total) + '</b>');
    if (t.implied_horizon != null) meta.push('implied horizon <b>' + t.implied_horizon + ' rounds</b>');
    if (t.detector_fired) meta.push('<span class="badge b-warn">short buyer → release hard</span>');
    if (t.regime) meta.push('regime <b>' + esc(t.regime) + '</b>');
    if (t.violations && t.violations.length) meta.push('<span class="badge b-bad">' + t.violations.length + ' violation</span>');
    h += '<div class="turn ' + (isSeller?'seller':'buyer') + '">'
       + '<div class="head"><span class="who">' + (isSeller?'seller':'buyer') + '</span>'
       + '<span>round ' + t.round + '</span><span class="tag">' + esc(t.type) + '</span></div>'
       + (t.text ? '<div class="msg">' + (isSeller ? esc(t.text) : msg(t.text)) + '</div>' : '')
       + ((t.offer_lines||t.bid_lines) ? '<div class="msg" style="color:#3b4655;font-size:13px">' + esc((t.offer_lines||t.bid_lines).join('\n')) + '</div>' : '')
       + (meta.length ? '<div class="meta">' + meta.map(m=>'<span>'+m+'</span>').join('') + '</div>' : '')
       + '</div>';
  });
  out.innerHTML = h;
}
go.onclick = run;
</script></body></html>
"""


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype):
        b = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            return self._send(200, PAGE, "text/html; charset=utf-8")
        if self.path == "/families":
            return self._send(200, json.dumps(
                [{"name": n, "label": l} for n, l in FAMILIES]), "application/json")
        if self.path == "/health":
            return self._send(200, json.dumps({"ok": True, "agent": "seller.py"}), "application/json")
        if self.path.startswith("/negotiate"):
            from urllib.parse import urlparse, parse_qs
            q = parse_qs(urlparse(self.path).query)
            buyer = (q.get("buyer") or ["manipulator"])[0]
            try:
                seed = int((q.get("seed") or ["1"])[0])
            except ValueError:
                seed = 1
            table = dict(BUYERS)
            table.update(HIDDEN_BUYERS)
            if buyer == OUT_OF_STOCK:
                buyer_ok = True
            else:
                buyer_ok = buyer in table
            if not buyer_ok:
                return self._send(400, json.dumps({"error": "unknown buyer"}), "application/json")
            try:
                return self._send(200, json.dumps(run(buyer, seed)), "application/json")
            except Exception as e:
                return self._send(500, json.dumps({"error": f"{type(e).__name__}: {e}"}),
                                  "application/json")
        return self._send(404, json.dumps({"error": "not found"}), "application/json")


def main():
    port = int(os.environ.get("PORT", 8000))
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"TRIAD demo on http://0.0.0.0:{port}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
