"""
ONE-TIME script: fills the climate of every climate zone using the free Open-Meteo API
(no key needed). Needs internet only while it runs; the app itself never calls the weather API.

    python load_climate.py                       fetch all zones
    python load_climate.py --manual Hyderabad 26.5 60 70     set one zone by hand (temp C, humidity %, rainfall mm/month)

What it stores per zone (average of the last YEARS full years):
    temperature = mean air temperature (C)
    humidity    = mean relative humidity (%)
    rainfall    = AVERAGE MONTHLY rainfall (mm)   <- assumption: the dataset's rainfall is on this scale
"""
import sys
import json
import time
import urllib.parse
import urllib.request
from datetime import date

from db import get_conn

YEARS = 3
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
SEARCH_NAMES = {"Mahabubnagar": ["Mahabubnagar", "Mahbubnagar"], "Karimnagar": ["Karimnagar"],
                "Hyderabad": ["Hyderabad"], "Nalgonda": ["Nalgonda"], "Warangal": ["Warangal"],
                "Nizamabad": ["Nizamabad"], "Adilabad": ["Adilabad"], "Khammam": ["Khammam"]}


def get_json(url, params, retries=4):
    full = url + "?" + urllib.parse.urlencode(params)
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(full, timeout=60) as r:
                return json.loads(r.read().decode())
        except Exception as e:
            wait = 5 * (attempt + 1)
            print(f"   request failed ({e}); retrying in {wait}s")
            time.sleep(wait)
    raise RuntimeError("weather API not reachable")


def geocode(name):
    for query in SEARCH_NAMES.get(name, [name]):
        data = get_json(GEOCODE_URL, {"name": query, "count": 10, "language": "en", "format": "json"})
        for r in data.get("results", []) or []:
            if r.get("country_code") == "IN" and "telangana" in (r.get("admin1") or "").lower():
                return r["latitude"], r["longitude"], f'{r["name"]}, {r.get("admin1")}'
    return None


def fetch_climate(lat, lon):
    end_year = date.today().year - 1
    start, end = f"{end_year - YEARS + 1}-01-01", f"{end_year}-12-31"
    data = get_json(ARCHIVE_URL, {"latitude": lat, "longitude": lon, "start_date": start, "end_date": end,
                                  "hourly": "temperature_2m,relative_humidity_2m,precipitation",
                                  "timezone": "Asia/Kolkata"})["hourly"]
    def avg(xs):
        xs = [x for x in xs if x is not None]
        return sum(xs) / len(xs)
    rain_total = sum(x for x in data["precipitation"] if x is not None)
    return (round(avg(data["temperature_2m"]), 2), round(avg(data["relative_humidity_2m"]), 2),
            round(rain_total / (YEARS * 12), 2))


def main():
    if len(sys.argv) == 6 and sys.argv[1] == "--manual":
        name, t, h, r = sys.argv[2], *map(float, sys.argv[3:6])
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("UPDATE climate_zones SET temperature=%s, humidity=%s, rainfall=%s, source='manual' "
                        "WHERE name=%s", (t, h, r, name))
            conn.commit()
            print("updated" if cur.rowcount else "zone not found")
        return

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, name, latitude, longitude FROM climate_zones ORDER BY name")
        for z in cur.fetchall():
            print(f"{z['name']}:")
            lat, lon = z["latitude"], z["longitude"]
            if lat is None:
                found = geocode(z["name"])
                if not found:
                    print("   could not find coordinates - skip (set it with --manual)")
                    continue
                lat, lon, label = found
                print(f"   matched '{label}' at {lat:.3f}, {lon:.3f}  (check this is the right place)")
            try:
                t, h, r = fetch_climate(lat, lon)
            except Exception as e:
                print("   failed:", e)
                continue
            cur.execute("UPDATE climate_zones SET latitude=%s, longitude=%s, temperature=%s, humidity=%s, "
                        "rainfall=%s, source='weather_api' WHERE id=%s", (lat, lon, t, h, r, z["id"]))
            conn.commit()
            print(f"   temperature {t} C | humidity {h} % | rainfall {r} mm/month")
            time.sleep(3)          # be polite to the free API
    print("Done. Run  python check_climate_fit.py  to see how these fit the dataset.")


if __name__ == "__main__":
    main()
