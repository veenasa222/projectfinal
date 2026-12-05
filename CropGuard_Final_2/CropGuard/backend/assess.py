"""
CropGuard - suitability logic (pure Python: no web or database code here).

IDEA: SOIL DECIDES, CLIMATE ONLY ADVISES.
  The dataset's climate ranges are narrow, so real weather often falls outside them even
  where a crop really grows. Therefore the verdict comes only from the soil values
  (N, P, K, pH) that the company measured. Climate (temperature, humidity, rainfall) gives
  a separate "climate fit" note and a small share of the score, but never causes a stop.

Per-parameter status
    green   inside the crop's ideal range
    amber   outside, but within `margin`
    red     further away than `margin`
    missing no value available

Verdict (soil only)
    any soil value red                    -> not_suitable   (stop)
    else any soil value missing           -> incomplete     (cannot be sure)
    else any soil value amber             -> borderline     (fixable, shows fix suggestions)
    else                                  -> suitable

Climate fit (advisory)   good / fair / poor / not_checked
Score 0-100 = 70 % soil + 20 % climate + 10 % ML probability (weights are re-balanced
              over the parts that are available), then limited by the verdict so that the number never
              contradicts the word:  not_suitable <= 40,  incomplete <= 70,  borderline <= 85.
"""

PARAMS = ["N", "P", "K", "ph", "temperature", "humidity", "rainfall"]
SOIL_PARAMS = ["N", "P", "K", "ph"]
CLIMATE_PARAMS = ["temperature", "humidity", "rainfall"]

STATUS_POINTS = {"green": 1.0, "amber": 0.5, "red": 0.0}
WEIGHTS = {"soil": 0.7, "climate": 0.2, "ml": 0.1}
NO_FIX_ADVICE = "Cannot be corrected on the land. Consider a different season or location."
CLIMATE_RED_ADVICE = "Climate differs a lot from this crop's usual range (advisory only, soil decides)."
NOT_SUITABLE_ADVICE = "Value is far outside the crop's range. Do not proceed with this plot."
SCORE_CAP = {"not_suitable": 40, "incomplete": 70, "borderline": 85, "suitable": 100}


def classify(value, ideal_min, ideal_max, margin):
    """Return 'green', 'amber' or 'red' for one value."""
    if ideal_min <= value <= ideal_max:
        return "green"
    distance = ideal_min - value if value < ideal_min else value - ideal_max
    return "amber" if distance <= margin else "red"


def direction_of(value, ideal_min, ideal_max):
    return "low" if value < ideal_min else "high"


def _mean_points(statuses):
    pts = [STATUS_POINTS[s] for s in statuses if s != "missing"]
    return sum(pts) / len(pts) if pts else None


def evaluate(values, requirements, ml_probability, amendments, climate_source="none"):
    """
    values         {"N":..,"P":..,"K":..,"ph":..,"temperature":..,"humidity":..,"rainfall":..}
                   any value may be None (missing)
    requirements   {param: {"ideal_min","ideal_max","margin"}}   (for ONE crop)
    ml_probability float 0-1 or None (None when the model could not be asked)
    amendments     list of dicts {id, parameter, direction, name, type, advice}
    """
    details = []

    for p in PARAMS:
        r = requirements[p]
        v = values.get(p)
        v = None if v is None else float(v)
        status = "missing" if v is None else classify(v, r["ideal_min"], r["ideal_max"], r["margin"])

        options = []
        if status == "amber":                       # a red value is a stop: no fix plan is offered
            direction = direction_of(v, r["ideal_min"], r["ideal_max"])
            options = [a for a in amendments if a["parameter"] == p and a["direction"] == direction]

        detail = {"parameter": p, "kind": "soil" if p in SOIL_PARAMS else "climate",
                  "value": v, "status": status,
                  "ideal_min": round(r["ideal_min"], 2), "ideal_max": round(r["ideal_max"], 2),
                  "fix_options": options, "advice": None, "amendment_id": None}

        if status == "missing":
            detail["advice"] = "No value available."
        elif status == "red":
            detail["advice"] = NOT_SUITABLE_ADVICE if p in SOIL_PARAMS else CLIMATE_RED_ADVICE
        elif status == "amber":
            if options:                                   # all options are returned in fix_options
                detail["advice"] = options[0]["advice"]    # the first one is the main suggestion
                detail["amendment_id"] = options[0]["id"]
            else:
                detail["advice"] = NO_FIX_ADVICE
        details.append(detail)

    soil = [d for d in details if d["kind"] == "soil"]
    climate = [d for d in details if d["kind"] == "climate"]
    soil_status = [d["status"] for d in soil]
    climate_status = [d["status"] for d in climate]
    missing_soil = [d["parameter"] for d in soil if d["status"] == "missing"]

    # ---- climate fit (advisory)
    checked = [s for s in climate_status if s != "missing"]
    if not checked:
        climate_fit = "not_checked"
    elif "red" in checked:
        climate_fit = "poor"
    elif "amber" in checked:
        climate_fit = "fair"
    else:
        climate_fit = "good"

    # ---- verdict (soil only)
    if "red" in soil_status:
        verdict, message = "not_suitable", "Stop: a soil value is far outside what this crop needs."
    elif missing_soil:
        verdict = "incomplete"
        message = "Cannot be sure: soil value(s) missing: " + ", ".join(missing_soil) + "."
    elif "amber" in soil_status:
        verdict, message = "borderline", "Borderline: the plot can work if the highlighted soil values are corrected."
    else:
        verdict, message = "suitable", "Suitable: all soil values are inside the crop's ideal range."

    if verdict in ("suitable", "borderline") and climate_fit == "poor":
        message += " Climate fit is poor (advisory)."
    elif verdict in ("suitable", "borderline") and climate_fit == "not_checked":
        message += " Climate was not checked."

    # ---- score
    parts = {"soil": _mean_points(soil_status), "climate": _mean_points(climate_status), "ml": ml_probability}
    used = {k: v for k, v in parts.items() if v is not None}
    total_w = sum(WEIGHTS[k] for k in used)
    score = round(100 * sum(WEIGHTS[k] * v for k, v in used.items()) / total_w) if used else 0
    score = min(score, SCORE_CAP[verdict])

    return {"verdict": verdict, "message": message, "score": score,
            "climate_fit": climate_fit, "climate_source": climate_source,
            "ml_probability": None if ml_probability is None else round(float(ml_probability), 4),
            "details": details}
