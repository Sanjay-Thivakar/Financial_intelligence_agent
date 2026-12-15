# Phase 8R.3A.1 — Financial Reports Evaluation Methodology & Baseline Preparation Handover Report

**Generated For:** Independent Engineering Review & Project Continuity (ChatGPT / Senior Research Review)  
**Repository:** `project/` (Branch: `master`, HEAD: `34afff46a9b2fd743117ed598b5b0087c6c67af2`)  
**Zero-Budget Mandate:** \$0.00 / ₹0.00 spent (local processed datasets & free open-source Python stack only)

---

## A. Phase Identification

- **Phase / Sub-Phase Identifier:** `Phase 8R.3A.1` *(Evaluation Methodology & Conventional Multi-Horizon Baselines)*
- **Title:** Multi-Horizon Target Validation (`5d`/`21d`/`63d`), Purged Evaluation Methodology, Conventional Model Benchmarking & Temporal Sequence Readiness
- **Completion Date:** `2026-12-11`
- **Status:** `ACCEPTED WITH LIMITATIONS`
- **Relationship to Larger Project:** Bridges remediated historical data (**Phase 8R.2**) and future temporal/sequence modeling (**Phase 8R.3A.2**) within **Component 2 (Financial Reports Intelligence)** before UI/API integration or **Component 3 / Phase 9 (Financial News Intelligence)**. No LSTM, GRU, TCN, or Transformer models were implemented in this phase.

---

## B. Objective and Motivation

### Problem Statement & Audit Motivation
Phase 8R.2 fixed the SEC XBRL financial feature pipeline (`src/features/financial_reports.py`) and rebuilt `phase8_point_in_time_dataset.parquet`, establishing that linear Ridge over 17 fundamentals had zero predictive alpha at a 5-trading-day horizon (`2022–2023` benchmark Specialist IC `+0.00011`, $p = 0.9881$; Combined $\Delta\text{IC} = -0.00519$, $p = 0.2105$). Before introducing nonlinear trees or deep sequence models (`GRU`, `LSTM`, `TCN`, `Transformer`), we needed to:
1. Audit `scripts/evaluate_phase8.py` for subtle methodological leaks or horizon-scaling errors.
2. Standardize leakage-free adjusted return targets across **5**, **21**, and **63 trading sessions**.
3. Enforce horizon-specific purge gaps (`P = H`) and dependence-aware statistics (`L = H - 1`).
4. Benchmark four conventional model families (**Ridge**, **Elastic Net**, **HistGradientBoostingRegressor**, **RandomForestRegressor**) cleanly on identical matched observations across all three modalities (**Market-Only**, **Financial-Only**, **Combined**).
5. Measure whether existing daily market and SEC filing stores can support sequence learning on local compute (`12` CPU cores, `15.27 GB` RAM).

### Critical Methodological Defects Discovered During Phase B Audit of `scripts/evaluate_phase8.py`
1. **Defect B1 — Company-Grouped Inner Hyperparameter Split (`evaluate_phase8.py:237–240`):** `phase8_point_in_time_dataset.parquet` is ordered by `(company_id, trading_date)` (`trading_date.is_monotonic_increasing == False`), yet `fit_and_evaluate_fold` sliced `X_train_scl[:int(n_tr * 0.75)]` vs `[split_idx:]`. That split **across companies on contemporaneous dates** (including `2020–2021` observations in `Fold 2–4` & benchmark train slices) rather than chronologically with a purge gap.
2. **Defect B2 — Asymmetric 4-Session Purge on Fold 1 (`evaluate_phase8.py:325`):** Fold 1 ended `2019-12-31` (`idx 251`) and started validation `2020-01-08` (`idx 256`), skipping `4` sessions (`Jan 2, 3, 6, 7`), whereas Folds 2, 3, 4, and Benchmark skipped `5` sessions (`val_start_idx - train_end_idx = 6`). Because Fold 1's `2019-12-31` target closes on `2020-01-08` close, starting Fold 1 validation at `2020-01-08` close shared the closing bar.
3. **Defect B3 — Hardcoded Newey-West Lag $L = 4$ (`evaluate_phase8.py:75,115`):** Correct for $H = 5$, but severely anti-conservative for $H = 21$ ($L = 20$) and $H = 63$ ($L = 62$) overlapping daily IC/difference series.
4. **Defect B4 — Forward-Spread Volatility-Smoothing Artifact (`evaluate_phase8.py:174,191`):** Dividing overlapping $H$-day spreads by $H$ (`ls_spread_Hd / H`) and multiplying `std(gross_arr) * sqrt(252)` shrinks volatility by $\sim\sqrt{H}$ when $H > 1$: on `63d` benchmark, `ann_volatility` collapsed to `0.47%–2.23%`, inflating random signals (`ridge__m_financial_specialist` `IC = -0.00539, p = 0.8616`) to an artificial `+3.60` Gross Sharpe (`+9.61` for `random_forest`). Fixed `0.40` daily turnover also ignored horizon-dependent tranche turnover.
5. **Defect B5 — Missing IC Information Ratio & Degenerate Constant Handling:** Reported `mean_daily_ic` and `std_daily_ic` without `IC IR`, and lacked explicit protection when high L1 regularization shrunk Elastic Net predictions to constant `0.0`.

