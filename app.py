"""Local interface for the expense checker.

  pip install -r requirements.txt
  export ANTHROPIC_API_KEY=...
  python app.py            then open http://127.0.0.1:5000

Left: cases, expense lines and receipts (add new ones).
Middle: rules and limits (change them).
Right: run the checker and see the score.
"""
import csv, json, os, pathlib, shutil
from flask import Flask, jsonify, request, render_template, send_file, abort
from evaluate import evaluate, load_cases, load_lines
from rules import load_settings, SETTINGS_FILE
from extract import extract_missing

FOLDERS = {"receipts": "Clean receipts", "receipts_hard": "Hard receipts (photos)"}
TYPES = ["Meal", "Hotel", "Taxi", "Fuel", "Mileage", "Daily allowance", "Office supplies", "Other"]
CASE_FIELDS = ["case", "country", "description", "expected", "rule"]
LINE_FIELDS = ["line", "case", "employee", "country", "expense_date", "type", "claimed", "currency", "merchant", "receipt_file", "location"]

app = Flask(__name__)
app.json.sort_keys = False   # keep the rules in their own order (R1..R8, then P1..P5)

def write_csv(path, fields, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

@app.get("/")
def index():
    return render_template("desk.html")          # the new interface

@app.get("/stamps")
def stamps():
    return render_template("desk_playful.html")  # the rubber-stamp version


@app.get("/api/data")
def data():
    lines = load_lines()
    cases = []
    for n, c in sorted(load_cases().items()):
        cases.append({**c, "case": n, "lines": [l for l in lines if int(l["case"]) == n]})
    return jsonify(cases=cases, settings=load_settings(), types=TYPES, folders=FOLDERS)

@app.post("/api/settings")
def save_settings():
    s = request.get_json()
    for code, c in s["countries"].items():
        c["meal"], c["hotel"] = float(c["meal"]), float(c["hotel"])
    s["max_age_days"] = int(s["max_age_days"])
    json.dump(s, open(SETTINGS_FILE, "w"), indent=1)
    return jsonify(ok=True)

@app.post("/api/cases")
def add_case():
    b = request.get_json()
    cases = list(load_cases().values())
    n = max((int(c["case"]) for c in cases), default=0) + 1
    cases.append({"case": n, "country": b["country"], "description": b["description"].strip(),
                  "expected": b["expected"], "rule": " ".join(b.get("rule", "").upper().split())})
    write_csv("data/cases.csv", CASE_FIELDS, cases)
    return jsonify(case=n)

@app.post("/api/lines")
def add_line():
    f = request.form
    n_case = int(f["case"])
    case = load_cases()[n_case]
    lines = load_lines()
    n = max((int(l["line"]) for l in lines), default=0) + 1
    receipt = ""
    up = request.files.get("receipt")
    if up and up.filename:
        ext = pathlib.Path(up.filename).suffix.lower()
        if ext not in (".png", ".jpg", ".jpeg"):
            return jsonify(error="The receipt must be a PNG or JPG image."), 400
        receipt = f"L{n:02d}{ext}"
        first = pathlib.Path(list(FOLDERS)[0]) / receipt
        up.save(first)
        for folder in list(FOLDERS)[1:]:        # the same receipt goes into every set
            shutil.copy(first, pathlib.Path(folder) / receipt)
    lines.append({"line": n, "case": n_case, "employee": f"E{n_case:02d}", "country": case["country"],
                  "expense_date": f["expense_date"], "type": f["type"], "claimed": float(f["claimed"]),
                  "currency": f["currency"], "merchant": f.get("merchant", "").strip(), "receipt_file": receipt,
                  "location": f.get("location", "")})
    write_csv("data/expense_lines.csv", LINE_FIELDS, lines)
    return jsonify(line=n)

@app.get("/receipt/<folder>/<stem>")
def receipt(folder, stem):
    if folder not in FOLDERS:
        abort(404)
    for p in pathlib.Path(folder).glob(stem + ".*"):
        return send_file(p.resolve())
    abort(404)

@app.post("/api/run")
def run():
    b = request.get_json()
    folder, offline = b.get("folder", "receipts"), b.get("offline", False)
    if folder not in FOLDERS:
        abort(400)
    read, error = 0, None
    if not offline and not os.environ.get("ANTHROPIC_API_KEY"):
        error = "No API key. Stop the app, run: export ANTHROPIC_API_KEY=... and start it again. New receipts were not read."
    elif not offline:
        try:
            read = extract_missing(folder)
        except Exception as e:                 # e.g. no API key, no network
            error = f"Could not read the receipts: {e}"
    rows, summary = evaluate(folder, offline)
    return jsonify(rows=rows, summary=summary, newly_read=read, error=error)

if __name__ == "__main__":
    app.run(debug=True)
