# CropGuard — plain HTML, CSS and JavaScript

This frontend contains no React, TypeScript, packages, package manager or build step. Your existing CropGuard FastAPI + MySQL backend provides the live ML analysis.

## Open in demo mode

Open `index.html` in a modern browser. If the backend is unavailable, the website clearly displays **“Demo mode — no ML model is running.”** Demo changes are temporary and disappear when the page reloads.

## Connect your existing backend

1. Start your original CropGuard FastAPI backend, normally at `http://127.0.0.1:8000`.
2. Open `index.html` through a local static server for the most consistent browser behaviour:

   ```bash
   python -m http.server 8080
   ```

   Then visit `http://localhost:8080`.
3. Select the connection pill at the top, enter your backend address and choose **Connect**.

The existing endpoints, query parameters and response fields are unchanged. Soil-test POST requests retain `N`, `P`, `K`, `ph` and `tested_on`; optional `temperature`, `humidity` and `rainfall` overrides use the fields already supported by your backend. District defaults are sent as `null` overrides.

## Features

- English, Telugu and Hindi interface selector
- Company and raw-material crop selection
- Suitability summary, candidate-land cards and ranking
- Full land analysis with soil ranges and fertiliser guidance
- Optional temperature, humidity and rainfall entry with district defaults
- Formal unusual-value wording without model-training details in warnings
- Multiple dated samples, history and an SVG soil trend
- Climate-zone guidance and model-evaluation insights
- Custom accessible add, settings and delete dialogs; no browser `alert`, `confirm` or `prompt`
- Normal-range hints under every soil and climate input
- Built-in “How to use CropGuard” guide

## Files

- `index.html` — semantic page structure
- `styles.css` — complete responsive design
- `app.js` — API connection, demo store, rendering and interactions
- `rules.js` — optional-climate and unusual-value rules
- `data.js` — crop requirements and reported model-evaluation data
- `translations.js` — English, Telugu and Hindi text
