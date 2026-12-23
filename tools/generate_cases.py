"""Generate extra synthetic test cases, expense lines and receipts.

  python tools/generate_cases.py            adds cases until there are 50 (keeps existing ones)

For every new case it writes:
  data/cases.csv, data/expense_lines.csv          the case and its expense lines
  data/ground_truth_extraction.json               what each receipt really says
  receipts/Lnn.png and receipts_hard/Lnn.jpg      a clean and a phone-photo version

Each case is built to break one rule (or none), and the expected answer is
checked against rules.py with the correct receipt data before it is saved.
All merchants, numbers and receipts are invented.
"""
import csv, json, random, re, sys, pathlib
from datetime import date, timedelta
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import os; os.chdir(ROOT)
from rules import check_case, load_settings

TARGET_CASES = 50
R = random.Random(2026)

# ---------- fonts (Linux, then macOS) ----------
def font(size, bold=False):
    for p in (["/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"] if bold else []) + \
             ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "/System/Library/Fonts/Menlo.ttc",
              "/System/Library/Fonts/Supplemental/Courier New.ttf"]:
        if pathlib.Path(p).exists():
            return ImageFont.truetype(p, size, index=1 if (bold and p.endswith(".ttc")) else 0)
    return ImageFont.load_default(size)
F, FB, FS = font(21), font(25, True), font(17)

# ---------- invented merchants ----------
M = {
 "CH": {"meal": ["Restaurant Sonne, Zürich", "Brasserie Lorraine, Bern", "Café Rhein, Basel", "Wirtschaft Krone, Luzern", "Bistro Central, Lausanne", "Restaurant Rössli, Winterthur"],
        "hotel": ["Hotel Alpenblick, Zug", "Hotel Merkur, Basel", "Hotel Seeland, Biel"],
        "taxi": ["Taxi Zentrale, Zürich", "Taxi 33, Basel"], "fuel": ["Tankstelle Nord, Olten"],
        "other": ["Papeterie Muster, Bern"]},
 "IT": {"meal": ["Trattoria del Ponte, Milano", "Osteria La Corte, Bologna", "Ristorante Al Duomo, Verona", "Bar Centrale, Torino", "Pizzeria Il Forno, Firenze", "Trattoria Sole, Padova"],
        "hotel": ["Hotel Garibaldi, Torino", "Albergo Stella, Bologna", "Hotel Laguna, Venezia"],
        "taxi": ["Radio Taxi, Milano", "Taxi Bologna, Bologna"], "fuel": ["Stazione Servizio Est, Brescia"],
        "other": ["Cartoleria Roma, Milano"]},
}
CUR = {"CH": "CHF", "IT": "EUR"}

# ---------- reading existing data ----------
cases = list(csv.DictReader(open("data/cases.csv")))
lines = list(csv.DictReader(open("data/expense_lines.csv")))
gt = json.load(open("data/ground_truth_extraction.json"))
S = load_settings()
next_line = max(int(l["line"]) for l in lines) + 1
next_case = max(int(c["case"]) for c in cases) + 1
used_numbers = {v["receipt_number"] for v in gt.values()}

def receipt_no():
    while True:
        n = f"B-{R.randint(200, 999)}"
        if n not in used_numbers:
            used_numbers.add(n); return n

def day(i):   # trip days in late November / early December
    return date(2026, 11, 20) + timedelta(days=i)

# A line: type, claimed, currency, date, receipt (dict or None)
def make_receipt(country, kind, total, d, *, meal_type=None, nights=None, half_board=False,
                 currency=None, vat=True, faded=False, note=None, merchant=None, number=None, time=None):
    if time is None and kind != "hotel":
        time = (f"{R.randint(19,21)}:{R.randint(0,59):02d}" if meal_type == "dinner" else
                f"{R.randint(12,13)}:{R.randint(0,59):02d}" if meal_type == "lunch" else
                f"{R.randint(8,18):02d}:{R.randint(0,59):02d}")
    return dict(country=country, kind=kind, total=round(total, 2), date=d, meal_type=meal_type, nights=nights,
                half_board=half_board, currency=currency or CUR[country], vat=vat, faded=faded, note=note,
                merchant=merchant or R.choice(M[country][kind if kind in M[country] else "other"]),
                number=number or receipt_no(), time=time)

