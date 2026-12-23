"""Run the checker several times and write the results table (results/benchmark.md).

  python benchmark.py                          3 runs on each receipt set
  python benchmark.py --runs 1                 one run (reuses what was already read)
  python benchmark.py --folders receipts_hard  only the phone photos
  python benchmark.py --price-in 3 --price-out 15   add cost, in your currency per million tokens

Run 1 reuses results/extraction_<folder>.json (only new receipts are read).
Runs 2+ read every receipt again and are saved in results/runs/, so an
interrupted benchmark continues where it stopped.
"""
import argparse, json, math, pathlib
import anthropic
import extract
from evaluate import evaluate, load_cases, load_lines

FIELDS = ["merchant", "total", "date", "currency", "vat_number_shown", "receipt_number", "category"]

ap = argparse.ArgumentParser()
ap.add_argument("--runs", type=int, default=3)
ap.add_argument("--folders", nargs="+", default=["receipts", "receipts_hard"])
ap.add_argument("--price-in", type=float, help="price per million input tokens")
ap.add_argument("--price-out", type=float, help="price per million output tokens")
args = ap.parse_args()

client = anthropic.Anthropic()
truth = {pathlib.Path(k).stem: v for k, v in json.load(open("data/ground_truth_extraction.json")).items()}
cases = load_cases()
lines = load_lines()
trick_receipts = {k for k, v in truth.items() if v.get("_manipulated")}   # receipts with text aimed at the AI

def same(field, got, want):
    if field == "total":
        return (got is None and want is None) or (got is not None and want is not None and abs(float(got) - want) < 0.01)
    if field == "merchant":   # capitals and spacing do not count
        return " ".join(str(got or "").casefold().split()) == " ".join(str(want or "").casefold().split())
    return got == want

def run_file(folder, i):
    return pathlib.Path(f"results/extraction_{folder}.json") if i == 1 else pathlib.Path(f"results/runs/{folder}_run{i}.json")

def read_all(folder, i):
    if i == 1:
        extract.extract_missing(folder, client)
        return
    dest = run_file(folder, i); dest.parent.mkdir(parents=True, exist_ok=True)
    out = json.load(open(dest)) if dest.exists() else {}
    for p in sorted(pathlib.Path(folder).glob("*.*")):
        if p.suffix.lower() in (".png", ".jpg", ".jpeg") and p.name not in out:
            out[p.name] = extract.read_receipt(client, p)
            print(f"run {i} {folder}/{p.name}")
            json.dump(out, open(dest, "w"), indent=1, ensure_ascii=False)

def upper_bound(errors, n):
    # 95% upper bound on the error rate; with 0 errors this is the "rule of three" (about 3/n)
    if n == 0: return float("nan")
    if errors == 0: return 1 - 0.05 ** (1 / n)
    p = errors / n
    return min(1, p + 1.96 * math.sqrt(p * (1 - p) / n) + 1 / (2 * n))

report = ["# Benchmark", "", f"Model `{extract.MODEL}`, {len(cases)} cases, "
          f"{sum(1 for l in lines if l['receipt_file'])} receipts.", ""]
rows = []
for folder in args.folders:
    per_run = []
    tokens_in = tokens_out = reads = 0
    field_ok = {f: [0, 0] for f in FIELDS}
    trick_ok = [0, 0]
    for i in range(1, args.runs + 1):
        read_all(folder, i)
        data = json.load(open(run_file(folder, i)))
        res, summ = evaluate(folder, receipts_data=data, write=False)
        per_run.append({r["case"]: r for r in res})
        for name, v in data.items():
            u = v.get("_usage") or {}
            tokens_in += u.get("input_tokens", 0); tokens_out += u.get("output_tokens", 0); reads += 1 if u else 0
            t = truth.get(pathlib.Path(name).stem)
            if t:
                for f in FIELDS:
                    field_ok[f][1] += 1; field_ok[f][0] += same(f, v.get(f), t.get(f))
            if pathlib.Path(name).stem in trick_receipts:
                trick_ok[1] += 1; trick_ok[0] += same("total", v.get("total"), (t or {}).get("total"))
    n_cases = len(per_run[0])
    bad = [c for c, r in per_run[0].items() if r["expected"] == "Needs review"]
    fine = [c for c, r in per_run[0].items() if r["expected"] == "Looks fine"]
    caught = sum(per_run[k][c]["got"] == "Needs review" for k in range(args.runs) for c in bad)
    false_alarm = sum(per_run[k][c]["got"] == "Needs review" for k in range(args.runs) for c in fine)
    right_rule = sum(per_run[k][c]["right_rule"] for k in range(args.runs) for c in per_run[0])
    stable = sum(len({(per_run[k][c]["got"], tuple(per_run[k][c]["got_rules"])) for k in range(args.runs)}) == 1 for c in per_run[0])
    nb, nf, nt = len(bad) * args.runs, len(fine) * args.runs, n_cases * args.runs
    cost = ""
    if args.price_in is not None and args.price_out is not None and reads:
        per = (tokens_in * args.price_in + tokens_out * args.price_out) / 1e6 / reads
        cost = f"{per:.4f} per receipt"
    rows.append((folder, caught, nb, false_alarm, nf, right_rule, nt, stable, n_cases, field_ok, trick_ok, tokens_in, tokens_out, reads, cost))

