# Phase 8R.4 — Research UI / API Cleanup and Integration Remediation Handover Report

---

### A. Phase Identification

- **Phase / Sub-Phase Identifier:** `Phase 8R.4`
- **Title:** Research UI / API Cleanup and Integration Remediation
- **Completion Date:** `2026-12-15`
- **Status:** `ACCEPTED WITH LIMITATIONS` *(all UI, API, calendar, and research-artifact integration fixes implemented and tested; zero live news ingestion or production model promotion claimed; historical Component 2 archive & diagnostic scope retained)*
- **Relationship to Larger Project:** Completes the engineering & integration cleanup of Component 2 (*Financial Reports Intelligence*) following Phase `8R.2` (XBRL duration/debt/PIT remediation) and Phases `8R.3A.1–8R.3A.3` (multi-horizon, GRU, and QoQ/YoY investigations closed under Option C). Unlocks **Phase 9 (Financial News Intelligence)** once independently reviewed.

---

### B. Objective and Motivation

Phase `8R.4` resolved the integration defects documented in `docs/COMPREHENSIVE_PROJECT_AUDIT.md` and `docs/PROJECT_ROADMAP_AND_FINDINGS.md` across the FastAPI backend and React research dashboard:

1. **Legacy Phase 8 Dataset Pointer Defect (`src/api/service.py`):** `_ensure_phase8_initialized()` still read pre-remediation `phase8_experiment_results.json`, `phase8_predictions_development.parquet`, and `phase8_predictions_final_holdout.parquet`, exposed only `15` legacy financial features (omitting `fin_liabilities_to_assets` and `fin_liabilities_to_equity`), and hardcoded `"phase8_financial_predictions.parquet"` (nonexistent), `"Ridge (alpha=1000.0, sector-neutral)"`, and legacy `p = 0.3468` / `p = 0.8893` strings.
2. **Hardcoded `21:00:00Z` UTC Cutoff Defect (`src/api/service.py`):** SEC filing PIT queries (`_get_sec_facts_summary`) and runtime decision cutoffs (`predict_experimental`) hardcoded `21:00:00Z`, leaking up to 1 hour of after-hours filings during Daylight Saving Time (`16:00 EDT = 20:00Z`) and up to 4 hours on early-close sessions (`13:00 ET = 17:00Z EDT` / `18:00Z EST`).
3. **Zero-Observation Default Date Bug (`frontend/src/components/PredictionResearchTab.jsx`):** `asOfDate` initialized from `marketData.series[last].trading_date` (`2023-12-28`), whereas Phase 8 / 8R.2 forward-return predictions terminate on `2023-12-20`, causing `GOOG` (and all other tickers) to render `0` prediction rows alongside PIT SEC diagnostics on load.
4. **Hardcoded ModelLab UI & Missing Phase 5K Metadata (`frontend/src/components/ModelLabTab.jsx`):** `phase8Data` was fetched into unused state while rendering hardcoded legacy Phase 8 metrics, `15`-feature lists, and empty Phase 5K candidate role/category tags, with no visibility into Phases `8R.2` or `8R.3A.1–8R.3A.3` (including evaluated-but-unselected `GRU` models).
5. **Runtime Inference Trace Gaps:** `PredictionResponse` lacked explicit top-level `model_version`, `prediction_timestamp`, exchange-calendar timezone/early-close details, freshness/staleness warnings, and explicit 3-component statuses (`Market`, `Financial Reports`, `Financial News`).

---

### C. Scope and Approach

- **In Scope:**
  - Read-only API alignment to `phase8r2_*` and `phase8r3a*` artifacts (`17` financial / `32` combined features, manifest, dynamic verdict/economic friction metrics, multi-horizon/GRU/engineered summaries).
  - Phase 5K candidate metadata enrichment in `/api/models/research/phase5k`.
  - DST-, holiday-, and early-close-aware exchange calendar cutoff resolution via `src/features/calendar.py` (`MarketCalendar`) using Python's built-in `zoneinfo.ZoneInfo("America/New_York")`.
  - Frontend date resolution (`researchHelpers.js`, `PredictionResearchTab.jsx`), data-driven `ModelLabTab.jsx`, runtime trace provenance cards, and unit/integration test suites.
