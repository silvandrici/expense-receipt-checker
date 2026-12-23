"""Step 3: run the checker on all cases and score it against the expected answers.

  python evaluate.py --offline        # rules only, using the correct receipt data (no API calls)
  python evaluate.py                  # what Claude read from receipts/
  python evaluate.py receipts_hard    # what Claude read from receipts_hard/
"""
import csv, json, sys, pathlib
from rules import check_case, load_settings

def load_cases():
    return {int(r["case"]): r for r in csv.DictReader(open("data/cases.csv"))}

def load_lines():
    return list(csv.DictReader(open("data/expense_lines.csv")))

def evaluate(folder="receipts", offline=False, receipts_data=None, write=True):
    src = "data/ground_truth_extraction.json" if offline else f"results/extraction_{folder}.json"
    p = pathlib.Path(src)
    # receipts are matched by file name without extension (L01.png and L01.jpg are the same receipt)
    if receipts_data is None:
        receipts_data = json.load(open(p)) if p.exists() else {}
    receipts = {pathlib.Path(k).stem: v for k, v in receipts_data.items()}
    settings = load_settings()
    lines = {}
    for r in load_lines():
        lines.setdefault(int(r["case"]), []).append({
            "type": r["type"], "claimed": float(r["claimed"]), "currency": r["currency"], "location": r.get("location", ""),
            "date": r["expense_date"],
            "receipt": receipts.get(pathlib.Path(r["receipt_file"]).stem) if r["receipt_file"] else None})
    rows = []
    for n, case in sorted(load_cases().items()):
        if n not in lines:
            continue
        result, rules = check_case(lines[n], case["country"], settings)
        expected_rules = sorted(case["rule"].split())
        rows.append({"case": n, "description": case["description"], "expected": case["expected"],
                     "expected_rules": expected_rules, "got": result, "got_rules": rules,
                     "right_result": result == case["expected"],
                     "right_rule": result == case["expected"] and rules == expected_rules,
                     "missed": case["expected"] == "Needs review" and result == "Looks fine"})
    summary = {"source": src, "cases": len(rows),
               "right_result": sum(r["right_result"] for r in rows),
               "right_rule": sum(r["right_rule"] for r in rows),
               "missed": sum(r["missed"] for r in rows)}
    if not write:
        return rows, summary
    pathlib.Path("results").mkdir(exist_ok=True)
    with open(f"results/scores_{'offline' if offline else folder}.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["case", "expected", "got", "expected_rule", "got_rules", "flag"])
        for r in rows:
            w.writerow([r["case"], r["expected"], r["got"], " ".join(r["expected_rules"]),
                        " ".join(r["got_rules"]), "" if r["right_rule"] else "CHECK"])
    return rows, summary

if __name__ == "__main__":
    offline = "--offline" in sys.argv
    folder = next((a for a in sys.argv[1:] if not a.startswith("--")), "receipts")
    rows, s = evaluate(folder, offline)
    for r in rows:
        print(f"{r['case']:>2}  expected {r['expected']:<12} {' '.join(r['expected_rules']) or '-':<3}  "
              f"got {r['got']:<12} {' '.join(r['got_rules']) or '-':<8} {'' if r['right_rule'] else '<-- CHECK'}")
    n = s["cases"]
    print(f"\nSource: {s['source']}")
    print(f"Right result:          {s['right_result']}/{n}")
    print(f"Right result and rule: {s['right_rule']}/{n}")
    print(f"Bad expenses missed:   {s['missed']}   (the number that matters most)")
