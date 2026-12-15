# Phase 8R.4.1 — Final Polish and Pre-Checkpoint Remediation Handover Report

---

### A. Phase Identification

- **Phase / Sub-Phase Identifier:** `Phase 8R.4.1`
- **Title:** Final Polish and Pre-Checkpoint Remediation
- **Completion Date:** `2026-12-15`
- **Status:** `ACCEPTED WITH LIMITATIONS` *(all independent-review defects remediated and regression-tested; live Chromium browser test unavailable because Playwright is not installed in the zero-dependency workspace)*
- **Relationship to Larger Project:** Resolves the two Medium-priority and three Low-priority findings from the Phase `8R.4` independent review ahead of Git checkpoint approval and Phase `9` unlock.

---

### B. Objective and Motivation

Phase `8R.4` received an independent verdict of `ACCEPT WITH LIMITATIONS` with specific actionable defects that needed fixing without expanding scope:
1. **Medium — Decision Funnel & Runtime Scope Mismatch:** `get_decision()` executes strictly on `m_market_only`, which could mislead users selecting `m_financial_specialist` or `m_combined` in `PredictionResearchTab.jsx`; non-pilot 305-cohort tickers like `MSFT` had archived Phase `8R.2` rows at `/phase8_predictions` while returning opaque unavailability on `POST /api/models/predict`.
2. **Medium — Empty-Phase-8 Ticker Date Initialization Race:** Direct navigation to a ticker without Phase `8R.2` rows (e.g. `BLK`) before `/api/companies/{ticker}/market` finished loading caused `marketLatestDate` to be empty during initial resolution and stay empty afterward.
3. **Low — Outdated UI Copy:** `OverviewTab.jsx` displayed legacy `15 financial ratios (Phase 8: 305-Co Evaluated, p=0.3468)` and `PredictionResearchTab.jsx` badged `2022–2023` benchmark rows as `Holdout (2022-23)` instead of `Reused Benchmark (2022-23)`.
4. **Low — Feature Formula Descriptions, Missing Diagnostic Cards & Freshness Rendering:** `ModelLabTab.jsx` needed exact formula wording from `src/features/financial_reports.py`; `PredictionResearchTab.jsx` omitted diagnostic cards for `fin_ocf_to_net_income` and `fin_earnings_yield` and did not render structured `data_freshness` fields (`market_latest_date`, `sec_latest_acceptance_timestamp`) directly in Section A.
5. **Low — Calendar & SEC Midnight-UTC Safeguards:** `US_MARKET_HOLIDAYS` missed `2025-01-09` (Jimmy Carter National Day of Mourning), and `_get_sec_facts_summary()` lacked a conservative date-only midnight-UTC quarantine guard.
6. **Artifact Contract — `16`-vs-`17` Manifest Reconciliation:** `phase8r2_dataset_manifest.json` records `16` financial ratio columns plus `filing_age_summary`, whereas `phase8r2_experiment_results.json` evaluates `17` model inputs (`16` ratios + `fin_filing_age_days`).

---

### C. Scope and Approach

- Narrow, surgical remediation within existing UI/API/calendar/test files only.
- **Explicit Exclusions:** Zero model retraining, zero dataset regeneration, zero metric/ranking modifications, zero Phase `9` news/NLP implementation, zero expansion of live/prototype runtime inference beyond the 4-ticker catalog (`AAPL`, `JPM`, `GOOG`, `TSLA`), zero dependency installs, and zero Git commits/pushes.

---

### D. Detailed Implementation — Defects, Root Causes & Solutions

#### 1. Model Selection & Decision Funnel Mismatch + MSFT Scope Transparency
- **Root Cause:** `get_decision()` always evaluates `m_market_only`, and `PredictionResearchTab.jsx` displayed Section C (`Phase 5G Decision & Risk Funnel`) alongside `m_financial_specialist`/`m_combined` without distinguishing policy model scope. Meanwhile `predict_experimental()` Stage 1 rejected non-pilot tickers (`MSFT`) without surfacing that their verified Phase `8R.2` archives exist on `/api/research/companies/{ticker}/phase8_predictions`.
- **Solution:**
  - Added `describeDecisionFunnelAlignment(runtimeModelId)` in `frontend/src/researchHelpers.js` and wired `#decision-funnel-title` + `#decision-funnel-model-mismatch-note` in `frontend/src/components/PredictionResearchTab.jsx`: when `runtimeModelId !== 'm_market_only'`, Section C explicitly titles itself **`Phase 5G Market-Only Prototype Policy (Independent of Selected Model)`** and warns that the selected financial/combined model serves archived Phase `8R.2` historical forecasts with no live estimator or decision funnel.
  - Updated `predict_experimental()` Stage 1 in `src/api/service.py` so tickers outside the 4-company catalog retain strict `status="unavailable"` (preserving backward compatibility with `"not in the verified experimental catalog"`), while explicitly appending `/api/research/companies/{ticker}/phase8_predictions` archive availability when `ticker` exists in `phase8r2_predictions_*`, and displaying both Phase `5K` and Phase `8R.2` archive availability in `PredictionResearchTab.jsx`.

