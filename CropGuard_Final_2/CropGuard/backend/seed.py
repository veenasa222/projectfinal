"""
Fills the database (run ONCE after schema.sql):   python seed.py

  crops, crop_requirements (ranges computed from the dataset), amendments (fix suggestions, no prices),
  climate_zones + locations (the 33 districts of Telangana, grouped - DRAFT grouping),
  two demo companies, and a few SAMPLE plots with soil tests so the dashboard is not empty.
  (use  python seed.py --no-demo  to skip the sample plots)
Climate numbers of the zones are filled afterwards by:  python load_climate.py
"""
import os
import sys
import pandas as pd
from db import get_conn
from assess import PARAMS, SOIL_PARAMS

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(BASE_DIR, "data", "Crop_recommendation.csv")

LOW_Q, HIGH_Q = 0.05, 0.95            # ideal range = 5th..95th percentile of the crop's own rows
SOIL_MARGIN_FRACTION = 0.25           # soil: amber zone = 25 % of the range width ...
MIN_MARGIN = {"N": 5, "P": 5, "K": 5, "ph": 0.3}   # ... but never smaller than this
# Climate: amber zone = 1 standard deviation of that column over the WHOLE dataset (wide, advisory)

# (parameter, direction, name, type, advice)   type: organic / inorganic / practice
AMENDMENTS = [
    ("N", "low",  "Urea",                      "inorganic", "Apply urea as top-dressing to raise nitrogen."),
    ("N", "low",  "Farmyard manure / compost", "organic",   "Add well-rotted compost or FYM to raise nitrogen slowly."),
    ("N", "high", "Stop nitrogen fertiliser",  "practice",  "Skip nitrogen fertiliser this season; grow a cover crop."),
    ("P", "low",  "Single super phosphate",    "inorganic", "Apply SSP or DAP before sowing to raise phosphorus."),
    ("P", "low",  "Bone meal",                 "organic",   "Add bone meal to raise phosphorus."),
    ("P", "high", "Stop phosphorus fertiliser","practice",  "Skip phosphorus fertiliser; excess P blocks other nutrients."),
    ("K", "low",  "Muriate of potash",         "inorganic", "Apply muriate of potash to raise potassium."),
    ("K", "low",  "Wood ash / compost",        "organic",   "Add wood ash or potassium-rich compost."),
    ("K", "high", "Stop potassium fertiliser", "practice",  "Skip potassium fertiliser this season."),
    ("ph", "low",  "Agricultural lime",        "inorganic", "Apply agricultural lime to raise soil pH."),
    ("ph", "low",  "Wood ash / dolomite",      "organic",   "Add wood ash or dolomite to raise soil pH gently."),
    ("ph", "high", "Elemental sulphur / gypsum","inorganic","Apply sulphur or gypsum to lower soil pH."),
    ("ph", "high", "Organic mulch / compost",  "organic",   "Add compost and organic mulch to lower pH over time."),
    ("rainfall", "low",  "Drip irrigation",    "practice",  "Use drip or sprinkler irrigation to make up the rainfall deficit."),
    ("rainfall", "high", "Drainage channels",  "practice",  "Dig drainage channels or raised beds to handle excess water."),
]

# DRAFT grouping of the 33 Telangana districts into climate zones. Zone name = major district.
# Check it with your team (you know the area) and edit if you disagree.
ZONES = {
    "Hyderabad":   ["Hyderabad", "Rangareddy", "Medchal-Malkajgiri", "Vikarabad", "Sangareddy", "Medak"],
    "Mahabubnagar": ["Mahabubnagar", "Wanaparthy", "Jogulamba Gadwal", "Nagarkurnool", "Narayanpet"],
    "Nalgonda":    ["Nalgonda", "Suryapet", "Yadadri Bhuvanagiri"],
    "Warangal":    ["Warangal", "Hanumakonda", "Jangaon", "Mahabubabad", "Jayashankar Bhupalpally", "Mulugu"],
    "Karimnagar":  ["Karimnagar", "Peddapalli", "Jagtial", "Rajanna Sircilla", "Siddipet"],
    "Nizamabad":   ["Nizamabad", "Kamareddy"],
    "Adilabad":    ["Adilabad", "Nirmal", "Mancherial", "Komaram Bheem Asifabad"],
    "Khammam":     ["Khammam", "Bhadradri Kothagudem"],
}

DEMO_COMPANIES = {
    "Demo Food Industries": ["rice", "maize", "chickpea", "pigeonpeas", "blackgram"],
}


