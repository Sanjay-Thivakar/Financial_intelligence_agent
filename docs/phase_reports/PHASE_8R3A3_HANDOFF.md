# Phase 8R.3A.3 — Controlled Financial Feature Engineering & Incremental Predictive Value Handover Report

**Generated For:** Independent Engineering Review & Project Continuity (ChatGPT / Senior Research Review)  
**Repository:** `project/` (Branch: `master`, HEAD: `34afff46a9b2fd743117ed598b5b0087c6c67af2`)  
**Zero-Budget Mandate:** \$0.00 / ₹0.00 spent (existing local SEC XBRL archives & open-source CPU libraries only; zero paid APIs/estimates)

---

## A. Phase Identification

- **Phase / Sub-Phase Identifier:** `Phase 8R.3A.3` *(Controlled Financial Feature Engineering & Incremental Predictive Value)*
- **Title:** Point-in-Time QoQ/YoY Financial Changes, Deterioration Indicators, and Periodic SEC Filing-Event Signals on `target_sec_excess_21d`
- **Completion Date:** `2026-12-15`
- **Status:** `ACCEPTED WITH LIMITATIONS` *(Experiment cleanly executed, tested, and audited; Empirical Decision: **Option C — Formally close the Financial Reports modeling research branch without further architecture experiments**)*
- **Relationship to Larger Project:** Final targeted research experiment under **Component 2 (Financial Reports Intelligence)** following Phase 8R.2 ([PHASE_8R2_HANDOFF.md](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/docs/phase_reports/PHASE_8R2_HANDOFF.md)), Phase 8R.3A.1 ([PHASE_8R3A1_HANDOFF.md](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/docs/phase_reports/PHASE_8R3A1_HANDOFF.md)), and Phase 8R.3A.2 ([PHASE_8R3A2_HANDOFF.md](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/docs/phase_reports/PHASE_8R3A2_HANDOFF.md)). Resolves the Component 2 research gate before fixing pre-existing UI/API display bugs and unlocking **Component 3 / Phase 9 (Financial News Intelligence)**.

---

## B. Objective and Motivation

### Problem Statement & Prior State
Three earlier milestones failed to find reliable predictive value in static SEC XBRL accounting levels or chronological filing trajectories:
- **Phase 8R.2 (`5d` Ridge):** Remediated financial ratios yielded Holdout Specialist IC `+0.00011` (`p = 0.9881`) and degraded Market+Financial Combined predictions (`Dev ΔIC = -0.01147, p = 0.0372`).
- **Phase 8R.3A.1 (`5d/21d/63d` Ridge/ElasticNet/HistGBR/RandomForest):** Nonlinear `HistGradientBoostingRegressor` and `RandomForestRegressor` on Market-Only features (`A_market_only`) reached strong `21d` Dev IC (`+0.04132, p = 0.0017` and `+0.04487, p = 0.0004`), whereas static Financial-Only (`B`) and Combined (`C`) systematically degraded tree performance.
- **Phase 8R.3A.2 (`21d` GRUs):** `FinancialEventGRU` (`K = 10` filings) and `DualBranchGRU` failed to beat conventional `21d` Market-Only trees (`gru_financial_only` Dev IC `-0.00905`, `gru_dual_branch` `-0.00337`; zeroing financial latent state improved performance).

### Motivating Question
Static fundamental levels (`Assets`, `ROE`, `Margins`) vary primarily across industries and slow balance-sheet regimes rather than short-horizon equity mispricing. Phase 8R.3A.3 tested whether representing periodic SEC reports through **changes, surprises, deterioration signs, and filing-event timing** unlocks incremental predictive power on `target_sec_excess_21d` beyond the `21d` Market-Only baseline (`Ridge`, `HistGBR`, `RandomForest`).

---

## C. Scope and Approach

### Included Scope
1. Comprehensive local SEC financial & Form 8-K data-availability audit distinguishing raw files, extracted XBRL facts, standalone quarter reconstructions, and model features.
2. Controlled implementation of **34 strictly point-in-time engineered features** across three families:
   - **Family A (`19` features):** Consecutive QoQ & same-quarter YoY changes plus earnings-quality divergences.
   - **Family B (`9` features):** Economic deterioration & improvement indicators (`< 0` / `> 0` fixed signs, no validation/benchmark threshold tuning).
   - **Family C (`6` features):** Periodic SEC filing-event intelligence (`10-K`/`10-Q`/`10-K/A`/`10-Q/A` age, filing type, amendment indicator, cadence, and prior-period revision ratio).
3. Matched `21d` purged chronological evaluation across Modalities **A–G** plus targeted **QoQ-only** and **YoY-only** ablations, `HistGBR` out-of-sample permutation importance stability, and feature-correlation diagnostics.

### Explicit Exclusions
- No GRUs, LSTMs, TCNs, or Transformers.
- No Phase 9 / Financial News or NLP sentiment implementation.
- No live ingestion or `BUY`/`HOLD`/`SELL` production-facing inference changes.
- No frontend or API edits.
- No Git commits/pushes and zero mutations to `data.zip` or prior `phase8*` / `phase8r2*` / `phase8r3a1*` / `phase8r3a2*` artifacts.