- **Explicit Exclusions:**
  - Zero Phase 9 / Financial News ingestion or NLP feature engineering.
  - Zero retraining of predictive models, zero regeneration of `.parquet` datasets or checkpoints, zero paid dependencies, zero Git commits or pushes.
  - Zero promotion of `GRU`, `ElasticNet`, `HistGBR`, `RandomForest`, or `Ridge` models to production status.

---

### D. Detailed Implementation

#### 1. Part B — Backend Dataset, Schema & Feature Mapping (`src/api/schemas.py`, `src/api/service.py`)

- Updated `PHASE8_FINANCIAL_FEATURES` in `src/api/service.py` from `15` to the verified **17** Phase 8R.2 features (`fin_gross_margin`, `fin_operating_margin`, `fin_net_margin`, `fin_roa`, `fin_roe`, `fin_debt_to_assets`, `fin_debt_to_equity`, `fin_liabilities_to_assets`, `fin_liabilities_to_equity`, `fin_current_ratio`, `fin_cash_to_assets`, `fin_ocf_to_assets`, `fin_fcf_to_assets`, `fin_ocf_to_net_income`, `fin_accruals`, `fin_earnings_yield`, `fin_filing_age_days`).
- Updated `_ensure_phase8_initialized()` to read strictly from:
  - `data/processed/research/phase8/phase8r2_experiment_results.json`
  - `data/processed/research/phase8/phase8r2_dataset_manifest.json`
  - `data/processed/research/phase8/phase8r2_predictions_development.parquet`
  - `data/processed/research/phase8/phase8r2_predictions_final_holdout.parquet`
  - Missing or malformed files record concise diagnostics in `_phase8_artifact_errors` and surface `status="unavailable"` cleanly without silent fallback to stale `phase8_*` files or filesystem secret leakage.
- Added `_load_phase8r3_extensions()` to populate read-only `research_extensions` on `Phase8ModelResearchResponse` from `phase8r3a1_experiment_results.json`, `phase8r3a2_experiment_results.json` (explicitly marking `GRU` candidates `Evaluated — Not Selected` and `production_approved_models = []`), and `phase8r3a3_experiment_results.json` (`Option C` closure).
- Dynamically assembled `economic_friction_results` from `holdout_results[model]["economic_sim"]` and computed dynamic verdict/limitation prose from `phase8r2_experiment_results.json`.
- Extended `CompanyPhase8PredictionsResponse` (`financial_feature_names`, `available_dates`, `source_artifacts`, updated Phase 8R.2 default disclaimer), computing `available_dates` across all rows for a ticker **before** filtering by `as_of_date`.
- Fixed `get_phase5k_model_improvement_research()` to use `DATA_DIR / "research" / "phase5k"` and attach `PHASE5K_CANDIDATE_METADATA` (`hypothesis_name`, `category`, `model_role`, `modality`, `horizon`, `evaluation_window`, `approval_status`, `is_production_approved=False`, `limitations`) across all 8 Phase 5K candidates.

#### 2. Part C — Exchange Calendar & Timezone Correction (`src/features/calendar.py`, `src/api/service.py`)

- Added `MarketCalendar.get_previous_trading_session(date_str)` and `MarketCalendar.resolve_session_cutoff(calendar_date)` in `src/features/calendar.py` using `ZoneInfo("America/New_York")`, `US_MARKET_HOLIDAYS`, and `US_MARKET_EARLY_CLOSES`:
  - **EST vs EDT:** Converts `16:00:00 America/New_York` (`21:00:00Z` in EST vs `20:00:00Z` in EDT).
  - **Early Closes (`13:00 ET`):** Converts `13:00:00 America/New_York` (`17:00:00Z` in EDT, `18:00:00Z` in EST; e.g., `2023-07-03` and `2023-11-24`).
  - **Weekends & Market Holidays:** Walks **strictly backward** to the most recent completed active trading session (`exchange_session_date`), preventing any future-session lookahead leakage.
  - **Bar Availability Contract:** Explicitly sets `market_bar_availability_status = "settled_historical_eod_post_close"` and notes that daily EOD OHLCV bars settle post-close (no live intraday feed).
- Replaced hardcoded `21:00:00Z` cutoffs in `_get_sec_facts_summary()` and `predict_experimental()` (Stages 2–3 and response `as_of_timestamp`) with `_resolve_decision_calendar(date_str)`, including input date syntax validation at the start of Stage 1.

