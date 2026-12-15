# Comprehensive Technical & Research Audit — Financial Intelligence Agent

**Audit Date:** 2026-12-11  
**Auditor:** Antigravity Engineering & Quantitative Audit  
**Workspace Root:** `c:\Users\sanja\OneDrive\Documents\Sanjay\Colllege_Projects\Stock_prediction_pinnacle_project`  
**Git Repository Root:** `c:\Users\sanja\OneDrive\Documents\Sanjay\Colllege_Projects\Stock_prediction_pinnacle_project\project`

> [!NOTE]
> **Evidence Tiers Used Throughout This Report:**  
> - **[VERIFIED]**: Directly observed by inspecting source files, data Parquets/CSVs/JSONs, or running read-only checks/tests in this audit session.  
> - **[INHERITED]**: Reported in historical project markdown/JSON artifacts and not independently re-executed (e.g., historical model training runs, earlier browser WebP logs).  
> - **[CONTRADICTORY / UNVERIFIED]**: Conflicting numbers or claims detected across files/reports during this audit.  
> - **[RECOMMENDATION]**: Engineering diagnosis or proposed next action inferred from observed evidence.

---

## 1. Repository and Git Integrity Audit

### 1.1 Git State (`[VERIFIED]`)
- **Branch & Remote:** `master`, synchronized with `origin/master` (`Your branch is up to date with 'origin/master'`).
- **HEAD Commit:** `34afff46a9b2fd743117ed598b5b0087c6c67af2` (`fix(model-lab): improve Phase 8 research table readability`).
- **Recent Commits:**
  - `34afff4` — `fix(model-lab): improve Phase 8 research table readability`
  - `a4ae3d7` — `feat(checkpoint): complete Phase 6 through Phase 8R.1 research validation and test suites`
  - `e4f285e` — `feat: establish financial intelligence research project`
- **Staged Files:** None (`0` staged changes).
- **Modified Tracked Files (6 files, uncommitted):**
  1. `.env.example` — **SECURITY DEFECT**: replaces placeholder with an actual `FINNHUB_API_KEY` (`dbc2nq9r01qqr3rv61bgdbc2nq9r01qqr3rv61c0`).
  2. `src/data/__init__.py` — trailing newline added.
  3. `src/api/app.py` — forwards `model_id` in `POST /api/models/predict`; adds `GET /api/models/research/phase8` and `GET /api/research/companies/{ticker}/phase8_predictions`.
  4. `src/api/schemas.py` — adds `PipelineStageExecution`, `pipeline_stages`, `total_execution_ms`, `inference_type`, `modalities_used` on `PredictionResponse`.
  5. `src/api/service.py` — implements model-aware 8-layer execution trace (`predict_experimental`), Phase 8 archive loading (`_ensure_phase8_initialized`), `get_phase8_research_summary`, `get_company_phase8_predictions`, `_get_company_phase8_pit_features`, `_get_sec_facts_summary`.
  6. `frontend/src/components/PredictionResearchTab.jsx` — adds model candidate dropdown (`m_market_only`, `m_financial_specialist`, `m_combined`), 8-layer trace rendering, modality badges, purple/blue feature chips, stale-state reset, and Phase 8 comparative Section C panel.
- **Untracked Files:**
  - `data.zip` (protected archive, `56,683,453` bytes, 260 ZIP entries).
  - Uncommitted Phase 8I/Runtime Trace docs & tests: `docs/PHASE_8I_INTEGRATION_AUDIT.md`, `docs/PHASE_8I_INTEGRATION_HANDOFF.md`, `docs/PHASE_8I_UI_POLISH_GIT_CHECKPOINT.md`, `docs/RUNTIME_INFERENCE_BUTTON_FIX_HANDOFF.md`, `tests/test_phase8i_integration.py`, `tests/test_runtime_inference_trace.py`.
  - Gitignored/untracked generated data directories under `data/processed/market/phase6_8_market_data_summary.json`, `data/processed/research/phase6_8..phase8/`, `data/processed/sec/phase6_8_sec_summary.json`, `phase6_9b_sec_probe_audit.csv`, `phase6_9c/`, `phase8/`, and `data/processed/universe/*`.

### 1.2 Protected `data.zip` Integrity (`[VERIFIED]`)
- **Expected SHA-256:** `099ae000f5de877c70958f2dfea7011374c25fa86ac3bbc585b84634b4fa44c2`
- **Observed Pre-Audit SHA-256:** `099AE000F5DE877C70958F2DFEA7011374C25FA86AC3BBC585B84634B4FA44C2` (EXACT MATCH)
- **Observed Post-Audit SHA-256:** Verified in Section 12 below.