---

## D. Detailed Implementation

Implemented in [financial_reports_engineered.py](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/src/features/financial_reports_engineered.py) (`Phase8EngineeredFinancialEngine`) and evaluated via [evaluate_phase8r3a3.py](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/scripts/evaluate_phase8r3a3.py):

1. **Unit, Metadata & Deduplication Guards:**
   - Filters monetary facts strictly to `unit == "USD"` (removing `2` `EUR` rows from `SLB`/`IR`) and per-share facts to `USD/shares`.
   - Ignores XBRL metadata `fiscal_year` (found `80` corrupted rows with `fy < 2000` or `> 2025`, e.g., `1215`) and aligns fiscal periods strictly using parsed `(period_start, period_end)` dates.
   - Deduplicates `(company_id, accession_number, _group, _bucket, _ps_ord, _pe_ord)` retaining preferred canonical GAAP tag priority (`TAG_PRIORITY`).
2. **Chronological Incremental PIT State Machine (`_build_company_timeline`):**
   - Processes each company's unique SEC accessions in strict `(acceptance_timestamp, accession_number)` order.
   - Tracks `first_stock_val` / `first_flow_val` vs `latest` values as of filing `k` so retrospective comparative restatements in later filings do **not** leak backward into earlier sessions, while emitting `fin_evt_metric_revision_ratio` exclusively at and after the revising filing's acceptance timestamp.
   - Query-time session cutoff uses `get_market_close_utc(T, "16:00:00")` (DST-aware EST UTC-5 / EDT UTC-4) via binary search (`np.searchsorted(..., side="right")`), with explicit `filed_date < trading_date` quarantine if any `00:00:00Z` ambiguous row exists.
3. **Standalone Quarter (`3M`) Reconstruction (`reconstruct_standalone_quarters`):**
   - Cash flows (`NetCashProvidedByUsedInOperatingActivities`, `CapEx`) are reported `3M` in Q1 and cumulatively YTD (`6M`, `9M`, `12M`) in Q2–Q4 (`72.7%` of panel OCF observations required YTD reconstruction).
   - Income items (`Revenues`, `GrossProfit`, `OperatingIncomeLoss`, `NetIncomeLoss`) report direct `3M` in Q1–Q3 and `12M` in `10-K`; Q4 (`10.9%` of panel Revenue observations) is reconstructed as `12M - 9M` (or fallback `12M - sum(Q1..Q3)`).
   - Cumulative subtraction is permitted **only** when cumulative periods share the same fiscal-year start (`abs(ps_curr - ps_prev) <= 5` days) and the differenced quarter spans `60..125` calendar days. Raw `6M`/`9M`/`12M` figures are never treated as standalone quarters.
4. **Denominator & Fiscal-Gap Safeguards:**
   - Percentage growth (`safe_growth_rate`) requires strictly positive lagged base `> $100,000` (`MIN_SCALE_USD`), returning `NaN` with status `invalid_denominator` on zero/negative denominators rather than generating infinite or sign-flipped growth rates.
   - Cash-flow & divergence changes normalize differences by `Assets_latest` (`> $1,000,000` floor).
   - **QoQ alignment** requires `60 <= (pe_t - pe_{t-1}) <= 125` days; **YoY alignment** requires `330 <= (pe_t - pe_{t-4}) <= 400` days; skipped quarters yield `NaN` rather than cross-year chaining.

---

## E. Data and Methodology

### 1. Financial Data Availability Audit (`phase8r3a3_data_coverage_audit.json`)
- **Cohort Coverage:** All **`305`** companies in `phase8_financial_facts.parquet` (`526,209` XBRL rows, `12,020` unique periodic accessions, `filed_date` `2014-01-02` to `2023-12-22`, **`0`** missing `acceptance_timestamp`, **`0`** midnight-UTC rows).
  - Companies with `10-Q`/`10-Q/A`: **`305 / 305`** (`339,478` `10-Q` + `801` `10-Q/A` rows).
  - Companies with `10-K`/`10-K/A`: **`305 / 305`** (`184,709` `10-K` + `1,221` `10-K/A` rows; mean `39.4` filings/company, min `19`).
  - *Corporate lifecycle exceptions preserved without fabrication:* `8` acquired firms cease before `2023-06` (`TIF`, `VAR`, `CERN`, `ALXN`, `ETFC`, `CXO`, `INFO`, `MYL`) and `6` NewCo/spinoffs start after `2016` (`FTV`, `IR`, `LIN`, `AVGO`, `CI`, `DIS`).
- **Empirical YTD-to-3M Reconstruction Accuracy (where BOTH cumulative YTD and direct 3M exist on identical period):**
  - `Revenues`: Q2 `97.86%` (`n = 1,637`), Q3 `98.52%` (`n = 1,620`) within `< 1%` of direct `3M`.
  - `OperatingIncomeLoss`: Q2 `97.50%` (`n = 2,525`), Q3 `97.85%` (`n = 2,516`) within `< 1%`.
  - `NetIncomeLoss`: Q2 `98.79%` (`n = 2,971`), Q3 `98.72%` (`n = 2,964`) within `< 1%`.
  - `NetCashProvidedByUsedInOperatingActivities`: Q2 `98.91%` (`n = 92`), Q3 `98.91%` (`n = 92`) within `< 1%`.