# SAMPLE DEMO DATA (invented values, only to show the app working).
# company -> list of (plot name, district, acres, notes, [(date, N, P, K, pH), ...])  None = value not measured
DEMO_PLOTS = {
    "Demo Food Industries": [
        ("Nizamabad North Farm",  "Nizamabad",    12, "Candidate land near the canal",
         [("2026-08-20", 53, 38, 36, 6.3), ("2026-10-05", 66, 41, 40, 6.4)]),
        ("Karimnagar River Field", "Karimnagar",   8, "Close to the river, slightly acidic",
         [("2026-10-12", 80, 52, 31, 5.0)]),
        ("Mahabubnagar Dry Plot", "Mahabubnagar", 15, "Red soil, low nitrogen",
         [("2026-10-18", 25, 70, 20, 7.0)]),
        ("Warangal Plot 4",       "Warangal",     10, "Potassium not tested yet",
         [("2026-11-02", 85, 48, None, 6.2)]),
        ("Medak Pulse Field",     "Medak",        20, "Well drained",
         [("2026-09-10", 30, 66, 21, 6.8)]),
        ("Adilabad East",         "Adilabad",      9, "Slightly alkaline",
         [("2026-10-25", 45, 70, 20, 7.4)]),
    ],
}


FARMERS = {"Nizamabad North Farm": "Demo Farmer A", "Karimnagar River Field": "Demo Farmer B",
           "Mahabubnagar Dry Plot": "Demo Farmer C", "Warangal Plot 4": "Demo Farmer D",
           "Medak Pulse Field": "Demo Farmer E", "Adilabad East": "Demo Farmer F"}


def seed_demo(cur, company_ids):
    for company, plots in DEMO_PLOTS.items():
        for name, district, acres, notes, tests in plots:
            cur.execute("SELECT id FROM locations WHERE district=%s", (district,))
            loc = cur.fetchone()
            cur.execute("INSERT INTO plots (company_id, location_id, name, area_acres, notes, farmer_name) VALUES (%s,%s,%s,%s,%s,%s)",
                        (company_ids[company], loc["id"], name, acres, notes, FARMERS.get(name)))
            plot_id = cur.lastrowid
            for tested_on, n, p, k, ph in tests:
                cur.execute("INSERT INTO soil_tests (plot_id, n, p, k, ph, tested_on) VALUES (%s,%s,%s,%s,%s,%s)",
                            (plot_id, n, p, k, ph, tested_on))


def main():
    df = pd.read_csv(CSV_PATH).drop_duplicates()
    climate_std = {p: float(df[p].std()) for p in ("temperature", "humidity", "rainfall")}

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS c FROM crops")
        if cur.fetchone()["c"] > 0:
            print("Database already seeded. Run database/schema.sql again to start fresh.")
            return

        crop_ids = {}
        for crop, group in df.groupby("label"):
            cur.execute("INSERT INTO crops (name) VALUES (%s)", (crop,))
            crop_ids[crop] = cur.lastrowid
            for p in PARAMS:
                lo, hi = float(group[p].quantile(LOW_Q)), float(group[p].quantile(HIGH_Q))
                if p in SOIL_PARAMS:
                    margin = max((hi - lo) * SOIL_MARGIN_FRACTION, MIN_MARGIN[p])
                else:
                    margin = climate_std[p]
                cur.execute(
                    "INSERT INTO crop_requirements (crop_id, parameter, ideal_min, ideal_max, margin) "
                    "VALUES (%s,%s,%s,%s,%s)", (crop_ids[crop], p, round(lo, 3), round(hi, 3), round(margin, 3)))

        cur.executemany("INSERT INTO amendments (parameter, direction, name, type, advice) "
                        "VALUES (%s,%s,%s,%s,%s)", AMENDMENTS)

        for zone, districts in ZONES.items():
            cur.execute("INSERT INTO climate_zones (name) VALUES (%s)", (zone,))
            zone_id = cur.lastrowid
            for d in districts:
                cur.execute("INSERT INTO locations (district, zone_id) VALUES (%s,%s)", (d, zone_id))

        company_ids = {}
        for company, crops in DEMO_COMPANIES.items():
            cur.execute("INSERT INTO companies (name, industry) VALUES (%s,%s)", (company, "Food processing"))
            cid = company_ids[company] = cur.lastrowid
            for c in crops:
                cur.execute("INSERT INTO company_crops (company_id, crop_id) VALUES (%s,%s)", (cid, crop_ids[c]))

        if "--no-demo" not in sys.argv:
            seed_demo(cur, company_ids)

        conn.commit()
        print(f"Seeded {len(crop_ids)} crops, {sum(len(v) for v in ZONES.values())} districts in "
              f"{len(ZONES)} climate zones, {len(DEMO_COMPANIES)} demo companies.")
        print("Next: python load_climate.py   (fills the climate of each zone from the weather API)")


if __name__ == "__main__":
    main()