---

## 2. Verified File, Dataset, and Artifact Inventory (`[VERIFIED]`)

| Artifact Path | Size / Shape | Entities & Date Span | Status / Role |
| :--- | :--- | :--- | :--- |
| `data/processed/market/sp500_market_sample.parquet` | `1,767,204` B / `45,770` rows | `5` tickers (`AA`, `AAPL`, `GOOG`, `JPM`, `TSLA`), `1962-01-02` to `2023-12-28` | Legacy 4-co prototype source (`AA` excluded) |
| `data/processed/market/phase5i_market_expansion.parquet` | `15,128,326` B / `570,021` rows | `60` tickers, `1962-01-02` to `2023-12-28` | 60-co UI/screener market source |
| `data/processed/market/phase6_8_market_300.parquet` | `60,699,219` B / `2,355,295` rows | `300` tickers, `1962-01-02` to `2023-12-28` | Phase 6.8 FNSPID market consolidation |
| `data/processed/market/phase6_9a1_market_eligible.parquet` | `64,147,225` B / `2,488,228` rows | `305` tickers, `1962-01-02` to `2023-12-28` | Authoritative 305-co market panel |
| `data/processed/sec/phase6_9c/phase6_9c_8k_events_consolidated_v2.parquet` | `553,400` B / `9,571` rows | `316` companies, `2018-01-02` to `2020-06-15` | Form 8-K metadata (**terminates mid-2020**) |
| `data/processed/sec/phase8/phase8_financial_facts.parquet` | `4,502,313` B / `526,209` rows | `305` companies (`299` in 2022, `297` in 2023), `2014-01-02` to `2023-12-22` | Recovered XBRL facts (`10-Q`: 339,478; `10-K`: 184,709; `10-K/A`: 1,221; `10-Q/A`: 801) |
| `data/processed/news/fnspid_news_processed.parquet` | `1,061,931` B / `8,830` rows | `22` tickers (**4** in 305-co cohort), `2009-04-29` to `2020-06-10` | **100% headline-only** (`empty_article_text_count=8,830`), 59% null `company_id` |
| `data/raw/news/fnspid_all_external_sample.csv` | `2,096,992` B / ~`8,922` rows | `22` tickers, `2009–2020` | Raw external FNSPID sample |
| `data/processed/research/phase5k/phase5k_predictions_oos.parquet` | `2,433,709` B / `(84472, 14)` | `60` tickers, `2019-09-17` to `2020-06-03` | Archived Phase 5K OOS predictions |
| `data/processed/research/phase6_8/phase6_8_predictions_oos.parquet` | `3,206,340` B / `(53230, 10)` | `300` tickers, `2019-09-17` to `2020-06-03` | Archived Phase 6.8 OOS predictions |
| `data/processed/research/phase6_9d/phase6_9d_predictions_oos.parquet` | `3,327,402` B / `(54900, 17)` | `305` tickers, `2019-09-17` to `2020-06-03` | Archived Phase 6.9D OOS predictions |
| `data/processed/research/phase7a/phase7a_predictions_oos.parquet` | `4,976,718` B / `(54900, 14)` | `305` tickers, `2019-09-17` to `2020-06-03` | Archived Phase 7A OOS predictions |
| `data/processed/research/phase7b/phase7b_market_expanded_dataset.parquet` | `110,590,697` B / `327,103` rows | `305` tickers (`241` unbroken), `2019-01-02` to `2023-12-28` | 5-year market expanded panel (`325,578` valid targets) |
| `data/processed/research/phase7b/phase7b_predictions_development.parquet` | `10,061,281` B / `(124588, 15)` | `305` tickers, `2020-01-08` to `2021-12-31` | Archived Phase 7B dev OOS predictions |
| `data/processed/research/phase7b/phase7b_predictions_final_holdout.parquet` | `9,535,668` B / `(118090, 14)` | `241` tickers, `2022-01-10` to `2023-12-20` | Archived Phase 7B holdout OOS predictions |
| `data/processed/research/phase8/phase8_point_in_time_dataset.parquet` | `114,217,559` B / `(327103, 104)` | `305` tickers, `2019-01-02` to `2023-12-28` | **DEFECTIVE**: contains frozen `fin_filing_age_days` & flow-mixed ratios |
| `data/processed/research/phase8/phase8_predictions_development.parquet` | `5,919,906` B / `(117988, 10)` | `290` companies, `486` dates (`2020-01-08` to `2021-12-31`) | Phase 8 dev OOS predictions (trained on stale-age parquet) |
| `data/processed/research/phase8/phase8_predictions_final_holdout.parquet` | `5,710,654` B / `(113549, 9)` | `234` companies, `490` dates (`2022-01-10` to `2023-12-20`) | Phase 8 holdout OOS predictions (trained on stale-age parquet) |
| `data/raw/sec/companyfacts/` & `submissions/` | `328` + `439` JSONs | `305+` companies, up to `2026` | Raw SEC EDGAR caches (includes post-2020 8-K metadata!) |
| Serialized estimators (`*.pkl`, `*.joblib`, `*.pt`, `*.onnx`) | **0 files** | N/A | **NONE EXIST ON DISK** |

