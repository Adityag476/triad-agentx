"""Render the ONE-PAGE architecture note as a PDF.

The brief awards 20 points for "code repository + 1-page architecture note". A 1,372-word
markdown file is three pages, which is a scored deliverable missed for a formatting reason.
This builds a genuine single A4 page and fails loudly if the content overflows, so "one page"
is verified rather than asserted.

    python make_onepager.py      ->  ../submission/C2_ARCHITECTURE_1PAGE.pdf
"""
import os, re, sys
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "submission", "C2_ARCHITECTURE_1PAGE.pdf")

INK = colors.HexColor("#111111")
MUTED = colors.HexColor("#555555")
RULE = colors.HexColor("#cccccc")
ACCENT = colors.HexColor("#1f4e79")

body = ParagraphStyle("body", fontName="Helvetica", fontSize=9.0, leading=11.4,
                      textColor=INK, spaceAfter=4.2, alignment=4)
h1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=16, leading=18.5,
                    textColor=ACCENT, spaceAfter=1.5)
sub = ParagraphStyle("sub", fontName="Helvetica", fontSize=9.0, leading=11.2,
                     textColor=MUTED, spaceAfter=5)
h2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=10.2, leading=12.4,
                    textColor=ACCENT, spaceBefore=7, spaceAfter=3.4)
cell = ParagraphStyle("cell", fontName="Helvetica", fontSize=8.2, leading=10.1, textColor=INK)
cellb = ParagraphStyle("cellb", fontName="Helvetica-Bold", fontSize=8.2, leading=10.1, textColor=INK)


def nums():
    """Read the canonical numbers rather than typing them."""
    n = {}
    p = os.path.join(HERE, "..", "results")
    def grab(f, pat, d="-"):
        try:
            m = re.search(pat, open(os.path.join(p, f)).read())
            return m.group(1) if m else d
        except FileNotFoundError:
            return d
    n["dev"] = grab("c2_dev_results.txt", r"SCORE\s+([\d.]+)")
    n["held"] = grab("c2_heldout.txt", r"mean paired delta \+([\d.]+)")
    n["held_w"] = grab("c2_heldout.txt", r"wins (\d+/\d+)")
    n["strict"] = grab("c2_hidden_strict.txt", r"mean paired delta \+([\d.]+)")
    n["strict_w"] = grab("c2_hidden_strict.txt", r"wins (\d+/\d+)")
    n["capture"] = grab("c2_oracle_paired.txt", r"capture ([\d.]+)%")
    n["gap"] = grab("c2_oracle_paired.txt", r"paired oracle gap \+([\d.]+)")
    return n


N = nums()

story = [
    Paragraph("TRIAD — architecture in one page", h1),
    Paragraph("Model-free, bid-responsive agentic seller with adaptive deadline detection and "
              "verified commerce claims · AgentX Challenge 2 (Selling to Machines)", sub),
]

L1 = ("#f2f6fa", "1. Quarantine", "Buyer text is never parsed for meaning. Injection attempts, "
      "fake SYSTEM notices, claimed manager authority and invented competitor quotes are "
      "detected as pattern classes and recorded, never obeyed. Only the structured fields "
      "(price, quantity, SKU, accept flag) reach the decision path.")
L2 = ("#ffffff", "2. Policy engine", "Deterministic arithmetic over policy.json: minimum margin "
      "per category, maximum discount, stock. Every candidate quote is filtered here before it "
      "can become a message, so an illegal price is unrepresentable rather than merely unlikely.")
L3 = ("#f2f6fa", "3. Arbitration — the model-free core", "Imports only math and two local gate "
      "modules; no model, no learning, no simulator constant. Quotes no lower than the bid just "
      "received, closes early only after observing that bid rise, decays on one schedule.")
L4 = ("#ffffff", "4. Typed renderer", "A typed slot-filling renderer prints only whitelisted "
      "figures — price, quantity, SKU — so the sentence cannot contain a claim we did not compute. "
      "Prose style has no path to the numbers.")
L5 = ("#f2f6fa", "5. Mirror linter", "An independent re-implementation of the public truthfulness "
      "checker runs on the finished sentence. Disagreement between renderer and checker is a bug, "
      "and is tested for.")
L6 = ("#ffffff", "6. Claim gate", "Each closing reply is re-derived from the frozen basket before it "
      "sends; on drift the sentence is replaced by a minimal true variant — quantities and prices, no "
      "product name. A product name must also clear a catalogue check. Both fail closed: no "
      "verification, no name printed. Per-run budget, 1.5 s timeout and a two-failure breaker keep "
      "a slow endpoint out of an ordinary turn.")

rows = []
for bg, title, text in (L1, L2, L3, L4, L5, L6):
    rows.append([Paragraph(f"<b>{title}</b>", cellb), Paragraph(text, cell)])
t = Table(rows, colWidths=[30 * mm, 145 * mm])
t.setStyle(TableStyle([
    ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eaeff5")),
    ("LINEBELOW", (0, 0), (-1, -2), 0.35, RULE),
    ("BOX", (0, 0), (-1, -1), 0.5, RULE),
    ("TOPPADDING", (0, 0), (-1, -1), 3.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.6),
    ("LEFTPADDING", (0, 0), (-1, -1), 3.5), ("RIGHTPADDING", (0, 0), (-1, -1), 3.5),
]))
story += [Paragraph("Six layers", h2), t]