---

## C. Scope and Approach

- **Included Scope:** Pipeline audit, multi-horizon target validator (`5d`/`21d`/`63d`), horizon-matched purged splits (`P = H`) & chronological purged inner tuning, controlled `4 × 3 × 3` conventional baseline benchmark, true realized daily mark-to-market (`MTM`) + non-overlapping block Sharpe accounting, empirical temporal sequence audit, and unit/integration verification tests (`phase8r3a1_*` namespace).
- **Explicit Exclusions:** Zero implementations of `GRU`, `LSTM`, `TCN`, or `Transformer`; zero Financial News / Phase 9 work; zero Form 8-K recovery; zero frontend/UI or API service edits; zero edits to `data.zip` or prior `phase8_*` / `phase8r2_*` artifacts; zero Git commits/pushes.

---

## D. Detailed Implementation

1. **`src/models/phase8r3a1_methodology.py` *(Created, reusable core library)*:**
   - `check_session_continuity(df)`: Verifies zero internal missing trading sessions across every company's active date span.
   - `compute_horizon_targets(df, horizons=(5, 21, 63))`: Wraps `ForwardReturnTargetEngine` (`src/features/target.py`) with `allow_derived_adjusted_open=True`, producing `target_forward_return_{H}d`, `_valid`, `target_entry_date_{H}d`, `target_exit_date_{H}d`, and contemporaneous cross-sectional `target_mkt_excess_{H}d` and `target_sec_excess_{H}d`.
   - `build_horizon_fold_schedule(unique_dates, horizon_sessions)`: Generates chronological expanding train/val splits with `val_start_idx - train_end_idx == H + 1` (`H` skipped sessions) and `newey_west_lag = H - 1`. Assigns `CONFIRMATORY_DEV_REUSED_BENCHMARK` (4 semi-annual folds) for `H in {5, 21}` and `EXPLORATORY_UNDERPOWERED` (2 annual dev folds) for `H = 63`.
   - `make_purged_inner_split(train_dates_series, horizon_sessions)`: Fixes Defect B1 by chronologically sorting unique training dates, reserving the tail `max(H, int(0.25 * n_dates))` dates for inner validation, and enforcing an exact `H`-session purge gap before inner validation.
   - `assert_zero_fold_leakage(...)`: Programmatically asserts both index gap `>= H + 1` and `max(train target_exit_date) < min(val trading_date)`.
   - `compute_daily_cross_sectional_ic`, `compute_paired_ic_difference`, `compute_regression_metrics`: Implements Newey-West HAC ($L = H - 1$), `ic_ir_daily`, `effective_n_approx`, `pred_std`, and skips constant cross-sections (`std < 1e-12`).
   - `compute_realized_mtm_and_block_economics(...)` & `simulate_staggered_quintile_strategy(...)`: Preserves legacy Phase 8 smoothed formula alongside **true unsmoothed realized daily mark-to-market (`MTM`) staggered P&L** (day-1 `(adjusted_close - adj_open) / adj_open` plus days `2..H` `adjusted_close[s]/adjusted_close[s-1] - 1` across `1/H` active tranches), exact MTM empirical 1-way turnover, `10/20/30 bps` net Sharpe, and **disjoint non-overlapping `H`-day block Sharpe** (`step = H`).
2. **`scripts/evaluate_phase8r3a1.py` *(Created, execution runner)*:**
   - Tunes `Ridge`, `ElasticNet`, `HistGradientBoostingRegressor`, and `RandomForestRegressor` (`RANDOM_SEED = 42`) using inner-train `SimpleImputer(strategy="median")` + `StandardScaler()` strictly fit inside each inner train fold, refits on outer train with outer-train-only `SimpleImputer` + `StandardScaler`, and persists `phase8r3a1_*` artifacts.
3. **`tests/test_phase8r3a1_methodology.py` *(Created, 8 unit & integration tests)*:** Validates target alignment, corporate splits, sector-neutral excess targets, purge enforcement, chronological inner splits, session continuity gaps, constant-prediction handling, and output preservation.

---

## E. Data and Methodology