#### 2. Empty-Phase-8 Ticker Date Initialization Race
- **Root Cause:** `initializeTickerDates` depended only on `[selectedTicker]` and snapshotted `marketLatestDate` before `/api/companies/{ticker}/market` resolved.
- **Solution:**
  - Replaced mutable string `asOfDate` with `{ ticker, date, hasEdited }` (`userDateState`) plus pure render-time derivation `computeEffectiveDecisionDate({ userDateState, dateState, selectedTicker, marketLatestDate })` in `frontend/src/researchHelpers.js`.
  - When a ticker has `0` Phase `8R.2` rows, `effectiveDate` automatically resolves to `marketLatestDate` as soon as `marketData` arrives without extra API requests or `oxlint` `set-state-in-effect` warnings, while strictly preserving manual user edits and retaining `AbortController` race cancellation across ticker switches.

#### 3. Obsolete UI Copy & Benchmark Labeling
- **Solution:**
  - Updated `frontend/src/components/OverviewTab.jsx` (`Layer 2`) to: `Point-in-time SEC acceptances, restatement isolation, 17 Phase 8R.2 XBRL diagnostics (16 accounting ratios + dynamic PIT filing age; 305-Co evaluated, benchmark ΔIC = -0.0052, p = 0.2105)`.
  - Updated `frontend/src/components/PredictionResearchTab.jsx` split badge from `Holdout (2022-23)` to `Reused Benchmark (2022-23)`.

#### 4. Feature Descriptions, Missing Diagnostic Cards & Structured Freshness Display
- **Root Cause & Verification against `src/features/financial_reports.py`:** `fin_earnings_yield` multiplies diluted EPS by `365.25 / duration` and divides by close price (`[-0.5, 0.5]` clip), and `fin_filing_age_days` measures elapsed days from `latest_accept_ts` to `cutoff_utc` (`get_session_close_utc`), not filing date.
- **Solution:**
  - Updated `PHASE8R2_FEATURE_DESCRIPTIONS` in `frontend/src/components/ModelLabTab.jsx`.
  - Added `OCF / Net Income` (`fin_ocf_to_net_income`) and `Earnings Yield (Ann. EPS)` (`fin_earnings_yield`) cards in `PredictionResearchTab.jsx` Section C so all `16` ratio cards + `Filing Age` badge = all `17` Phase `8R.2` features display.
  - Added `#runtime-freshness-grid` in `PredictionResearchTab.jsx` Section A rendering `market_latest_date`, `sec_latest_acceptance_timestamp`, `filing_age_days`, and `missing_financial_features` strictly from API `data_freshness` without fabricating unavailable values.

#### 5. Calendar `2025-01-09` Closure & SEC Midnight-UTC Guard
- **Solution:**
  - Added `"2025-01-09"` (National Day of Mourning for President Jimmy Carter) to `US_MARKET_HOLIDAYS` in `src/data/market/validator.py`.
  - Updated `_get_sec_facts_summary()` in `src/api/service.py` so date-only midnight-UTC timestamps (`00:00:00Z`) are quarantined when `filed_date >= exchange_session_date` (entering only on `T+1`), while timestamped intraday records continue comparing `acceptance_timestamp <= session_close_utc_ts`. Exposes `midnight_utc_quarantined_count` without altering stored historical SEC facts (`0` midnight rows exist in `phase8_financial_facts.parquet`).

