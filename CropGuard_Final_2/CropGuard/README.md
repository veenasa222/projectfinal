# CropGuard - backend (FastAPI + MySQL), Telangana

A food company checks whether a candidate plot suits the crop it needs.
Soil values (N, P, K, pH) decide the verdict. Climate comes from the district (saved once from a weather API) and only advises.
Verdicts: **suitable / borderline (with organic / inorganic fix suggestions) / not suitable (stop) / incomplete (values missing)**.

## Run it (Windows, Command Prompt, inside the `backend` folder)

```
pip install -r requirements.txt
mysql -u root -p < database/schema.sql          (WARNING: deletes and recreates the cropguard database)
set DB_PASSWORD=your_mysql_password             (needed again in every new Command Prompt window)
python seed.py                                  (once: crops, ranges, fixes, 33 districts, demo plots)
python load_climate.py                          (once, needs internet: fills each zone's climate)
python check_climate_fit.py                     (shows how the climate numbers fit the dataset)
python tests/run_tests.py                       (logic tests, no database needed)
set ML_API_URL=https://cropredcommadation-project-1.onrender.com
python -m uvicorn app:app --reload
```
Open the website: http://127.0.0.1:8000/app/   (API docs: http://127.0.0.1:8000/docs)
Check the badge at the top right: it must say **Live backend · MySQL**. "Demo data" means the backend is not reachable and nothing is saved.
The website has four pages (Lands, Ranking, Climate, How to use) and three languages (English, Telugu, Hindi). Only one demo company is created.
Without `ML_API_URL` the local model file is used (the answer says `ml_source: local`).

If the weather loader fails or the numbers look wrong, set a zone by hand:
`python load_climate.py --manual Hyderabad 26.5 60 70`   (temperature C, humidity %, rainfall mm per month)

## Already have the database from before? Add farmer + contract status without losing data
```
mysql -u root -p < database/upgrade.sql
```
(Starting fresh with schema.sql + seed.py already includes them.)

## Update the hosted model (Render) - optional, one line
`render_api/app.py` is your original API plus one extra field, `all_probabilities`, in the `/predict` answer.
Replace `app.py` in your Render repository with it and redeploy. Until you do, the app still works: it falls back to the local model.
Before the review, open the Render URL once to wake it up (free tier sleeps).

## What each button/endpoint does (no login: every call carries `?company_id=`)

| Frontend feature | Endpoint |
|---|---|
| Company dropdown | `GET /companies` |
| Plot dashboard (latest verdict per plot) | `GET /dashboard?company_id=1&crop=rice` |
| District dropdown | `GET /locations` |
| Add / edit / delete plot | `POST /plots`, `PUT /plots/{id}`, `DELETE /plots/{id}` |
| Add / edit / delete soil sample | `POST /plots/{id}/soil-tests`, `PUT /soil-tests/{id}`, `DELETE /soil-tests/{id}` |
| **Analysis** button | `POST /analysis` (saves the result) |
| View Details page | `GET /plots/{id}/details`, `GET /plots/{id}/trend?crop=rice` |
| Rank my plots for a crop | `POST /rank` |
| **Where to source this crop** (crop -> conditions -> areas) | `GET /sourcing?crop=rice` |
| Contract decision per plot (none / shortlisted / contracted / rejected) | `PUT /plots/{id}/contract` |
| Which crops suit this plot? | `GET /plots/{id}/best-crops` |
| Quick check without saving | `POST /quick-check` |
| Company's crops | `GET/PUT /my/crops` |
| Crop ideal ranges | `GET /crops/{name}/requirements` |
| Original recommendation | `POST /predict` |
| Status of API, database, model | `GET /health` |

## ML part (problem statement)
`python ml_evaluation.py` writes `models/evaluation/`: class-wise report, confusion matrix, stability test, outlier report,
and `models/outlier_detector.pkl` (flags unusual combinations; used by `/predict` and the analysis).

## Honest limits (say them yourself in the review)
- The dataset has 2,200 rows and narrow climate ranges, so climate only advises; soil decides.
- Zone climate = average of the last 3 full years, rainfall as mm per month (an assumption about the dataset's scale).
- The grouping of districts into climate zones is a draft; demo plots are invented; fix suggestions are general guidance and carry no prices (an agronomist should confirm them).
- No login: the company dropdown is for demonstration, not security.
