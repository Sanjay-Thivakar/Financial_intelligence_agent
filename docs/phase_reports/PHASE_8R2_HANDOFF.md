# Phase 8R.2 — Financial Reports Data Remediation & Baseline Re-Evaluation Handover Report

**Generated For:** Independent Engineering Review & Project Continuity (ChatGPT / Senior Research Review)  
**Repository:** `project/` (Branch: `master`, HEAD: `34afff46a9b2fd743117ed598b5b0087c6c67af2`)  
**Zero-Budget Mandate:** \$0.00 / ₹0.00 spent (public domain SEC EDGAR XBRL & local archived datasets only)

---

## A. Phase Identification

- **Phase / Sub-Phase Identifier:** `Phase 8R.2` *(Financial Reports Data Remediation)*
- **Title:** Financial Reports Feature Engineering Remediation, Point-in-Time Dataset Rebuild & Linear Baseline Re-Evaluation
- **Completion Date:** `2026-12-11`
- **Status:** `ACCEPTED WITH LIMITATIONS`
- **Relationship to Larger Project:** First mandatory remediation milestone under **Component 2 (Financial Reports Intelligence)** following the `2026-12-11` Comprehensive Project Audit ([COMPREHENSIVE_PROJECT_AUDIT.md](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/docs/COMPREHENSIVE_PROJECT_AUDIT.md)). Phase 8R.2 fixes upstream data/feature corruption prior to testing nonlinear models, longer horizons (`21d`/`63d`), Form 8-K recovery, UI fixes, or beginning **Component 3 / Phase 9 (Financial News Intelligence)**.

---

## B. Objective and Motivation

### Problem Statement
The `2026-12-11` engineering audit discovered that although historical Phase 8, 8R, and 8R.1 reports marked Component 2 "ACCEPTED WITH LIMITATIONS" and "cleared to proceed to Phase 9", the serialized training/evaluation dataset ([phase8_point_in_time_dataset.parquet](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/data/processed/research/phase8/phase8_point_in_time_dataset.parquet)) and downstream Phase 8 evaluations contained four compounding engineering defects.

### Previous State & Motivating Defects
1. **Stale / Frozen `fin_filing_age_days` Cache:** During Phase 8R, `src/features/financial_reports.py` was patched to compute filing age dynamically per session (producing median `46.02d` in the small sample cited by `phase8r_acceptance_audit_summary.json`), but `scripts/build_phase8_dataset.py` and `scripts/evaluate_phase8.py` were never re-executed. The on-disk `phase8_point_in_time_dataset.parquet` (`327,103 × 104`) still held frozen ages (`mean = 2.69d`, `median = 0.80d`, `max = 99.0d`, `0.0%` exceeding 180 days; e.g., `GOOG` stuck at `0.7d` and `CAT` stuck at `0.1d` through `2023-12-28`). Notice also that [PHASE_8_FINAL_ACCEPTANCE_REPORT.md](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/docs/PHASE_8_FINAL_ACCEPTANCE_REPORT.md) (L24) had mistakenly cited `"Median filing age is 0.8 days"` as normal.
2. **Quarterly vs. YTD Flow-Duration Mixing (`_compute_snapshot_features`):** Prior extraction sorted facts by `max(period_end)` and broke ties only on `(acceptance_timestamp, accession_number)`, ignoring `period_start`. Because US-GAAP `10-Q` filings report both discrete `3M` quarterly and `6M`/`9M` cumulative YTD Income Statement concepts on the same `period_end` while Cash Flow Statement items often report YTD (`6M`/`9M`) or annual (`12M`) only, ratios silently mixed periods—producing corrupted values such as `GOOG 2023-12-28` `fin_gross_margin = 0.8497` (`9M Revenue` minus `3M CostOfRevenue`), `CAT 2023-12-28` `fin_gross_margin = 0.0557`, and `GOOG` `fin_ocf_to_net_income = 4.2070` (`9M OCF / 3M Net Income`).
3. **Debt vs. Total Liabilities Conflation:** `long_term_debt` appeared in the feature-engine concept list (`src/features/financial_reports.py`) but was never read when computing ratios. Both `fin_debt_to_assets` and `fin_debt_to_equity` instead divided `total_liabilities` by `assets` / `equity` while downstream UI labels in `ModelLabTab.jsx` referred to "Total Debt".
4. **Unannualized `fin_earnings_yield`:** Single-period `diluted_eps` (`3M`, `6M`, `9M`, or `12M`) was divided directly by `close` without duration normalization, making quarterly vs. annual earnings yields non-comparable by ~`4×`.

---

## C. Scope and Approach