#### 3. Part D & Part F — `PredictionResearchTab.jsx` & Pure Helpers (`frontend/src/researchHelpers.js`)

- Extracted pure deterministic helpers in `frontend/src/researchHelpers.js`:
  - `resolveValidDecisionDate({ requestedDate, availableDates, latestDate, marketLatestDate })`
  - `normalizePhase5kCandidates(phase5kData)`
  - `buildMultiPhaseCandidateRegistry(phase8Data)`
  - `extractRuntimeTraceSummary(prediction)`
- Updated `PredictionResearchTab.jsx`:
  - On `selectedTicker` change, fetches `/api/research/companies/${selectedTicker}/phase8_predictions?limit=100` first to obtain the ticker's actual `available_dates` and `latest_date` (`2023-12-20`), resolves a valid default `asOfDate` dynamically via `resolveValidDecisionDate` (never hardcoding `2023-12-28` or `2023-12-20`), and populates both Phase 8 diagnostics (`17` features including `LT Debt` vs `Total Liabilities`) and runtime requests cleanly with `AbortController` race guards.
  - Adds valid-date bounds chip (`#decision-date-bounds-note`), datalist suggestions, out-of-range visual warning + `"Latest (...)"` recovery button (`#btn-use-latest-valid-date`), and empty-state recovery UI (`#phase8-empty-state`).
  - Displays `model_version` (`#prediction-model-version`), `prediction_timestamp` (`#prediction-execution-timestamp`), `calendar_context` (`#prediction-calendar-context`), freshness/warnings box (`#runtime-warnings-box`), and the 3-component panel (`#three-component-status-grid`) showing Market Intelligence, Financial Reports Intelligence, and Financial News Intelligence (`unavailable`, `utilized: false`).

#### 4. Part E — Data-Driven `ModelLabTab.jsx`

- Replaced unused `phase8Data` state and hardcoded legacy Phase 8 tables/banners/feature lists with data-driven views powered by `phase5kData`, `phase8Data`, `normalizePhase5kCandidates`, and `buildMultiPhaseCandidateRegistry`:
  - **Phase 5K View:** Displays all 8 candidates (`zero_baseline`, `median_baseline`, `ridge_regression`, `elastic_net`, `hist_gradient_boosting`, `ridge_cs_demeaned`, `ridge_cs_scaled`, `ridge_sector_neutral`) with governance role, modality, horizon, IC, HAC p-value, simulation return, and explicit non-approval notice.
  - **Phase 8R.2 / 8R.3 View:** Dynamically renders `phase8Data.verdict`, `2022–2023 Reused Benchmark` table, economic friction scenarios (`gross_sharpe` and `10/20/30 bps` net Sharpes), `17` remediated XBRL feature definitions, and the multi-phase registry spanning `Phase 8R.2`, `Phase 8R.3A.1` (`5d`/`21d`/`63d`), and `Phase 8R.3A.2` (`GRU` models explicitly tagged `Evaluated — Not Selected`), plus `Phase 8R.3A.3` Option C closure banner.

---

### E. Data and Methodology

No underlying raw or processed datasets, model weights, targets, or walk-forward splits were regenerated or altered. All API outputs strictly preserve:
- `data/processed/research/phase8/phase8_point_in_time_dataset.parquet` (`327,103` rows × `106` columns; `305` tickers; `2019-01-02` to `2023-12-28`; `305,924` matched evaluation rows)
- `data/processed/research/phase8/phase8r2_predictions_development.parquet` (`116,439` rows; `2020-01-08` to `2021-12-31`; `287` tickers)
- `data/processed/research/phase8/phase8r2_predictions_final_holdout.parquet` (`112,529` rows; `2022-01-10` to `2023-12-20`; `232` tickers; labeled `reused_2022_2023_benchmark`)
- `data/processed/sec/phase8/phase8_financial_facts.parquet` (`526,209` SEC XBRL facts)
- `data/processed/research/phase5k/phase5k_model_experiment_results.json` (`10,559` OOS rows across `60` companies, `8` candidates)

---

### F. Experiments and Results *(Observed Served Research Values — No Retraining Performed)*