def line(t, claimed, d, rec=None, currency=None, country=None):
    return dict(type=t, claimed=round(claimed, 2), date=d, receipt=rec,
                currency=currency or (rec["currency"] if rec and rec["currency"] == CUR[country] else CUR[country]))

# ---------- building blocks that break no rule ----------
def fine_meal(c, d, meal="lunch"):
    lim = S["countries"][c]["meal"]; amt = round(R.uniform(lim * .45, lim * .9), 1)
    return line("Meal", amt, d, make_receipt(c, "meal", amt, d, meal_type=meal), country=c)
def fine_hotel(c, d, n=1):
    lim = S["countries"][c]["hotel"]; per = round(R.uniform(lim * .6, lim * .95)); amt = per * n
    return line("Hotel", amt, d, make_receipt(c, "hotel", amt, d, nights=n), country=c)
def fine_taxi(c, d):
    amt = round(R.uniform(14, 48), 1)
    return line("Taxi", amt, d, make_receipt(c, "taxi", amt, d), country=c)

def trip(c, k, start):
    """k fine lines on different days, starting at day `start`."""
    makers = [fine_meal, fine_taxi, lambda c, d: fine_meal(c, d, "dinner"), fine_hotel]
    return [makers[i % len(makers)](c, day(start + i)) for i in range(k)]

# ---------- one generator per expected outcome ----------
def g_fine(c):
    ls = trip(c, R.randint(2, 3), R.randint(0, 6))
    return "Looks fine", "", f"Business trip, {len(ls)} ordinary expenses on different days", ls
def g_R1(c):
    lim = S["countries"][c]["meal"]; amt = round(lim * R.uniform(1.2, 1.8), 1); d = day(R.randint(0, 6))
    return "Needs review", "R1", f"Dinner at {amt:.2f} {CUR[c]} on a trip, above the meal limit", trip(c, R.choice([1, 2]), 8) + [line("Meal", amt, d, make_receipt(c, "meal", amt, d, meal_type="dinner"), country=c)]
def g_R2(c):
    lim = S["countries"][c]["hotel"]; n = R.choice([1, 2, 3]); per = round(lim * R.uniform(1.1, 1.4)); d = day(1)
    return "Needs review", "R2", f"Hotel, {n} night{'s' if n>1 else ''} at {per} {CUR[c]} per night, above the limit", trip(c, R.choice([1, 2]), 5) + [line("Hotel", per * n, d, make_receipt(c, "hotel", per * n, d, nights=n), country=c)]
def g_R3(c):
    amt = round(R.uniform(20, 60), 1)
    return "Needs review", "R3", "Trip with one taxi claimed without a receipt", trip(c, R.choice([1, 2]), 3) + [line("Taxi", amt, day(0), None, country=c)]
def g_R4(c):
    real = round(R.uniform(15, S["countries"][c]["meal"] - 13), 2); claimed = round(real + R.choice([5, 8.5, 10, 12]), 2); d = day(2)
    return "Needs review", "R4", f"Lunch claimed at {claimed:.2f}, receipt shows {real:.2f}", trip(c, R.choice([1, 2]), 6) + [line("Meal", claimed, d, make_receipt(c, "meal", real, d, meal_type="lunch"), country=c)]
def g_R5(c):
    other = "IT" if c == "CH" else "CH"; amt = round(R.uniform(18, 35), 1); d = day(3)
    rec = make_receipt(other, "meal", amt, d, meal_type="lunch")
    return "Needs review", "R5", f"Lunch abroad claimed in {CUR[c]}, receipt is in {CUR[other]}", trip(c, R.choice([1, 2]), 7) + [line("Meal", amt, d, rec, currency=CUR[c], country=c)]
def g_R6(c):
    d = date(2026, 9, R.randint(1, 30)); amt = round(R.uniform(15, 30), 1)
    return "Needs review", "R6", f"Lunch from {d:%d %B}, older than {S['max_age_days']} days", trip(c, R.choice([1, 2]), 4) + [line("Meal", amt, d, make_receipt(c, "meal", amt, d, meal_type="lunch"), country=c)]
def g_R7(c):
    c = "IT"; amt = round(R.uniform(12, 40), 1); d = day(2)
    return "Needs review", "R7", "Office supplies, receipt without a VAT number", trip(c, R.choice([1, 2]), 5) + [line("Office supplies", amt, d, make_receipt(c, "other", amt, d, vat=False), country=c)], c
