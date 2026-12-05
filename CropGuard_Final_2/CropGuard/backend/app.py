# CropGuard - FastAPI backend v2 (crop suitability for food companies in Telangana)
import os
from datetime import date
from typing import List, Optional

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from assess import CLIMATE_PARAMS, classify, evaluate
from db import get_conn
import ml_client

app = FastAPI(title="CropGuard - Crop Suitability API")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


# ------------------------------------------------------------------ input models
class CropInput(BaseModel):                                   # original /predict input (kept)
    N: float = Field(ge=0, le=300)
    P: float = Field(ge=0, le=300)
    K: float = Field(ge=0, le=400)
    temperature: float = Field(ge=-5, le=55)
    humidity: float = Field(ge=0, le=100)
    ph: float = Field(ge=0, le=14)
    rainfall: float = Field(ge=0, le=1000)


class SoilTestIn(BaseModel):
    """Soil values the company measured. Everything is optional so partial data is accepted.
    temperature / humidity / rainfall are OPTIONAL overrides of the district's typical climate."""
    N: Optional[float] = Field(default=None, ge=0, le=300)
    P: Optional[float] = Field(default=None, ge=0, le=300)
    K: Optional[float] = Field(default=None, ge=0, le=400)
    ph: Optional[float] = Field(default=None, ge=0, le=14)
    temperature: Optional[float] = Field(default=None, ge=-5, le=55)
    humidity: Optional[float] = Field(default=None, ge=0, le=100)
    rainfall: Optional[float] = Field(default=None, ge=0, le=1000)
    tested_on: Optional[date] = None


class CompanyIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    industry: Optional[str] = None


class CompanyCropsIn(BaseModel):
    crops: List[str]


class PlotIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    district: str                                   # must be one of GET /locations
    area_acres: Optional[float] = Field(default=None, gt=0)
    notes: Optional[str] = None
    farmer_name: Optional[str] = Field(default=None, max_length=100)    # farmer / supplier who owns the land
    image_url: Optional[str] = None


class ClimateIn(BaseModel):
    temperature: float = Field(ge=-5, le=55)
    humidity: float = Field(ge=0, le=100)
    rainfall: float = Field(ge=0, le=1000)


class AnalysisIn(BaseModel):
    plot_id: int
    crop: str
    soil_test_id: Optional[int] = None              # default: the latest soil test of the plot


class RankIn(BaseModel):
    crop: str
    plot_ids: Optional[List[int]] = None            # default: all plots of the company


class QuickIn(SoilTestIn):
    crop: str
    district: Optional[str] = None                  # to take the district's typical climate


# ------------------------------------------------------------------ helpers
def dump(m):
    return m.model_dump() if hasattr(m, "model_dump") else m.dict()


def current_company(company_id: int):
    """No login in this demo: the frontend sends ?company_id=<id> chosen from a dropdown."""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, name FROM companies WHERE id=%s", (company_id,))
        company = cur.fetchone()
    if not company:
        raise HTTPException(404, "Company not found")
    return company


PLOT_SQL = (
    "SELECT p.*, l.district, z.id AS zone_id, z.name AS zone_name, "
    "       z.temperature AS z_temperature, z.humidity AS z_humidity, z.rainfall AS z_rainfall, "
    "       z.source AS zone_source "
    "FROM plots p JOIN locations l ON l.id=p.location_id JOIN climate_zones z ON z.id=l.zone_id "
)


def get_plot(cur, plot_id, company_id):
    cur.execute(PLOT_SQL + "WHERE p.id=%s AND p.company_id=%s", (plot_id, company_id))
    plot = cur.fetchone()
    if not plot:
        raise HTTPException(404, "Plot not found")
    return plot


def get_crop(cur, name):
    cur.execute("SELECT id, name FROM crops WHERE name=%s", (name.strip().lower(),))
    crop = cur.fetchone()
    if not crop:
        raise HTTPException(404, f"Unknown crop '{name}'. See GET /crops")
    return crop


def get_location(cur, district):
    cur.execute("SELECT id FROM locations WHERE district=%s", (district.strip(),))
    loc = cur.fetchone()
    if not loc:
        raise HTTPException(404, f"Unknown district '{district}'. See GET /locations")
    return loc