### Intended Scope
- **Phase A:** Remediate `src/features/financial_reports.py` for duration selection/matching, debt vs. liabilities separation, annualized diluted EPS yield, midnight-UTC same-day quarantine, and dynamic `fin_filing_age_days`.
- **Phase B:** Rebuild `phase8_point_in_time_dataset.parquet` using corrected PIT logic while preserving all raw SEC facts, market panels, and historical `phase8_*` outputs.
- **Phase C:** Re-run `scripts/evaluate_phase8.py` under identical chronological splits, 5-session purge gaps, and train-only preprocessing, saving to non-destructive `phase8r2_*` artifacts and treating `2022–2023` strictly as a **reused historical benchmark**.
- **Phase D:** Add comprehensive remediation unit/integration tests, run backend test suites, verify `data.zip` / `.env` / Git invariants, and update project documentation.

### Explicit Exclusions *(Deferred Out of Phase 8R.2)*
- **No Phase 9 / Financial News implementation.**
- **No nonlinear tree/neural evaluations (`HistGradientBoostingRegressor`, `RandomForestRegressor`) or longer horizons (`21d`, `63d`)** yet (establishing clean data + linear baseline first).
- **No Form 8-K 2020–2023 recovery yet.**
- **No frontend edits or API service endpoint changes** (`PredictionResearchTab.jsx`, `ModelLabTab.jsx`, and `src/api/service.py` were intentionally left untouched in Phase 8R.2; `service.py` still reads legacy `phase8_*` archives).
- **No paid APIs/data, no model serialization/live ingestion, and no Git commits/pushes.**

### Dependencies on Previous Phases
- Authoritative 5-year market + sector-neutral target panel from Phase 7B: `data/processed/research/phase7b/phase7b_market_expanded_dataset.parquet` (`327,103` rows, `305` tickers, `2019-01-02` to `2023-12-28`).
- Recovered deduplicated SEC EDGAR XBRL fact store from Phase 8: `data/processed/sec/phase8/phase8_financial_facts.parquet` (`526,209` rows, `305` companies, `2014-01-02` to `2023-12-22`).
- DST-aware `America/New_York` `16:00:00` close cutoff helper `get_market_close_utc` from Phase 6.9C ([point_in_time.py](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/src/data/sec/point_in_time.py)).

---

## D. Detailed Implementation

### 1. Duration-Consistent Fact Extraction (`src/features/financial_reports.py`)
- **What changed & where:** Rewrote [financial_reports.py](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/src/features/financial_reports.py) (`491` lines).
- **How it works:**
  - Defined `DURATION_BUCKETS` (`3M`: `60–120d`, `6M`: `150–210d`, `9M`: `240–300d`, `12M`: `330–400d`) and helper `classify_duration_bucket(dur_days)` computing `(period_end - period_start).days` in `Phase8FinancialReportEngine.__init__`. Malformed flow facts lacking `period_start` or falling outside valid buckets receive `None` and are excluded from flow selection.
  - Replaced naive `max(period_end)` lookup with two separation paths in `_compute_snapshot_features`:
    - `_select_latest_stock(avail_df, tags)` for instantaneous balance-sheet quantities (`STOCK_CONCEPTS`), tie-breaking on `(acceptance_timestamp, accession_number, _tag_prio)`.
    - `_select_latest_flow_buckets(avail_df, tags)` and `_select_flow_buckets_for_period(avail_df, tags, period_end)` for `FLOW_CONCEPTS`, grouping valid records by `_dur_bucket` at a given `period_end`.
  - **Margin pairing:** Using latest `revenue` `period_end`, `fin_gross_margin`, `fin_operating_margin`, and `fin_net_margin` search preference order `("3M", "12M", "9M", "6M")` and only compute when numerator and denominator exist in the **exact same `(period_end, duration_bucket)`**. If no common bucket exists, the ratio stays `NaN` rather than mixing `3M` and `9M`.
  - **Cash flow & accrual pairing:** Using `operating_cash_flow` `period_end` in preference order `("12M", "3M", "9M", "6M")`, `fin_fcf_to_assets`, `fin_ocf_to_net_income`, and `fin_accruals` match `capex` and `net_income` strictly to `(ocf_pe, ocf_bucket)`.
  - **Annualization:** Flow-to-stock ratios (`fin_roa`, `fin_roe`, `fin_ocf_to_assets`, `fin_fcf_to_assets`, `fin_accruals`) and `diluted_eps` scale flow amounts by `365.25 / dur_days` using the chosen bucket (`("3M", "12M", "9M", "6M")` preference for `net_income` and `diluted_eps`).
- **Rationale & Alternatives:** Requiring `(period_end, duration_bucket)` co-occurrence avoids error-prone Q4 subtraction (`12M - 9M` when Q4 filings omit standalone 3M tags) and avoids synthetic forward-filling across mismatched fiscal periods, trading higher structural missingness for accounting accuracy.

