"""Step 2: plain Python applies the expense rules.

The limits, dates and which rules are switched on live in data/settings.json,
so they can be changed (by hand or in the interface) without touching the code.

Input: the claimed expense lines plus what Claude read on each receipt.
Output: for each case, "Looks fine" or "Needs review" and the rules that fired.
"""
import json
from datetime import date
from itertools import combinations

SETTINGS_FILE = "data/settings.json"

def load_settings():
    return json.load(open(SETTINGS_FILE))

CURRENCY_NAMES = {"EURO": "EUR", "€": "EUR", "FR.": "CHF", "SFR": "CHF", "CHF.": "CHF"}

def norm_currency(c):
    c = (c or "").strip().upper()
    return CURRENCY_NAMES.get(c, c)

def location(line, s):
    """Country where the expense took place: as entered, else as read on the receipt,
    else guessed from the receipt currency, else the employee's country."""
    if line.get("location"):
        return line["location"]
    r = line["receipt"] or {}
    if r.get("country") in s["countries"]:
        return r["country"]
    cur = norm_currency(r.get("currency"))
    matches = [k for k, v in s["countries"].items() if v["currency"] == cur]
    return matches[0] if len(matches) == 1 else line.get("employee_country")

def same_merchant(a, b):
    # "TRATTORIA DEL PONTE, Milano" and "Trattoria del Ponte, Milano" are the same place
    norm = lambda m: " ".join((m or "").casefold().split())
    return bool(norm(a)) and norm(a) == norm(b)

def is_meal(line):
    # A meal is a meal whatever category the employee chose (case 13)
    r = line["receipt"]
    return line["type"] == "Meal" or (r is not None and r.get("category") == "meal")

def check_line(line, c, s):
    """Rules R1-R8 on one expense line. c = the country's limits, s = all settings."""
    hits, r = set(), line["receipt"]
    if r is None:
        if line["type"] not in s["no_receipt_needed"]:
            hits.add("R3")
        return hits
    if any(r.get(k) in (None, "") for k in ("merchant", "date", "total", "currency")):
        hits.add("R8")                       # unreadable: a person must look
    if is_meal(line) and line["claimed"] > c["meal"]:
        hits.add("R1")
    if r.get("category") == "hotel" and line["claimed"] / (r.get("nights") or 1) > c["hotel"]:
        hits.add("R2")
    if r.get("total") is not None and abs(r["total"] - line["claimed"]) > 0.005:
        hits.add("R4")
    # R5: the claimed currency must be the local currency where the expense took place,
    # and must match the currency on the receipt
    claimed_cur = norm_currency(line["currency"])
    local = s["countries"].get(location(line, s) or "", {}).get("currency")
    if (local and claimed_cur != local) or (r.get("currency") and norm_currency(r["currency"]) != claimed_cur):
        hits.add("R5")
    if r.get("date") and (date.fromisoformat(s["submitted"]) - date.fromisoformat(r["date"])).days > s["max_age_days"]:
        hits.add("R6")
    if c.get("vat_number_required") and not r.get("vat_number_shown"):
        hits.add("R7")
    if r.get("date") and line.get("date") and r["date"] != line["date"]:
        hits.add("R9")                       # the claimed date must be the date on the receipt
    return hits

def check_pairs(lines, c):
    """Rules P1-P5 on two lines from the same day."""
    hits = set()
    for a, b in combinations(lines, 2):
        if a["date"] != b["date"]:
            continue
        ra, rb = a["receipt"] or {}, b["receipt"] or {}
        na, nb = ra.get("receipt_number"), rb.get("receipt_number")
        if na and na == nb:
            hits.add("P2")
        elif (a["receipt"] and b["receipt"] and (not na or not nb)        # a number could not be read:
              and same_merchant(ra.get("merchant"), rb.get("merchant"))   # same merchant, day and amount
              and abs(a["claimed"] - b["claimed"]) < 0.005               # is treated as a possible duplicate,
              and not (ra.get("time") and rb.get("time") and ra["time"] != rb["time"])):   # unless the times differ
            hits.add("P2")
        for x, y in ((a, b), (b, a)):
            rx = x["receipt"] or {}
            if x["type"] == "Daily allowance" and is_meal(y):
                hits.add("P1")
            if x["type"] == "Mileage" and y["type"] == "Fuel":
                hits.add("P3")
            if rx.get("dinner_included") and is_meal(y) and (y["receipt"] or {}).get("meal_type") == "dinner":
                hits.add("P4")
        if (is_meal(a) and is_meal(b) and "P2" not in hits
                and same_merchant(ra.get("merchant"), rb.get("merchant"))
                and a["claimed"] + b["claimed"] > c["meal"]):
            hits.add("P5")
    return hits

def check_case(lines, country, settings=None):
    s = settings or load_settings()
    c = s["countries"][country]
    hits = set()
    for line in lines:
        line.setdefault("employee_country", country)
        hits |= check_line(line, c, s)
    hits |= check_pairs(lines, c)
    hits = {h for h in hits if s["rules"].get(h, {}).get("on", True)}   # rules switched off are ignored
    return ("Needs review" if hits else "Looks fine"), sorted(hits)