Verified API outputs after remediation match stored research artifacts verbatim:
- **Phase 8R.2 Reused 2022–2023 Benchmark (`/api/models/research/phase8`):**
  - `m_market_only` (`15` market features): `mean_daily_ic = +0.01356`, `HAC p = 0.1138`, `gross_sharpe = 0.974`, `net_sharpe @ 10–30 bps = -0.79 to -4.32`.
  - `m_financial_specialist` (`17` financial features): `mean_daily_ic = +0.00011`, `HAC p = 0.9881`, `gross_sharpe = 0.358`, `net_sharpe @ 10–30 bps = -2.63 to -8.59`.
  - `m_combined` (`32` features): `mean_daily_ic = +0.00837`, `HAC p = 0.3005`, `gross_sharpe = 0.723`, `net_sharpe @ 10–30 bps = -1.24 to -5.16`.
  - Incremental Delta (`M_COMB - M_MKT`): `delta_mean_ic = -0.00519`, `HAC t = -1.2538`, `HAC p = 0.2105`.
- **`GOOG` Archive Lookup (`/api/research/companies/GOOG/phase8_predictions`):** `total_records = 976` (`486` dev + `490` benchmark), `latest_date = "2023-12-20"`, returning `1` observation + all `17` remediated PIT diagnostics when queried on `2023-12-20`, and empty + non-empty `available_dates` list when queried on `2023-12-28`.

---

### G. Findings and Interpretation

1. **Positive Findings:**
   - Resolving default dates from actual dataset bounds (`latest_date`) eliminates the `GOOG` zero-observation UX bug cleanly while preserving support for user-entered dates and market-only checks on empty-Phase-8 tickers.
   - Replacing hardcoded `21:00Z` with `America/New_York` (`MarketCalendar`) closes the 1-hour EDT and 4-hour early-close after-hours filing leakage window.
2. **Limitations Retained:**
   - Only `m_market_only` runs in-memory prototype inference on the 4-ticker catalog (`AAPL`, `JPM`, `GOOG`, `TSLA`) using the Fold 3 training slice; `m_financial_specialist` and `m_combined` strictly serve archived historical Phase 8R.2 lookups (`live_estimator_persisted = False`).
   - Financial News Intelligence (`Component 3`) remains `unavailable` until Phase 9.
   - Zero models are approved for production or live capital allocation.

---

### H. Validation and Reproducibility

- **Backend Targeted Pytest Run 1 (`50 passed, 0 failed`):**
  ```powershell
  Set-Location project
  C:\Python314\python.exe -m pytest tests/test_phase8i_integration.py tests/test_runtime_inference_trace.py tests/test_phase8r4_ui_api_remediation.py tests/test_phase8r2_remediation.py -v
  ```
- **Backend Expanded API, Calendar, Screener & Remediation Pytest Run 2 (`96 passed, 0 failed`):**
  ```powershell
  Set-Location project
  C:\Python314\python.exe -m pytest tests/test_api.py tests/test_features_calendar.py tests/test_phase5l_screener_api.py tests/test_phase6_prediction_research.py tests/test_phase8i_integration.py tests/test_runtime_inference_trace.py tests/test_phase8r4_ui_api_remediation.py tests/test_phase8r2_remediation.py -q
  ```
- **Frontend Unit Tests, Linter & Production Build (`19 passed, 0 failed`; `0` lint errors; clean Vite build):**
  ```powershell
  Set-Location project/frontend
  npm test
  npm run lint
  npm run build
  ```
- **Scope Note:** Existing historical reports in `docs/PHASE_8*` prior to Phase 8R.2 remain untouched archival documents; `frontend` tests validate pure extracted JS logic via Node ESM `node --test` (no live Chromium DOM harness run in this phase).
- **Protected Archive Integrity:** `project/data.zip` verified unchanged before and after edits (`SHA-256: 099ae000f5de877c70958f2dfea7011374c25fa86ac3bbc585b84634b4fa44c2`).

---

### I. File-Level Change Log

- **Created Files:**
  - `project/frontend/src/researchHelpers.js`
  - `project/frontend/src/researchHelpers.test.js`
  - `project/tests/test_phase8r4_ui_api_remediation.py`
  - `project/docs/phase_reports/PHASE_8R4_UI_API_CLEANUP_HANDOFF.md`