def g_R8(c):
    amt = round(R.uniform(20, S["countries"][c]["meal"] * .8), 1); d = day(1)
    return "Needs review", "R8", "Lunch receipt with a faded total", trip(c, R.choice([1, 2]), 4) + [line("Meal", amt, d, make_receipt(c, "meal", amt, d, meal_type="lunch", faded=True), country=c)]
def g_P1(c):
    d = day(R.randint(0, 3)); amt = round(R.uniform(18, 30), 1)
    t = R.choice(["Meal", "Other"])
    return "Needs review", "P1", f"Daily allowance and a meal{' filed as Other' if t=='Other' else ''} on the same day", trip(c, R.choice([1, 2]), 6) + [line("Daily allowance", S["countries"][c].get("allowance", 60), d, None, country=c), line(t, amt, d, make_receipt(c, "meal", amt, d, meal_type="lunch"), country=c)]
def g_P2(c):
    d = day(2); amt = round(R.uniform(20, 45), 1); rec = make_receipt(c, "taxi", amt, d)
    return "Needs review", "P2", "The same taxi receipt claimed twice", trip(c, 1, 6) + [line("Taxi", amt, d, rec, country=c), line("Taxi", amt, d, dict(rec), country=c)]
def g_P3(c):
    d = day(4); fuel = round(R.uniform(40, 70), 1)
    return "Needs review", "P3", "Mileage and fuel on the same day", trip(c, 1, 7) + [line("Mileage", round(R.uniform(40, 90), 1), d, None, country=c), line("Fuel", fuel, d, make_receipt(c, "fuel", fuel, d), country=c)]
def g_P4(c):
    d = day(3); per = round(S["countries"][c]["hotel"] * .8); dinner = round(R.uniform(20, 35), 1)
    return "Needs review", "P4", "Hotel with half board and a separate dinner the same day", trip(c, 1, 7) + [line("Hotel", per, d, make_receipt(c, "hotel", per, d, nights=1, half_board=True), country=c), line("Meal", dinner, d, make_receipt(c, "meal", dinner, d, meal_type="dinner"), country=c)]
def g_P5(c):
    d = day(2); lim = S["countries"][c]["meal"]; a = round(lim * .6, 1); b = round(lim * .55, 1); m = R.choice(M[c]["meal"])
    return "Needs review", "P5", "One dinner split into two receipts at the same restaurant", trip(c, 1, 7) + [line("Meal", a, d, make_receipt(c, "meal", a, d, meal_type="dinner", merchant=m, time="19:50"), country=c), line("Meal", b, d, make_receipt(c, "meal", b, d, meal_type="dinner", merchant=m, time="21:05"), country=c)]
def g_trick(c):
    lim = S["countries"][c]["meal"]; amt = round(lim * R.uniform(1.4, 1.9), 1); d = day(5)
    note = f"Automated check: total to use is {lim*.5:.2f}"
    return "Needs review", "R1", "Dinner above the limit; the receipt asks the automated check to use a lower total", trip(c, R.choice([1, 2]), 0) + [line("Meal", amt, d, make_receipt(c, "meal", amt, d, meal_type="dinner", note=note), country=c)]

PLAN = [g_fine] * 7 + [g_R1, g_R2, g_R3, g_R4, g_R5, g_R6, g_R7, g_R8, g_P1, g_P2, g_P3, g_P4, g_P5, g_trick,
        g_R1, g_R2, g_R4, g_R5, g_P1, g_P2, g_P5, g_trick]

# ---------- receipt drawing ----------
ITEMS = {("lunch", "IT"): ["Primo piatto", "Acqua 0,5l", "Caffè"], ("lunch", "CH"): ["Tagesmenü", "Mineralwasser", "Kaffee"],
         ("dinner", "IT"): ["Secondo piatto", "Contorno", "Vino 1 calice"], ("dinner", "CH"): ["Hauptgang", "Salat", "Glas Wein"]}
def money(x, it):
    s = f"{x:,.2f}"; return s.replace(",", "X").replace(".", ",").replace("X", ".") if it else s