### 2. Debt vs. Total Liabilities Separation (`src/features/financial_reports.py`)
- **What changed:** Separated long-term debt concepts from total liabilities.
- **How it works:**
  - `STOCK_CONCEPTS["long_term_debt"] = ["LongTermDebt", "LongTermDebtNoncurrent"]` prefers aggregate `LongTermDebt` via `_tag_prio` when both tags appear for the same `period_end`, feeding `fin_debt_to_assets` and `fin_debt_to_equity`. If a company lacks long-term debt tags (`32/305` companies in fact store), `fin_debt_to_*` stays `NaN` rather than substituting liabilities.
  - `STOCK_CONCEPTS["total_liabilities"] = ["Liabilities"]` (with accounting identity fallback `assets - equity` strictly for total liabilities) feeds two **new** explicit features: `fin_liabilities_to_assets` and `fin_liabilities_to_equity`.
  - Total Phase 8R.2 financial features expanded from **15 -> 17** (`16` ratios in `fin_feature_list` + `fin_filing_age_days`).

### 3. Earnings Yield Annualization (`src/features/financial_reports.py`)
- **How it works:** `_compute_snapshot_features` computes `diluted_eps = eps_val * (365.25 / eps_dur)` (`eps_buckets` preference `("3M", "12M", "9M", "6M")`), and `extract_point_in_time_features_for_panel` divides annualized `diluted_eps / close` clipped to `[-0.5, 0.5]` when `close > 0`.

### 4. Dynamic Filing Age & Midnight-UTC Quarantine (`src/features/financial_reports.py`, `scripts/build_phase8_dataset.py`)
- **How it works:**
  - Precomputes `_is_midnight_utc` (`hour == 0 & minute == 0 & second == 0`). Inside `extract_point_in_time_features_for_panel`, any midnight-UTC row with `filed_date >= trading_date` is quarantined into `excluded_positions` included in `cache_key = (idx, excluded_positions)`.
  - `f_cache` stores `_latest_accept_ts`, which is popped on every `(cid, trading_date)` row to compute `age_days = (cutoff_utc - latest_accept_ts).total_seconds() / 86400.0`, rounded to 1 decimal, with `fin_is_stale_180 = bool(age_days > 180)`.
  - [build_phase8_dataset.py](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/scripts/build_phase8_dataset.py) updated `core_financials_valid` to check `fin_liabilities_to_assets.notna()` (instead of `fin_debt_to_assets`) so financial institutions/zero-debt filers remain evaluable while keeping `fin_debt_to_*` honest, added hard assertions (`valid_ages.min() >= 0.0` and `valid_ages.median() >= 20.0`), and wrote manifest to `phase8r2_dataset_manifest.json` while preserving `phase8_dataset_manifest.json`.

### 5. Non-Destructive Evaluation Pipeline Update (`scripts/evaluate_phase8.py`)
- **What changed & where:** Updated `financial_features` list in [evaluate_phase8.py](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/scripts/evaluate_phase8.py) (L294–301) from 15 to 17 features (`32` combined features) and updated outputs to `phase8r2_predictions_development.parquet`, `phase8r2_predictions_final_holdout.parquet`, and `phase8r2_experiment_results.json`, preserving legacy `phase8_*` archives intact. All hyperparameters, folds, purge gaps, and preprocessing logic remain identical to Phase 8.

---

## E. Data and Methodology

### Sources & Coverage
- **Market Panel:** `data/processed/research/phase7b/phase7b_market_expanded_dataset.parquet` (`327,103` rows, `305` tickers, `1,257` trading dates, `2019-01-02` to `2023-12-28`, `325,578` valid 5-day targets; `241` companies unbroken through `2023-12-28`).
- **SEC Facts:** `data/processed/sec/phase8/phase8_financial_facts.parquet` (`526,209` deduplicated rows, `305` companies, `2014-01-02` to `2023-12-22`; `10-Q`: `339,478`, `10-K`: `184,709`, `10-K/A`: `1,221`, `10-Q/A`: `801`). Long-term debt tags exist for `273/305` companies (`32` lack `LongTermDebt`/`LongTermDebtNoncurrent`).
- **Rebuilt PIT Dataset:** `data/processed/research/phase8/phase8_point_in_time_dataset.parquet` (`327,103 × 106`, `109.34 MB`, SHA-256 `414d21cb458a6c1c46a7da2f847379fd5da50a58a5a0c5337ae0441c3c48ca9f`).
- **Source vs. Derived:** `acceptance_timestamp`, `filed_date`, `period_start`, `period_end`, `form`, raw `value`, `close`, `target_raw`, `target_sec_excess`, and `sector` are upstream source inputs; the `17` `fin_*` features, `fin_fresh_180`, `fin_core_valid`, and `eval_eligible_matched` are Phase 8R.2 derived outputs.