def merged_values(test, zone_climate):
    """Soil values from the test; climate = the test's own value if given, else the zone's typical value."""
    values = {"N": test["n"], "P": test["p"], "K": test["k"], "ph": test["ph"]}
    manual = zone = False
    for p in CLIMATE_PARAMS:
        if test[p] is not None:
            values[p], manual = test[p], True
        elif zone_climate.get(p) is not None:
            values[p], zone = zone_climate[p], True
        else:
            values[p] = None
    return values, ("manual" if manual else "zone" if zone else "none")


def plot_zone_climate(plot):
    return {p: plot["z_" + p] for p in CLIMATE_PARAMS}


def run_assessment(cur, crop, values, climate_source, use_hosted=False):
    cur.execute("SELECT parameter, ideal_min, ideal_max, margin FROM crop_requirements WHERE crop_id=%s",
                (crop["id"],))
    requirements = {r["parameter"]: r for r in cur.fetchall()}
    cur.execute("SELECT * FROM amendments")
    amendments = cur.fetchall()
    view = ml_client.ml_view(values, crop["name"], climate_source, use_hosted)
    score_prob = view["probability"] if view["in_score"] else None
    result = evaluate(values, requirements, score_prob, amendments, climate_source)
    result.update({"crop": crop["name"], "values_used": values, "warnings": view["warnings"],
                   "ml_probability": view["probability"], "ml_source": view["source"],
                   "ml_top3": view["top3"], "ml_agrees": view["agrees"], "ml_in_score": view["in_score"]})
    return result


def analyse_test(cur, crop, plot, test, use_hosted=False):
    values, source = merged_values(test, plot_zone_climate(plot))
    return run_assessment(cur, crop, values, source, use_hosted)


def latest_test(cur, plot_id):
    cur.execute("SELECT * FROM soil_tests WHERE plot_id=%s ORDER BY tested_on DESC, id DESC LIMIT 1", (plot_id,))
    return cur.fetchone()


def save_assessment(cur, soil_test_id, crop, r):
    cur.execute(
        "INSERT INTO assessments (soil_test_id, crop_id, verdict, score, climate_fit, climate_source, "
        "ml_probability, ml_source) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
        (soil_test_id, crop["id"], r["verdict"], r["score"], r["climate_fit"], r["climate_source"],
         r["ml_probability"], r["ml_source"]))
    aid = cur.lastrowid
    for d in r["details"]:
        cur.execute(
            "INSERT INTO assessment_details (assessment_id, parameter, value, status, ideal_min, ideal_max, "
            "amendment_id) VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (aid, d["parameter"], d["value"], d["status"], d["ideal_min"], d["ideal_max"], d["amendment_id"]))
    return aid


def short(r):
    return {k: r[k] for k in ("verdict", "score", "climate_fit", "message")}


# ------------------------------------------------------------------ basic
FRONTEND_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend")
if os.path.isdir(FRONTEND_DIR):                       # the dashboard is served by the same server
    app.mount("/app", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse(url="/app/" if os.path.isdir(FRONTEND_DIR) else "/docs")


@app.get("/health")
def health():
    try:
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS c FROM crops")
            db = "ok" if cur.fetchone()["c"] > 0 else "connected but empty - run seed.py"
    except Exception as e:
        db = f"error: {e}"
    return {"status": "ok", "database": db, "model": ml_client.MODEL_NAME,
            "hosted_model_url": ml_client.ML_API_URL or None,
            "unusual_combination_check": ml_client._detector is not None}


@app.post("/predict")
def predict(data: CropInput):
    """Original recommendation endpoint: which crop is best for these 7 values?"""
    values = dump(data)
    probs = ml_client.local_probabilities(values)
    top3 = sorted(probs.items(), key=lambda kv: kv[1], reverse=True)[:3]
    top3 = [{"crop": c, "confidence": round(p, 4)} for c, p in top3]
    out = ml_client.out_of_training_range(values)
    unusual = ml_client.is_unusual(values)
    best = top3[0]
    if out:
        status, rec = "out_of_range", None
    elif unusual:
        status, rec = "unusual_combination", None
    elif best["confidence"] < ml_client.THRESHOLD:
        status, rec = "low_confidence", None
    else:
        status, rec = "success", best["crop"]
    return {"status": status, "recommended_crop": rec, "best_guess": best["crop"],
            "confidence": best["confidence"], "top_3_predictions": top3,
            "all_probabilities": {c: round(p, 4) for c, p in probs.items()},
            "out_of_range_features": out, "unusual_combination": unusual}


@app.get("/crops")
def list_crops():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, name FROM crops ORDER BY name")
        return cur.fetchall()


@app.get("/crops/{name}/requirements")
def crop_requirements(name: str):
    with get_conn() as conn, conn.cursor() as cur:
        crop = get_crop(cur, name)
        cur.execute("SELECT parameter, ideal_min, ideal_max, margin FROM crop_requirements WHERE crop_id=%s",
                    (crop["id"],))
        return {"crop": crop["name"], "requirements": cur.fetchall()}


@app.get("/locations")
def list_locations():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT l.id, l.district, z.name AS zone FROM locations l JOIN climate_zones z "
                    "ON z.id=l.zone_id ORDER BY l.district")
        return cur.fetchall()


@app.get("/zones")
def list_zones():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT z.*, (SELECT COUNT(*) FROM locations l WHERE l.zone_id=z.id) AS districts "
                    "FROM climate_zones z ORDER BY z.name")
        return cur.fetchall()