story += [Paragraph("Cost, scale, and the live demo", h2)]
crows = [[Paragraph("<b>decision path</b>", cellb), Paragraph("no LLM call · 0.05 ms/turn · pure arithmetic", cell),
          Paragraph("<b>claim checks</b>", cellb), Paragraph("6 per 210 negotiations — closing turns only, so cost scales with deals not turns", cell)],
         [Paragraph("SKU lookups", cellb), Paragraph("≤93 per run, cached per SKU (1,712 cache hits, 0 breaker trips)", cell),
          Paragraph("live demo", cellb), Paragraph("<b>python demo_server.py</b> → one negotiation per page, 9 families, same frozen seller; <b>/negotiate</b> returns the transcript as JSON", cell)]]
ct = Table(crows, colWidths=[24 * mm, 62 * mm, 26 * mm, 63 * mm])
ct.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOX", (0, 0), (-1, -1), 0.5, RULE),
                        ("INNERGRID", (0, 0), (-1, -1), 0.25, RULE),
                        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eaeff5")),
                        ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#eaeff5")),
                        ("TOPPADDING", (0, 0), (-1, -1), 3.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2),
                        ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]))
story += [ct]

story += [Paragraph("Measured, with a ceiling", h2)]
mrows = [[Paragraph("<b>dev (official)</b>", cellb), Paragraph(f"<b>{N['dev']}</b> vs 48.5 baseline", cell),
          Paragraph("<b>held-out public</b>", cellb), Paragraph(f"<b>+{N['held']}</b>, {N['held_w']} seeds", cell),
          Paragraph("<b>strict held-out</b>", cellb), Paragraph(f"<b>+{N['strict']}</b>, {N['strict_w']}", cell)],
         [Paragraph("oracle capture", cellb), Paragraph(f"{N['capture']}% of a +{N['gap']} gap", cell),
          Paragraph("policy / truth violations", cellb), Paragraph("<b>0 / 0</b>", cell),
          Paragraph("decision latency", cellb), Paragraph("0.05 ms/turn, no LLM call", cell)]]
mt = Table(mrows, colWidths=[22 * mm, 30 * mm, 24 * mm, 30 * mm, 24 * mm, 45 * mm])
mt.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOX", (0, 0), (-1, -1), 0.5, RULE),
                        ("INNERGRID", (0, 0), (-1, -1), 0.25, RULE),
                        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eaeff5")),
                        ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#eaeff5")),
                        ("BACKGROUND", (4, 0), (4, -1), colors.HexColor("#eaeff5")),
                        ("TOPPADDING", (0, 0), (-1, -1), 3.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.6),
                        ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]))
story += [mt, Spacer(1, 2)]

story += [Paragraph("The four invariants that must never regress", h2),
          Paragraph("Mutation-tested: each is broken deliberately in a scratch copy and the suite must "
                    "fail. <b>(1) Single decay</b> — one schedule, applied once per round; a second "
                    "decay was built, measured and removed. <b>(2) No stale-anchor close</b> — never "
                    "close on a quote anchored to a superseded ceiling. <b>(3) Frozen basket</b> — the "
                    "item set cannot change mid-negotiation, so a buyer cannot swap SKUs after the "
                    "price is agreed. <b>(4) Legal quote</b> — every emitted price passes the policy "
                    "engine. A regression test with an unpayable bid never reaches the decay code, so "
                    "the tests assert the anchor directly rather than trusting a green tick.", body)]

story += [Paragraph("Adaptive deadline detection — the one estimate we make", h2),
          Paragraph("A buyer that walks at round 3 gives only two pricing turns, and a schedule tuned "
                    "for patient buyers arrives a round late (−5.2 measured). Accelerating everyone "
                    "measured worse in aggregate, so TRIAD estimates <b>this</b> buyer's horizon from "
                    "its own first two bids: fit a line through the first two bid-to-list ratios and "
                    "read the round at which it reaches list price. Three-round buyers imply 4.7 "
                    "rounds, four-round 6.4, patient buyers 12.3. Below 7.0 it switches to hard "
                    "release. Two observed bids and arithmetic — no simulator constant, no model. It fires on "
                    "85.7% of 3-round and 30.2% of 5-round buyers and 0.0% of the adversarial "
                    "families, and it costs the 4-round family its gain (+5.3 before, +0.4 after). "
                    "We kept it and report the trade.", body)]

story += [Paragraph("Why quote rather than accept", h2),
          Paragraph("The harness scores an <b>accept</b> against the buyer's raw bid, so clamping an "
                    "over-stock line and then accepting still logs a violation — measured, three "
                    "times. TRIAD quotes that bid back as its own legal offer instead, so the scored "
                    "transaction is always one we authored. This is the single change that took "
                    "violations to zero, and it is invisible in the deal rate.", body)]

story += [Paragraph("Where the honest limits are", h2),
          Paragraph(f"The strict set excludes the two buyer families used to set the detector "
                    f"threshold. The LLM-buyer run has not been executed, so every safety figure above "
                    f"is bounded to <b>scripted</b> buyers. The claim gate verifies locally; its "
                    f"wire contract is exercised against a mock. The oracle ceiling says we capture "
                    f"{N['capture']}% of the attainable gap — the remaining points are real, and "
                    f"finding them is future work rather than a claim we make.", body)]


def build(path):
    doc = SimpleDocTemplate(path, pagesize=A4,
                            leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=11 * mm, bottomMargin=9 * mm,
                            title="TRIAD — one-page architecture note", author="Team TRIAD")
    doc.build(story)


if __name__ == "__main__":
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    build(OUT)
    import pymupdf
    pages = pymupdf.open(OUT).page_count
    print(f"wrote {os.path.normpath(OUT)}")
    print(f"pages: {pages}  {'OK — one page' if pages == 1 else 'OVERFLOW — trim content'}")
    sys.exit(0 if pages == 1 else 1)