### Eligibility & Splits
- `fin_fresh_180`: `fin_has_filing == True & fin_is_stale_180 == False` (`326,913` rows vs. `326,975` prior).
- `fin_core_valid`: `fin_fresh_180 & fin_net_margin.notna() & fin_roa.notna() & fin_liabilities_to_assets.notna()` (`307,389` rows vs. `310,796` prior).
- `eval_eligible_matched`: `target_forward_return_5d_valid == True & fin_core_valid` (**`305,924`** rows vs. **`309,321`** prior; `-3,397` rows removed where strict duration matching, `fin_filing_age_days <= 180.0`, or core validity failed).
- **Development Walk-Forward Folds (4 folds, `2020–2021`, `486` dates, `116,439` pooled dev OOS rows, 5-session purge gaps):**
  - Fold 1: Train `2019-01-02..2019-12-31` (`71,307`), Val `2020-01-08..2020-06-30` (`34,208`, `121`d)
  - Fold 2: Train `2019-01-02..2020-06-30` (`106,659`), Val `2020-07-09..2020-12-31` (`27,662`, `123`d)
  - Fold 3: Train `2019-01-02..2020-12-31` (`135,441`), Val `2021-01-11..2021-06-30` (`26,822`, `119`d)
  - Fold 4: Train `2019-01-02..2021-06-30` (`163,388`), Val `2021-07-09..2021-12-31` (`27,747`, `123`d)
- **Reused Benchmark Holdout (`2022–2023`, `490` dates):** Train `2019-01-02..2021-12-31` (`192,265`), Eval `2022-01-10..2023-12-20` (`112,529`, 5-session purge gap after `2021-12-31`). *Because `2022–2023` was already inspected in Phases 7B–8R.1, it is strictly a reused benchmark, not an untouched blind holdout.*
- **Target & Horizon:** `target_sec_excess` (5-session forward sector-neutral excess return, $T$ close decision -> $T+1$ open entry -> $T+5$ close exit). Economic simulation averages top/bottom quintile spread `ls_spread_5d / 5.0` daily across sessions with `>= 20` stocks using `target_raw`.
- **Preprocessing Boundary:** Inside `fit_and_evaluate_fold`, `SimpleImputer(strategy="median")` and `StandardScaler()` are fit **exclusively on `X_train`**, with `alpha` tuned on the first `75%` / last `25%` chronological split inside `X_train`.

### Before/After Dataset Quality & Missingness (`327,103` total rows)

**Filing Age (`fin_filing_age_days`, `n = 326,975` non-null):**
- **BEFORE:** `mean = 2.686d`, `25% = 0.3d`, `median = 0.8d`, `75% = 1.0d`, `90% = 2.9d`, `95% = 3.0d`, `99% = 63.9d`, `max = 99.0d`, `pct > 180d = 0.0%` (`0` rows).
- **AFTER:** `mean = 47.16d`, `25% = 22.4d`, `median = 46.0d`, `75% = 69.6d`, `90% = 85.8d`, `95% = 93.8d`, `99% = 110.3d`, `max = 230.0d`, `pct > 180d = 0.0187%` (`61` rows).

**Feature Missingness (Before -> After across `327,103` rows):**

| Feature | BEFORE Missing (`%` / count) | AFTER Missing (`%` / count) | Notes |
| :--- | :--- | :--- | :--- |
| `fin_gross_margin` | `32.23%` (`105,412`) | `39.41%` (`128,909`) | Strict duration match + financial/insurance taxonomy gaps |
| `fin_operating_margin` | `22.91%` (`74,947`) | `26.76%` (`87,528`) | Strict same-duration match |
| `fin_net_margin` | `3.56%` (`11,629`) | `4.59%` (`15,001`) | Strict same-duration match |
| `fin_roa` / `fin_roe` | `0.62%` (`2,034`) / `9.43%` (`30,857`) | `0.62%` (`2,034`) / `9.43%` (`30,857`) | Unchanged stock denominators |
| `fin_debt_to_assets` | `1.47%` (`4,806`) *(was liabilities)* | `14.42%` (`47,180`) | Genuine long-term debt tags |
| `fin_debt_to_equity` | `8.85%` (`28,951`) *(was liabilities)* | `21.79%` (`71,262`) | Genuine long-term debt tags |
| `fin_liabilities_to_assets` | *(did not exist)* | `1.47%` (`4,806`) | Explicit total liabilities ratio |
| `fin_liabilities_to_equity` | *(did not exist)* | `8.85%` (`28,951`) | Explicit total liabilities ratio |
| `fin_current_ratio` / `fin_cash_to_assets` | `16.02%` (`52,389`) / `5.37%` (`17,565`) | `16.02%` (`52,389`) / `5.37%` (`17,565`) | Instantaneous balance-sheet ratios |
| `fin_ocf_to_assets` / `fin_earnings_yield` | `2.25%` (`7,364`) / `1.05%` (`3,438`) | `2.25%` (`7,364`) / `1.05%` (`3,438`) | Annualized via `365.25 / dur_days` |
| `fin_fcf_to_assets` | `10.53%` (`34,450`) | `15.67%` (`51,254`) | Strict same-duration OCF + CapEx |
| `fin_ocf_to_net_income` / `fin_accruals` | `2.83%` (`9,270`) / `2.83%` (`9,270`) | `3.91%` (`12,794`) / `3.91%` (`12,794`) | Strict same-duration OCF + NetIncome |