- **Form 8-K Coverage Investigation:**
  - `phase6_9c_8k_events_consolidated_v2.parquet` genuinely ends on **`2020-06-15`** (`9,571` rows, `2018-01-02` to `2020-06-15`).
  - Inspecting local `data/raw/sec/submissions/CIK*.json` (`305 / 305` files present) alongside v2 consolidated events reveals **`257 / 305` companies complete across `2018–2023`**, while **`48 / 305` companies (`15.7%`)** — systematically skewed toward large-cap and mega-bank heavy filers (`ACN`, `AMZN`, `BAC`, `C`, `GS`, `CRM`, `GOOG`, etc.) — exceed SEC's 1,000-entry `filings.recent` buffer and overflow into un-fetched paginated `filings.files` archive JSONs, leaving a post-`2020-06-15` blind gap.
  - **Decision:** Explicitly **defer un-paginated Form 8-K modeling** rather than introducing size-skewed 8-K missingness bias or downloading 48 external SEC archive sets; evaluate **Modality F (`Filing-Event Intelligence`)** using the 100%-complete `305/305` `10-K`/`10-Q` accession stream (`phase8_financial_facts.parquet`).

### 2. Evaluation Panel, Features & Splits (`phase8r3a3_feature_manifest.json`)
- **Dataset & Matched Cohort:** Extracted `34` PIT features across all `327,103` panel rows in `22.12s` (`SHA-256` preserved: `414d21cb...`), yielding **`301,236` identical `21d`-eligible observations across `293` companies** (`99,803` Dev pooled across `421` dates in `4` expanding 21d-purged semi-annual folds `2020–2021`; `105,201` Reused `2022–2023` Benchmark across `458` dates).
- **Missingness Classification Breakdown (Structured Accounting Reasons vs Random Missingness):**
  - `fin_rev_growth_yoy` (`98.2%` valid): `8,291` `not_applicable`, `5,307` `not_yet_reported`, `1,101` `genuinely_unavailable`, `145` `invalid_or_unreconstructable`.
  - `fin_gp_change_yoy` (`67.3%` valid): `96,092` `not_applicable` *(financials/utilities without GAAP GrossProfit or COR)* vs only `965` `invalid_or_unreconstructable`.
  - `fin_roe_chg_yoy` (`88.3%` valid) & `fin_debt_to_eq_chg_yoy` (`69.5%` valid): `35,338` and `62,553` `invalid_or_unreconstructable` *(zero/negative equity or zero long-term debt denominators cleanly isolated)*.
- **Preprocessing & Models:** `SimpleImputer(strategy="median", keep_empty_features=True)` + `StandardScaler()` fitted strictly inside purged inner tuning (`21d` gap) and refitted inside outer fold training slices; identical `MODEL_GRIDS` and `RANDOM_SEED = 42` for `ridge`, `hist_gbr`, and `random_forest` as Phase 8R.3A.1.

---

## F. Experiments and Results *(21-Day Primary Target `target_sec_excess_21d`, Newey–West `L = 20`)*

### 1. Pooled Development Walk-Forward Results (`2020–2021`, `99,803` rows, `421` dates)

