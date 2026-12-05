"""
Tests of the suitability logic and the ML helper. They need NO database and NO internet.
Run from the backend folder:     python tests/run_tests.py
"""
import os
import sys
import types
import warnings

warnings.filterwarnings("ignore")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:                                    # seed.py imports db.py -> pymysql; not needed for these tests
    import pymysql  # noqa: F401
except ImportError:
    stub = types.ModuleType("pymysql"); stub.connect = None
    cur = types.ModuleType("pymysql.cursors"); cur.DictCursor = None
    sys.modules["pymysql"], sys.modules["pymysql.cursors"] = stub, cur

import pandas as pd
import seed
import ml_client
from assess import PARAMS, SOIL_PARAMS, evaluate, classify

df = pd.read_csv(seed.CSV_PATH).drop_duplicates()
STD = {p: float(df[p].std()) for p in ("temperature", "humidity", "rainfall")}
AMENDMENTS = [dict(id=i, parameter=a[0], direction=a[1], name=a[2], type=a[3], advice=a[4])
              for i, a in enumerate(seed.AMENDMENTS, 1)]


def requirements(crop):
    g, out = df[df.label == crop], {}
    for p in PARAMS:
        lo, hi = float(g[p].quantile(seed.LOW_Q)), float(g[p].quantile(seed.HIGH_Q))
        margin = max((hi - lo) * seed.SOIL_MARGIN_FRACTION, seed.MIN_MARGIN[p]) if p in SOIL_PARAMS else STD[p]
        out[p] = dict(ideal_min=lo, ideal_max=hi, margin=margin)
    return out


ZONE = dict(temperature=27.0, humidity=65.0, rainfall=65.0)       # an example district climate


def check(crop, n, p, k, ph, climate=None, source=None):
    """Same steps as app.run_assessment: ask the ML view, then evaluate."""
    values = dict(N=n, P=p, K=k, ph=ph, **(climate or dict(temperature=None, humidity=None, rainfall=None)))
    source = source or ("zone" if climate else "none")
    view = ml_client.ml_view(values, crop, source)
    r = evaluate(values, requirements(crop), view["probability"] if view["in_score"] else None,
                 AMENDMENTS, source)
    r["ml"] = view
    return r


passed = failed = 0


def expect(name, condition, info=""):
    global passed, failed
    if condition:
        passed += 1; print(f"  ok    {name}")
    else:
        failed += 1; print(f"  FAIL  {name}  {info}")


print("classify()")
expect("inside range is green", classify(5, 1, 10, 2) == "green")
expect("slightly outside is amber", classify(11.5, 1, 10, 2) == "amber")
expect("far outside is red", classify(20, 1, 10, 2) == "red")

print("demo plots (soil only, no climate)")
r = check("rice", 53, 38, 36, 6.3);  expect("Nizamabad sample 1 -> borderline", r["verdict"] == "borderline", r["verdict"])
expect("  fix suggestions (organic + inorganic) are offered", any(len(d["fix_options"]) >= 2 for d in r["details"]))
r = check("rice", 66, 41, 40, 6.4);  expect("Nizamabad sample 2 -> suitable", r["verdict"] == "suitable", r["verdict"])
r = check("rice", 80, 52, 31, 5.0);  expect("Karimnagar -> borderline", r["verdict"] == "borderline", r["verdict"])
r = check("rice", 25, 70, 20, 7.0);  expect("Mahabubnagar -> not suitable", r["verdict"] == "not_suitable", r["verdict"])
expect("  a stop has no fix suggestions", all(not d["fix_options"] for d in r["details"]))
expect("  score never above 40 for a stop", r["score"] <= 40, r["score"])
r = check("rice", 85, 48, None, 6.2); expect("Warangal (K missing) -> incomplete", r["verdict"] == "incomplete", r["verdict"])
expect("  says what is missing", "K" in r["message"])
r = check("pigeonpeas", 30, 66, 21, 6.8); expect("Medak pigeonpeas -> suitable", r["verdict"] == "suitable", r["verdict"])
r = check("pigeonpeas", 45, 70, 20, 7.4); expect("Adilabad pigeonpeas -> borderline", r["verdict"] == "borderline", r["verdict"])

print("alternative crops for the Mahabubnagar plot")
good = [c for c in sorted(df.label.unique()) if check(c, 25, 70, 20, 7.0)["verdict"] == "suitable"]
print("        suitable crops:", good)
expect("pigeonpeas and blackgram are suitable", {"pigeonpeas", "blackgram"} <= set(good))

print("climate is advisory only")
bad_climate = dict(temperature=45.0, humidity=15.0, rainfall=290.0)
r = check("rice", 66, 41, 40, 6.4, bad_climate)
expect("good soil + bad climate is still suitable", r["verdict"] == "suitable", r["verdict"])
expect("  but climate fit is poor", r["climate_fit"] == "poor", r["climate_fit"])
r = check("rice", 66, 41, 40, 6.4, ZONE)
print("        with a typical Telangana-like climate: verdict", r["verdict"], "| climate fit", r["climate_fit"],
      "| ML probability", r["ml"]["probability"], "| score", r["score"])
expect("ML view is shown for district climate but NOT counted in the score",
       r["ml"]["probability"] is not None and r["ml"]["in_score"] is False and r["ml_probability"] is None)
r = check("rice", 90, 42, 43, 6.5, dict(temperature=21.0, humidity=82.0, rainfall=203.0), source="manual")
expect("measured climate: ML is counted and agrees", r["ml"]["in_score"] and r["ml"]["agrees"], r["ml"])
expect("  such a plot scores high", r["verdict"] == "suitable" and r["score"] >= 90, (r["verdict"], r["score"]))

print("unusual combinations")
absurd = dict(N=140, P=145, K=205, temperature=9, humidity=15, ph=3.6, rainfall=21)
expect("absurd combination is flagged", ml_client.is_unusual(absurd) is True)
expect("typical row is not flagged", ml_client.is_unusual(dict(N=90, P=42, K=43, temperature=21, humidity=82, ph=6.5, rainfall=203)) is False)
expect("cannot check when a value is missing", ml_client.is_unusual(dict(N=90, P=42, K=43)) is None)

print("ML helper")
p, src = ml_client.crop_probability(dict(N=90, P=42, K=43, temperature=21, humidity=82, ph=6.5, rainfall=203), "rice")
expect("rice values give rice a high probability", p is not None and p > 0.8, p)
p, src = ml_client.crop_probability(dict(N=90, P=42, K=43, temperature=None, humidity=82, ph=6.5, rainfall=203), "rice")
expect("missing value -> no probability (no guessing)", p is None)

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
