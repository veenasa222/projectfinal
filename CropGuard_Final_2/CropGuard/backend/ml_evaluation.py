"""
ML evaluation for the problem statement (run from the backend folder):   python ml_evaluation.py

It produces, inside models/evaluation/ :
  1. class_report.csv        precision / recall / F1 for EVERY crop (class-wise performance)
  2. confusion_matrix.png    where the model confuses one crop with another
  3. stability.csv           how often the recommended crop stays the same when the inputs change a little
  4. outlier_report.txt      test of the "unusual combination" detector
and it saves models/outlier_detector.pkl, which the API uses to flag unusual combinations
instead of confidently recommending a crop for every input.
"""
import os
import joblib
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.ensemble import IsolationForest
from sklearn.metrics import classification_report, confusion_matrix, ConfusionMatrixDisplay
from sklearn.model_selection import train_test_split

from feature_engineering import add_features  # noqa: F401  (needed to load the saved model)

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "models", "evaluation")
os.makedirs(OUT, exist_ok=True)

saved = joblib.load(os.path.join(BASE, "models", "crop_recommendation.pkl"))
model, FEATURES = saved["model"], saved["features"]

data = pd.read_csv(os.path.join(BASE, "data", "Crop_recommendation.csv")).drop_duplicates()
X, y = data[FEATURES], data["label"]
# same split as train.py, so these are results on data the model never trained on
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.20, random_state=42, stratify=y)

# ---------------------------------------------------------------- 1. class-wise performance
pred = model.predict(X_test)
report = pd.DataFrame(classification_report(y_test, pred, output_dict=True, zero_division=0)).T
report.round(4).to_csv(os.path.join(OUT, "class_report.csv"))
print("\n== Class-wise performance (test set) ==")
print(report.round(3).to_string())

labels = sorted(y.unique())
fig, ax = plt.subplots(figsize=(11, 10))
ConfusionMatrixDisplay(confusion_matrix(y_test, pred, labels=labels), display_labels=labels).plot(
    ax=ax, xticks_rotation=90, colorbar=False)
plt.tight_layout()
plt.savefig(os.path.join(OUT, "confusion_matrix.png"), dpi=130)
plt.close()

# ---------------------------------------------------------------- 2. stability under input changes
rng = np.random.default_rng(42)
base = model.predict(X_test)
rows = []
for pct in (0.02, 0.05, 0.10):
    same = np.zeros(len(X_test))
    draws = 20
    for _ in range(draws):
        noise = rng.uniform(1 - pct, 1 + pct, size=X_test.shape)
        same += (model.predict(pd.DataFrame(X_test.values * noise, columns=FEATURES)) == base)
    same /= draws
    rows.append({"change_up_to": f"+/-{int(pct * 100)} %", "same_crop_overall": round(same.mean(), 4),
                 **{c: round(same[(y_test == c).values].mean(), 3) for c in labels}})
stab = pd.DataFrame(rows).set_index("change_up_to")
stab.to_csv(os.path.join(OUT, "stability.csv"))
print("\n== Stability: share of predictions that stay the same when every input is changed randomly ==")
print(stab[["same_crop_overall"]].to_string())
weakest = stab.drop(columns="same_crop_overall").loc["+/-10 %"].sort_values().head(3)
print("Least stable crops at +/-10 %:", ", ".join(f"{c} ({v})" for c, v in weakest.items()))

# ---------------------------------------------------------------- 3. unusual-combination detector
detector = IsolationForest(n_estimators=300, contamination=0.01, random_state=42).fit(X[FEATURES])
joblib.dump({"detector": detector, "features": FEATURES}, os.path.join(BASE, "models", "outlier_detector.pkl"))

train_flag = (detector.predict(X[FEATURES]) == -1).mean()
absurd = pd.DataFrame([
    [140, 145, 205, 9, 15, 3.6, 21],     # extremes of everything at once
    [0, 5, 5, 43, 15, 9.9, 298],          # hot + dry air + very alkaline + very wet
    [140, 5, 205, 8.9, 99, 3.6, 20],
], columns=FEATURES)
typical = X.sample(200, random_state=1)
shifted = typical * rng.uniform(0.9, 1.1, size=typical.shape)
lines = [
    "Unusual-combination detector (Isolation Forest, trained on the dataset)",
    f"- flagged in the training data itself : {train_flag:.1%}  (set by contamination = 1 %)",
    f"- typical rows changed by +/-10 % flagged: {(detector.predict(shifted) == -1).mean():.1%}",
    f"- absurd combinations flagged         : {(detector.predict(absurd) == -1).sum()} of {len(absurd)}",
]
open(os.path.join(OUT, "outlier_report.txt"), "w").write("\n".join(lines) + "\n")
print("\n== " + "\n".join(lines))
print("\nSaved results to", OUT, "and models/outlier_detector.pkl")