@app.put("/zones/{zone_id}/climate")
def set_zone_climate(zone_id: int, body: ClimateIn):
    """Manual fallback if the weather API could not be used."""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("UPDATE climate_zones SET temperature=%s, humidity=%s, rainfall=%s, source='manual' "
                    "WHERE id=%s", (body.temperature, body.humidity, body.rainfall, zone_id))
        if cur.rowcount == 0:
            cur.execute("SELECT id FROM climate_zones WHERE id=%s", (zone_id,))
            if not cur.fetchone():
                raise HTTPException(404, "Zone not found")
        conn.commit()
        return {"zone_id": zone_id, **dump(body), "source": "manual"}


# ------------------------------------------------------------------ companies
@app.get("/companies")
def list_companies():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, name, industry FROM companies ORDER BY name")
        return cur.fetchall()


@app.post("/companies", status_code=201)
def create_company(body: CompanyIn):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM companies WHERE name=%s", (body.name,))
        if cur.fetchone():
            raise HTTPException(409, "Company already exists")
        cur.execute("INSERT INTO companies (name, industry) VALUES (%s,%s)", (body.name, body.industry))
        conn.commit()
        return {"id": cur.lastrowid, **dump(body)}


@app.get("/my/crops")
def my_crops(company=Depends(current_company)):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT c.id, c.name FROM company_crops cc JOIN crops c ON c.id=cc.crop_id "
                    "WHERE cc.company_id=%s ORDER BY c.name", (company["id"],))
        return cur.fetchall()


@app.put("/my/crops")
def set_my_crops(body: CompanyCropsIn, company=Depends(current_company)):
    with get_conn() as conn, conn.cursor() as cur:
        crops = [get_crop(cur, n) for n in body.crops]
        cur.execute("DELETE FROM company_crops WHERE company_id=%s", (company["id"],))
        for c in crops:
            cur.execute("INSERT INTO company_crops (company_id, crop_id) VALUES (%s,%s)", (company["id"], c["id"]))
        conn.commit()
        return {"crops": [c["name"] for c in crops]}