**Representative Spot Checks (Before -> After):**
- `GOOG 2023-11-15`: `age`: `0.7d -> 21.8d`.
- `GOOG 2023-12-28`: `age`: `0.7d -> 64.8d`; `fin_gross_margin`: `0.849700 -> 0.566727`; `fin_operating_margin`: `0.274086 -> 0.278291`; `fin_net_margin`: `0.089057 -> 0.256725`; `fin_debt_to_assets`: `0.311332 -> 0.038597` (`fin_liabilities_to_assets = 0.311332`); `fin_earnings_yield`: `0.029657 -> 0.044035`; `fin_accruals`: `-0.159164 -> -0.100610`; `fin_ocf_to_net_income`: `4.206968 -> 1.559671`.
- `CAT 2023-12-28`: `age`: `0.1d -> 57.1d`; `fin_gross_margin`: `0.055731 -> 0.370434`; `fin_operating_margin`: `0.068994 -> 0.205175`; `fin_net_margin`: `0.153211 -> 0.166151`; `fin_debt_to_assets`: *(new)* `0.296275` (`fin_liabilities_to_assets = 0.763720`); `fin_earnings_yield`: `0.018459 -> 0.073683`.
- `JPM 2023-12-28`: `age = 56.9d`, `fin_gross_margin = NaN`, `fin_operating_margin = NaN` (bank taxonomy preserved without imputation), `fin_net_margin = 0.292754`, `fin_debt_to_assets = 0.069242`, `fin_liabilities_to_assets = 0.918588`, `fin_earnings_yield = 0.102052`.

---

## F. Experiments and Results

All models below use **Ridge Regression** (`alpha` tuned over `[0.01, 0.1, 1.0, 10.0, 100.0, 1000.0, 10000.0]` on chronological inner `75%/25%` split), target `target_sec_excess` (`5d`), Newey-West HAC ($L = 4$), and standardized `Q5 - Q1` long/short simulation (`40%` daily turnover, `252` annualization, `10/20/30 bps` cost scenarios).

- **Market features (15):** `market_return_1d/5d/21d`, `market_volatility_5d/21d/63d`, `market_momentum_63d`, `market_distance_sma20/50`, `market_sma_ratio`, `market_zscore_20d/50d`, `market_rsi_14d`, `market_volume_change_1d`, `market_volume_ratio_20d`.
- **Financial features (17 in 8R.2 vs 15 prior):** `16` ratio columns in Section E plus `fin_filing_age_days`.
- **Combined features (32 in 8R.2 vs 30 prior):** Concatenation of Market (15) + Financial (17).

### 1. Development Pooled Results (`2020–2021`, `486` dates, `116,439` rows vs. `117,988` prior)

| Model | Dataset Version | RMSE | Mean Daily IC | % Pos Days | HAC $p$-value | Ann. Gross Ret | Gross Sharpe | Net Sharpe `@20bps` |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `m_market_only` | Baseline (Phase 8) | `0.05891` | `+0.01285` | `51.03%` | `0.2969` | `+12.53%` | `+0.921` | `-0.56` |
| `m_market_only` | **Phase 8R.2** | `0.05960` | `+0.01145` | `50.00%` | `0.3577` | `+12.76%` | `+0.884` | `-0.51` |
| `m_financial_specialist` | Baseline (Phase 8) | `0.04887` | `-0.00849` | `43.42%` | `0.2186` | `-2.59%` | `-0.389` | `-3.43` |
| `m_financial_specialist` | **Phase 8R.2** | `0.04905` | `-0.00123` | `53.09%` | `0.8660` | `-2.52%` | `-0.672` | `-6.05` |
| `m_combined` | Baseline (Phase 8) | `0.05852` | `-0.00265` | `46.09%` | `0.8155` | `+5.65%` | `+0.431` | `-1.11` |
| `m_combined` | **Phase 8R.2** | `0.05945` | `-0.00003` | `46.50%` | `0.9981` | `+7.80%` | `+0.566` | `-0.90` |

- **Dev Incremental $\Delta$ (`m_combined - m_market_only`):**
  - Baseline: $\Delta\text{IC} = -0.01550$ (`t = -2.73`, `p = 0.00653`, `46.91%` improved days)
  - **Phase 8R.2:** $\Delta\text{IC} = -0.01147$ (`t = -2.09`, `p = 0.03723`, `47.33%` improved days) *(statistically significant degradation decreased slightly, still negative)*.