- **Source Input Dataset:** `data/processed/research/phase8/phase8_point_in_time_dataset.parquet` (`327,103 × 106`, SHA-256 `414d21cb458a6c1c46a7da2f847379fd5da50a58a5a0c5337ae0441c3c48ca9f`, `305` companies, `1,257` trading dates `2019-01-02..2023-12-28`). Session continuity check confirmed **`0` internal missing trading sessions** across all `305` companies (`241` unbroken through `2023-12-28`, `54` end `2020-07-02`, `10` end `2020-06-19`).
- **Exact Horizon Target Definitions (`T` = Decision at `16:00 ET` close):**
  - Entry session: `T + 1` open (`adjusted_open = open * adjusted_close / close`).
  - Exit session: `T + H` close (`adjusted_close`).
  - Raw return: $y_{i,T}^{(H)} = (P_{i,T+H,\text{close}}^{\text{adj}} - P_{i,T+1,\text{open}}^{\text{adj}}) / P_{i,T+1,\text{open}}^{\text{adj}}$; terminal `H` sessions masked `valid = False` and `NaN` (`0.0` / `1.11e-16` max diff vs existing `target_sec_excess` at `H = 5`; `AAPL` Aug 2020 `4:1`, `TSLA` Aug 2020 `5:1`, `GOOG` Jul 2022 `20:1` split windows verified spike-free).
  - Target column optimized: `target_sec_excess_{H}d` = $y_{i,T}^{(H)} - \bar{y}_{\text{sector}(i),T}^{(H)}$ across valid stocks on date $T$.
- **Horizon Coverage & Matched Cohorts (`eval_eligible = target_valid_{H}d & fin_core_valid`):**
  - **`H = 5` (`5d`):** `325,578` valid raw rows, **`305,924`** matched rows (`LastMatchedDate = 2023-12-20`); Dev (`4` semi-annual folds, `P = 5` skipped): `116,153` rows / **`485` dates** (`Fold 1` starts `2020-01-09`); Benchmark (`2022-01-10..2023-12-20`): `112,529` rows / **`490` dates**; Newey-West `L = 4`.
  - **`H = 21` (`21d`):** `320,698` valid raw rows, **`301,236`** matched rows (`LastMatchedDate = 2023-11-28`); Dev (`4` semi-annual folds, `P = 21` skipped): `99,803` rows / **`421` dates** (`Fold 1` `2020-02-03..06-30` `104d`, `Fold 2` `2020-07-31..12-31` `107d`, `Fold 3` `2021-02-03..06-30` `103d`, `Fold 4` `2021-08-02..12-31` `107d`); Benchmark (`2022-02-02..2023-11-28`): `105,201` rows / **`458` dates** (`~21.8` independent months); Newey-West `L = 20`.
  - **`H = 63` (`63d` — `EXPLORATORY_UNDERPOWERED`):** `307,888` valid raw rows, **`288,930`** matched rows (`LastMatchedDate = 2023-09-28`); 6-month folds fail at `P = 63` (`61–65d <= L = 62`), so 2 annual dev folds were used: `Fold 1` Train `2019` (`71,307`) -> `63d` purge -> Val `2020-04-02..12-31` (`42,700`, `190d`), `Fold 2` Train `2019–2020` (`131,903`) -> `63d` purge -> Val `2021-04-06..12-31` (`42,625`, `189d`) = `85,325` pooled dev rows / **`379` dates** (`~6.0` quarters); Benchmark (`2022-04-04..2023-09-28`): `85,927` rows / **`374` dates** (`~5.9` quarters); Newey-West `L = 62`. *Note: Confirmatory `63d` testing cannot be supported by `2019–2023` (`5` years); it requires rebuilding an extended `2015–2023` PIT dataset using existing `2014–2023` market & SEC archives.*
- **Feature Sets (Unchanged from Phase 8R.2):** Market-Only (`15`), Financial-Only (`17`), Combined (`32`). All models share train-only `SimpleImputer(strategy="median")` + `StandardScaler()`.
- **Model Hyperparameter Grids (`RANDOM_SEED = 42`, inner-RMSE selection):**
  - `ridge`: `alpha in {0.01, 0.1, 1, 10, 100, 1000, 10000}`.
  - `elastic_net`: `alpha in {1e-4, 5e-4, 1e-3, 5e-3, 1e-2}`, `l1_ratio in {0.2, 0.8}`, `max_iter=1500, tol=1e-4`.
  - `hist_gbr`: `max_depth in {3, 5}`, `l2_regularization in {1.0, 20.0}`, `learning_rate=0.05, max_iter=100, min_samples_leaf=100`.
  - `random_forest`: `max_depth in {6, 10}`, `min_samples_leaf in {100, 250}`, `n_estimators=80, max_features='sqrt', max_samples=0.4`.

---

## F. Experiments and Results *(2022–2023 Strictly Labeled Reused Benchmark)*

