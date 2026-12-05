# Postman / /docs examples  (company_id 1 = Demo Food Industries after `python seed.py`)

1. `GET /health`                                    -> database "ok", model name
2. `GET /companies`                                 -> the dropdown
3. `GET /dashboard?company_id=1&crop=rice`          -> one card per plot with its live verdict
4. `POST /plots?company_id=1`
   `{"name":"My new plot","district":"Siddipet","area_acres":6}`
5. `POST /plots/5/soil-tests?company_id=1`          (use the id returned in step 4)
   `{"N":70,"P":45,"K":38,"ph":6.2,"tested_on":"2026-12-01"}`
6. `POST /analysis?company_id=1`
   `{"plot_id":5,"crop":"rice"}`                    -> verdict, per-value status, fix suggestions, model view
7. Partial data (missing K):
   `POST /plots/5/soil-tests?company_id=1`  `{"N":70,"P":45,"ph":6.2}`  then step 6 -> verdict "incomplete"
8. `POST /rank?company_id=1`  `{"crop":"rice"}`     -> plots ranked best to worst
9. `GET /plots/3/best-crops?company_id=1`           -> Mahabubnagar Dry Plot: crops that suit it instead of rice
10. `GET /plots/1/trend?company_id=1&crop=rice`     -> graph data over the two Nizamabad samples
11. `POST /quick-check?company_id=1`  `{"crop":"rice","N":25,"P":70,"K":20,"ph":7.0}`  -> not suitable, nothing saved
12. `POST /predict` `{"N":140,"P":145,"K":205,"temperature":9,"humidity":15,"ph":3.6,"rainfall":21}`
    -> status "out_of_range" / "unusual_combination": no confident recommendation
13. `GET /sourcing?company_id=1&crop=rice` -> what rice needs + every district: climate fit and your suitable / borderline plots
14. `PUT /plots/1/contract?company_id=1`  `{"status":"shortlisted"}`  -> saved decision