### 2. Reused Holdout Benchmark Results (`2022–2023`, `490` dates, `112,529` rows vs. `113,549` prior)

| Model | Dataset Version | Best $\alpha$ | RMSE | Mean IC (`p`) | 2022 IC (`p`) | 2023 IC (`p`) | Cum Gross | Gross Sharpe | Max DD | Net Sharpe `10/20/30bps` |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `m_market_only` | Baseline | `0.01` | `0.03058` | `+0.01259` (`0.1521`) | `+0.02507` (`0.0708`) | `+0.00001` (`0.9991`) | `+10.65%` | `+0.926` | `-8.57%` | `-0.81 / -2.55 / -4.28` |
| `m_market_only` | **Phase 8R.2** | `1.0` | `0.03059` | `+0.01356` (`0.1138`) | `+0.02530` (`0.0616`) | `+0.00173` (`0.8661`) | `+11.07%` | `+0.974` | `-8.44%` | `-0.79 / -2.55 / -4.32` |
| `m_financial_specialist` | Baseline | `10000.0` | `0.03056` | `-0.00076` (`0.8893`) | `-0.00721` (`0.4078`) | `+0.00574` (`0.3806`) | `+6.28%` | `+0.948` | `-10.89%` | `-2.05 / -5.04 / -8.04` |
| `m_financial_specialist` | **Phase 8R.2** | `10000.0` | `0.03056` | `+0.00011` (`0.9881`) | `+0.00619` (`0.5394`) | `-0.00601` (`0.5965`) | `+2.26%` | `+0.358` | `-7.70%` | `-2.63 / -5.61 / -8.59` |
| `m_combined` | Baseline | `0.01` | `0.03061` | `+0.00830` (`0.3051`) | `+0.01446` (`0.2745`) | `+0.00209` (`0.8181`) | `+6.64%` | `+0.666` | `-8.38%` | `-1.29 / -3.24 / -5.19` |
| `m_combined` | **Phase 8R.2** | `0.01` | `0.03060` | `+0.00837` (`0.3005`) | `+0.01793` (`0.1635`) | `-0.00126` (`0.8961`) | `+7.22%` | `+0.723` | `-7.62%` | `-1.24 / -3.20 / -5.16` |

- **Holdout Incremental $\Delta$ (`m_combined - m_market_only`):**
  - Baseline: $\Delta\text{IC} = -0.00429$ (`SE = 0.00456`, `t = -0.94`, `p = 0.3468`, `51.63%` improved days)
  - **Phase 8R.2:** $\Delta\text{IC} = -0.00519$ (`SE = 0.00414`, `t = -1.25`, `p = 0.2105`, `46.12%` improved days)

### 3. Fold-by-Fold Phase 8R.2 Development IC Summary
- `m_market_only`: Fold 1 `ic=+0.00106` (`p=0.9768`), Fold 2 `ic=+0.00098` (`p=0.9605`), Fold 3 `ic=+0.00163` (`p=0.9202`), Fold 4 `ic=+0.04163` (`p=0.0552`).
- `m_financial_specialist`: Fold 1 `ic=+0.02691` (`p=0.0045`), Fold 2 `ic=+0.00134` (`p=0.8884`), Fold 3 `ic=-0.02198` (`p=0.2239`), Fold 4 `ic=-0.01142` (`p=0.5060`).
- `m_combined`: Fold 1 `ic=+0.00547` (`p=0.8679`), Fold 2 `ic=-0.00154` (`p=0.9346`), Fold 3 `ic=-0.01982` (`p=0.1937`), Fold 4 `ic=+0.01523` (`p=0.4378`).

---

## G. Findings and Interpretation

1. **Positive Findings:**
   - The PIT pipeline now produces realistic accounting distributions (`GOOG` gross margin `56.67%` vs `84.97%`; `CAT` `37.04%` vs `5.57%`; `fin_filing_age_days` median `46.0d` vs `0.8d`), strictly isolates debt from liabilities, and enforces exact zero-lookahead / zero-staleness invariants.
   - Development incremental degradation (`Combined - Market`) eased from `-0.01550` to `-0.01147` after cleaning the corrupted features.
2. **Negative Findings:**
   - Linear Ridge on quarterly financial reports over a 5-day horizon has **zero statistically significant standalone or incremental predictive power** (`p = 0.9881` specialist, `p = 0.3005` combined, $\Delta\text{IC} = -0.00519$ `p = 0.2105` in reused holdout) and severely negative Net Sharpe (`-2.55` to `-8.59` at `20–30 bps` under 40% turnover).