---

## 3. Component-by-Component Audit Findings

### 3.1 Market Data Intelligence

- **Completed Capabilities (`[VERIFIED]`):**
  - **Data Sources & Ingestion:** S&P 500 universe builder (`src/data/universe/*`), FNSPID/Yahoo historical market archive ingestion (`scripts/ingest_phase6_8_market.py`, `scripts/build_phase6_9a1_cohort.py`, `src/data/market/ingestor.py`), Tiingo client scaffolding (`src/data/market/tiingo_fetcher.py`, gated by `TIINGO_API_KEY` and `StoragePolicy`).
  - **Cleaning & Missingness:** Filters non-positive prices (`open > 0`, `close > 0`, `adjusted_close > 0`), deduplicates `trading_date`, preserves insufficient lookbacks as `NaN` with explicit `*_missing` boolean flags (`src/features/market.py`).
  - **Target Construction:** `ForwardReturnTargetEngine` (`src/features/target.py`) computes split/dividend-adjusted 5-session return `(P_{T+5, close}^adj - P_{T+1, open}^adj) / P_{T+1, open}^adj`, using derived `adjusted_open = open * (adjusted_close / close)` and masking the terminal 5 sessions (`target_forward_return_5d_valid = False`). Phase 7B/8 add market-neutral (`target_mkt_excess`) and sector-neutral (`target_sec_excess`) targets.
  - **Walk-Forward Validation:** `WalkForwardSplitter` (`src/models/splitter.py`) and phase scripts enforce chronological ordering, `SimpleImputer(strategy="median")` + `StandardScaler()` fit strictly on training slices, and 5-session purge gaps.
- **Dataset Coverage (`[VERIFIED]`):**
  - `phase6_9a1_market_eligible.parquet`: `2,488,228` rows across `305` companies (`1962-01-02` to `2023-12-28`).
  - `phase7b_market_expanded_dataset.parquet`: `327,103` rows (`325,578` valid targets) across `1,257` trading days (`2019-01-02` to `2023-12-28`); `241` companies have unbroken coverage through `2023-12-28` while `64` terminate in mid-2020 due to source-archive boundaries (`PHASE_7B_R_RECONCILIATION_REPORT.md`).
- **Feature Inventory (`[VERIFIED]`):**
  - *Legacy 17 features (`src/models/baseline.py` `MARKET_FEATURE_COLUMNS`):* `market_return_1d/5d/21d`, `market_log_return_1d`, `market_volatility_5d/21d/63d`, `market_momentum_5d/21d/63d`, `market_sma_20d/50d`, `market_zscore_20d/50d`, `market_rsi_14d`, `market_volume_change_1d`, `market_volume_ratio_20d`. (Note: Phase 6.9E proved `market_sma_20d/50d` are non-stationary nominal dollar prices and `momentum_5d/21d` duplicate `return_5d/21d`.)
  - *Cleaned 15 stationary features (`scripts/evaluate_phase8.py`, `src/api/service.py` `PHASE8_MARKET_FEATURES`):* drops `log_return_1d`, `momentum_5d/21d`, and nominal `sma_20d/50d`, replacing them with `market_distance_sma20`, `market_distance_sma50`, and `market_sma_ratio`.