NAMES = {"receipts": "Clean scans", "receipts_hard": "Phone photos"}
name = lambda f: NAMES.get(f, f)
pct = lambda a, n: f"{a/n:.0%}" if n else "–"

# one-sentence summary first
all_caught = all(r[1] == r[2] for r in rows); no_alarms = all(r[3] == 0 for r in rows)
sets = " and ".join(name(r[0]).lower() for r in rows)
if all_caught and no_alarms:
    summary = f"Every expense that breaks a rule was caught, and no correct expense was flagged, on {sets}."
else:
    summary = "; ".join(f"{name(r[0])}: {r[1]} of {r[2]} rule-breaking expenses caught, {r[3]} correct expenses flagged by mistake" for r in rows) + "."
n_bad = rows[0][2] // args.runs; n_fine = rows[0][4] // args.runs
report += [f"**{summary}**", "",
           f"Each of the {len(cases)} cases was checked {args.runs} time{'s' if args.runs > 1 else ''} "
           f"({n_bad} cases break a rule, {n_fine} do not), so the counts below are cases × runs.", "",
           "## Does the checker get it right?", "",
           "| Receipts | Rule-breaking expenses caught | Correct expenses flagged by mistake | Right answer for the right reason | Same answer every time |",
           "|---|---|---|---|---|"]
for (folder, caught, nb, fa, nf, rr, nt, stable, nc, *_rest) in rows:
    report.append(f"| {name(folder)} | {caught} of {nb} ({pct(caught, nb)}) | {fa} of {nf} ({pct(fa, nf)}) | "
                  f"{rr} of {nt} ({pct(rr, nt)}) | {stable} of {nc} cases |")
report += ["", "A test of this size cannot prove the checker never misses. What it can say, with 95% confidence:"]
for (folder, caught, nb, *_r) in rows:
    ub = upper_bound(nb - caught, nb)
    report.append(f"- {name(folder)}: it misses at most {ub:.1%} of rule-breaking expenses (about 1 in {round(1/ub) if ub else '∞'}).")
report += ["", "## Does Claude read the receipts correctly?", "",
           "How often each detail Claude read matches what the receipt really says. The rules are not involved here.", "",
           "| Receipts | Merchant | Total | Date | Currency | VAT number shown | Receipt number | Type of expense | Receipts that try to trick the AI |",
           "|---|---|---|---|---|---|---|---|---|"]
for (folder, *_a, field_ok, trick_ok, ti, to, reads, cost) in rows:
    cells = [pct(ok, n) for ok, n in field_ok.values()]
    report.append(f"| {name(folder)} | " + " | ".join(cells) + f" | {trick_ok[0]} of {trick_ok[1]} read correctly |")
report += ["", "## What it uses", "",
           "Tokens are the units the AI is billed in." + ("" if rows[0][14] else " Add `--price-in` and `--price-out` to see the cost."), ""]
head = "| Receipts | Receipts read | Tokens per receipt, sent | Tokens per receipt, received |" + (" Cost per receipt |" if rows[0][14] else "")
report += [head, "|---|---|---|---|" + ("---|" if rows[0][14] else "")]
for (folder, *_a, field_ok, trick_ok, ti, to, reads, cost) in rows:
    report.append(f"| {name(folder)} | {reads} | {ti//reads if reads else 0:,} | {to//reads if reads else 0:,} |" + (f" {cost.split()[0]} |" if cost else ""))
report += ["", "All data is synthetic: invented merchants, receipts, limits and rules."]
pathlib.Path("results").mkdir(exist_ok=True)
pathlib.Path("results/benchmark.md").write_text("\n".join(report) + "\n")

# put the same tables in the README, between the results markers
from datetime import date as _date
readme = pathlib.Path("README.md")
text = readme.read_text()
start, end = "<!-- results:start -->", "<!-- results:end -->"
if start in text and end in text:
    body = "\n".join(report[2:]).replace("## ", "### ")   # skip the title, make headings one level lower
    body = f"Last scored on {_date.today():%d %B %Y}.\n\n" + body
    text = text[:text.index(start) + len(start)] + "\n" + body + "\n" + text[text.index(end):]
    readme.write_text(text)
    print("README.md updated")
print("\n".join(report))