# ------------------------------------------------------------------ plots (CRUD)
@app.post("/plots", status_code=201)
def create_plot(body: PlotIn, company=Depends(current_company)):
    with get_conn() as conn, conn.cursor() as cur:
        loc = get_location(cur, body.district)
        cur.execute("INSERT INTO plots (company_id, location_id, name, area_acres, notes, farmer_name, image_url) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                    (company["id"], loc["id"], body.name, body.area_acres, body.notes, body.farmer_name, body.image_url))
        conn.commit()
        return {"id": cur.lastrowid, **dump(body)}


@app.get("/plots")
def list_plots(company=Depends(current_company)):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(PLOT_SQL + "WHERE p.company_id=%s ORDER BY p.created_at DESC", (company["id"],))
        return cur.fetchall()


@app.get("/plots/{plot_id}")
def read_plot(plot_id: int, company=Depends(current_company)):
    with get_conn() as conn, conn.cursor() as cur:
        return get_plot(cur, plot_id, company["id"])


@app.put("/plots/{plot_id}")
def update_plot(plot_id: int, body: PlotIn, company=Depends(current_company)):
    with get_conn() as conn, conn.cursor() as cur:
        get_plot(cur, plot_id, company["id"])
        loc = get_location(cur, body.district)
        cur.execute("UPDATE plots SET name=%s, location_id=%s, area_acres=%s, notes=%s, farmer_name=%s, image_url=%s WHERE id=%s",
                    (body.name, loc["id"], body.area_acres, body.notes, body.farmer_name, body.image_url, plot_id))
        conn.commit()
        return {"id": plot_id, **dump(body)}


class ContractIn(BaseModel):
    status: str                                     # none / shortlisted / contracted / rejected


@app.put("/plots/{plot_id}/contract")
def set_contract(plot_id: int, body: ContractIn, company=Depends(current_company)):
    """The buyer's decision about a plot, saved in MySQL."""
    if body.status not in ("none", "shortlisted", "contracted", "rejected"):
        raise HTTPException(422, "status must be none, shortlisted, contracted or rejected")
    with get_conn() as conn, conn.cursor() as cur:
        get_plot(cur, plot_id, company["id"])
        cur.execute("UPDATE plots SET contract_status=%s WHERE id=%s", (body.status, plot_id))
        conn.commit()
        return {"plot_id": plot_id, "contract_status": body.status}


@app.delete("/plots/{plot_id}")
def delete_plot(plot_id: int, company=Depends(current_company)):
    with get_conn() as conn, conn.cursor() as cur:
        get_plot(cur, plot_id, company["id"])
        cur.execute("DELETE FROM plots WHERE id=%s", (plot_id,))       # soil tests + assessments cascade
        conn.commit()
        return {"deleted": plot_id}


# ------------------------------------------------------------------ soil tests (samples)
@app.post("/plots/{plot_id}/soil-tests", status_code=201)
def add_soil_test(plot_id: int, body: SoilTestIn, company=Depends(current_company)):
    if all(getattr(body, f) is None for f in ("N", "P", "K", "ph", "temperature", "humidity", "rainfall")):
        raise HTTPException(422, "Enter at least one value")
    with get_conn() as conn, conn.cursor() as cur:
        get_plot(cur, plot_id, company["id"])
        cur.execute(
            "INSERT INTO soil_tests (plot_id, n, p, k, ph, temperature, humidity, rainfall, tested_on) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (plot_id, body.N, body.P, body.K, body.ph, body.temperature, body.humidity, body.rainfall,
             body.tested_on or date.today()))
        conn.commit()
        return {"id": cur.lastrowid, "plot_id": plot_id}


@app.get("/plots/{plot_id}/soil-tests")
def list_soil_tests(plot_id: int, company=Depends(current_company)):
    with get_conn() as conn, conn.cursor() as cur:
        get_plot(cur, plot_id, company["id"])
        cur.execute("SELECT * FROM soil_tests WHERE plot_id=%s ORDER BY tested_on DESC, id DESC", (plot_id,))
        return cur.fetchall()


@app.put("/soil-tests/{test_id}")
def update_soil_test(test_id: int, body: SoilTestIn, company=Depends(current_company)):
    if all(getattr(body, f) is None for f in ("N", "P", "K", "ph", "temperature", "humidity", "rainfall")):
        raise HTTPException(422, "Enter at least one value")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT st.id FROM soil_tests st JOIN plots p ON p.id=st.plot_id "
                    "WHERE st.id=%s AND p.company_id=%s", (test_id, company["id"]))
        if not cur.fetchone():
            raise HTTPException(404, "Soil test not found")
        cur.execute("UPDATE soil_tests SET n=%s, p=%s, k=%s, ph=%s, temperature=%s, humidity=%s, rainfall=%s, "
                    "tested_on=COALESCE(%s, tested_on) WHERE id=%s",
                    (body.N, body.P, body.K, body.ph, body.temperature, body.humidity, body.rainfall,
                     body.tested_on, test_id))
        conn.commit()
        return {"id": test_id, "updated": True}


@app.delete("/soil-tests/{test_id}")
def delete_soil_test(test_id: int, company=Depends(current_company)):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT st.id FROM soil_tests st JOIN plots p ON p.id=st.plot_id "
                    "WHERE st.id=%s AND p.company_id=%s", (test_id, company["id"]))
        if not cur.fetchone():
            raise HTTPException(404, "Soil test not found")
        cur.execute("DELETE FROM soil_tests WHERE id=%s", (test_id,))
        conn.commit()
        return {"deleted": test_id}