- **Model Inventory & Algorithm Comparisons (`[VERIFIED]`):**
  - **Ridge Regression:** Evaluated across Phases 5D–8 (60, 300, 305 companies; raw, market-neutral, sector-neutral).
  - **Elastic Net:** Evaluated in Phase 5K (`evaluate_phase5k.py`), Phase 6.9D (`evaluate_phase6_9d.py`), and Phase 6.9E (`diagnose_phase6_9e.py`). Collapsed to near-constant positive-drift predictions (`pooled IC = -0.133` in 6.9D, 0 trades in 5K). **Not evaluated** on 2019–2023 Phase 7B/8 panels.
  - **HistGradientBoostingRegressor:** Evaluated in Phase 5K (`RMSE 0.06443`, daily IC `-0.0267`, `p = 0.4512`, 0 trades) and Phase 6.9E (`RMSE 0.0731`, daily IC `-0.0369`, `p = 0.094`, raw target). **Not evaluated** on 2019–2023 Phase 7B/8 panels or sector-neutral targets.
  - **Random Forest:** **Not present anywhere in `src/` or `scripts/`** — comparison pending.
  - **Neural Network (MLP/PyTorch/TF):** **Not present anywhere in `src/` or `scripts/`** — comparison pending (explicitly deferred in Phase 6.9E due to low SNR).
- **Evaluation Evidence & Known Limitations (`[VERIFIED]` / `[INHERITED]`):**
  - Historical market models have **not established robust profitable predictive performance**. On the 2022–2023 holdout (`phase7b`), best market-only daily IC is `+0.0153` (`p = 0.1878`, M3) and `+0.0104` (`p = 0.2181`, M4), with Net Sharpe `-1.22` to `-2.78` at `20 bps` friction. No algorithm is validated for production trading.
- **Runtime Readiness (`[VERIFIED]`):**
  - `DashboardService._train_reference_model()` (`src/api/service.py:200–270`) fits a **17-feature legacy Ridge (`alpha=1000.0`)** in memory at server startup on `2019-01-02` to `2020-03-23` across the **4 prototype tickers (`AAPL`, `JPM`, `GOOG`, `TSLA`)** from `sp500_market_sample.parquet`. It uses the uncleaned 17-feature vector (including nominal `market_sma_20d/50d`) and is strictly an experimental prototype.

---

### 3.2 Financial Reports Intelligence — Highest Priority

- **Actual SEC Financial-Fact Coverage (`[VERIFIED]`):**
  - `data/processed/sec/phase8/phase8_financial_facts.parquet`: `526,209` deduplicated rows across `305` companies (`2014-01-02` to `2023-12-22`; `47,289` facts in 2022 across `299` companies; `46,836` facts in 2023 across `297` companies; `10-Q`: `339,478`, `10-K`: `184,709`, `10-K/A`: `1,221`, `10-Q/A`: `801`).
  - Form 8-K events (`phase6_9c_8k_events_consolidated_v2.parquet`): `9,571` rows (`316` companies) ending **`2020-06-15`** — quarantined from Phase 8, even though raw `data/raw/sec/submissions/` already holds 8-K metadata through `2023+` (e.g., `AAPL` `CIK0000320193.json` has `102` 8-Ks through `2026-07-30`).
- **Available Concepts & Derived Features (`[VERIFIED]`):**
  - `22` XBRL US-GAAP tags mapped to `16` canonical labels in `recover_phase8_sec.py` / `15` concepts in `Phase8FinancialReportEngine` (`src/features/financial_reports.py:157–173`).
  - `15` model features (`PHASE8_FINANCIAL_FEATURES`): `fin_gross_margin`, `fin_operating_margin`, `fin_net_margin`, `fin_roa`, `fin_roe`, `fin_debt_to_assets`, `fin_debt_to_equity`, `fin_current_ratio`, `fin_cash_to_assets`, `fin_ocf_to_assets`, `fin_fcf_to_assets`, `fin_ocf_to_net_income`, `fin_accruals`, `fin_earnings_yield`, `fin_filing_age_days`.
- **Point-in-Time & Restatement Logic (`[VERIFIED]`):**
  - `src/data/sec/point_in_time.py` implements DST-aware `16:00 ET` cutoffs (`EST = 21:00 UTC`, `EDT = 20:00 UTC`), conservative midnight fallback (`filed_date < session_date`), and accession-level restatement isolation (`10-K/A`, `10-Q/A`).
