/* CropGuard standalone browser application. No frameworks, packages or build step. */
(function () {
  "use strict";

  const D = window.CropData;
  const I18N = window.CropGuardTranslations;
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const esc = (value) => String(value ?? "").replace(/[&<>'"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" })[c]);
  const cap = (value) => value ? value.charAt(0).toUpperCase() + value.slice(1) : "";
// crop and district names in the chosen language (English values stay the same inside the database)
const nm = (kind, value) => {
  if (!value) return "";
  const group = (window.CropNames || {})[{ crop: "crops", district: "districts", plot: "plots", note: "notes", company: "companies" }[kind]] || {};
  return (group[state.lang] || {})[value] || (kind === "crop" ? cap(value) : value);
};
const nmc = (value) => (value ? nm("crop", value) : "…");
  const pct = (value) => `${(Number(value) * 100).toFixed(1)}%`;
  const dateOnly = (value) => value ? String(value).slice(0, 10) : "—";
  const clone = (value) => JSON.parse(JSON.stringify(value));
  const CROPS = Object.keys(D.REQ).sort();
  const SOIL_PARAMS = ["N", "P", "K", "ph"];
  const CLIMATE_PARAMS = ["temperature", "humidity", "rainfall"];
  const ORDER = { suitable: 0, borderline: 1, not_suitable: 2, incomplete: 3 };
  const VERDICT_ICON = { suitable: "✓", borderline: "⚠", not_suitable: "×", incomplete: "?" };
  const API_KEY = "cropguard_api_url";
  const LANG_KEY = "cropguard_language";
  const DEFAULT_API = "http://127.0.0.1:8000";

  const state = {
    lang: localStorage.getItem(LANG_KEY) || "en", mode: "pending",
    companies: [], locations: [], zones: [], myCrops: [], plots: [],
    companyId: null, crop: null, loading: true,
    openPlot: null, details: null, analysis: null, trend: [], best: [],
    drawerLoading: false, drawerError: ""
  };
  if (!I18N[state.lang]) state.lang = "en";
  let dashboardVersion = 0;
  let drawerVersion = 0;
  let lastFocus = null;

  function t(key, vars = {}) {
    let text = (I18N[state.lang] && I18N[state.lang][key]) || I18N.en[key] || key;
    Object.entries(vars).forEach(([name, value]) => { text = text.replaceAll(`{${name}}`, String(value)); });
    return text;
  }
  function toast(message, error = false) {
    const node = document.createElement("div");
    node.className = `toast${error ? " error" : ""}`;
    node.textContent = message;
    $("#toast-region").appendChild(node);
    setTimeout(() => node.remove(), 4500);
  }
  function getApiUrl() { return localStorage.getItem(API_KEY) || DEFAULT_API; }
  async function http(path, init = {}) {
    const response = await fetch(`${getApiUrl()}${path}`, { ...init, headers: { "Content-Type": "application/json" } });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (${response.status})`);
    }
    return response.json();
  }
  const post = (body) => ({ method: "POST", body: JSON.stringify(body) });

  /* ------------------------ Demo store: no ML is run here ------------------------ */
  const ZONE_DISTRICTS = {
    Hyderabad: ["Hyderabad", "Rangareddy", "Medchal-Malkajgiri", "Vikarabad", "Sangareddy", "Medak"],
    Mahabubnagar: ["Mahabubnagar", "Wanaparthy", "Jogulamba Gadwal", "Nagarkurnool", "Narayanpet"],
    Nalgonda: ["Nalgonda", "Suryapet", "Yadadri Bhuvanagiri"],
    Warangal: ["Warangal", "Hanumakonda", "Jangaon", "Mahabubabad", "Jayashankar Bhupalpally", "Mulugu"],
    Karimnagar: ["Karimnagar", "Peddapalli", "Jagtial", "Rajanna Sircilla", "Siddipet"],
    Nizamabad: ["Nizamabad", "Kamareddy"],
    Adilabad: ["Adilabad", "Nirmal", "Mancherial", "Komaram Bheem Asifabad"],
    Khammam: ["Khammam", "Bhadradri Kothagudem"]
  };
  const ZONE_CLIMATE = {
    Hyderabad: [26.5, 60, 70], Mahabubnagar: [28.2, 55, 52], Nalgonda: [28.6, 58, 60], Warangal: [28, 62, 80],
    Karimnagar: [27.8, 60, 78], Nizamabad: [27.1, 60, 86], Adilabad: [27, 63, 96], Khammam: [28.5, 66, 90]
  };
  const demoZones = Object.keys(ZONE_DISTRICTS).map((name, i) => ({ id: i + 1, name, temperature: ZONE_CLIMATE[name][0], humidity: ZONE_CLIMATE[name][1], rainfall: ZONE_CLIMATE[name][2], source: "manual", districts: ZONE_DISTRICTS[name].length }));
  const demoLocations = Object.entries(ZONE_DISTRICTS).flatMap(([zone, districts]) => districts.map((district) => ({ district, zone }))).map((location, i) => ({ id: i + 1, ...location }));
  const demoCompanies = [{ id: 1, name: "Demo Food Industries", industry: "Food processing" }];
  const companyCrops = { 1: ["rice", "maize", "chickpea", "pigeonpeas", "blackgram"] };
  const plots = [], tests = [], history = [];
  let sequence = 100;
  const seed = [
    [1, "Nizamabad North Farm", "Nizamabad", 12, "Candidate land near the canal", [["2026-08-20", 53, 38, 36, 6.3], ["2026-10-05", 66, 41, 40, 6.4]]],
    [1, "Karimnagar River Field", "Karimnagar", 8, "Close to the river, slightly acidic", [["2026-10-12", 80, 52, 31, 5]]],
    [1, "Mahabubnagar Dry Plot", "Mahabubnagar", 15, "Red soil, low nitrogen", [["2026-10-18", 25, 70, 20, 7]]],
    [1, "Warangal Plot 4", "Warangal", 10, "Potassium not tested yet", [["2026-11-02", 85, 48, null, 6.2]]],
    [1, "Medak Pulse Field", "Medak", 20, "Well drained", [["2026-09-10", 30, 66, 21, 6.8]]],
    [1, "Adilabad East", "Adilabad", 9, "Slightly alkaline", [["2026-10-25", 45, 70, 20, 7.4]]]
  ];
  seed.forEach(([companyId, name, district, acres, notes, samples], index) => {
    plots.push({ id: index + 1, company_id: companyId, name, district, area_acres: acres, notes, created: index });
    samples.forEach(([testedOn, n, p, k, ph]) => tests.push({ id: ++sequence, plot_id: index + 1, n, p, k, ph, temperature: null, humidity: null, rainfall: null, tested_on: testedOn }));
  });
  const zoneOf = (district) => (demoLocations.find((location) => location.district === district) || {}).zone;
  const latest = (plotId) => tests.filter((test) => test.plot_id === plotId).sort((a, b) => b.tested_on.localeCompare(a.tested_on) || b.id - a.id)[0];
  function getPlot(companyId, plotId) {
    const plot = plots.find((item) => item.id === plotId && item.company_id === companyId);
    if (!plot) throw new Error("Plot not found");
    return plot;
  }
  const AMENDMENTS = [
    ["N", "low", "Urea", "inorganic", "Apply urea as top-dressing to raise nitrogen."], ["N", "low", "Farmyard manure / compost", "organic", "Add well-rotted compost or FYM to raise nitrogen slowly."], ["N", "high", "Stop nitrogen fertiliser", "practice", "Skip nitrogen fertiliser this season; grow a cover crop."],
    ["P", "low", "Single super phosphate", "inorganic", "Apply SSP or DAP before sowing to raise phosphorus."], ["P", "low", "Bone meal", "organic", "Add bone meal to raise phosphorus."], ["P", "high", "Stop phosphorus fertiliser", "practice", "Skip phosphorus fertiliser; excess P blocks other nutrients."],
    ["K", "low", "Muriate of potash", "inorganic", "Apply muriate of potash to raise potassium."], ["K", "low", "Wood ash / compost", "organic", "Add wood ash or potassium-rich compost."], ["K", "high", "Stop potassium fertiliser", "practice", "Skip potassium fertiliser this season."],
    ["ph", "low", "Agricultural lime", "inorganic", "Apply agricultural lime to raise soil pH."], ["ph", "low", "Wood ash / dolomite", "organic", "Add wood ash or dolomite to raise soil pH gently."], ["ph", "high", "Elemental sulphur / gypsum", "inorganic", "Apply sulphur or gypsum to lower soil pH."], ["ph", "high", "Organic mulch / compost", "organic", "Add compost and organic mulch to lower pH over time."]
  ].map(([parameter, direction, name, type, advice], index) => ({ id: index + 1, parameter, direction, name, type, advice }));
  function evaluate(values, crop, climateSource) {
    const req = D.REQ[crop];
    const details = [...SOIL_PARAMS, ...CLIMATE_PARAMS].map((parameter) => {
      const [lo, hi, margin] = req[parameter];
      const value = values[parameter] == null ? null : Number(values[parameter]);
      const status = value == null ? "missing" : value >= lo && value <= hi ? "green" : (value < lo ? lo - value : value - hi) <= margin ? "amber" : "red";
      const kind = SOIL_PARAMS.includes(parameter) ? "soil" : "climate";
      let fixOptions = [];
      if (status === "amber" && kind === "soil") fixOptions = AMENDMENTS.filter((item) => item.parameter === parameter && item.direction === (value < lo ? "low" : "high"));
      return { parameter, kind, value, status, ideal_min: lo, ideal_max: hi, fix_options: fixOptions, advice: null };
    });
    const soil = details.filter((item) => item.kind === "soil");
    const climate = details.filter((item) => item.kind === "climate");
    const missing = soil.filter((item) => item.status === "missing");
    const checkedClimate = climate.filter((item) => item.status !== "missing");
    const climateFit = !checkedClimate.length ? "not_checked" : checkedClimate.some((item) => item.status === "red") ? "poor" : checkedClimate.some((item) => item.status === "amber") ? "fair" : "good";
    let verdict;
    if (soil.some((item) => item.status === "red")) verdict = "not_suitable";
    else if (missing.length) verdict = "incomplete";
    else if (soil.some((item) => item.status === "amber")) verdict = "borderline";
    else verdict = "suitable";
    const points = { green: 1, amber: 0.5, red: 0 };
    const mean = (items) => {
      const present = items.filter((item) => item.status !== "missing");
      return present.length ? present.reduce((sum, item) => sum + points[item.status], 0) / present.length : null;
    };
    const soilMean = mean(soil), climateMean = mean(climate);
    const used = [[0.7, soilMean], [0.2, climateMean]].filter((entry) => entry[1] != null);
    const weight = used.reduce((sum, entry) => sum + entry[0], 0);
    const capScore = { not_suitable: 40, incomplete: 70, borderline: 85, suitable: 100 }[verdict];
    const score = Math.min(weight ? Math.round(100 * used.reduce((sum, entry) => sum + entry[0] * entry[1], 0) / weight) : 0, capScore);
    return { verdict, score, climate_fit: climateFit, climate_source: climateSource, ml_probability: null, details, message: "" };
  }
  function demoAnalyse(crop, district, test) {
    const defaults = ZONE_CLIMATE[zoneOf(district)];
    const manual = CLIMATE_PARAMS.some((parameter) => test[parameter] != null);
    const values = {
      N: test.n, P: test.p, K: test.k, ph: test.ph,
      temperature: test.temperature ?? defaults[0], humidity: test.humidity ?? defaults[1], rainfall: test.rainfall ?? defaults[2]
    };
    const result = evaluate(values, crop, manual ? "manual" : "zone");
    const warnings = Object.entries(values).filter(([parameter, value]) => value != null && D.NORMAL_RANGE[parameter] && (value < D.NORMAL_RANGE[parameter][0] || value > D.NORMAL_RANGE[parameter][1])).map(([parameter]) => `${parameter} unusual`);
    const soilKnown = SOIL_PARAMS.every((parameter) => values[parameter] != null);
    if (soilKnown && CROPS.every((name) => evaluate(values, name, "zone").verdict === "not_suitable")) warnings.push("Unusual combination");
    return { ...result, crop, values_used: values, warnings, ml_source: null, ml_top3: [], ml_agrees: null };
  }
  function shortAnalysis(result) { return { verdict: result.verdict, score: result.score, climate_fit: result.climate_fit, message: result.message }; }
  const demo = {
    companies: async () => clone(demoCompanies), crops: async () => [...CROPS], companyCrops: async (id) => [...(companyCrops[id] || [])],
    locations: async () => clone(demoLocations), zones: async () => clone(demoZones),
    dashboard: async (companyId, crop) => plots.filter((plot) => plot.company_id === companyId).sort((a, b) => b.created - a.created).map((plot) => {
      const test = latest(plot.id);
      return { plot_id: plot.id, name: plot.name, district: plot.district, zone: zoneOf(plot.district), area_acres: plot.area_acres, samples: tests.filter((item) => item.plot_id === plot.id).length, latest_sample_date: test ? test.tested_on : null, analysis: test ? shortAnalysis(demoAnalyse(crop, plot.district, test)) : null };
    }),
    analysis: async (companyId, plotId, crop) => {
      const plot = getPlot(companyId, plotId), test = latest(plotId);
      if (!test) throw new Error(t("noAnalysis"));
      const result = demoAnalyse(crop, plot.district, test), id = ++sequence;
      history.unshift({ id, plot_id: plotId, created_at: new Date().toISOString(), verdict: result.verdict, score: result.score, climate_fit: result.climate_fit, crop, tested_on: test.tested_on });
      return { ...result, assessment_id: id, plot_id: plotId, plot_name: plot.name, district: plot.district, tested_on: test.tested_on };
    },
    details: async (companyId, plotId) => {
      const plot = getPlot(companyId, plotId), [temperature, humidity, rainfall] = ZONE_CLIMATE[zoneOf(plot.district)];
      return { plot: { id: plot.id, name: plot.name, district: plot.district, zone_name: zoneOf(plot.district), area_acres: plot.area_acres, notes: plot.notes, z_temperature: temperature, z_humidity: humidity, z_rainfall: rainfall }, soil_tests: clone(tests.filter((test) => test.plot_id === plotId).sort((a, b) => b.tested_on.localeCompare(a.tested_on))), analyses: clone(history.filter((item) => item.plot_id === plotId)) };
    },
    trend: async (companyId, plotId, crop) => {
      const plot = getPlot(companyId, plotId);
      return tests.filter((test) => test.plot_id === plotId).sort((a, b) => a.tested_on.localeCompare(b.tested_on)).map((test) => {
        const result = demoAnalyse(crop, plot.district, test);
        return { soil_test_id: test.id, tested_on: test.tested_on, verdict: result.verdict, score: result.score, N: test.n, P: test.p, K: test.k, ph: test.ph };
      });
    },
    bestCrops: async (companyId, plotId) => {
      const plot = getPlot(companyId, plotId), test = latest(plotId);
      if (!test) return [];
      return CROPS.map((crop) => ({ crop, ...shortAnalysis(demoAnalyse(crop, plot.district, test)) })).sort((a, b) => ORDER[a.verdict] - ORDER[b.verdict] || b.score - a.score).slice(0, 5);
    },
    createPlot: async (companyId, body) => {
      const id = ++sequence;
      plots.push({ id, company_id: companyId, name: body.name, district: body.district, area_acres: body.area_acres ?? null, notes: body.notes ?? null, created: id });
      return { id };
    },
    addSoilTest: async (companyId, plotId, sample) => {
      getPlot(companyId, plotId);
      const id = ++sequence;
      tests.push({ id, plot_id: plotId, n: sample.N ?? null, p: sample.P ?? null, k: sample.K ?? null, ph: sample.ph ?? null, temperature: sample.temperature ?? null, humidity: sample.humidity ?? null, rainfall: sample.rainfall ?? null, tested_on: sample.tested_on || new Date().toISOString().slice(0, 10) });
      return { id };
    },
    deleteSoilTest: async (companyId, testId) => {
      const index = tests.findIndex((test) => test.id === testId);
      if (index < 0 || !getPlot(companyId, tests[index].plot_id)) throw new Error(t("requestFailed"));
      tests.splice(index, 1);
      return { deleted: testId };
    },
    deletePlot: async (companyId, plotId) => {
      getPlot(companyId, plotId);
      plots.splice(plots.findIndex((plot) => plot.id === plotId), 1);
      return { deleted: plotId };
    }
  };

  /* ------------------------ Existing FastAPI endpoints ------------------------ */
  const live = {
    companies: () => http("/companies"), crops: async () => (await http("/crops")).map((crop) => crop.name),
    companyCrops: async (id) => { const result = await http(`/my/crops?company_id=${id}`); return Array.isArray(result) ? result.map((crop) => crop.name) : result.crops; },
    locations: () => http("/locations"), zones: () => http("/zones"),
    dashboard: async (companyId, crop) => (await http(`/dashboard?company_id=${companyId}&crop=${encodeURIComponent(crop)}`)).plots,
    analysis: (companyId, plotId, crop) => http(`/analysis?company_id=${companyId}`, post({ plot_id: plotId, crop })),
    details: (companyId, plotId) => http(`/plots/${plotId}/details?company_id=${companyId}`),
    trend: async (companyId, plotId, crop) => (await http(`/plots/${plotId}/trend?company_id=${companyId}&crop=${encodeURIComponent(crop)}`)).points,
    bestCrops: async (companyId, plotId) => (await http(`/plots/${plotId}/best-crops?company_id=${companyId}`)).best_crops,
    createPlot: (companyId, body) => http(`/plots?company_id=${companyId}`, post(body)),
    addSoilTest: (companyId, plotId, sample) => http(`/plots/${plotId}/soil-tests?company_id=${companyId}`, post(sample)),
    deleteSoilTest: (companyId, testId) => http(`/soil-tests/${testId}?company_id=${companyId}`, { method: "DELETE" }),
    deletePlot: (companyId, plotId) => http(`/plots/${plotId}?company_id=${companyId}`, { method: "DELETE" })
  };
  function api(name, ...args) { return (state.mode === "live" ? live : demo)[name](...args); }
  async function detectMode() {
    try {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 2500);
      const response = await fetch(`${getApiUrl()}/health`, { signal: controller.signal });
      clearTimeout(timeout);
      return response.ok ? "live" : "demo";
    } catch (_) { return "demo"; }
  }

  /* ------------------------ Rendering ------------------------ */
  function messageFor(result) {
    if (!result) return "";
    const key = { suitable: "msgSuitable", borderline: "msgBorderline", not_suitable: "msgNotSuitable", incomplete: "msgIncomplete" }[result.verdict];
    return t(key) + ((result.verdict === "suitable" || result.verdict === "borderline") && result.climate_fit === "poor" ? t("climatePoorSuffix") : "");
  }
  function badge(verdict) { return `<span class="badge ${esc(verdict)}">${VERDICT_ICON[verdict] || "?"} ${esc(t(verdict))}</span>`; }
  function renderMode() {
    const button = $("#backend-button");
    button.className = `status-pill ${state.mode}`;
    button.innerHTML = `<span aria-hidden="true">●</span><span>${esc(state.mode === "pending" ? t("connecting") : state.mode === "live" ? t("liveMode") : t("demoMode"))}</span>`;
    $("#demo-banner").classList.toggle("hidden", state.mode !== "demo");
  }
  function renderCompanies() {
    $("#company").innerHTML = state.companies.map((company) => `<option value="${company.id}"${company.id === state.companyId ? " selected" : ""}>${esc(company.name)}</option>`).join("");
  $("#company").classList.toggle("hidden", state.companies.length <= 1);
    const company = state.companies.find((item) => item.id === state.companyId);
    $("#company-name").textContent = company ? nm("company", company.name) : "…";
  }
  function renderCrops() {
    $("#hero-crop").textContent = nmc(state.crop);
  $("#crop-select").innerHTML = CROPS.map((crop) => `<option value="${esc(crop)}"${crop === state.crop ? " selected" : ""}>${esc(nm("crop", crop))}</option>`).join("");
    $("#crop-buttons").innerHTML = state.myCrops.map((crop) => `<button class="button small ${crop === state.crop ? "primary" : "outline"}" type="button" data-crop="${esc(crop)}">♨ ${esc(nm("crop", crop))}</button>`).join("");
    $("#other-crop").innerHTML = `<option value="">${esc(t("otherCrop"))}</option>` + CROPS.map((crop) => `<option value="${esc(crop)}"${crop === state.crop && !state.myCrops.includes(crop) ? " selected" : ""}>${esc(nm("crop", crop))}</option>`).join("");
    $("#lands-subtitle").textContent = t("landsSubtitle", { crop: nmc(state.crop) });
    $("#ranking-title").textContent = t("bestLands", { crop: nmc(state.crop) });
    $("#zones-subtitle").textContent = t("zonesSubtitle", { crop: nmc(state.crop) });
  }
  function renderSummary() {
    const counts = {};
    Object.keys(ORDER).forEach((verdict) => { counts[verdict] = state.plots.filter((plot) => plot.analysis && plot.analysis.verdict === verdict); });
    const acres = [...counts.suitable, ...counts.borderline].reduce((sum, plot) => sum + (plot.area_acres || 0), 0);
    $("#summary").innerHTML = Object.keys(ORDER).map((verdict) => `<article class="summary-card ${verdict}"><span class="summary-icon">${VERDICT_ICON[verdict]}</span><strong>${counts[verdict].length}</strong><span>${esc(t(verdict))}</span></article>`).join("") + `<article class="summary-card acres"><span class="summary-icon">♧</span><strong>${acres}</strong><span>${esc(t("acresUsable", { crop: nmc(state.crop) }))}</span></article>`;
  }
  function renderPlots() {
    $("#lands-status").textContent = state.loading ? t("loadingLands") : "";
    if (!state.loading && !state.plots.length) {
      $("#plot-grid").innerHTML = `<p class="empty-state">${esc(t("noLands"))}</p>`;
      return;
    }
    $("#plot-grid").innerHTML = state.plots.map((plot) => {
      const analysis = plot.analysis;
      return `<article class="plot-card"><div class="verdict-bar ${analysis ? esc(analysis.verdict) : ""}"></div><div class="plot-body">
        <div class="plot-title-row"><div><h3 title="${esc(nm("plot", plot.name))}">${esc(nm("plot", plot.name))}</h3><p class="plot-location">⌖ ${esc(nm("district", plot.district))} · ${esc(t("zoneName", { zone: nm("district", plot.zone) }))}${plot.area_acres ? ` · ${plot.area_acres} ac` : ""}</p></div>${analysis ? `<span class="score-number">${analysis.score}</span>` : ""}</div>
        ${analysis ? badge(analysis.verdict) : `<span class="muted small">${esc(t("noSoil"))}</span>`}
        ${analysis ? `<p class="plot-message">${esc(messageFor(analysis))}</p>` : ""}
        ${analysis && analysis.climate_fit === "poor" ? `<p class="climate-warning">☁ ${esc(t("climateWarning"))}</p>` : ""}
        <p class="sample-meta">${esc(t("samples", { count: plot.samples }))}${plot.latest_sample_date ? ` · ${esc(t("latest", { date: dateOnly(plot.latest_sample_date) }))}` : ""}</p>
        <button class="button outline small" type="button" data-action="open-plot" data-plot="${plot.plot_id}">${esc(t("analyse"))}</button></div></article>`;
    }).join("");
  }
  function renderRanking() {
    const ranked = state.plots.filter((plot) => plot.analysis).sort((a, b) => ORDER[a.analysis.verdict] - ORDER[b.analysis.verdict] || b.analysis.score - a.analysis.score);
    $("#ranking-body").innerHTML = ranked.map((plot, index) => `<tr class="clickable-row" data-action="open-plot" data-plot="${plot.plot_id}" tabindex="0"><td><strong>${index + 1}</strong></td><td><strong>${esc(nm("plot", plot.name))}</strong></td><td>${esc(nm("district", plot.district))}</td><td>${plot.area_acres ?? "—"}</td><td class="score-cell"><span class="score-track"><span class="score-fill ${esc(plot.analysis.verdict)}" style="width:${plot.analysis.score}%"></span></span>${plot.analysis.score}</td><td>${badge(plot.analysis.verdict)}</td></tr>`).join("");
  }
  function renderZones() {
    const req = D.REQ[state.crop];
    $("#zone-grid").innerHTML = state.zones.map((zone) => {
      const warnings = req ? CLIMATE_PARAMS.filter((parameter) => zone[parameter] != null && (zone[parameter] < req[parameter][0] - req[parameter][2] || zone[parameter] > req[parameter][1] + req[parameter][2])) : [];
      return `<article class="zone-card${warnings.length ? " warning" : ""}"><h3>${esc(nm("district", zone.name))}${warnings.length ? "<span title=\"Climate warning\">⚠</span>" : ""}</h3><p>${esc(t("districts", { count: zone.districts }))}</p><div class="zone-values"><span>🌡 ${zone.temperature == null ? "—" : Number(zone.temperature).toFixed(1)}°</span><span>💧 ${zone.humidity == null ? "—" : Number(zone.humidity).toFixed(0)}%</span><span>☂ ${zone.rainfall == null ? "—" : Number(zone.rainfall).toFixed(0)}mm</span></div>${warnings.length ? `<p class="zone-warning">${esc(t("farFrom", { params: warnings.join(", "), crop: state.crop }))}</p>` : ""}</article>`;
    }).join("");
  }
  function applyLanguage() {
    document.documentElement.lang = state.lang;
    $("#language").value = state.lang;
    $$('[data-i18n]').forEach((node) => { node.textContent = t(node.dataset.i18n); });
    renderMode(); renderCompanies(); renderCrops(); renderSummary(); renderPlots(); renderRanking(); renderZones();
    if (state.openPlot != null) renderDrawer();
  }

  /* ------------------------ Data flows ------------------------ */
  async function loadDashboard() {
    if (state.companyId == null || !state.crop) return;
    const version = ++dashboardVersion;
    state.loading = true; renderPlots();
    try {
      const result = await api("dashboard", state.companyId, state.crop);
      if (version !== dashboardVersion) return;
      state.plots = result; state.loading = false;
      renderSummary(); renderPlots(); renderRanking();
    } catch (error) {
      if (version !== dashboardVersion) return;
      state.loading = false; state.plots = [];
      renderSummary(); renderPlots(); renderRanking(); toast(error.message || t("requestFailed"), true);
    }
  }
  async function selectCompany(companyId) {
    state.companyId = companyId; state.crop = null; closeDrawer(); renderCompanies();
    try {
      state.myCrops = await api("companyCrops", companyId);
      state.crop = state.myCrops.includes("rice") ? "rice" : (state.myCrops[0] || "rice");
      renderCrops(); await loadDashboard();
    } catch (error) { toast(error.message || t("requestFailed"), true); }
  }
  async function selectCrop(crop) {
    if (!crop) return;
    state.crop = crop; renderCrops(); renderZones(); await loadDashboard();
    if (state.openPlot != null) await openPlot(state.openPlot);
  }
  async function openPlot(plotId) {
    const version = ++drawerVersion;
    state.openPlot = plotId; state.details = null; state.analysis = null; state.trend = []; state.best = []; state.drawerLoading = true; state.drawerError = "";
    $("#drawer-backdrop").classList.remove("hidden");
    $("#plot-drawer").classList.add("open"); $("#plot-drawer").setAttribute("aria-hidden", "false");
    document.body.style.overflow = "hidden"; renderDrawer();
    const companyId = state.companyId, crop = state.crop;
    const [details, analysis, trend, best] = await Promise.allSettled([
      api("details", companyId, plotId), api("analysis", companyId, plotId, crop), api("trend", companyId, plotId, crop), api("bestCrops", companyId, plotId)
    ]);
    if (version !== drawerVersion || state.openPlot !== plotId) return;
    state.drawerLoading = false;
    if (details.status === "fulfilled") state.details = details.value; else state.drawerError = details.reason.message;
    if (analysis.status === "fulfilled") state.analysis = analysis.value; else state.drawerError = analysis.reason.message || t("noAnalysis");
    if (trend.status === "fulfilled") state.trend = trend.value;
    if (best.status === "fulfilled") state.best = best.value;
    renderDrawer();
  }
  function closeDrawer() {
    ++drawerVersion; state.openPlot = null;
    $("#drawer-backdrop").classList.add("hidden"); $("#plot-drawer").classList.remove("open"); $("#plot-drawer").setAttribute("aria-hidden", "true");
    if ($("#modal-backdrop").classList.contains("hidden")) document.body.style.overflow = "";
  }
  function formalWarnings(result) {
    if (!result) return [];
    const warnings = [];
    window.CropGuardRules.unusualParameters(result.values_used || {}, D.NORMAL_RANGE).forEach((parameter) => {
      warnings.push(t("unusualParam", { param: t(parameter) }));
    });
    return warnings;
  }
  function rangeBar(detail) {
    const span = detail.ideal_max - detail.ideal_min || 1, lo = detail.ideal_min - span * 1.2, hi = detail.ideal_max + span * 1.2;
    const position = (value) => Math.min(100, Math.max(0, (value - lo) / (hi - lo) * 100));
    return `<div class="range-item"><div class="range-item-header"><strong>${esc(t(detail.parameter))}</strong><span><b>${detail.value == null ? "—" : Number(detail.value.toFixed(1))}</b> · ${esc(t("ideal", { min: Number(detail.ideal_min.toFixed(1)), max: Number(detail.ideal_max.toFixed(1)) }))}</span></div><div class="range-track"><span class="ideal-band" style="left:${position(detail.ideal_min)}%;width:${position(detail.ideal_max) - position(detail.ideal_min)}%"></span>${detail.value == null ? "" : `<span class="value-dot ${esc(detail.status)}" style="left:${position(detail.value)}%"></span>`}</div></div>`;
  }
  function trendChart(points) {
    if (!points.length) return "";
    const width = 600, height = 230, left = 38, right = 12, top = 15, bottom = 40;
    const series = [["N", "var(--chart-1)"], ["P", "var(--chart-2)"], ["K", "var(--chart-3)"], ["score", "var(--chart-4)"]];
    const maxValue = Math.max(100, ...points.flatMap((point) => series.map(([key]) => Number(point[key]) || 0)));
    const x = (index) => left + (points.length === 1 ? (width - left - right) / 2 : index * (width - left - right) / (points.length - 1));
    const y = (value) => top + (maxValue - value) * (height - top - bottom) / maxValue;
    const grid = [0, .25, .5, .75, 1].map((fraction) => `<line x1="${left}" y1="${y(maxValue * fraction)}" x2="${width - right}" y2="${y(maxValue * fraction)}" stroke="var(--border)" stroke-dasharray="3 3"/><text x="3" y="${y(maxValue * fraction) + 4}" font-size="10" fill="var(--muted-foreground)">${Math.round(maxValue * fraction)}</text>`).join("");
    const lines = series.map(([key, colour]) => {
      const available = points.map((point, index) => point[key] == null ? null : [x(index), y(Number(point[key]))]).filter(Boolean);
      return `<polyline points="${available.map((pair) => pair.join(",")).join(" ")}" fill="none" stroke="${colour}" stroke-width="2.5" stroke-dasharray="${key === "score" ? "5 3" : "none"}"/>` + available.map(([cx, cy]) => `<circle cx="${cx}" cy="${cy}" r="3" fill="${colour}"/>`).join("");
    }).join("");
    const dates = points.map((point, index) => `<text x="${x(index)}" y="${height - 12}" text-anchor="middle" font-size="9" fill="var(--muted-foreground)">${esc(dateOnly(point.tested_on).slice(5))}</text>`).join("");
    return `<div class="chart-box"><svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(t("soilOverTime"))}">${grid}${lines}${dates}</svg><div class="chart-legend">${series.map(([key, colour]) => `<span><i class="legend-dot" style="background:${colour}"></i>${key}</span>`).join("")}</div></div>`;
  }
  function renderDrawer() {
    const plot = state.details && state.details.plot;
    $("#drawer-title").textContent = plot ? nm("plot", plot.name) : t("loading");
    $("#drawer-subtitle").textContent = plot ? `${nm("district", plot.district)} ${t("district")} · ${t("zoneName", { zone: nm("district", plot.zone_name) })}${plot.area_acres ? ` · ${plot.area_acres} ${t("acres")}` : ""}${plot.notes ? ` · ${esc(nm("note", plot.notes))}` : ""}` : "";
    if (state.drawerLoading) { $("#drawer-content").innerHTML = `<p class="loading-text">◌ ${esc(t("analysing", { crop: nmc(state.crop) }))}</p>`; return; }
    const result = state.analysis;
    const soil = result ? result.details.filter((detail) => detail.kind === "soil") : [];
    const climate = result ? result.details.filter((detail) => detail.kind === "climate") : [];
    const fixes = soil.filter((detail) => detail.status === "amber" && detail.fix_options.length);
    const warnings = formalWarnings(result);
    const latestTest = state.details && state.details.soil_tests[0];
    const manualClimate = latestTest && CLIMATE_PARAMS.some((parameter) => latestTest[parameter] != null);
    let html = "";
    if (state.drawerError) html += `<p class="warning-box">${esc(state.drawerError)}</p>`;
    if (result) html += `<section class="analysis-card ${esc(result.verdict)}"><div class="analysis-top"><div><p>${esc(t("analysisFor", { crop: nm("crop", result.crop || state.crop) }))}</p><h3>${esc(t(result.verdict))}</h3><p>${esc(messageFor(result))}</p></div><div class="analysis-score"><strong>${result.score}</strong><span>${esc(t("score100"))}</span></div></div>${result.tested_on ? `<p class="small" style="margin-top:12px">${esc(t("basedSample", { date: dateOnly(result.tested_on) }))}</p>` : ""}</section>`;
    if (warnings.length) html += `<section class="warning-box"><span>⚠</span><div><h3>${esc(t("unusualTitle"))}</h3><ul>${warnings.map((warning) => `<li>${esc(warning)}</li>`).join("")}</ul></div></section>`;
    if (result) html += `<section class="detail-section"><h3>⚗ ${esc(t("soilVs", { crop: nmc(state.crop) }))}</h3><div class="range-list">${soil.map(rangeBar).join("")}</div></section>`;
    if (fixes.length) html += `<section class="fix-box"><h3>♧ ${esc(t("fixesTitle"))}</h3><p class="form-note">${esc(t("fixesNote"))}</p>${fixes.map((detail) => `<div><p class="small"><strong>${esc(t(detail.value < detail.ideal_min ? "valueLow" : "valueHigh", { param: t(detail.parameter) }))}</strong></p><div class="fix-grid">${detail.fix_options.map((fix) => `<div class="fix-card"><strong>${esc(fix.name)}</strong> <span class="tag">${esc(fix.type)}</span><p>${esc(fix.advice)}</p></div>`).join("")}</div></div>`).join("")}</section>`;
    if (result) html += `<section class="detail-section"><h3>☁ ${esc(t("climateCheck"))}</h3><div class="climate-fit ${esc(result.climate_fit)}">${esc(t({ good: "fitGood", fair: "fitFair", poor: "fitPoor", not_checked: "fitNotChecked" }[result.climate_fit] || "fitNotChecked"))}. ${esc(t("climateAdvisory"))} ${esc(manualClimate ? t("manualClimate") : t("districtDefault"))}</div><div class="range-list">${climate.map(rangeBar).join("")}</div></section>`;
    if (state.mode === "demo") html += `<section class="panel"><strong>ML</strong><p class="muted small" style="margin:6px 0 0">${esc(t("mlUnavailable"))}</p></section>`;
    else if (result && result.ml_top3 && result.ml_top3.length) html += `<section class="panel"><strong>ML</strong><div class="tag-list" style="margin-top:10px">${result.ml_top3.map((item) => `<span class="tag">${esc(nm("crop", item.crop))} · ${pct(item.confidence)}</span>`).join("")}</div></section>`;
    html += `<section class="detail-section"><div class="action-heading"><h3>${esc(t("soilSamples"))}</h3><button class="button outline small" type="button" data-action="add-sample">＋ ${esc(t("addSample"))}</button></div><div class="table-wrap"><table class="drawer-table"><thead><tr><th>${esc(t("date"))}</th><th>N</th><th>P</th><th>K</th><th>pH</th><th>°C</th><th>%</th><th>mm</th><th></th></tr></thead><tbody>${state.details ? state.details.soil_tests.map((test) => `<tr><td>${esc(dateOnly(test.tested_on))}</td><td>${test.n ?? "—"}</td><td>${test.p ?? "—"}</td><td>${test.k ?? "—"}</td><td>${test.ph ?? "—"}</td><td>${test.temperature ?? "—"}</td><td>${test.humidity ?? "—"}</td><td>${test.rainfall ?? "—"}</td><td><button class="button ghost-danger small" type="button" data-action="delete-sample" data-test="${test.id}" title="${esc(t("removeSample"))}" aria-label="${esc(t("removeSample"))}">✕</button></td></tr>`).join("") : ""}</tbody></table></div></section>`;
    if (state.details && state.details.analyses.length) html += `<section class="detail-section"><h3>${esc(t("analysisHistory"))}</h3><div class="table-wrap"><table class="drawer-table"><tbody>${state.details.analyses.slice(0, 8).map((item) => `<tr><td>${esc(nm("crop", item.crop))} · ${esc(t("sample"))} ${esc(dateOnly(item.tested_on))}</td><td>${item.score}</td><td>${badge(item.verdict)}</td></tr>`).join("")}</tbody></table></div></section>`;
    if (state.best.length) html += `<section class="detail-section"><h3>♧ ${esc(t("bestCropsTitle"))}</h3><p class="form-note">${esc(t("bestCropsCopy"))}</p><div class="tag-list" style="margin-top:10px">${state.best.map((item) => `<span class="tag">${esc(nm("crop", item.crop))} · ${item.score}</span>`).join("")}</div></section>`;
    html += `<div class="delete-row"><button class="button ghost-danger small" type="button" data-action="delete-plot">⌫ ${esc(t("removePlot"))}</button></div>`;
    $("#drawer-content").innerHTML = html;
  }

  /* ------------------------ Custom dialogs and forms ------------------------ */
  function openModal(title, body, small = false) {
    lastFocus = document.activeElement;
    $("#modal-title").textContent = title; $("#modal-body").innerHTML = body;
    $("#modal").classList.toggle("small-modal", small); $("#modal-backdrop").classList.remove("hidden");
    document.body.style.overflow = "hidden";
    setTimeout(() => { const target = $("#modal-body input:not([type=checkbox]), #modal-body select, #modal-body button"); if (target) target.focus(); }, 0);
  }
  function closeModal() {
    $("#modal-backdrop").classList.add("hidden");
    if (!$("#plot-drawer").classList.contains("open")) document.body.style.overflow = "";
    if (lastFocus && document.contains(lastFocus)) lastFocus.focus();
  }
  function field(name, label, type = "number", extra = "") {
    return `<div class="field"><label for="field-${name}">${esc(label)}</label><input id="field-${name}" name="${name}" type="${type}" ${extra}><p class="field-hint">${esc(t(`hint${name}`))}</p></div>`;
  }
  function soilFields() { return `<div class="form-row four">${field("N", "N (kg/ha)", "number", 'step="any" min="0"')}${field("P", "P (kg/ha)", "number", 'step="any" min="0"')}${field("K", "K (kg/ha)", "number", 'step="any" min="0"')}${field("ph", "pH", "number", 'step="any" min="0" max="14"')}</div>`; }
  function climateFields() {
    return `<div><label class="checkbox-row"><input type="checkbox" name="useDefaultClimate" checked><span><strong>${esc(t("useDefaultClimate"))}</strong><small>${esc(t("useDefaultHelp"))}</small></span></label><div class="climate-fields hidden" style="margin-top:12px"><p class="form-section-title">${esc(t("enterClimate"))}</p><div class="form-row" style="grid-template-columns:repeat(3,minmax(0,1fr));margin-top:10px">${field("temperature", t("temperature"), "number", 'step="any" min="-5" max="55" disabled')}${field("humidity", t("humidity"), "number", 'step="any" min="0" max="100" disabled')}${field("rainfall", t("rainfall"), "number", 'step="any" min="0" disabled')}</div></div></div>`;
  }
  function openAddPlot() {
    const groups = [...new Set(state.locations.map((location) => location.zone))].map((zone) => `<optgroup label="${esc(t("zoneName", { zone: nm("district", zone) }))}">${state.locations.filter((location) => location.zone === zone).map((location) => `<option value="${esc(location.district)}">${esc(nm("district", location.district))}</option>`).join("")}</optgroup>`).join("");
    openModal(t("addCandidate"), `<form id="plot-form" class="form-grid"><div class="field"><label for="plot-name">${esc(t("landName"))}</label><input id="plot-name" name="name" required placeholder="${esc(t("landPlaceholder"))}"></div><div class="form-row"><div class="field"><label for="plot-district">${esc(t("district"))}</label><select id="plot-district" name="district" required><option value="">—</option>${groups}</select></div><div class="field"><label for="plot-acres">${esc(t("area"))}</label><input id="plot-acres" name="acres" type="number" min="0" step="any"></div></div><div class="field"><label for="plot-notes">${esc(t("notes"))}</label><input id="plot-notes" name="notes" placeholder="${esc(t("notesPlaceholder"))}"></div><p class="form-section-title"><strong>${esc(t("soilOptional"))}</strong></p>${soilFields()}${climateFields()}<div class="modal-actions"><button class="button outline" type="button" data-action="close-modal">${esc(t("cancel"))}</button><button class="button primary" type="submit">${esc(t("saveLand"))}</button></div></form>`);
  }
  function openAddSample() {
    const today = new Date().toISOString().slice(0, 10);
    openModal(t("newSample"), `<form id="sample-form" class="form-grid">${soilFields()}<p class="form-note">${esc(t("leaveEmpty"))}</p>${climateFields()}<div class="field"><label for="sample-date">${esc(t("testedOn"))}</label><input id="sample-date" name="tested_on" type="date" value="${today}" required></div><div class="modal-actions"><button class="button outline" type="button" data-action="close-modal">${esc(t("cancel"))}</button><button class="button primary" type="submit">${esc(t("saveSample"))}</button></div></form>`);
  }
  function openSettings() {
    openModal(t("settingsTitle"), `<p class="confirm-copy">${esc(t(state.mode === "live" ? "connectedText" : "disconnectedText"))}</p><form id="settings-form" class="form-grid" style="margin-top:16px"><div class="field"><label for="backend-url">${esc(t("backendAddress"))}</label><input id="backend-url" name="url" type="url" value="${esc(getApiUrl())}" required></div><div class="modal-actions"><button class="button outline" type="button" data-action="close-modal">${esc(t("cancel"))}</button><button class="button primary" type="submit">${esc(t("connect"))}</button></div></form>`, true);
  }
  function openDelete() {
    openModal(t("deleteTitle"), `<p class="confirm-copy">${esc(t("deleteCopy"))}</p><form id="delete-form"><div class="modal-actions"><button class="button outline" type="button" data-action="close-modal">${esc(t("cancel"))}</button><button class="button danger" type="submit">${esc(t("delete"))}</button></div></form>`, true);
  }
  function numberValue(form, name) { const value = form.elements[name].value.trim(); return value === "" ? null : Number(value); }
  function soilPayload(form) {
    const defaults = form.elements.useDefaultClimate.checked;
    const climate = window.CropGuardRules.climatePayload({ temperature: numberValue(form, "temperature"), humidity: numberValue(form, "humidity"), rainfall: numberValue(form, "rainfall") }, defaults);
    return { N: numberValue(form, "N"), P: numberValue(form, "P"), K: numberValue(form, "K"), ph: numberValue(form, "ph"), tested_on: form.elements.tested_on ? form.elements.tested_on.value : new Date().toISOString().slice(0, 10), ...climate };
  }
  function setBusy(form, busy) { $$('button[type="submit"]', form).forEach((button) => { button.disabled = busy; }); }

  /* ------------------------ Events ------------------------ */
  document.addEventListener("click", async (event) => {
    const cropButton = event.target.closest("[data-crop]");
    if (cropButton) { await selectCrop(cropButton.dataset.crop); return; }
    const target = event.target.closest("[data-action]");
    if (!target) return;
    const action = target.dataset.action;
    if (action === "settings") openSettings();
    else if (action === "add-plot") openAddPlot();
    else if (action === "add-sample") openAddSample();
    else if (action === "open-plot") await openPlot(Number(target.dataset.plot));
    else if (action === "close-drawer") closeDrawer();
    else if (action === "close-modal") closeModal();
    else if (action === "delete-plot") openDelete();
    else if (action === "delete-sample") {
      if (!confirm(t("removeSampleConfirm"))) return;
      try { await api("deleteSoilTest", state.companyId, Number(target.dataset.test)); toast(t("sampleRemoved")); await loadDashboard(); await openPlot(state.openPlot); }
      catch (error) { toast(error.message || t("requestFailed"), true); }
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") { if (!$("#modal-backdrop").classList.contains("hidden")) closeModal(); else if (state.openPlot != null) closeDrawer(); }
    const row = event.target.closest && event.target.closest("tr[data-plot]");
    if (row && (event.key === "Enter" || event.key === " ")) { event.preventDefault(); openPlot(Number(row.dataset.plot)); }
  });
  document.addEventListener("change", (event) => {
    if (event.target.name === "useDefaultClimate") {
      const fields = event.target.closest("form").querySelector(".climate-fields");
      fields.classList.toggle("hidden", event.target.checked);
      $$('input', fields).forEach((input) => { input.disabled = event.target.checked; });
    }
  });
  document.addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.target;
    if (form.id === "settings-form") { localStorage.setItem(API_KEY, form.elements.url.value.replace(/\/$/, "")); location.reload(); return; }
    setBusy(form, true);
    try {
      if (form.id === "plot-form") {
        const name = form.elements.name.value.trim(), district = form.elements.district.value;
        if (!name || !district) throw new Error(t("required"));
        const created = await api("createPlot", state.companyId, { name, district, area_acres: numberValue(form, "acres"), notes: form.elements.notes.value.trim() || null });
        const sample = soilPayload(form);
        if (["N", "P", "K", "ph", "temperature", "humidity", "rainfall"].some((key) => sample[key] != null)) await api("addSoilTest", state.companyId, created.id, sample);
        closeModal(); toast(t("landAdded")); await loadDashboard(); await openPlot(created.id);
      } else if (form.id === "sample-form") {
        await api("addSoilTest", state.companyId, state.openPlot, soilPayload(form));
        closeModal(); toast(t("sampleAdded")); await loadDashboard(); await openPlot(state.openPlot);
      } else if (form.id === "delete-form") {
        await api("deletePlot", state.companyId, state.openPlot);
        closeModal(); closeDrawer(); toast(t("plotRemoved")); await loadDashboard();
      }
    } catch (error) { toast(error.message || t("requestFailed"), true); setBusy(form, false); }
  });
  $("#language").addEventListener("change", (event) => { state.lang = event.target.value; localStorage.setItem(LANG_KEY, state.lang); closeModal(); applyLanguage(); });
  $("#company").addEventListener("change", (event) => selectCompany(Number(event.target.value)));
  $("#other-crop").addEventListener("change", (event) => selectCrop(event.target.value));
$("#crop-select").addEventListener("change", (event) => selectCrop(event.target.value));

  // ---------- pages: each tab is its own page (#/lands, #/ranking, #/climate, #/guide)
const VIEWS = ["lands", "ranking", "climate", "guide"];
function route() {
  const wanted = location.hash.replace(/^#\/?/, "");
  const view = VIEWS.includes(wanted) ? wanted : "lands";
  $$("[data-view]").forEach((node) => {
    const on = node.dataset.view === view;
    node.classList.toggle("view-hidden", !on);
    if (on) { node.classList.remove("view-in"); void node.offsetWidth; node.classList.add("view-in"); }
  });
  $$(".main-nav a").forEach((link) => link.classList.toggle("active", link.getAttribute("href") === "#/" + view));
  window.scrollTo({ top: 0, behavior: "smooth" });
}
window.addEventListener("hashchange", route);

async function init() {
  route();
    applyLanguage();
    state.mode = await detectMode(); renderMode();
    try {
      [state.companies, state.locations, state.zones] = await Promise.all([api("companies"), api("locations"), api("zones")]);
      renderZones();
      if (state.companies.length) await selectCompany(state.companies[0].id);
      else { state.loading = false; renderPlots(); }
    } catch (error) { state.loading = false; renderPlots(); toast(error.message || t("requestFailed"), true); }
  }
  init();
})();