# ------------------------------------------------------------------ analysis
@app.post("/analysis")
def analysis(body: AnalysisIn, company=Depends(current_company)):
    """The 'Analysis' button: check one crop on one plot's soil test (latest by default) and save the result."""
    with get_conn() as conn, conn.cursor() as cur:
        plot = get_plot(cur, body.plot_id, company["id"])
        crop = get_crop(cur, body.crop)
        if body.soil_test_id is not None:
            cur.execute("SELECT * FROM soil_tests WHERE id=%s AND plot_id=%s", (body.soil_test_id, plot["id"]))
            test = cur.fetchone()
        else:
            test = latest_test(cur, plot["id"])
        if not test:
            raise HTTPException(422, "This plot has no soil test yet. Add a sample first.")
        result = analyse_test(cur, crop, plot, test, use_hosted=True)
        result.update({"assessment_id": save_assessment(cur, test["id"], crop, result),
                       "plot_id": plot["id"], "plot_name": plot["name"], "district": plot["district"],
                       "soil_test_id": test["id"], "tested_on": test["tested_on"]})
        conn.commit()
        return result


@app.post("/rank")
def rank_plots(body: RankIn, company=Depends(current_company)):
    """Rank the company's plots for one crop, using each plot's latest soil test."""
    with get_conn() as conn, conn.cursor() as cur:
        crop = get_crop(cur, body.crop)
        cur.execute(PLOT_SQL + "WHERE p.company_id=%s", (company["id"],))
        plots = [p for p in cur.fetchall() if not body.plot_ids or p["id"] in body.plot_ids]
        ranking, skipped = [], []
        for plot in plots:
            test = latest_test(cur, plot["id"])
            if not test:
                skipped.append({"plot_id": plot["id"], "plot_name": plot["name"], "reason": "no soil test yet"})
                continue
            r = analyse_test(cur, crop, plot, test)
            r.update({"assessment_id": save_assessment(cur, test["id"], crop, r), "plot_id": plot["id"],
                      "plot_name": plot["name"], "district": plot["district"]})
            ranking.append(r)
        conn.commit()
        order = {"suitable": 0, "borderline": 1, "incomplete": 2, "not_suitable": 3}
        ranking.sort(key=lambda r: (order[r["verdict"]], -r["score"]))
        for i, r in enumerate(ranking, 1):
            r["rank"] = i
        return {"crop": crop["name"], "ranking": ranking, "skipped": skipped}


@app.get("/plots/{plot_id}/best-crops")
def best_crops_for_plot(plot_id: int, top: int = 5, company=Depends(current_company)):
    """Mode 2: 'Which crops suit this plot?'  All 22 crops are checked on the plot's latest soil test.
    Nothing is saved. Crops are ordered: suitable, borderline, incomplete, not suitable (then by score)."""
    with get_conn() as conn, conn.cursor() as cur:
        plot = get_plot(cur, plot_id, company["id"])
        test = latest_test(cur, plot_id)
        if not test:
            raise HTTPException(422, "This plot has no soil test yet. Add a sample first.")
        cur.execute("SELECT id, name FROM crops ORDER BY name")
        results = []
        for crop in cur.fetchall():
            r = analyse_test(cur, crop, plot, test)
            results.append({"crop": crop["name"], **short(r), "ml_probability": r["ml_probability"]})
        order = {"suitable": 0, "borderline": 1, "incomplete": 2, "not_suitable": 3}
        results.sort(key=lambda r: (order[r["verdict"]], -r["score"]))
        return {"plot_id": plot_id, "plot_name": plot["name"], "soil_test_id": test["id"],
                "tested_on": test["tested_on"], "best_crops": results[:max(1, min(top, 22))],
                "suitable_count": sum(r["verdict"] == "suitable" for r in results),
                "borderline_count": sum(r["verdict"] == "borderline" for r in results)}