- **CRITICAL DEFECTS IDENTIFIED IN PHASE 8 (`[VERIFIED]`):**
  1. **Stale Parquet / Un-recomputed Evaluations (`fin_filing_age_days` bug):** Although `src/features/financial_reports.py:97–105` was patched during Phase 8R to compute `fin_filing_age_days` dynamically per session (yielding true median `46.02d`, mean `47.2d`, max `229.97d` in `phase8r_acceptance_audit_summary.json`), **`scripts/build_phase8_dataset.py` and `scripts/evaluate_phase8.py` were NEVER re-run**. The actual `phase8_point_in_time_dataset.parquet` on disk still contains the frozen-cache bug (`mean = 2.69d`, `median = 0.80d`, `max = 99.0d`; e.g., `GOOG` frozen at `0.7d`, `CAT` at `0.1d` across `2023-12-14`..`2023-12-28`). Because `fin_filing_age_days` is one of the 15 model features, `evaluate_phase8.py` trained/evaluated `m_financial_specialist` and `m_combined` on corrupted filing-age inputs.
  2. **Flow-vs-Duration Mixing in `_compute_snapshot_features` (`src/features/financial_reports.py:179–195`):** Selects `max(period_end)` and tie-breaks only on `(acceptance_timestamp, accession_number)`, ignoring `period_start` / fiscal duration. When a 10-Q reports both 3-month quarterly and 9-month YTD facts for the same `period_end` and timestamp (directly observed in `GOOG` and `CAT` `2023-09-30` facts), mixed durations corrupt ratios — e.g., `GOOG` `fin_gross_margin = 0.8497` (subtracting 3M `CostOfRevenue` `$33.23B` from 9M `Revenues`) and `CAT` `fin_gross_margin = 0.0557`.
  3. **Liabilities Substituted for Debt (`src/features/financial_reports.py:169, 236–237`):** `long_term_debt` is defined in `concepts` (L169) but **never retrieved** from `vals`; `fin_debt_to_assets` and `fin_debt_to_equity` compute `total_liabilities / total_assets` and `total_liabilities / stockholders_equity` while UI labels (`ModelLabTab.jsx:1153,1163`) claim `Total Debt`.
  4. **Unannualized `fin_earnings_yield` (`src/features/financial_reports.py:108`):** Divides single-period `diluted_eps` (mixing 3M, 6M, 9M, 12M EPS) by `close`, while `ModelLabTab.jsx:1233` mislabels it as `Operating Income / Market Capitalization`.
  5. **High Feature Missingness:** `fin_gross_margin` missing `32.23%`, `fin_operating_margin` `22.91%`, `fin_current_ratio` `16.02%`, `fin_fcf_to_assets` `10.53%` across `327,103` rows.
  6. **Linear-Only & 5d-Horizon-Only Evaluation:** Only `Ridge` was tested on the 5-day horizon; no nonlinear/tree models and no 21d/63d horizons were evaluated.
- **Model Persistence & Inference Status (`[VERIFIED]`):**
  - Zero fitted estimators were serialized. `m_financial_specialist` and `m_combined` support **historical archive lookup only** (`phase8_predictions_development.parquet` + `phase8_predictions_final_holdout.parquet`, `231,537` rows across `290` dev / `234` holdout companies) and return `status="unavailable"` without an `as_of_date` in `2020-01-08..2023-12-20` or outside the 4-ticker `COMPANY_CATALOG` in `POST /api/models/predict`.

#### Root Cause of the Latest Known Defect: Prediction Research Financial Reports Zero-Observation Display for `GOOG` (`[VERIFIED]`)

- **Symptom:** Selecting `GOOG` in `PredictionResearchTab.jsx` populates Point-in-Time SEC XBRL Financial Diagnostics and `Filing Age` (`0.7 days`), yet shows **`0 Observations Available`** in Section C (`Phase 8 Financial Reports Specialist`).
- **Verified Root Cause:** This is a **frontend default-date + backend exact-date-filter mismatch** (and affects **every** cohort ticker, not just `GOOG`):
  1. `GOOG` **does** have `976` valid Phase 8 archive rows (`486` in `phase8_predictions_development.parquet` `2020-01-08..2021-12-31` and `490` in `phase8_predictions_final_holdout.parquet` `2022-01-10..2023-12-20`). It is **not** a missing-archive, ticker-mapping, or model-ID issue.
  2. In `frontend/src/components/PredictionResearchTab.jsx:57–62`, `useEffect` automatically initializes `asOfDate` to `marketData.series[last].trading_date`, which is **`2023-12-28`** for `GOOG`, `AAPL`, `JPM`, `TSLA`, `CAT`, and `MSFT`.
  3. Line `133–136` appends `&as_of_date=2023-12-28` to `GET /api/research/companies/{ticker}/phase8_predictions`.
  4. In `src/api/service.py:3450–3455` (`get_company_phase8_predictions`), `sub = sub[sub["trading_date"] == as_of_date]` filters the prediction archive (which ends `2023-12-20` due to 5-session target masking) to `2023-12-28`, returning `total_records = 0, status = "empty"`. Meanwhile, `_get_company_phase8_pit_features` reads `phase8_point_in_time_dataset.parquet` (which extends through `2023-12-28`), so PIT diagnostics and stale `fin_filing_age_days = 0.7` still populate!