| Model Key (`Family__Modality`) | Features | Pooled Dev IC (`p`, `IR`) | Pos Folds (`F1..F4` ICs) | RMSE | MTM GSh (`N10 / N20 / N30 Sh`) | Emp 1-Way TO (`MDD`) | Block Sh (`n=21`) | Paired $\Delta\text{IC}$ vs Mkt (`NW t`, `p`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`ridge__A_market_only`** | `15` | `+0.00961` (`0.5649`, `+0.068`) | `4/4` (`+.011,+.011,+.006,+.010`) | `0.1060` | `+0.25` (`+.19 / +.13 / +.07`) | `5.94%` (`-28.40%`) | `+0.63` | *(baseline)* |
| `ridge__B_fin_engineered_only` | `34` | `-0.00184` (`0.8861`, `-0.022`) | `1/4` (`-.017,+.055,-.029,-.018`) | `0.1062` | `-0.04` (`-.15 / -.26 / -.36`) | `3.73%` (`-13.11%`) | `-0.21` | `-0.01145` (`-0.57`, `0.5685`) |
| `ridge__C_market_plus_qoq_yoy` | `34` | `+0.00057` (`0.9719`, `+0.005`) | `1/4` (`-.003,+.032,-.023,-.004`) | `0.1062` | `+0.17` (`+.12 / +.07 / +.02`) | `4.62%` (`-23.49%`) | `+0.04` | `-0.00904` (`-0.80`, `0.4223`) |
| `ridge__D_market_plus_deterioration` | `24` | `+0.00718` (`0.6721`, `+0.056`) | `2/4` (`+.030,+.036,-.009,-.028`) | `0.1061` | `+0.26` (`+.20 / +.15 / +.10`) | `4.87%` (`-23.80%`) | `+0.50` | `-0.00243` (`-0.21`, `0.8326`) |
| `ridge__E_market_plus_all_fin_eng` | `43` | `-0.00103` (`0.9483`, `-0.009`) | `2/4` (`+.010,+.036,-.027,-.024`) | `0.1062` | `+0.18` (`+.13 / +.08 / +.03`) | `4.46%` (`-21.89%`) | `+0.22` | `-0.01064` (`-0.81`, `0.4184`) |
| `ridge__F_market_plus_filing_events` | `21` | `+0.00844` (`0.6011`, `+0.064`) | `3/4` (`+.021,+.007,-.009,+.014`) | `0.1061` | `+0.28` (`+.22 / +.15 / +.08`) | `5.96%` (`-24.35%`) | `+0.62` | `-0.00117` (`-0.17`, `0.8615`) |
| `ridge__G_market_plus_all_eng_and_events` | `49` | `+0.00202` (`0.8956`, `+0.017`) | `2/4` (`+.015,+.029,-.023,-.013`) | `0.1063` | `+0.21` (`+.16 / +.10 / +.04`) | `4.59%` (`-21.00%`) | `+0.27` | `-0.00759` (`-0.57`, `0.5676`) |
| **`hist_gbr__A_market_only`** | `15` | **`+0.04132` (`0.0017`, `+0.381`)** | **`4/4` (`+.073,+.021,+.012,+.059`)** | `0.1068` | **`+0.95` (`+.87 / +.79 / +.71`)** | `5.69%` (`-13.44%`) | **`+0.55`** | *(baseline)* |
| `hist_gbr__B_fin_engineered_only` | `34` | `+0.00673` (`0.5960`, `+0.086`) | `3/4` (`+.014,-.031,+.026,+.019`) | `0.1073` | `-0.10` (`-.20 / -.29 / -.38`) | `3.52%` (`-11.56%`) | `-0.79` | `-0.03459` (`-1.87`, `0.0617`) |
| `hist_gbr__C_market_plus_qoq_yoy` | `34` | `+0.00393` (`0.8054`, `+0.037`) | `3/4` (`+.003,-.050,+.053,+.012`) | `0.1074` | `+0.08` (`+.03 / -.03 / -.08`) | `4.01%` (`-16.77%`) | `-0.86` | `-0.03739` (`-1.88`, `0.0609`) |
| `hist_gbr__D_market_plus_deterioration` | `24` | `+0.02656` (`0.0319`, `+0.292`) | `4/4` (`+.038,+.019,+.023,+.026`) | `0.1067` | `+0.63` (`+.56 / +.49 / +.42`) | `5.05%` (`-11.73%`) | `+0.24` | `-0.01476` (`-1.07`, `0.2840`) |
| `hist_gbr__E_market_plus_all_fin_eng` | `43` | `+0.00078` (`0.9632`, `+0.007`) | `3/4` (`+.014,-.062,+.042,+.011`) | `0.1074` | `-0.08` (`-.14 / -.20 / -.27`) | `4.03%` (`-18.72%`) | `-0.58` | **`-0.04054` (`-2.06`, `0.0404`)** |
| `hist_gbr__F_market_plus_filing_events` | `21` | `+0.04280` (`0.0026`, `+0.423`) | `4/4` (`+.104,+.025,+.017,+.026`) | `0.1073` | `+0.65` (`+.55 / +.46 / +.37`) | `5.16%` (`-15.34%`) | `+0.31` | `+0.00148` (`+0.14`, `0.8851`) |
| `hist_gbr__G_market_plus_all_eng_and_events` | `49` | `-0.00399` (`0.8180`, `-0.035`) | `3/4` (`+.004,-.065,+.032,+.014`) | `0.1073` | `-0.06` (`-.11 / -.16 / -.22`) | `4.12%` (`-21.43%`) | `-0.95` | **`-0.04531` (`-2.18`, `0.0300`)** |
| `hist_gbr__ABL_market_plus_qoq_only` | `20` | `+0.02614` (`0.1010`, `+0.245`) | `3/4` (`+.047,-.032,+.038,+.052`) | `0.1072` | `+0.06` (`-.01 / -.07 / -.14`) | `4.63%` (`-16.13%`) | `-0.21` | `-0.01518` (`-0.97`, `0.3336`) |
| `hist_gbr__ABL_market_plus_yoy_only` | `29` | `-0.00919` (`0.6362`, `-0.078`) | `3/4` (`+.017,-.109,+.048,+.010`) | `0.1087` | `-0.22` (`-.28 / -.34 / -.40`) | `4.18%` (`-20.51%`) | `-0.96` | **`-0.05051` (`-2.39`, `0.0171`)** |
| **`random_forest__A_market_only`** | `15` | **`+0.04487` (`0.0004`, `+0.422`)** | **`4/4` (`+.048,+.059,+.012,+.059`)** | `0.1061` | **`+0.84` (`+.76 / +.68 / +.61`)** | `5.64%` (`-16.13%`) | **`+0.67`** | *(baseline)* |
| `random_forest__B_fin_engineered_only` | `34` | `+0.00516` (`0.6337`, `+0.074`) | `3/4` (`+.009,+.004,-.000,+.007`) | `0.1061` | `-0.07` (`-.15 / -.22 / -.30`) | `3.25%` (`-18.95%`) | `+0.54` | **`-0.03971` (`-2.58`, `0.0102`)** |
| `random_forest__C_market_plus_qoq_yoy` | `34` | `+0.01739` (`0.1746`, `+0.179`) | `4/4` (`+.017,+.005,+.001,+.046`) | `0.1061` | `+0.41` (`+.35 / +.29 / +.23`) | `4.13%` (`-17.89%`) | `+0.13` | **`-0.02748` (`-2.44`, `0.0149`)** |
| `random_forest__D_market_plus_deterioration` | `24` | `+0.03794` (`0.0014`, `+0.397`) | `4/4` (`+.043,+.057,+.023,+.028`) | `0.1061` | `+0.83` (`+.77 / +.70 / +.63`) | `5.30%` (`-16.75%`) | `+0.69` | `-0.00693` (`-0.67`, `0.5051`) |
| `random_forest__E_market_plus_all_fin_eng` | `43` | `+0.02206` (`0.0889`, `+0.219`) | `4/4` (`+.018,+.017,+.001,+.051`) | `0.1061` | `+0.51` (`+.45 / +.40 / +.34`) | `4.13%` (`-15.25%`) | `+0.28` | `-0.02282` (`-1.86`, `0.0634`) |
| `random_forest__F_market_plus_filing_events` | `21` | `+0.05820` (`0.0001`, `+0.519`) | `4/4` (`+.090,+.046,+.022,+.074`) | `0.1061` | `+1.02` (`+.95 / +.88 / +.81`) | `5.43%` (`-16.47%`) | `+0.60` | `+0.01333` (`+1.41`, `0.1585`) |
| `random_forest__G_market_plus_all_eng_and_events` | `49` | `+0.02115` (`0.1238`, `+0.206`) | `4/4` (`+.004,+.024,+.000,+.054`) | `0.1061` | `+0.44` (`+.38 / +.31 / +.24`) | `4.36%` (`-15.82%`) | `+0.07` | **`-0.02372` (`-1.98`, `0.0484`)** |
| `random_forest__ABL_market_plus_qoq_only` | `20` | `+0.03947` (`0.0011`, `+0.421`) | `4/4` (`+.055,+.031,+.035,+.037`) | `0.1061` | `+0.98` (`+.89 / +.81 / +.72`) | `5.18%` (`-15.83%`) | `+0.54` | `-0.00540` (`-0.55`, `0.5801`) |
| `random_forest__ABL_market_plus_yoy_only` | `29` | `+0.00977` (`0.4102`, `+0.103`) | `2/4` (`+.030,-.020,-.002,+.031`) | `0.1062` | `+0.39` (`+.32 / +.26 / +.19`) | `4.29%` (`-15.54%`) | `-0.10` | **`-0.03510` (`-2.67`, `0.0078`)** |

### 2. Reused Historical Benchmark (`2022–2023`, `105,201` rows, `458` dates — NOT used for selection)

| Model Key (`Family__Modality`) | Bench IC (`p`, `IR`) | RMSE | MTM GSh (`N10 / N20 / N30 Sh`) | Emp 1-Way TO (`MDD`) | Block Sh (`n=22`) | Paired $\Delta\text{IC}$ vs Mkt (`NW t`, `p`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`ridge__A_market_only`** | `+0.01074` (`0.5241`, `+0.082`) | `0.0645` | `+0.43` (`+.29 / +.15 / +.02`) | `6.68%` (`-9.06%`) | `-0.35` | *(baseline)* |
| `ridge__B_fin_engineered_only` | **`-0.02161` (`0.0380`, `-0.321`)** | `0.0647` | `-0.88` (`-1.01 / -1.13 / -1.26`) | `3.24%` (`-12.72%`) | `-0.85` | `-0.03235` (`-1.63`, `0.1037`) |
| `ridge__C_market_plus_qoq_yoy` | `-0.00784` (`0.6899`, `-0.060`) | `0.0646` | `+0.23` (`+.13 / +.02 / -.08`) | `4.80%` (`-9.34%`) | `-0.19` | `-0.01857` (`-1.71`, `0.0875`) |
| `ridge__D_market_plus_deterioration` | `+0.00666` (`0.6560`, `+0.062`) | `0.0645` | `+0.25` (`+.15 / +.06 / -.04`) | `4.84%` (`-12.53%`) | `-0.44` | `-0.00408` (`-0.46`, `0.6459`) |
| `ridge__E_market_plus_all_fin_eng` | `-0.00553` (`0.7144`, `-0.054`) | `0.0646` | `+0.00` (`-.09 / -.18 / -.28`) | `4.28%` (`-11.11%`) | `-0.48` | `-0.01627` (`-1.55`, `0.1227`) |
| `ridge__F_market_plus_filing_events` | `+0.00143` (`0.9302`, `+0.011`) | `0.0645` | `+0.30` (`+.18 / +.06 / -.07`) | `6.27%` (`-11.75%`) | `-0.68` | `-0.00931` (`-1.16`, `0.2476`) |
| `ridge__G_market_plus_all_eng_and_events` | `-0.01064` (`0.4530`, `-0.109`) | `0.0647` | `-0.11` (`-.21 / -.31 / -.41`) | `4.51%` (`-11.20%`) | `-0.78` | `-0.02138` (`-1.71`, `0.0875`) |
| **`hist_gbr__A_market_only`** | **`+0.03286` (`0.1579`, `+0.229`)** | `0.0645` | **`+0.82` (`+.73 / +.64 / +.54`)** | `5.63%` (`-11.30%`) | **`+0.90`** | *(baseline)* |
| `hist_gbr__B_fin_engineered_only` | `-0.00471` (`0.6586`, `-0.069`) | `0.0654` | `+0.07` (`-.04 / -.14 / -.24`) | `2.81%` (`-7.58%`) | `+0.01` | `-0.03758` (`-1.72`, `0.0868`) |
| `hist_gbr__C_market_plus_qoq_yoy` | `+0.00953` (`0.4110`, `+0.121`) | `0.0650` | `+0.36` (`+.25 / +.14 / +.02`) | `4.29%` (`-8.18%`) | `+0.81` | `-0.02333` (`-1.32`, `0.1871`) |
| `hist_gbr__D_market_plus_deterioration` | `+0.03445` (`0.0638`, `+0.304`) | `0.0646` | `+0.79` (`+.69 / +.59 / +.49`) | `5.04%` (`-9.42%`) | `+0.64` | `+0.00159` (`+0.16`, `0.8722`) |
| `hist_gbr__E_market_plus_all_fin_eng` | `+0.01870` (`0.1166`, `+0.238`) | `0.0651` | `+0.59` (`+.48 / +.36 / +.25`) | `4.23%` (`-7.10%`) | `+1.00` | `-0.01416` (`-0.81`, `0.4194`) |
| `hist_gbr__F_market_plus_filing_events` | `+0.02341` (`0.2715`, `+0.177`) | `0.0664` | `+0.78` (`+.68 / +.58 / +.47`) | `5.17%` (`-9.51%`) | `+0.91` | `-0.00945` (`-1.15`, `0.2510`) |
| `hist_gbr__G_market_plus_all_eng_and_events` | `+0.01566` (`0.2619`, `+0.175`) | `0.0652` | `+0.46` (`+.36 / +.27 / +.17`) | `4.12%` (`-9.84%`) | `+0.79` | `-0.01720` (`-1.09`, `0.2774`) |
| `hist_gbr__ABL_market_plus_qoq_only` | `+0.04374` (`0.0137`, `+0.398`) | `0.0644` | `+1.07` (`+.96 / +.86 / +.75`) | `4.77%` (`-7.19%`) | `+1.19` | `+0.01088` (`+1.09`, `0.2759`) |
| `hist_gbr__ABL_market_plus_yoy_only` | `+0.01022` (`0.4948`, `+0.109`) | `0.0652` | `+0.50` (`+.37 / +.25 / +.13`) | `4.29%` (`-6.14%`) | `+0.80` | `-0.02264` (`-1.14`, `0.2535`) |
| **`random_forest__A_market_only`** | `+0.02526` (`0.2438`, `+0.183`) | `0.0645` | `+0.67` (`+.57 / +.46 / +.36`) | `5.95%` (`-10.21%`) | `+0.80` | *(baseline)* |
| `random_forest__B_fin_engineered_only` | `+0.00164` (`0.8950`, `+0.022`) | `0.0646` | `+0.62` (`+.54 / +.45 / +.37`) | `2.63%` (`-10.42%`) | `+0.52` | `-0.02362` (`-1.00`, `0.3189`) |
| `random_forest__C_market_plus_qoq_yoy` | `+0.00954` (`0.5548`, `+0.093`) | `0.0645` | `+0.31` (`+.22 / +.13 / +.04`) | `4.21%` (`-11.07%`) | `+0.48` | `-0.01572` (`-1.22`, `0.2220`) |
| `random_forest__D_market_plus_deterioration` | `+0.02902` (`0.1432`, `+0.232`) | `0.0645` | `+0.89` (`+.78 / +.67 / +.55`) | `5.62%` (`-7.45%`) | `+0.85` | `+0.00376` (`+0.60`, `0.5472`) |
| `random_forest__E_market_plus_all_fin_eng` | `+0.01202` (`0.4022`, `+0.127`) | `0.0645` | `+0.31` (`+.22 / +.13 / +.03`) | `4.30%` (`-10.49%`) | `+0.50` | `-0.01324` (`-1.04`, `0.2968`) |
| `random_forest__F_market_plus_filing_events` | `+0.01542` (`0.4753`, `+0.115`) | `0.0646` | `+0.75` (`+.64 / +.53 / +.42`) | `5.70%` (`-8.69%`) | `+0.90` | `-0.00984` (`-1.38`, `0.1693`) |
| `random_forest__G_market_plus_all_eng_and_events` | `+0.00755` (`0.6452`, `+0.073`) | `0.0645` | `+0.52` (`+.43 / +.34 / +.25`) | `4.36%` (`-10.42%`) | `+0.89` | `-0.01771` (`-1.39`, `0.1655`) |
| `random_forest__ABL_market_plus_qoq_only` | `+0.03581` (`0.0623`, `+0.294`) | `0.0644` | `+0.93` (`+.81 / +.70 / +.59`) | `5.44%` (`-7.74%`) | `+0.98` | `+0.01055` (`+1.33`, `0.1844`) |
| `random_forest__ABL_market_plus_yoy_only` | `+0.01337` (`0.4558`, `+0.117`) | `0.0645` | `+0.52` (`+.43 / +.34 / +.25`) | `4.41%` (`-9.07%`) | `+0.58` | `-0.01190` (`-1.04`, `0.2976`) |

---

## G. Findings and Interpretation

1. **Negative / Null Standalone Signal (`B_fin_engineered_only`):** Even with validated YTD-to-3M reconstruction (`~98–99%` exactness), zero-denominator protection, and strict PIT isolation, standalone financial changes and deterioration indicators produce near-zero or negative IC (`Dev`: `-0.0018` Ridge, `+0.0067` HistGBR, `+0.0052` RF; `Benchmark`: **`-0.0216, p = 0.038`** Ridge, `-0.0047` HistGBR, `+0.0016` RF) and consistently negative Net MTM Sharpe on Development (`-0.29` to `-0.22`).
2. **Systematic Multimodal Degradation From Adding Accounting Changes (`C`, `E`, `G`):** Adding Family A (QoQ/YoY) or combined engineered features to Market features significantly *hurts* Development IC in `HistGradientBoostingRegressor` (`E`: $\Delta = -0.04054, p = 0.0404$; `G`: $\Delta = -0.04531, p = 0.0300$) and `RandomForestRegressor` (`C`: $\Delta = -0.02748, p = 0.0149$; `G`: $\Delta = -0.02372, p = 0.0484$).
3. **Ablation Findings — Why YoY Overfits While QoQ & Filing Events Fail Out-of-Sample Confirmation:**
   - **YoY (`ABL_market_plus_yoy_only`):** Severely degraded Dev IC (`HistGBR`: `-0.00919`, $\Delta = -0.05051, p = 0.0171$; `RF`: `+0.00977`, $\Delta = -0.03510, p = 0.0078$). Slow-moving YoY ratios act as low-frequency 2020 COVID regime/company identifiers rather than generalizable `21d` cross-sectional signals.
   - **QoQ (`ABL_market_plus_qoq_only`):** Damaged Dev far less (`HistGBR` `+0.02614`, `RF` `+0.03947`), and showed `+0.04374` (`HistGBR`) / `+0.03581` (`RF`) on the reused `2022–2023` benchmark — **however**, it still trailed `A_market_only` across Dev (`-0.01518` and `-0.00540`) and its benchmark $\Delta\text{IC}$ was statistically indistinguishable from zero (`p = 0.2759` HistGBR; `p = 0.1844` RF). It cannot be promoted under Dev-only selection rules.
   - **Filing Events (`F_market_plus_filing_events`):** Showed suggestive Dev upside in `RF` (`+0.05820`, $\Delta = +0.01333, p = 0.1585$, driven by Fold 1 COVID), **failed to beat `A_market_only` on Dev MTM Net Sharpe in `HistGBR` (`+0.46` vs `+0.79`)**, and **fell below `A_market_only` across all 3 families on `2022–2023`** (`-0.00931` to `-0.00984`).
4. **Feature Correlation & Permutation Instability:**
   - Several engineered accounting pairs are strongly collinear (`fin_ocf_chg_qoq_assets` vs `fin_fcf_chg_qoq_assets` $r = +0.941$; `fin_net_margin_chg_yoy` vs `fin_roa_chg_yoy` $r = +0.898$; continuous YoY changes vs binary deterioration flags $|r| = 0.72\text{–}0.87$).
   - Cross-modal correlations with market features on `2019–2021` are tiny ($|r| \le 0.122$), confirming backward-looking XBRL filings lack additive short-horizon alpha rather than merely duplicating price signals.
   - `HistGBR` out-of-sample permutation importances in Dev Folds 1–4 are minuscule (`~0.0000–0.0001` RMSE gain) and sign-unstable across folds (e.g., `fin_gp_change_qoq` flips `+0.00041` in Fold 2 to `-0.00022` in Fold 4).

---

## H. Validation and Reproducibility

- **Full Backend Regression & New Test Execution (Executed After Final Edits):**
  `cd project; python -m pytest tests/test_phase8r3a3_financial_features.py tests/test_phase8r3a1_methodology.py tests/test_phase8r2_remediation.py tests/test_phase8_experiments.py tests/test_phase8r_acceptance.py tests/test_phase8r1_final_verification.py tests/test_phase8i_integration.py tests/test_runtime_inference_trace.py tests/test_api.py tests/test_phase5l_screener_api.py tests/test_phase6_capability_contract.py tests/test_phase6_market_layer.py tests/test_phase6_prediction_research.py -v`
  -> **`159 passed, 0 failed, 0 skipped`** (`48.16s`, `1` pre-existing `StarletteDeprecationWarning` on `httpx`), including all `9/9` new tests in [test_phase8r3a3_financial_features.py](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/tests/test_phase8r3a3_financial_features.py) covering QoQ/YoY period alignment, YTD subtraction, unit filtering, deduplication, zero/negative denominators, DST cutoffs, midnight-UTC quarantine, amendment isolation, missingness classification, train-only preprocessing, deterministic replay (`seed = 42`), and artifact preservation.
- **Full Pipeline Reproduction Command:** `python project/scripts/evaluate_phase8r3a3.py` (`980.5s` / `16m 20s` end-to-end on CPU).

---

## I. File-Level Change Log

- **Created Code & Tests:**
  - [financial_reports_engineered.py](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/src/features/financial_reports_engineered.py)
  - [evaluate_phase8r3a3.py](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/scripts/evaluate_phase8r3a3.py)
  - [test_phase8r3a3_financial_features.py](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/tests/test_phase8r3a3_financial_features.py)
- **Created Research Artifacts (`project/data/processed/research/phase8/`):**
  - [phase8r3a3_data_coverage_audit.json](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/data/processed/research/phase8/phase8r3a3_data_coverage_audit.json)
  - [phase8r3a3_feature_manifest.json](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/data/processed/research/phase8/phase8r3a3_feature_manifest.json)
  - [phase8r3a3_experiment_results.json](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/data/processed/research/phase8/phase8r3a3_experiment_results.json)
  - `phase8r3a3_predictions_21d_development.parquet` & `phase8r3a3_predictions_21d_benchmark_2022_2023.parquet`
- **Documentation Created & Updated:**
  - [PHASE_8R3A3_HANDOFF.md](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/docs/phase_reports/PHASE_8R3A3_HANDOFF.md)
  - [PHASE_REPORT_INDEX.md](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/docs/phase_reports/PHASE_REPORT_INDEX.md)
  - [PROJECT_ROADMAP_AND_FINDINGS.md](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/docs/PROJECT_ROADMAP_AND_FINDINGS.md)
- **Preserved:** `data.zip` (`SHA-256: 099ae000f5de877c70958f2dfea7011374c25fa86ac3bbc585b84634b4fa44c2`), all prior `phase8*` / `phase8r2*` / `phase8r3a1*` / `phase8r3a2*` archives, pre-existing working tree (`HEAD: 34afff46a9b2fd743117ed598b5b0087c6c67af2`), and system `.env` hygiene.

---

## J. Decisions and Unresolved Work

### Explicit Section 16 Decision: **Option C**
> **Decision C:** *Engineered periodic financial-report features fail to demonstrate reliable incremental predictive value over the Market-Only baseline (`HistGBR` Dev IC `+0.04132`, Bench `+0.03286`). Formally close the Financial Reports modeling research branch without further architecture experiments (`LSTM`, `TCN`, `Transformer`, or endless ratio fishing).*

### Unresolved / Remaining Engineering Closure Before Phase 9
1. **Component 2 UI / Service Defect Closure (Non-Research Engineering):** Resolve the pre-existing `PredictionResearchTab.jsx` `asOfDate = 2023-12-28` zero-observation defect, dynamic `ModelLabTab.jsx` binding, and `src/api/service.py` pointer updates.
2. **Deferred 2020–2023 Form 8-K Pagination (`48 / 305` heavy filers):** Deferred as a prerequisite for Component 2 periodic XBRL closure; however, downloading SEC paginated `filings.files` + `Exhibit 99.1` press releases will belong naturally inside **Phase 9 (Financial News Intelligence)** if SEC 8-K Exhibit 99.1 is used as the zero-budget corporate event/news corpus.

---

## K. Recommended Next Phase

Await ChatGPT review and formal sign-off on **Closing Financial Reports Research (Option C)** and moving directly to:
1. Fixing the pre-existing Component 2 UI/API display bugs (`Phase 8I/UI cleanup`), and then
2. Opening **Phase 9 — Financial News Intelligence** (where timely unexpected news/press releases and SEC Form 8-K Item/Exhibit 99.1 text represent fresh event shocks rather than 46-day-lagged periodic XBRL statements).

---

## L. Final Handover Summary

Across four rigorously controlled phases (**8R.2 -> 8R.3A.1 -> 8R.3A.2 -> 8R.3A.3**), Component 2 exhausted static ratios (`5d/21d/63d`), linear/tree models (`Ridge`, `ElasticNet`, `HistGBR`, `RF`), sequential neural filing trajectories (`MarketGRU`, `FinancialEventGRU`, `DualBranchGRU`), and PIT QoQ/YoY growth, deterioration, and filing-event features on `301,236` matched observations. Periodic `10-K`/`10-Q` XBRL fundamentals do **not** improve 21-day cross-sectional excess return forecasts beyond `HistGBR` Market-Only (`+0.04132` Dev IC) and consistently degrade nonlinear trees when combined. Closing the Financial Reports modeling branch (`Option C`) ends unproductive feature loops honestly and clears the path for UI bug-fixing and Phase 9 News Intelligence.