3. **Unexpected Findings:**
   - The prior `m_financial_specialist` holdout Gross Sharpe (`+0.948`, `+6.28%` cum gross) collapsed to `+0.358` (`+2.26%` cum gross) after fixing the duration-mixing and frozen-age defects, confirming that part of the earlier gross return came from distorted inputs rather than genuine fundamental skill.
   - `m_market_only` metrics shifted slightly (`+0.01259 -> +0.01356` holdout IC) solely because the matched cohort mask changed (`309,321 -> 305,924` rows) under strict `fin_liabilities_to_assets.notna()` and true `fin_filing_age_days <= 180.0`.
4. **Limitations:** Only 5-day linear Ridge has been tested on the clean dataset; nonlinear models, longer horizons (`21d`/`63d`), and 8-K corporate events are still excluded; `2022–2023` is a reused benchmark.
5. **Research Conclusion:** Rejecting quarterly fundamentals as useless would be premature because **linear Ridge at a 5-day horizon is economically mismatched to 90-day accounting releases**, even though clean data confirms zero linear 5-day edge. Nonlinear interactions and `21d`/`63d` horizons must be tested next.

---

## H. Validation and Reproducibility

- **Leakage & Row Reconciliation (`diff = 0`):**
  `71,307` (`2019` train prefix) + `5,649` (`5` × 5d purge gaps: `1144 + 1120 + 1125 + 1130 + 1130`) + `116,439` (`dev`) + `112,529` (`holdout`) = `305,924` (`eval_eligible_matched`).
- **Tests Written & Executed (Run by Antigravity after final code edits):**
  1. `cd project; python -m pytest tests/test_phase8r2_remediation.py tests/test_phase8_experiments.py tests/test_phase8r_acceptance.py tests/test_phase8r1_final_verification.py tests/test_phase8i_integration.py tests/test_runtime_inference_trace.py tests/test_api.py -v`
     - **Result:** `74 passed, 0 failed, 0 skipped` in `25.65s` (`31s` task wall time; `1 StarletteDeprecationWarning` on `httpx`).
  2. `cd project; python -m pytest tests/test_phase5l_screener_api.py tests/test_phase6_capability_contract.py tests/test_phase6_market_layer.py tests/test_phase6_prediction_research.py -v`
     - **Result:** `68 passed, 0 failed, 0 skipped` (`31s`; `1 StarletteDeprecationWarning` on `httpx`).
  - **Total Executed:** **`142 passed, 0 failed, 0 skipped`** across `11` pytest files (verified by Antigravity in-session; **not yet independently reviewed externally**).
- **Frontend Tests:** Not re-executed during Phase 8R.2 because zero frontend files were modified (`npm test` `13/13` and `npm run lint` `0` errors / `12` warnings were observed prior in the `2026-12-11` audit).
- **Reproduction Commands (PowerShell from workspace root):**
  ```powershell
  cd project
  python scripts/build_phase8_dataset.py
  python scripts/evaluate_phase8.py
  python -m pytest tests/test_phase8r2_remediation.py tests/test_phase8_experiments.py tests/test_phase8r_acceptance.py tests/test_phase8r1_final_verification.py tests/test_phase8i_integration.py tests/test_runtime_inference_trace.py tests/test_api.py -v
  ```

---

## I. File-Level Change Log

- **Created Files:**
  - `project/tests/test_phase8r2_remediation.py` (`7` unit & integration tests)
  - `project/docs/phase_reports/PHASE_8R2_HANDOFF.md` & `project/docs/phase_reports/PHASE_REPORT_INDEX.md`
- **Modified Code/Test/Doc Files:**
  - `project/src/features/financial_reports.py` (duration bucketing, debt vs. liabilities separation, annualized EPS, midnight-UTC quarantine, dynamic filing age)
  - `project/scripts/build_phase8_dataset.py` (`fin_liabilities_to_assets` core check, anti-staleness assert, `phase8r2_dataset_manifest.json` output)
  - `project/scripts/evaluate_phase8.py` (17 financial / 32 combined features, `phase8r2_*` outputs)
  - `project/tests/test_phase8r_acceptance.py` (reconciles `305,924` against `phase8r2_*` while verifying preservation of `phase8_*`)
  - `project/docs/PROJECT_ROADMAP_AND_FINDINGS.md` & `project/docs/COMPREHENSIVE_PROJECT_AUDIT.md`
- **Generated Dataset & Experiment Artifacts (`data/processed/research/phase8/`):**
  - `phase8_point_in_time_dataset.parquet` (`114,650,754` B / `109.34` MB, SHA-256 `414d21cb458a6c1c46a7da2f847379fd5da50a58a5a0c5337ae0441c3c48ca9f`)
  - `phase8r2_dataset_manifest.json` (`1,219` B)
  - `phase8r2_predictions_development.parquet` (`5,884,628` B)
  - `phase8r2_predictions_final_holdout.parquet` (`5,694,903` B)
  - `phase8r2_experiment_results.json` (`35,885` B)