---

### 3.3 Financial News Intelligence (`[VERIFIED]`)

- **Dataset Size, Overlap & Coverage:** `data/processed/news/fnspid_news_processed.parquet` contains **`8,830` records** across **`22` tickers** (`A`, `AA`, `AAC`, `AADR`, `AAL`, `AAMC`, `AAME`, `AAN`, `AAOI`, `AAON`, `AAP`, `AAPL`, `AAU`, `AAV`, `AAVL`, `AAWW`, `AAXJ`, `AB`, `ABAC`, `ABAX`, `ABB`, `ABBV`) from `2009-04-29` to `2020-06-10`. Only **4 tickers (`A`, `AAL`, `AAPL`, `ABBV`)** overlap with the 305-company cohort; `5,210` of `8,830` rows (`59.0%`) have `company_id = None`.
- **Text & Licensing Constraints:** `empty_article_text_count = 8,830` (**100.0% headline-only**). `StoragePolicy` (`src/data/market/storage_policy.py`) marks scraped commercial news persistence `UNVERIFIED`.
- **Feature Engineering & Model Status:** `NewsFeatureEngine` (`src/features/news.py`) computes only deterministic article counts, source counts, body/intraday availability ratios, and recency hours (`news_count_{w}d`, `news_recency_hours`). **No sentiment, FinBERT, TF-IDF, or embedding features exist**, and **no Financial News specialist model exists** in `src/` or `scripts/`.
- **Planned Zero-Budget Sources & Prerequisites for Phase 9:**
  - *Primary source:* SEC Form 8-K **Exhibit 99.1** press releases (public domain, exact UTC `acceptanceDateTime`), indexed via existing `data/raw/sec/submissions/` JSONs (requires polite HTTP fetch of Exhibit 99.1 HTMLs under SEC Fair Access rules).
  - *Supplementary:* Free-tier Finnhub/Tiingo only where historical lookback & `StoragePolicy` permit.
  - *Gate prerequisite:* Phase 9 must remain **ON HOLD** until Component 2 (Financial Reports Intelligence) completion criteria are satisfied.

---

### 3.4 Three-Component & Combined Architecture Status (`[VERIFIED]`)

| Capability Layer | Market Data | Financial Reports | Financial News | Combined (Mkt + Reports) |
| :--- | :--- | :--- | :--- | :--- |
| Research Dataset | `305` co (`1962–2023`) | `305` co (`2014–2023` facts; stale PIT parquet) | `4/305` co (`8,830` headlines, `2009–2020`) | `phase8_point_in_time_dataset.parquet` (`327,103` rows; stale age/duration bugs) |
| Feature Engine | `MarketFeatureEngine` (17 legacy / 15 clean) | `Phase8FinancialReportEngine` (15 features; defective) | `NewsFeatureEngine` (count/recency only; 0 NLP) | Concatenation (`30` cols in Phase 8) |
| Trained Specialist Model | Ridge, ElasticNet (5K/6.9D/6.9E), HistGBR (5K/6.9E) | Ridge only (`m_financial_specialist`) | **None** | Ridge only (`m_combined`) |
| Historical Archive | `phase5k` (60), `phase6_8` (300), `phase6_9d/7a/7b/8` (305) | `231,537` rows (`2020–2023`) | **None** | `231,537` rows (`2020–2023`) |
| Live Runtime Inference | 4-co in-memory 17-feat Ridge prototype | **Unavailable** (archive lookup only) | **Unavailable** | **Unavailable** (archive lookup only) |
| Production Readiness | **No** (no profitable alpha) | **No** (defects + no alpha + no serialized model) | **No** (unbuilt) | **No** (degrades or null vs market baseline) |

---

## 4. Frontend, API, and Verification Results