@app.post("/quick-check")
def quick_check(body: QuickIn, company=Depends(current_company)):
    """Check values without saving anything. Climate comes from the district unless typed."""
    with get_conn() as conn, conn.cursor() as cur:
        crop = get_crop(cur, body.crop)
        zone_climate = {p: None for p in CLIMATE_PARAMS}
        if body.district:
            cur.execute("SELECT z.temperature, z.humidity, z.rainfall FROM locations l JOIN climate_zones z "
                        "ON z.id=l.zone_id WHERE l.district=%s", (body.district.strip(),))
            z = cur.fetchone()
            if not z:
                raise HTTPException(404, f"Unknown district '{body.district}'")
            zone_climate = dict(z)
        test = {"n": body.N, "p": body.P, "k": body.K, "ph": body.ph, "temperature": body.temperature,
                "humidity": body.humidity, "rainfall": body.rainfall}
        values, source = merged_values(test, zone_climate)
        return run_assessment(cur, crop, values, source)


@app.get("/dashboard")
def dashboard(crop: Optional[str] = None, company=Depends(current_company)):
    """One card per plot: latest sample and (if a crop is chosen) the live verdict. Nothing is saved."""
    with get_conn() as conn, conn.cursor() as cur:
        crop_row = get_crop(cur, crop) if crop else None
        cur.execute(PLOT_SQL + "WHERE p.company_id=%s ORDER BY p.created_at DESC", (company["id"],))
        cards = []
        for plot in cur.fetchall():
            cur.execute("SELECT COUNT(*) AS c FROM soil_tests WHERE plot_id=%s", (plot["id"],))
            count = cur.fetchone()["c"]
            test = latest_test(cur, plot["id"])
            card = {"plot_id": plot["id"], "name": plot["name"], "district": plot["district"],
                    "zone": plot["zone_name"], "area_acres": plot["area_acres"],
                    "farmer_name": plot["farmer_name"], "contract_status": plot["contract_status"], "image_url": plot["image_url"],
                    "samples": count, "latest_sample_date": test["tested_on"] if test else None,
                    "analysis": None}
            if crop_row and test:
                card["analysis"] = short(analyse_test(cur, crop_row, plot, test))
            cards.append(card)
        return {"crop": crop_row["name"] if crop_row else None, "plots": cards}


@app.get("/sourcing")
def sourcing(crop: str, company=Depends(current_company)):
    """'Where can I source this crop?'  Crop -> conditions -> areas.
    1. what the crop needs (ideal ranges from the dataset)
    2. every Telangana district: how well its typical climate fits the crop (indicative only)
    3. for each district: the buyer's own tested plots that are suitable / borderline / ... for the crop"""
    with get_conn() as conn, conn.cursor() as cur:
        crop_row = get_crop(cur, crop)
        cur.execute("SELECT parameter, ideal_min, ideal_max, margin FROM crop_requirements WHERE crop_id=%s",
                    (crop_row["id"],))
        reqs = {r["parameter"]: r for r in cur.fetchall()}
        cur.execute("SELECT l.district, z.name AS zone, z.temperature, z.humidity, z.rainfall FROM locations l "
                    "JOIN climate_zones z ON z.id=l.zone_id ORDER BY l.district")
        districts = {}
        for row in cur.fetchall():
            st = [classify(row[p], reqs[p]["ideal_min"], reqs[p]["ideal_max"], reqs[p]["margin"])
                  for p in CLIMATE_PARAMS if row[p] is not None]
            fit = "not_checked" if not st else "poor" if "red" in st else "fair" if "amber" in st else "good"
            districts[row["district"]] = {"district": row["district"], "zone": row["zone"], "climate_fit": fit,
                                          "plots": 0, "suitable": 0, "borderline": 0, "incomplete": 0, "not_suitable": 0}
        cur.execute(PLOT_SQL + "WHERE p.company_id=%s", (company["id"],))
        for plot in cur.fetchall():
            d = districts[plot["district"]]
            d["plots"] += 1
            test = latest_test(cur, plot["id"])
            if test:
                d[analyse_test(cur, crop_row, plot, test)["verdict"]] += 1
        order = {"good": 0, "fair": 1, "poor": 2, "not_checked": 3}
        rows = sorted(districts.values(), key=lambda d: (-d["suitable"], -d["borderline"], order[d["climate_fit"]], d["district"]))
        needs = [{"parameter": p, "ideal_min": round(reqs[p]["ideal_min"], 2), "ideal_max": round(reqs[p]["ideal_max"], 2)}
                 for p in ("N", "P", "K", "ph", "temperature", "humidity", "rainfall")]
        return {"crop": crop_row["name"], "needs": needs, "districts": rows}


