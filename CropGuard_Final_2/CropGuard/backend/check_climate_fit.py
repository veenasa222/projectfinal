"""
Calibration check: for every climate zone, how many crops have a green / amber / red climate fit?
Run after load_climate.py. If almost everything is red, the weather numbers do not match the
dataset's scale - say so in your review (soil still decides the verdict, climate is advisory).
"""
from db import get_conn
from assess import classify, CLIMATE_PARAMS


def main():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM climate_zones ORDER BY name")
        zones = cur.fetchall()
        cur.execute("SELECT c.name AS crop, r.parameter, r.ideal_min, r.ideal_max, r.margin "
                    "FROM crop_requirements r JOIN crops c ON c.id=r.crop_id "
                    "WHERE r.parameter IN ('temperature','humidity','rainfall')")
        reqs = {}
        for r in cur.fetchall():
            reqs.setdefault(r["crop"], {})[r["parameter"]] = r

    print(f"{'zone':<14}{'temp':>7}{'hum':>7}{'rain':>8}   crops: good / fair / poor")
    for z in zones:
        if z["temperature"] is None:
            print(f"{z['name']:<14}  (no climate loaded)")
            continue
        count = {"good": 0, "fair": 0, "poor": 0}
        for crop, rq in reqs.items():
            st = [classify(z[p], rq[p]["ideal_min"], rq[p]["ideal_max"], rq[p]["margin"]) for p in CLIMATE_PARAMS]
            count["poor" if "red" in st else "fair" if "amber" in st else "good"] += 1
        print(f"{z['name']:<14}{z['temperature']:>7.1f}{z['humidity']:>7.1f}{z['rainfall']:>8.1f}   "
              f"{count['good']} / {count['fair']} / {count['poor']}")


if __name__ == "__main__":
    main()