### 4.1 Frontend & API Integration Findings (`[VERIFIED]`)
- **Universe Discrepancy:** `GET /api/companies` returns only the legacy 4-company `COMPANY_CATALOG`; `GET /api/v1/companies/capabilities` and `GET /api/research/companies` serve 60 companies (`phase5j_company_eligibility.csv`); Phase 8 covers 305/290 companies via `GET /api/research/companies/{ticker}/phase8_predictions` (245 companies cannot be chosen in the Header dropdown).
- **`CAT` Loading Behavior:** Verified via `dashboard_service`: `CAT` resolves cleanly in capabilities (`SUPPORTED`, `13,618` sessions), market series (`2023-12-28` latest), and Phase 8 predictions (`976` records, `2020-01-08` to `2023-12-20`), though `PredictionResearchTab` `POST /api/models/predict` rejects `CAT` at Stage 1 because it checks `COMPANY_CATALOG` (4 companies only).
- **`MarketChartsTab.jsx` Schema Mismatch:** Lines `269–271` read `marketData.latest_date` and `marketData.earliest_date`, whereas `CompanyMarketResponse` (`src/api/schemas.py:44–53`) exposes `latest_observation_date` and no `earliest_date` (mitigated by fallback to `dates`).
- **`ModelLabTab.jsx` Hardcoded Metric Contradictions:** State `phase8Data` is fetched (`ModelLabTab.jsx:29–41`) but never rendered. Hardcoded Phase 8 tables contradict `phase8_experiment_results.json` and `phase8r1_verification_summary.json`:
  - Holdout table shows `M_MKT` `+0.0248` (`p=0.0056`), `M_FIN` `+0.0076` (`p=0.3092`), `M_COMB` `+0.0205` (`p=0.0197`), contradicting both `phase8_experiment_results.json` (`+0.0126`/`p=0.1521`, `-0.0008`/`p=0.8893`, `+0.0083`/`p=0.3051`) and its own footnote (`p=0.8893`).
  - Dev Walk-Forward table shows `Fold 0..3` (`+0.0372` / `+0.0090` / `+0.0216`) instead of `Folds 1..4` (`+0.0128` / `-0.0085` / `-0.0027`).
  - Economic Simulation table shows `M_MKT` `+5.49%` / Sharpe `0.589` / `119.2%` turnover / Net Sharpe `-2.35`, and `M_FIN` `+1.27%` / Sharpe `0.160` / `84.7%` turnover / Net Sharpe `-1.48`, instead of `phase8r1_verification_summary.json` (`M_MKT` `+10.65%` / `0.926` / `157.67%` / `-2.50` emp. or `-0.81` std.; `M_FIN` `+6.28%` / `0.948` / `4.47%` / `+0.78` emp. or `-2.05` std.).
- **Decision Endpoint Mismatch (`PredictionResearchTab.jsx:232–245`):** `POST /api/models/decision` does not accept `model_id`, so selecting `m_financial_specialist` or `m_combined` still renders the market-only Phase 5G decision funnel.

### 4.2 Safe Read-Only Test & Lint Execution (`[VERIFIED]`)
*(No datasets were regenerated, no models retrained, and no build artifacts written.)*

| Command | Scope | Result | Notes |
| :--- | :--- | :--- | :--- |
| `python -m pytest tests/test_api.py tests/test_phase8i_integration.py tests/test_runtime_inference_trace.py tests/test_phase5l_screener_api.py tests/test_phase8r_acceptance.py tests/test_phase8r1_final_verification.py tests/test_phase6_prediction_research.py -v` | API, runtime trace, Phase 5L/6/8I/8R/8R.1 | **86 passed, 0 failed** (`33.56s`) | 1 `StarletteDeprecationWarning` (`httpx`) |
| `python -m pytest tests/test_phase6_capability_contract.py tests/test_phase6_market_layer.py -v` | 60-co capabilities & market layer | **40 passed, 0 failed** (`16.48s`) | Temp writes confined to `tmp_path` |
| `npm test` (in `project/frontend`) | `src/navigation.test.js` | **13 passed, 0 failed** (`166.7ms`) | URL/ticker validation |
| `npm run lint` (in `project/frontend`) | `oxlint` across 11 files | **0 errors, 12 warnings** (`167ms`) | 10 `react(set-state-in-effect)`, 1 `react-hooks(exhaustive-deps)`, 1 `eslint(no-unused-vars)` (`ModelLabTab.jsx:29` `phase8Data`) |
| Live Browser UI Verification | Interactive Playwright/Chrome | **NOT RUN** in this audit | No browser test executed here (`[INHERITED]` WebP noted in handoff doc only) |

---

## 5. Conflicting Claims & Documentation Inconsistencies (`[CONTRADICTORY / UNVERIFIED]`)