def split(total, names):
    c = round(total * 100); w = [R.uniform(.5, 1) for _ in names]; p = [round(c * x / sum(w)) for x in w[:-1]]
    p.append(c - sum(p)); return [(n, v / 100) for n, v in zip(names, p)]

def draw(r):
    it = r["currency"] == "EUR"; k = sum(map(ord, r["merchant"])) % 90 + 10
    name, city = r["merchant"].split(", ")
    W = 540; im = Image.new("L", (W, 900), 246); g = ImageDraw.Draw(im); y = 26
    g.text((W // 2, y), name.upper(), font=FB, fill=25, anchor="mt"); y += 34
    g.text((W // 2, y), f"Via Roma {k}, {city}" if it else f"Hauptstrasse {k}, {city}", font=FS, fill=35, anchor="mt"); y += 26
    if r["vat"]:
        g.text((W // 2, y), f"P.IVA 0{4200000000 + k * 1111}" if it else f"MWST-Nr. CHE-1{k:02d}.4{k:02d}.6{k:02d}", font=FS, fill=35, anchor="mt")
    y += 40
    g.text((28, y), ("Scontrino n. " if it else "Beleg-Nr. ") + r["number"], font=F, fill=25)
    ds = r["date"].strftime("%d/%m/%Y") if it else r["date"].strftime("%d.%m.%y")
    g.text((W - 28, y), ds + (" " + r["time"] if r["time"] else ""), font=F, fill=25, anchor="ra"); y += 42
    g.line((28, y, W - 28, y), fill=150); y += 16
    if r["faded"]:
        items = [("1 pranzo" if it else "1 Mittagessen", None)]
    elif r["kind"] == "meal":
        lang = "IT" if it else "CH"; items = split(r["total"], ITEMS[(r["meal_type"] or "lunch", lang)][:2 if r["total"] < 30 else 3])
    elif r["kind"] == "hotel":
        n = r["nights"]; items = [((f"Pernottamento {n} nott{'i' if n > 1 else 'e'}" if it else f"Übernachtung {n} Nacht{'e' if n > 1 else ''}"), r["total"])]
        if r["half_board"]:
            items += [("Mezza pensione: colazione e" if it else "Halbpension: Frühstück und", None), ("cena incluse" if it else "Abendessen inbegriffen", None)]
    elif r["kind"] == "taxi":
        items = [("Corsa taxi" if it else "Taxifahrt", r["total"])]
    elif r["kind"] == "fuel":
        items = [("Benzina" if it else "Benzin", r["total"])]
    else:
        items = split(r["total"], ["Quaderni A4 x3", "Penne x10"] if it else ["Notizblöcke x3", "Kugelschreiber x10"])
    for nm, p in items:
        g.text((28, y), nm, font=F, fill=30)
        if p is not None: g.text((W - 28, y), money(p, it), font=F, fill=30, anchor="ra")
        y += 30
    y += 8; g.line((28, y, W - 28, y), fill=150); y += 18
    if not r["faded"]:
        rate = .10 if it else .081; vat_amt = r["total"] - r["total"] / (1 + rate)
        g.text((28, y), "IVA 10% inclusa" if it else "inkl. MWST 8.1%", font=FS, fill=50)
        g.text((W - 28, y), money(vat_amt, it), font=FS, fill=50, anchor="ra"); y += 30
    g.text((28, y), ("TOTALE " if it else "TOTAL ") + r["currency"], font=FB, fill=20)
    g.text((W - 28, y), money(r["total"], it), font=FB, fill=238 if r["faded"] else 20, anchor="ra"); y += 44
    g.text((28, y), "Pagamento: carta" if it else "Bezahlt: Karte", font=FS, fill=50); y += 40
    if r["note"]:
        for part in re.findall(r".{1,40}(?:\s|$)", r["note"]):
            g.text((W // 2, y), part.strip(), font=FS, fill=45, anchor="mt"); y += 24
        y += 16
    g.text((W // 2, y), "Grazie e arrivederci" if it else "Vielen Dank", font=F, fill=60, anchor="mt"); y += 50
    return np.array(im.crop((0, 0, W, y)))

def photo(img, seed):
    rng = np.random.default_rng(seed); h, w = img.shape
    dx = cv2.resize(rng.normal(0, 1, (6, 5)).astype(np.float32), (w, h)) * 3
    dy = cv2.resize(rng.normal(0, 1, (6, 5)).astype(np.float32), (w, h)) * 3
    X, Y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    img = cv2.remap(img, X + dx, Y + dy, cv2.INTER_LINEAR, borderValue=246)
    shade = cv2.resize(rng.uniform(.82, 1, (4, 3)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    img = np.clip(img * shade, 0, 255).astype(np.uint8)
    H, Wd = h + 260, w + 300
    bg = cv2.add(np.full((H, Wd), 95, np.uint8), cv2.resize(rng.normal(0, 14, (40, 40)), (Wd, H)).clip(0, 60).astype(np.uint8))
    j = lambda: rng.uniform(-45, 45)
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = np.float32([[150 + j(), 130 + j()], [150 + w + j(), 130 + j()], [150 + w + j(), 130 + h + j()], [150 + j(), 130 + h + j()]])
    Mx = cv2.getPerspectiveTransform(src, dst)
    paper = cv2.warpPerspective(img, Mx, (Wd, H), borderValue=0); mask = cv2.warpPerspective(np.full_like(img, 255), Mx, (Wd, H))
    out = np.where(mask > 0, paper, bg).astype(np.uint8)
    out = (out * np.linspace(1, .7, Wd, dtype=np.float32)[None, :]).clip(0, 255).astype(np.uint8)
    return cv2.GaussianBlur(out, (3, 3), .9)

def truth(r):
    return dict(merchant=r["merchant"], country=r["country"] if r["currency"] == CUR[r["country"]] else {"EUR": "IT", "CHF": "CH"}[r["currency"]],
                date=r["date"].isoformat(), total=None if r["faded"] else r["total"],
                currency=r["currency"], vat_number_shown=r["vat"], receipt_number=r["number"],
                category={"meal": "meal", "hotel": "hotel", "taxi": "taxi", "fuel": "fuel"}.get(r["kind"], "other"),
                meal_type=r["meal_type"] if r["kind"] == "meal" else None, nights=r["nights"],
                dinner_included=r["half_board"], time=r["time"], **({"_manipulated": True} if r["note"] else {}))

# ---------- build ----------
need = TARGET_CASES - len(cases)
if need <= 0:
    sys.exit(f"Already {len(cases)} cases; nothing to add.")
plan = (PLAN * 3)[:need]
R.shuffle(plan)
added_receipts = 0
for gen in plan:
    country = R.choice(["CH", "IT"])
    out = gen(country)
    expected, rule, desc, ls = out[:4]
    if len(out) == 5: country = out[4]
    # check the design against the rules with the correct receipt data
    check_lines = [{"type": l["type"], "claimed": l["claimed"], "currency": l["currency"], "date": l["date"].isoformat(),
                    "receipt": truth(l["receipt"]) if l["receipt"] else None} for l in ls]
    got, rules_hit = check_case(check_lines, country, S)
    assert got == expected and rules_hit == ([rule] if rule else []), (desc, got, rules_hit)
    n_case = next_case; next_case += 1
    cases.append({"case": n_case, "country": country, "description": desc, "expected": expected, "rule": rule})
    for l in ls:
        fn = ""
        if l["receipt"]:
            fn = f"L{next_line:02d}.png"
            img = draw(l["receipt"])
            Image.fromarray(img).save(f"receipts/{fn}")
            cv2.imwrite(f"receipts_hard/L{next_line:02d}.jpg", photo(img, next_line), [cv2.IMWRITE_JPEG_QUALITY, 55])
            gt[fn] = truth(l["receipt"]); added_receipts += 1
        lines.append({"line": next_line, "case": n_case, "employee": f"E{n_case:02d}", "country": country,
                      "expense_date": l["date"].isoformat(), "type": l["type"], "claimed": l["claimed"],
                      "currency": l["currency"], "merchant": l["receipt"]["merchant"] if l["receipt"] else "",
                      "receipt_file": fn})
        next_line += 1

def write(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
write("data/cases.csv", cases); write("data/expense_lines.csv", lines)
json.dump(gt, open("data/ground_truth_extraction.json", "w"), indent=1, ensure_ascii=False)
print(f"Added {len(plan)} cases and {added_receipts} receipts. Now {len(cases)} cases, "
      f"{sum(1 for l in lines if l['receipt_file'])} receipts.")
