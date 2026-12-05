# Code walkthrough (for the viva): what happens when the user presses **Analysis**

1. Frontend sends `POST /analysis {plot_id, crop}` (`app.py: analysis`).
2. `get_plot` loads the plot, its district, and the district's climate zone (JOIN `plots -> locations -> climate_zones`).
3. `latest_test` picks the newest soil sample of the plot.
4. `merged_values`: soil values come from the sample; each climate value = the typed value, else the zone's saved value.
5. `run_assessment` loads the crop's ideal ranges (`crop_requirements`) and the fixes (`amendments`).
6. `ml_client.ml_view` asks the model (hosted Render API first, local file if it fails) - only when all 7 values exist and the
   combination is not unusual (`is_unusual`, Isolation Forest). It is added to the score only when the climate was typed by the user.
7. `assess.evaluate` (pure logic, no database):
   - each value -> green / amber / red / missing (`classify`)
   - soil decides: any red = not_suitable, else missing = incomplete, else amber = borderline, else suitable
   - climate gives a separate `climate_fit` (good / fair / poor), never a stop
   - amber values get fix suggestions (organic and inorganic options); a red value gets none
   - score 0-100 = 70 % soil + 20 % climate + 10 % ML (when counted), capped by the verdict
8. `save_assessment` stores one row in `assessments` and one per value in `assessment_details`.
9. The JSON goes back; the frontend colours each value and lists the fixes.

Change-a-line ideas the evaluators may ask: the amber margin (`seed.SOIL_MARGIN_FRACTION`), the score weights (`assess.WEIGHTS`),
the percentile range (`seed.LOW_Q/HIGH_Q`), the "unusual" strictness (`contamination` in `ml_evaluation.py`).