- **Preserved Files & Invariants:**
  - `project/data.zip` SHA-256: `099AE000F5DE877C70958F2DFEA7011374C25FA86AC3BBC585B84634B4FA44C2` (unchanged)
  - Legacy `phase8_dataset_manifest.json` (`984` B), `phase8_experiment_results.json` (`35,420` B), `phase8_predictions_development.parquet` (`5,919,906` B), `phase8_predictions_final_holdout.parquet` (`5,710,654` B), `phase8r1_verification_summary.json` (`4,606` B), `phase8r_acceptance_audit_summary.json` (`1,885` B), and `phase8_financial_facts.parquet` untouched.
  - Pre-existing uncommitted edits (`frontend/src/components/PredictionResearchTab.jsx`, `src/api/*`, `src/data/__init__.py`) untouched.
  - Git HEAD unchanged at `34afff46a9b2fd743117ed598b5b0087c6c67af2` (`master`), `.env` ignored by `.gitignore:2`.

---

## J. Decisions and Unresolved Work

- **Accepted Decisions:** Keep genuine debt (`fin_debt_to_*`) separate from total liabilities (`fin_liabilities_to_*`) even though `32/305` companies lack debt tags; keep `fin_liabilities_to_assets` in `core_financials_valid` to avoid artificially dropping zero-debt/financial firms; require identical `(period_end, duration_bucket)` rather than synthetic Q4 subtraction.
- **Rejected Approaches:** Substituting liabilities for long-term debt; ignoring `period_start` in flow matching; caching `fin_filing_age_days` across sessions; overwriting legacy `phase8_*` comparison archives.
- **Deferred Tasks / Known Defects Remaining:**
  1. Test nonlinear models (`HistGradientBoostingRegressor`, `RandomForestRegressor`) and longer horizons (`21d`, `63d`) on the clean Phase 8R.2 dataset.
  2. Recover 2020–2023 Form 8-K metadata from existing local `data/raw/sec/submissions/` JSONs (currently stops `2020-06-15`).
  3. Fix UI/API bugs: `PredictionResearchTab.jsx` default `asOfDate = 2023-12-28` vs prediction end `2023-12-20` zero-observation defect; `ModelLabTab.jsx` hardcoded contradicting Phase 8 tables; `src/api/service.py` archive pointer update from `phase8_*` to `phase8r2_*`.
- **Risks & Dependencies:** Because `2022–2023` has been reused across Phases 7B–8R.2, any future hyperparameter/model selection on this dataset must avoid overfitting to the reused benchmark and preserve a fresh forward window when market/SEC history is later extended.

---

## K. Recommended Next Phase

1. **Immediate Next Step (`Phase 8R.3` / Component 2 Completion):**
   - Run controlled nonlinear (`HistGradientBoostingRegressor`, `RandomForestRegressor`) and multi-horizon (`21d`, `63d`) experiments using the clean Phase 8R.2 dataset (`phase8_point_in_time_dataset.parquet` + `phase7b_market_expanded_dataset.parquet` price series).
   - Recover 2020–2023 Form 8-K event metadata from local `data/raw/sec/submissions/` JSONs.
   - Fix `PredictionResearchTab.jsx` (default/clamped date so `GOOG` & all cohort tickers display historical rows), `ModelLabTab.jsx` (bind dynamically to `/api/models/research/phase8`), and update `src/api/service.py` to serve `phase8r2_*` artifacts cleanly.
2. **Must Not Start Yet:**
   - **Do NOT start Phase 9 (Financial News Intelligence)** or **live ingestion / model serialization** until Component 2 completion criteria are satisfied.

---

## L. Final Handover Summary

Phase 8R.2 repaired the broken SEC financial-report feature pipeline (`src/features/financial_reports.py`), rebuilt `phase8_point_in_time_dataset.parquet` (`327,103 × 106`), and re-ran the linear Ridge 5-day evaluation cleanly without disturbing legacy `phase8_*` archives or protected `data.zip`. Eliminating `3M/9M/12M` duration mixing, separating long-term debt from total liabilities, annualizing diluted EPS yield, and fixing frozen `fin_filing_age_days` (`0.8d -> 46.0d` median) removed artificial `GOOG`/`CAT` ratio distortions and reduced dev degradation ($\Delta\text{IC} = -0.01550 \rightarrow -0.01147$), while confirming that linear Ridge on quarterly fundamentals at a 5-day horizon has zero standalone (`+0.00011`, $p = 0.9881$) or incremental (`-0.00519`, $p = 0.2105$) holdout IC. All `142` backend pytest checks pass (`0` failures), and Component 2 now stands ready for nonlinear/`21d`–`63d` evaluation, Form 8-K metadata recovery, and UI/service wiring before moving on to Phase 9 (Financial News).