@app.get("/plots/{plot_id}/trend")
def plot_trend(plot_id: int, crop: str, company=Depends(current_company)):
    """How the plot changed over its samples (oldest to newest) for one crop. Computed live."""
    with get_conn() as conn, conn.cursor() as cur:
        plot = get_plot(cur, plot_id, company["id"])
        crop_row = get_crop(cur, crop)
        cur.execute("SELECT * FROM soil_tests WHERE plot_id=%s ORDER BY tested_on ASC, id ASC", (plot_id,))
        points = []
        for t in cur.fetchall():
            r = analyse_test(cur, crop_row, plot, t)
            points.append({"soil_test_id": t["id"], "tested_on": t["tested_on"], "verdict": r["verdict"],
                           "score": r["score"], "N": t["n"], "P": t["p"], "K": t["k"], "ph": t["ph"]})
        return {"plot_id": plot_id, "crop": crop_row["name"], "points": points}


@app.get("/plots/{plot_id}/details")
def plot_details(plot_id: int, company=Depends(current_company)):
    """Data for the View Details page: plot, all samples, all saved analyses."""
    with get_conn() as conn, conn.cursor() as cur:
        plot = get_plot(cur, plot_id, company["id"])
        cur.execute("SELECT * FROM soil_tests WHERE plot_id=%s ORDER BY tested_on DESC, id DESC", (plot_id,))
        tests = cur.fetchall()
        cur.execute(
            "SELECT a.id, a.created_at, a.verdict, a.score, a.climate_fit, c.name AS crop, "
            "       st.tested_on FROM assessments a JOIN soil_tests st ON st.id=a.soil_test_id "
            "JOIN crops c ON c.id=a.crop_id WHERE st.plot_id=%s ORDER BY a.created_at DESC, a.id DESC", (plot_id,))
        return {"plot": plot, "soil_tests": tests, "analyses": cur.fetchall()}


# ------------------------------------------------------------------ history
@app.get("/assessments")
def assessment_history(plot_id: Optional[int] = None, company=Depends(current_company)):
    with get_conn() as conn, conn.cursor() as cur:
        sql = ("SELECT a.id, a.created_at, a.verdict, a.score, a.climate_fit, c.name AS crop, "
               "p.id AS plot_id, p.name AS plot_name, st.tested_on FROM assessments a "
               "JOIN soil_tests st ON st.id=a.soil_test_id JOIN plots p ON p.id=st.plot_id "
               "JOIN crops c ON c.id=a.crop_id WHERE p.company_id=%s")
        args = [company["id"]]
        if plot_id is not None:
            sql += " AND p.id=%s"
            args.append(plot_id)
        cur.execute(sql + " ORDER BY a.created_at DESC, a.id DESC", args)
        return cur.fetchall()


@app.get("/assessments/{assessment_id}")
def assessment_detail(assessment_id: int, company=Depends(current_company)):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT a.*, c.name AS crop, p.name AS plot_name FROM assessments a "
            "JOIN soil_tests st ON st.id=a.soil_test_id JOIN plots p ON p.id=st.plot_id "
            "JOIN crops c ON c.id=a.crop_id WHERE a.id=%s AND p.company_id=%s", (assessment_id, company["id"]))
        a = cur.fetchone()
        if not a:
            raise HTTPException(404, "Assessment not found")
        cur.execute(
            "SELECT d.parameter, d.value, d.status, d.ideal_min, d.ideal_max, am.name AS fix_name, "
            "am.type AS fix_type, am.advice FROM assessment_details d "
            "LEFT JOIN amendments am ON am.id=d.amendment_id WHERE d.assessment_id=%s", (assessment_id,))
        a["details"] = cur.fetchall()
        for d in a["details"]:                      # every organic / inorganic option for an amber value
            d["fix_options"] = []
            if d["status"] == "amber" and d["value"] is not None:
                direction = "low" if d["value"] < d["ideal_min"] else "high"
                cur.execute("SELECT name, type, advice FROM amendments WHERE parameter=%s AND direction=%s",
                            (d["parameter"], direction))
                d["fix_options"] = cur.fetchall()
        return a