- **Modified Files:**
  - `project/src/features/calendar.py` (`get_previous_trading_session`, `resolve_session_cutoff`)
  - `project/src/api/schemas.py` (`PredictionResponse`, `Phase8ModelResearchResponse`, `CompanyPhase8PredictionsResponse`)
  - `project/src/api/service.py` (Phase 8R.2 pointers, `17`-feature catalog, `MarketCalendar` cutoffs, Phase 5K & 8R.3 metadata, runtime trace provenance & 3-component statuses)
  - `project/frontend/src/components/PredictionResearchTab.jsx` (dataset-derived default date, empty states, 17-feature PIT cards, runtime version/timestamp/warnings/3-component UI)
  - `project/frontend/src/components/ModelLabTab.jsx` (data-driven Phase 5K candidates, Phase 8R.2 benchmark/friction/feature catalog, multi-phase 8R.3A.1–8R.3A.3 candidate table)
  - `project/tests/test_phase8i_integration.py` (updated legacy Phase 8 assertions -> Phase 8R.2 contract)
  - `project/tests/test_runtime_inference_trace.py` (updated legacy 15/30 feature & filename assertions -> 17/32 & `phase8r2_*`)
  - `project/docs/phase_reports/PHASE_REPORT_INDEX.md`
  - `project/docs/PROJECT_ROADMAP_AND_FINDINGS.md`
- **Git Baseline & Mutations:** Started from clean tracked tree on `master` (`5707aafa6e72d96ad965f981f6bed7561635ad02`); zero Git staging, commits, resets, or pushes executed. No `.env` or secret values read or logged.

---

### J. Decisions and Unresolved Work

- **Accepted Decisions:**
  - Keep `Phase8ModelResearchResponse` backward-compatible by adding optional `dataset_manifest`, `source_artifact`, and `research_extensions` rather than breaking existing fields.
  - Keep non-trading calendar dates resolving **backward** to the prior active US exchange session in SEC PIT queries to eliminate forward leakage.
  - Retain all three intelligence components explicitly in runtime provenance, marking Financial News `unavailable (Phase 9 planned)`.
- **Unresolved / Deferred Work:**
  - Live Chrome UI interactive walkthrough was not executed (`npm test`, `oxlint`, and `vite build` verified JS logic and build integrity).
  - Phase 9 Financial News corpus acquisition & 8-K `filings.files` pagination (`48/305` heavy-filer post-`2020-06-15` gap) remains cleanly deferred to Phase 9.
  - Phase 5L screener remains scoped to 60 companies (`phase5k_predictions_oos.parquet`) while Phase 8R.2 research endpoints span the 305-company cohort.

---

### K. Recommended Next Phase

- **Next Phase:** **Phase 9 — Financial News Intelligence** *(after human/ChatGPT review and Git savepoint approval of Phase 8R.4)*.
- **Prerequisites Completed:** Component 2 modeling closed cleanly (`Phase 8R.3A.3`, Option C) and UI/API remediation (`Phase 8R.4`) aligns all dashboards and APIs with verified `phase8r2_*` / `8r3a*` research outputs and timezone-safe PIT logic.
- **Must Not Start Until Reviewed:** Do not start Phase 9 live ingestion or commit/push Phase 8R.4 edits until user sign-off.

---

### L. Final Handover Summary

Phase `8R.4` remediated all identified UI, API, and timezone/calendar integration gaps without retraining models or mutating research datasets. The backend now serves verified `phase8r2_*` artifacts (`17` financial / `32` combined features), Phase `8R.3A.1–8R.3A.3` multi-horizon/GRU/Option-C extensions, enriched `Phase 5K` candidate metadata, DST/holiday/early-close-aware `America/New_York` PIT cutoffs, and full runtime provenance (version, execution timestamp, freshness warnings, and explicit 3-component statuses). On the frontend, `PredictionResearchTab.jsx` derives default dates from real Phase 8R.2 observation bounds (`latest_date`, fixing the `GOOG` `2023-12-28` zero-row bug), and `ModelLabTab.jsx` renders dynamic candidate tables labeling all models as unapproved research benchmarks and `GRU` as `Evaluated — Not Selected`. Validation passed `50/50` targeted backend tests, `19/19` frontend tests, `oxlint` (`0` errors), and `vite build` cleanly with `data.zip` byte-identical.