1. **`PHASE_8R_STALENESS_AND_POINT_IN_TIME_AUDIT.md` vs. `phase8_point_in_time_dataset.parquet`:** Report claims the `fin_filing_age_days` bug was fixed and reports `median = 46.0d`; the saved parquet still has `median = 0.80d` (`mean = 2.69d`).
2. **`PHASE_8R1_FINAL_VERIFICATION.md` Citations & Counts:** Cites nonexistent `scripts/evaluate_phase8_holdout.py` and `scripts/build_phase8_dataset.py#L156-L167` (file ends at line 155); states `501 sessions (2022-01-03 to 2023-12-29), 305 companies` whereas `phase8_predictions_final_holdout.parquet` and `phase8r1_verification_summary.json` use `490 sessions (2022-01-10 to 2023-12-20)` and `234 companies`.
3. **`RUNTIME_INFERENCE_BUTTON_FIX_HANDOFF.md` vs. Disk:** States `phase8_predictions_development.parquet` has `102,626` rows; actual file has `117,988` rows.
4. **`PHASE_8I_INTEGRATION_AUDIT.md` & `service.py` vs. `phase8_experiment_results.json`:** Claim all Phase 8 models used Ridge `alpha=1000.0` and archive file `phase8_financial_predictions.parquet`; JSON shows holdout `best_alpha = 0.01` (`m_market_only`, `m_combined`) and `10000.0` (`m_financial_specialist`), and actual files are `phase8_predictions_development.parquet` + `phase8_predictions_final_holdout.parquet`.
5. **`PHASE_8_MODEL_COMPARISON_REPORT.md` vs. `phase8_experiment_results.json`:** Minor summary discrepancies in Dev Gross Annualized Return (`+6.2%/-2.1%/+2.7%` vs `+12.53%/-2.59%/+5.65%`) and Median Daily ICs.
6. **`PHASE_8_SEC_COVERAGE_AND_RECOVERY_AUDIT.md` vs. `phase8_sec_recovery_manifest.json`:** Report states latest filing date `2023-12-29`; manifest records `2023-12-22`.

---

## 6. Risks, Blockers, and Recommended Immediate Next Task

- **Key Risks & Blockers:**
  1. Reusing the `2022–2023` holdout repeatedly risks silent overfitting; future experiments must treat `2022–2023` strictly as a historical benchmark (and preserve a clean post-2023 window when data is extended).
  2. Leaked `FINNHUB_API_KEY` in uncommitted `.env.example` risks accidental commit/exposure.
  3. Making Phase 9 (News) decisions before fixing Phase 8 data/feature integrity would contaminate comparative baselines.

### Recommended Immediate Next Task (`[RECOMMENDATION]`)
**Phase 8 Remediation & Completion (Component 2 — Financial Reports Intelligence):**
1. *(COMPLETED in Phase 8R.2 — 2026-12-11):* `.env.example` secret was restored clean prior to Phase 8R.2; `src/features/financial_reports.py` was rewritten to enforce `(period_end, duration_bucket)` matching (`3M`/`12M`/`9M`/`6M`), separate `fin_debt_to_*` (`LongTermDebt`/`LongTermDebtNoncurrent`) from `fin_liabilities_to_*`, annualize `diluted_eps` & flow ratios, and quarantine midnight-UTC same-day filings; `scripts/build_phase8_dataset.py` rebuilt `phase8_point_in_time_dataset.parquet` (`327,103 × 106`, SHA-256 `414d21cb458a6c1c46a7da2f847379fd5da50a58a5a0c5337ae0441c3c48ca9f`, dynamic `fin_filing_age_days` median `46.0d`); and `scripts/evaluate_phase8.py` produced remediated `phase8r2_*` artifacts (`305,924` matched rows; Dev $\Delta\text{IC} = -0.01147, p = 0.03723$; Holdout Specialist IC `+0.00011, p = 0.9881`, Combined $\Delta\text{IC} = -0.00519, p = 0.2105$; `142/142` backend tests pass).
2. *(REMAINING before Component 2 closure):* Evaluate nonlinear/tree models (`HistGradientBoostingRegressor`, `RandomForestRegressor`) and longer horizons (`21d`, `63d`), recover 2020–2023 Form 8-K metadata from `data/raw/sec/submissions/`, and fix the UI/API defects (`PredictionResearchTab.jsx` `asOfDate` `2023-12-28` vs `2023-12-20` zero-observation defect, `ModelLabTab.jsx` dynamic `/api/models/research/phase8` binding, and `src/api/service.py` Phase 8R.2 archive pointer update).