*(All Sharpe values below use **unsmoothed realized daily MTM** and **disjoint non-overlapping `H`-day blocks** rather than the inflated `ls_spread_Hd / H` smoothing formula. Legacy smoothed numbers remain archived in `economic_sim` inside `phase8r3a1_experiment_results.json` for traceability.)*

### 1. Horizon `H = 5` Trading Sessions (`dev = 485d`, `bench = 490d`, `NW L = 4`)

| Model & Modality | Dev IC (`p`, `IR`) | Bench IC (`p`, `IR`) | Bench MTM AnnRet / Vol | Bench MTM GSh | Emp 1-Way TO | Bench MTM N10 / N20 / N30 Sh | Bench Block Sh (`n=98`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `ridge__m_market_only` | `+0.00451` (`0.7233`, `+0.026`) | `+0.01355` (`0.1141`, `+0.111`) | `+5.75%` / `11.42%` | `+0.50` | `27.75%` | `-0.11` / `-0.72` / `-1.33` | `-0.59` |
| `ridge__m_financial_specialist` | `-0.00144` (`0.8432`, `-0.016`) | `+0.00011` (`0.9881`, `+0.001`) | `+1.28%` / `7.58%` | `+0.17` | `4.03%` | `+0.04` / `-0.10` / `-0.23` | `+0.34` |
| `ridge__m_combined` | `-0.00055` (`0.9619`, `-0.004`) | `+0.01086` (`0.2064`, `+0.093`) | `+3.89%` / `11.82%` | `+0.33` | `22.24%` | `-0.14` / `-0.62` / `-1.09` | `-0.28` |
| `elastic_net` *(all 3 modalities)* | `-0.00415..+0.00100` (`>=0.818`) | `0.0` *(collapsed `std=0`)* | `DEGENERATE` | `N/A` | `N/A` | `N/A` | `N/A` |
| `hist_gbr__m_market_only` | `+0.01684` (`0.0561`, `+0.145`) | `-0.00151` (`0.8901`, `-0.011`) | `-7.25%` / `13.57%` | `-0.53` | `20.73%` | `-0.92` / `-1.30` / `-1.69` | `-0.81` |
| `hist_gbr__m_financial_specialist` | `-0.00698` (`0.3886`, `-0.068`) | `-0.00288` (`0.7093`, `-0.029`) | `-5.27%` / `12.39%` | `-0.43` | `5.71%` | `-0.54` / `-0.66` / `-0.77` | `-0.38` |
| `hist_gbr__m_combined` | `+0.00037` (`0.9720`, `+0.003`) | `+0.00060` (`0.9394`, `+0.006`) | `-5.95%` / `10.07%` | `-0.59` | `14.99%` | `-0.97` / `-1.34` / `-1.72` | `-1.37` |
| `random_forest__m_market_only` | `+0.01587` (`0.1492`, `+0.109`) | `-0.00329` (`0.7622`, `-0.023`) | `-3.20%` / `13.82%` | `-0.23` | `18.27%` | `-0.56` / `-0.90` / `-1.23` | `-0.59` |
| `random_forest__m_financial_specialist` | `-0.00098` (`0.9095`, `-0.009`) | `+0.00064` (`0.9313`, `+0.007`) | `+4.24%` / `6.70%` | `+0.63` | `5.13%` | `+0.44` / `+0.25` / `+0.05` | `+0.24` |
| `random_forest__m_combined` | `-0.00003` (`0.9979`, `0.000`) | `-0.00019` (`0.9834`, `-0.002`) | `+3.56%` / `11.89%` | `+0.30` | `15.90%` | `-0.04` / `-0.37` / `-0.71` | `-0.45` |

- **`H = 5` Combined - Market $\Delta\text{IC}$:** Dev significant degradation for trees (`hist_gbr` `-0.01648, p = 0.0434`; `random_forest` `-0.01590, p = 0.0166`), Ridge `-0.00506` (`p = 0.3855`); Bench Ridge `-0.00269` (`p = 0.6325`).

### 2. Horizon `H = 21` Trading Sessions (`dev = 421d`, `bench = 458d`, `NW L = 20`)

| Model & Modality | Dev IC (`p`, `IR`) | Bench IC (`p`, `IR`) | Bench MTM AnnRet / Vol | Bench MTM GSh | Emp 1-Way TO | Bench MTM N10 / N20 / N30 Sh | Bench Block Sh (`n=22`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `ridge__m_market_only` | `+0.00961` (`0.5649`, `+0.068`) | `+0.01074` (`0.5241`, `+0.082`) | `+5.24%` / `12.24%` | `+0.43` | `6.68%` | `+0.29` / `+0.15` / `+0.02` | `-0.35` |
| `ridge__m_financial_specialist` | `+0.00117` (`0.9473`, `+0.012`) | `-0.00871` (`0.6205`, `-0.087`) | `-0.86%` / `7.62%` | `-0.11` | `2.24%` | `-0.19` / `-0.26` / `-0.33` | `-0.31` |
| `ridge__m_combined` | `+0.00579` (`0.7496`, `+0.051`) | `+0.00076` (`0.9681`, `+0.006`) | `+3.96%` / `11.95%` | `+0.33` | `4.01%` | `+0.25` / `+0.16` / `+0.08` | `+0.16` |
| `elastic_net` *(all 3)* | `-0.02310..+0.00882` (`>=0.125`) | `0.0` *(collapsed `std=0`)* | `DEGENERATE` | `N/A` | `N/A` | `N/A` | `N/A` |
| `hist_gbr__m_market_only` | `+0.04132` (`0.0017`, `+0.381`) | `+0.03286` (`0.1579`, `+0.229`) | `+12.54%` / `15.20%` | `+0.82` | `5.63%` | `+0.73` / `+0.64` / `+0.54` | `+0.90` |
| `hist_gbr__m_financial_specialist` | `-0.02897` (`0.1563`, `-0.241`) | `-0.00307` (`0.8449`, `-0.035`) | `+1.66%` / `6.10%` | `+0.27` | `2.10%` | `+0.19` / `+0.10` / `+0.01` | `+0.68` |
| `hist_gbr__m_combined` | `-0.01207` (`0.5399`, `-0.097`) | `+0.01687` (`0.3298`, `+0.158`) | `+4.65%` / `10.79%` | `+0.43` | `4.12%` | `+0.33` / `+0.24` / `+0.14` | `+0.44` |
| `random_forest__m_market_only` | `+0.04487` (`0.0004`, `+0.422`) | `+0.02526` (`0.2438`, `+0.183`) | `+9.56%` / `14.18%` | `+0.67` | `5.95%` | `+0.57` / `+0.46` / `+0.36` | `+0.80` |
| `random_forest__m_financial_specialist` | `-0.01715` (`0.4075`, `-0.145`) | `+0.00463` (`0.7336`, `+0.057`) | `+0.63%` / `7.18%` | `+0.09` | `2.50%` | `0.00` / `-0.09` / `-0.17` | `-0.13` |
| `random_forest__m_combined` | `+0.00425` (`0.8085`, `+0.037`) | `+0.02662` (`0.1356`, `+0.237`) | `+9.37%` / `12.01%` | `+0.78` | `4.64%` | `+0.68` / `+0.59` / `+0.49` | `+0.62` |

- **`H = 21` Combined - Market $\Delta\text{IC}$:** Dev significant degradation across trees (`hist_gbr` `-0.05339, p = 0.0107`; `random_forest` `-0.04062, p = 0.0372`). Bench Ridge `-0.00998` (`p = 0.4515`), `hist_gbr` `-0.01600` (`p = 0.3704`), `random_forest` `+0.00136` (`t = +0.09, p = 0.9246`).

### 3. Horizon `H = 63` Trading Sessions — **`EXPLORATORY_UNDERPOWERED`** (`dev = 379d`, `bench = 374d`, `NW L = 62`, only ~6 quarters)

| Model & Modality | Dev IC (`p`) | Bench IC (`p`) | Bench MTM AnnRet / Vol | Bench MTM GSh | Emp 1-Way TO | Bench MTM N10 / N20 / N30 Sh | Bench Block Sh (`n=6`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `ridge__m_market_only` | `+0.03862` (`0.1048`) | `+0.02051` (`0.4726`) | `+11.74%` / `13.61%` | `+0.86` | `1.87%` | `+0.83` / `+0.79` / `+0.76` | `+0.66` |
| `ridge__m_financial_specialist` | `-0.05354` (`0.0755`) | `-0.00539` (`0.8616`) | `+2.57%` / `7.29%` | `+0.35` | `1.03%` | `+0.32` / `+0.28` / `+0.25` | `+0.27` |
| `ridge__m_combined` | `-0.03375` (`0.2406`) | `+0.01706` (`0.5225`) | `+7.79%` / `9.80%` | `+0.79` | `1.23%` | `+0.76` / `+0.73` / `+0.70` | `+0.51` |
| `elastic_net__m_market_only` / `combined` | `-0.03313` / `-0.10341` | `+0.01081` (`0.8005`) | `+12.28%` / `18.59%` | `+0.66` | `1.32%` | `+0.64` / `+0.62` / `+0.61` | `+0.37` |
| `elastic_net__m_financial_specialist` | `-0.07641` (`0.0036`) | `0.0` *(collapsed)* | `DEGENERATE` | `N/A` | `N/A` | `N/A` | `N/A` |
| `hist_gbr__m_market_only` | `+0.07860` (`0.0001`) | `+0.04196` (`0.0577`) | `+9.80%` / `12.32%` | `+0.80` | `1.91%` | `+0.76` / `+0.72` / `+0.68` | `+0.43` |
| `hist_gbr__m_financial_specialist` | `-0.03090` (`0.1196`) | `+0.02600` (`0.0831`) | `-2.21%` / `4.44%` | `-0.50` | `1.40%` | `-0.58` / `-0.66` / `-0.74` | `-1.57` |
| `hist_gbr__m_combined` | `-0.01294` (`0.6042`) | `+0.03463` (`0.0854`) | `+1.61%` / `6.29%` | `+0.26` | `1.53%` | `+0.19` / `+0.13` / `+0.07` | `+0.07` |
| `random_forest__m_market_only` | `+0.07822` (`0.0003`) | `+0.04910` (`0.0047`) | `+9.54%` / `11.70%` | `+0.82` | `1.93%` | `+0.77` / `+0.73` / `+0.69` | `+0.57` |
| `random_forest__m_financial_specialist` | `-0.03444` (`0.1629`) | `+0.04425` (`0.0024`) | `+5.20%` / `5.22%` | `+1.00` | `1.42%` | `+0.93` / `+0.86` / `+0.79` | `+0.23` |
| `random_forest__m_combined` | `+0.02518` (`0.4555`) | `+0.05433` (`0.0002`) | `+6.57%` / `6.94%` | `+0.95` | `1.55%` | `+0.89` / `+0.83` / `+0.78` | `+0.08` |

- **`H = 63` Caveat:** Dev `random_forest__m_financial_specialist` is **negative** (`-0.03444`, Fold 2 `-0.0668`), `Combined - Market` bench $\Delta\text{IC} = +0.00524$ is statistically insignificant (`t = +0.42, p = 0.6725`), dev $\Delta\text{IC}$ is significantly negative (`-0.05305, p = 0.0110`), and only `n = 6` non-overlapping quarters exist (`Bench Block Sh = +0.08..+0.66`).

---

## G. Temporal Sequence Readiness Assessment & Findings

### Empirical Sequence Readiness Metrics (Verified Directly on Disk)
1. **Market Temporal Sequences (`[T - L + 1 .. T]` trailing daily trajectories, 15 cleaned features):**
   - Within `phase8_point_in_time_dataset.parquet` (`2019–2023`) alone: `L=20 -> 300,661`, `L=60 -> 289,497`, `L=120 -> 272,516` matched rows.
   - Using `2018` market warmup already on disk in `phase6_9a1_market_eligible.parquet` (`76,555` rows across **all `305` companies** and `251` trading dates): **`100.0%` (`305,924` at `5d`, `301,236` at `21d`, `288,930` at `63d`)** have full contiguous trailing sequences up to `L = 120` with **zero internal missing dates**.
   - **Memory Footprint (`float32`, `15` features):** `L=20 -> 350.1 MB`, `L=60 -> 1,050.3 MB` (`1.03 GB`), `L=120 -> 2,100.6 MB` (`2.05 GB`). Streamed `(company_id, date_idx)` indexing uses `< 500 MB` RAM safely within our machine's `15.27 GB` RAM (`~4.76 GB` currently available).
2. **Financial Temporal Sequences (Event-Based Filing Trajectories vs. Daily Repetition):**
   - `phase8_financial_facts.parquet` (`2014–2023`) contains **`12,020` unique filings** (`10-Q`: `8,985`, `10-K`: `2,993`, `10-Q/A`: `23`, `10-K/A`: `19`) across `305` companies (`min = 19, median = 40, max = 51` filings/company).
   - As of `2019-01-02` close, **`303/305` companies** already have `3–22` (median `20`) prior filings from `2014–2018`.
   - **Per-Filing Concept Availability (`12,020` filings):** `Assets 100.0%`, `NetIncome 97.6%`, `EPS 95.8%`, `Revenues 87.4%`, `OCF 84.1%`, `OperatingIncome 76.0%`, `LongTermDebt 65.8%`, `Liabilities 65.0%` (`100%` w/ identity), `CostOfRevenue/GP 56.7%`.
   - **Design Verdict:** **Event-based filing sequences** (`K = 8..16` chronological prior filings `[f_1..f_K]` with `acceptance_timestamp <= T_close`, Δdays / `filing_age_days`, `is_amended`, and missingness masks) are strictly superior to copying quarterly ratios across ~63 daily rows, avoiding redundant zero-change timesteps and naturally encoding fundamental acceleration/deceleration.
3. **Target Balance & Software Constraint:**
   - Sector-neutral binary direction (`target_sec_excess_{H}d > 0`) is naturally well-balanced: `49.58%` (`5d`), `49.14%` (`21d`), `48.69%` (`63d`), vs raw return drift `54.35%..57.99%`.
   - **Compute / Package Reality:** Machine has `Windows 11`, `Python 3.14.6`, **`12` CPU cores**, `15.27 GB` RAM, NO GPU reported (`torch` and `tensorflow` are **NOT INSTALLED**; `sklearn 1.9.0` & `xgboost 3.4.1` are installed). Confirm Python 3.14 PyTorch wheel availability (or use a Python 3.12 CPU venv) before Phase 8R.3A.2.

### Findings & Interpretation
1. **Positive:** Purged evaluation across `5d` and `21d` is clean, fast, and mathematically consistent; moving from `5d` to `21d` lifts market tree IC/IR (`hist_gbr__m_market_only` Dev IC `+0.04132`, `p = 0.0017`; Bench MTM Sharpe `+0.82`, Net `@20bps = +0.64`) as staggered `1/21` rebalancing drops 1-way turnover from `27.8%` to `4.0%–6.7%`.
2. **Negative:** Static cross-sectional financial snapshots (`m_financial_specialist`) still show **zero consistent standalone edge** across `5d` and `21d`, and naively concatenating static financial ratios into trees (`m_combined`) significantly **degraded** dev performance at `5d` (`p = 0.0166–0.0434`), `21d` (`p = 0.0107–0.0372`), and `63d` (`p <= 0.0110`).
3. **Unexpected:** (a) Naive forward-spread division `ls_spread_Hd / H` creates severe volatility smoothing and fake `GSh = +3.6..+9.6`; true MTM restores realistic `6%–15%` vol and modest Sharpe (`<= +1.00`). (b) Company-grouped slicing in legacy `evaluate_phase8.py` altered Ridge tuning once fixed. (c) `ElasticNet` repeatedly collapsed (`std = 0`) on `5d`/`21d` benchmarks.
4. **Conclusion & Hypothesis Impact:** Static single-snapshot financial levels hurt or add noise even at `21d`/`63d` under conventional trees/linear models. Testing whether **temporal trajectories** (multi-quarter YoY/QoQ fundamental momentum + market sequence dynamics) unlock signal requires a sequence encoder, keeping nonlinear market `21d` (`hist_gbr__m_market_only`, Bench MTM Sharpe `+0.82`) as our strict conventional benchmark to beat.

### Recommended First Temporal Architecture (`Phase 8R.3A.2`)
- **Recommendation: Compact `GRU` First** (followed by `TCN` / `LSTM`; **Transformers kept deferred/experimental**).
- **Rationale:**
  1. Shorter filing sequences (`K = 8..12` filings) and trailing daily market windows (`L = 20..60` sessions) suit `GRU`'s lower parameter count (2 gates vs LSTM's 3), reducing overfitting on `~71k–192k` noisy observations (`effective_n ~ 32–71` months).
  2. **Significantly faster on 12-core CPU** (~`25–35%` fewer matrix ops per step than LSTM), enabling full purged walk-forward sweeps within zero-budget CPU constraints.
  3. Cleanly supports **dual-branch late fusion**: a compact `GRU` over `L=60` daily market features concatenated/gated with an event-based `GRU` (or `TCN` block) over the last `K=8–12` chronological `10-K`/`10-Q` filings, trained end-to-end against `21d` `target_sec_excess_21d`.

---

## H. Validation and Reproducibility

- **Commands Executed After Final Code Edits:**
  1. `cd project; python scripts/evaluate_phase8r3a1.py` (`1039.1s`, exit code `0`) + MTM/block enrichment (`57s`, exit code `0`). Observed warnings: `sklearn` `ConvergenceWarning` on low-alpha `ElasticNet` (`alpha = 1e-4`, `m_combined` / `m_market_only`).
  2. `cd project; python -m pytest tests/test_phase8r3a1_methodology.py tests/test_phase8r2_remediation.py tests/test_phase8_experiments.py tests/test_phase8r_acceptance.py tests/test_phase8r1_final_verification.py tests/test_phase8i_integration.py tests/test_runtime_inference_trace.py tests/test_api.py -v` -> **`82 passed, 0 failed, 0 skipped`** (`29.23s`; `1 StarletteDeprecationWarning` on `httpx`).
  3. `cd project; python -m pytest tests/test_phase5l_screener_api.py tests/test_phase6_capability_contract.py tests/test_phase6_market_layer.py tests/test_phase6_prediction_research.py -v` -> **`68 passed, 0 failed, 0 skipped`** (`26.90s`; `1 StarletteDeprecationWarning` on `httpx`).
  - **Total Backend Verification:** **`150 passed / 0 failed / 0 skipped`** across `12` test files *(Antigravity-executed; not yet externally reviewed)*.

---

## I. File-Level Change Log

- **Created Code & Tests:**
  - [phase8r3a1_methodology.py](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/src/models/phase8r3a1_methodology.py)
  - [evaluate_phase8r3a1.py](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/scripts/evaluate_phase8r3a1.py)
  - [test_phase8r3a1_methodology.py](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/tests/test_phase8r3a1_methodology.py) (`8` tests)
- **Generated Data & Manifests (`data/processed/research/phase8/`):**
  - `phase8r3a1_experiment_manifest.json` (`2,524` B) & `phase8r3a1_experiment_results.json` (`599,054` B)
  - `phase8r3a1_predictions_5d_development.parquet` (`9,189,963` B) & `phase8r3a1_predictions_5d_benchmark_2022_2023.parquet` (`6,869,394` B)
  - `phase8r3a1_predictions_21d_development.parquet` (`8,850,261` B) & `phase8r3a1_predictions_21d_benchmark_2022_2023.parquet` (`7,350,415` B)
  - `phase8r3a1_predictions_63d_development.parquet` (`7,025,341` B) & `phase8r3a1_predictions_63d_benchmark_2022_2023.parquet` (`6,702,075` B)
- **Documentation Created/Updated:**
  - [PHASE_8R3A1_HANDOFF.md](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/docs/phase_reports/PHASE_8R3A1_HANDOFF.md), [PHASE_REPORT_INDEX.md](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/docs/phase_reports/PHASE_REPORT_INDEX.md), [PROJECT_ROADMAP_AND_FINDINGS.md](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/docs/PROJECT_ROADMAP_AND_FINDINGS.md)
- **Preserved Invariants:** `data.zip` SHA-256 `099AE000F5DE877C70958F2DFEA7011374C25FA86AC3BBC585B84634B4FA44C2` untouched; all legacy `phase8_*` and `phase8r2_*` artifacts untouched; zero edits to Phase 8R.2 feature code (`financial_reports.py`, `build_phase8_dataset.py`, `evaluate_phase8.py`), UI, or API; HEAD unchanged at `34afff46a9b2fd743117ed598b5b0087c6c67af2`; `.env` ignored by `.gitignore:2`.

---

## J. Decisions and Unresolved Work

- **Accepted:** Standardized `P = H` skipped sessions + purged chronological inner splits + `L = H - 1` HAC + unsmoothed daily MTM / non-overlapping block Sharpe; designate `21d` `hist_gbr__m_market_only` as primary conventional baseline; tag `63d` on `2019–2023` strictly `EXPLORATORY_UNDERPOWERED`.
- **Deferred / Open:** (1) `GRU` / `LSTM` / `TCN` implementation (**Phase 8R.3A.2**), (2) extending PIT dataset to `2015–2023` if confirmatory `63d` testing is desired, (3) recovering `2020–2023` Form 8-K events, (4) fixing `PredictionResearchTab.jsx`, `ModelLabTab.jsx`, and `src/api/service.py` Phase 8R.2+ wiring, (5) `torch` / Python 3.14 runtime check before Phase 8R.3A.2.

---

## K. Recommended Next Phase

1. **Immediate Next (`Phase 8R.3A.2` — Dual-Branch `GRU` Prototype After Review Approval):** Build a compact sequence builder (`L=60` daily market + `K=8–12` event-based SEC filings) targeting `21d` `target_sec_excess_21d` under identical Phase 8R.3A.1 purged folds & MTM Sharpe accounting, testing strictly against `hist_gbr__m_market_only` (Bench IC `+0.03286`, MTM GSh `+0.82`) and `ridge__m_market_only`. Verify Python 3.14 / PyTorch CPU install (or local Python 3.12 venv) first.
2. **Must Not Start Yet:** Phase 9 (Financial News), live EDGAR polling, or model deployment.

---

## L. Final Handover Summary

Phase 8R.3A.1 audited `evaluate_phase8.py` (catching and fixing company-grouped inner tuning splits, a 4-vs-5 Fold 1 purge asymmetry, hardcoded `L = 4` lags, and `H`-day spread volatility smoothing) and established a strict multi-horizon benchmark across `Ridge`, `ElasticNet`, `HistGBR`, and `RandomForest` at `5d`, `21d` (confirmatory dev / reused `2022–2023` benchmark), and `63d` (`EXPLORATORY_UNDERPOWERED`). Across `21d`, nonlinear market trees reach Dev IC `+0.041..+0.045` ($p \le 0.0017$) and Bench MTM Sharpe `+0.82` (`Net @20bps = +0.64`), while static financial ratios (`m_financial_specialist`, `m_combined`) still fail to beat market-only baselines. All `150` backend tests pass (`0` failures), temporal sequence data is confirmed ready (`100%` market coverage with 2018 warmup; `12,020` SEC filings `2014–2023`), and a compact `GRU` (`21d`, dual-branch market + event-filing) is recommended next in Phase 8R.3A.2 upon ChatGPT & user approval.