#### 6. Manifest Reconciliation (`16` vs `17` Features)
- **Findings (`scripts/build_phase8_dataset.py` vs `scripts/evaluate_phase8.py`):** The `16`-vs-`17` count difference is **intentional** across the two artifacts: `phase8r2_dataset_manifest.json` lists the `16` accounting ratio/valuation features in `financial_features` and reports `fin_filing_age_days` separately under `filing_age_summary`, whereas `phase8r2_experiment_results.json` feeds all `17` features (`16` ratios + `fin_filing_age_days`) into `M_FIN` and `M_COMB`.
- **Solution:** Preserved `phase8r2_dataset_manifest.json` untouched on disk and added an in-memory `financial_feature_reconciliation` block in `_ensure_phase8_initialized()` plus explicit note in `get_phase8_research_summary().governance_notes` and `ModelLabTab.jsx` (`#manifest-reconciliation-note`).

---

### E. Files Changed

- **Modified:**
  - `project/src/data/market/validator.py` (`2025-01-09` holiday added)
  - `project/src/api/service.py` (MSFT/non-pilot scope message, `financial_feature_reconciliation`, midnight-UTC guard)
  - `project/frontend/src/researchHelpers.js` (`computeEffectiveDecisionDate`, `describeDecisionFunnelAlignment`)
  - `project/frontend/src/components/OverviewTab.jsx` (17-feature Phase `8R.2` Layer 2 summary)
  - `project/frontend/src/components/ModelLabTab.jsx` (accurate EPS/filing-age descriptions + manifest reconciliation caption)
  - `project/frontend/src/components/PredictionResearchTab.jsx` (race-free date derivation, Market-Only policy mismatch framing, `Reused Benchmark (2022-23)`, 17 PIT diagnostic cards, `#runtime-freshness-grid`)
  - `project/tests/test_phase8r4_ui_api_remediation.py` (added `2025-01-09`, midnight-UTC guard, 16+1 manifest & `MSFT` scope tests)
  - `project/frontend/src/researchHelpers.test.js` (added empty-Phase-8 async date resolution & funnel mismatch tests)
  - `project/docs/phase_reports/PHASE_REPORT_INDEX.md`
  - `project/docs/PROJECT_ROADMAP_AND_FINDINGS.md`
- **Created:**
  - `project/docs/phase_reports/PHASE_8R4_1_FINAL_POLISH_HANDOFF.md`

---

### F. Validation, Test Counts & Browser Limitations

- **Backend Regression Suite (`105 passed, 0 failed`, `1` httpx deprecation warning, `26.03s`):** Executed after the final backend edit across `tests/test_phase8r_acceptance.py`, `tests/test_phase8r2_remediation.py`, `tests/test_phase8r4_ui_api_remediation.py`, `tests/test_phase8i_integration.py`, `tests/test_runtime_inference_trace.py`, `tests/test_api.py`, `tests/test_features_calendar.py`, `tests/test_phase5l_screener_api.py`, and `tests/test_phase6_prediction_research.py`.
- **Frontend Unit Tests, Linter & Build (Verified After Final Frontend Edit):**
  - `npm test` (`node --test src/**/*.test.js`): **`21 passed, 0 failed`** (`13` navigation + `8` research/date/funnel helper tests).
  - `npm run lint` (`oxlint`): **`0` errors** (`6` pre-existing `set-state-in-effect`/`exhaustive-deps` warnings confined to untouched `App.jsx` and `CompanyExplorerTab.jsx`; `0` warnings in all Phase `8R.4`/`8R.4.1` edited files).
  - `npm run build` (`vite build`): Succeeded cleanly in `1.73s`.
- **Browser Test Limitation:** Playwright is **not installed** in either the Python (`find_spec('playwright') == False`) or Node (`npx --no-install playwright --version` exit code `1`) environment. In accordance with zero-unnecessary-dependency rules, Playwright was not installed; live Chromium DOM rendering, interactive `<select>` switching, and real-browser navigation to `BLK` remain **untested in a live browser** and are covered instead through Node ESM unit tests (`researchHelpers.test.js`), FastAPI `TestClient` integration tests, and clean `vite build`.

---

### G. Protected Archive & Git Status

- **Protected `project/data.zip` SHA-256:** `099ae000f5de877c70958f2dfea7011374c25fa86ac3bbc585b84634b4fa44c2` *(verified unchanged)*.
- **Git Branch & Status:** `master...origin/master` (HEAD `5707aafa6e72d96ad965f981f6bed7561635ad02`); zero Git commits, staging, resets, or pushes performed. Zero `.env` secrets accessed or exposed.

---

### H. Final Recommendation

- **Recommendation:** **ACCEPT WITH LIMITATIONS** *(All Phase `8R.4.1` code, data-contract, calendar, SEC timestamp, UI, and unit/API regression items are remediated and verified; only an optional manual browser smoke check in Chromium remains unexecuted).*
