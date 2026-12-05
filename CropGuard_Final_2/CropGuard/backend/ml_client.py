"""
Asks the ML model how likely a crop is for a set of values.
  1. If ML_API_URL is set (e.g. your Render URL), the HOSTED API is called first.
     (the hosted /predict must return an extra field "all_probabilities" - see README)
  2. Otherwise, or if the hosted call fails, the LOCAL model file is used.
The probability is only available when all 7 values are known.
"""
import os
import json
import urllib.request

import joblib
import pandas as pd

from feature_engineering import add_features  # noqa: F401  (needed so joblib can load the model)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
saved = joblib.load(os.path.join(BASE_DIR, "models", "crop_recommendation.pkl"))
model = saved["model"]
FEATURES = saved["features"]               # ['N','P','K','temperature','humidity','ph','rainfall']
RANGES = saved["input_ranges"]
THRESHOLD = saved["confidence_threshold"]
MODEL_NAME = saved["model_name"]

ML_API_URL = os.getenv("ML_API_URL", "").rstrip("/")

# Detector that flags unusual COMBINATIONS (made by ml_evaluation.py). Optional: skipped if the file is missing.
_detector_path = os.path.join(BASE_DIR, "models", "outlier_detector.pkl")
try:
    _detector = joblib.load(_detector_path)["detector"]
except Exception:
    _detector = None


def local_probabilities(values):
    X = pd.DataFrame([[float(values[f]) for f in FEATURES]], columns=FEATURES)
    probs = model.predict_proba(X)[0]
    return {str(c): float(p) for c, p in zip(model.classes_, probs)}


def hosted_probabilities(values):
    body = json.dumps({f: float(values[f]) for f in FEATURES}).encode()
    req = urllib.request.Request(ML_API_URL + "/predict", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read().decode()).get("all_probabilities")


def all_probabilities(values, use_hosted=False):
    """Probability of every crop. Returns (dict, 'hosted' or 'local'). Needs all 7 values."""
    if use_hosted and ML_API_URL:
        try:
            probs = hosted_probabilities(values)
            if probs:
                return {k: float(v) for k, v in probs.items()}, "hosted"
        except Exception:
            pass                            # internet / Render problem: use the local model
    return local_probabilities(values), "local"


def crop_probability(values, crop, use_hosted=False):
    """Returns (probability or None, source 'hosted'/'local' or None)."""
    if any(values.get(f) is None for f in FEATURES):
        return None, None
    probs, source = all_probabilities(values, use_hosted)
    return probs.get(crop, 0.0), source


def out_of_training_range(values):
    """Names of values outside the range the model was trained on (a warning, not an error)."""
    return [f for f in FEATURES
            if values.get(f) is not None and not RANGES[f]["min"] <= values[f] <= RANGES[f]["max"]]


def is_unusual(values):
    """True if the 7 values form a combination the training data hardly ever shows.
    None when it cannot be checked (a value is missing, or the detector file is not there)."""
    if _detector is None or any(values.get(f) is None for f in FEATURES):
        return None
    X = pd.DataFrame([[float(values[f]) for f in FEATURES]], columns=FEATURES)
    return bool(_detector.predict(X)[0] == -1)


def ml_view(values, crop, climate_source, use_hosted=False):
    """
    What the ML model says about `crop` for these values.

    The probability only goes INTO THE SCORE when the climate was typed by the user (measured values).
    With a district's typical climate the model mostly reacts to how the climate compares with the
    dataset's narrow climate ranges - that is already shown as "climate fit", so counting it again
    would punish good soil twice. It is still shown, as extra information.
    """
    LABEL = {"N": "nitrogen (N)", "P": "phosphorus (P)", "K": "potassium (K)", "ph": "pH", "temperature": "temperature",
             "humidity": "humidity", "rainfall": "rainfall"}
    warnings = [f"The {LABEL.get(f, f)} value looks unusual. Please check it." for f in out_of_training_range(values)]
    view = {"probability": None, "source": None, "top3": [], "agrees": None, "in_score": False,
            "warnings": warnings}
    if any(values.get(f) is None for f in FEATURES):
        return view                                       # not all 7 values: the model is not asked
    if is_unusual(values):
        warnings.append("These values look unusual together. Please check them.")
        view["source"] = "skipped"
        return view
    probs, source = all_probabilities(values, use_hosted)
    top3 = sorted(probs.items(), key=lambda kv: kv[1], reverse=True)[:3]
    view.update(probability=round(float(probs.get(crop, 0.0)), 4), source=source,
                top3=[{"crop": c, "confidence": round(p, 4)} for c, p in top3],
                agrees=crop in [c for c, _ in top3], in_score=(climate_source == "manual"))
    return view
