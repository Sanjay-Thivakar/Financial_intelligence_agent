# Historical-to-Near-Real-Time Financial Intelligence Architecture

**Document Role:** Authoritative Target System Architecture & Engineering Specification  
**Last Updated:** `2026-12-15`  
**Repository Baseline:** `project/` (Branch: `master`, HEAD: `34afff46a9b2fd743117ed598b5b0087c6c67af2`)  
**Zero-Budget Invariant:** \$0.00 / ₹0.00 spend (public domain & verified free-tier entitlements only)  
**Master Roadmap:** [PROJECT_ROADMAP_AND_FINDINGS.md](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/docs/PROJECT_ROADMAP_AND_FINDINGS.md)

---

## 1. System Overview & Honest Current-State Reality Check

The **Financial Intelligence Agent** is an equity research platform targeting the **S&P 500** that combines three independent information components (**Market Intelligence**, **Financial Reports Intelligence**, and **Financial News Intelligence**) into historically trained, point-in-time validated specialist and fusion models to generate risk-gated **BUY / HOLD / SELL** research signals under periodic near-real-time updates.

### Repository Implementation Reality Matrix
*(Strictly distinguishes verified current repository capabilities from planned future infrastructure.)*

| Capability Area | Current Status in Repo | Verified Evidence on Disk | What Remains Unbuilt |
| :--- | :--- | :--- | :--- |
| **Component 1 — Market Research Pipeline** | `IMPLEMENTED (RESEARCH)` / `PROTOTYPE RUNTIME` | `phase6_9a1_market_eligible.parquet` (`305` co), `MarketFeatureEngine` (`15` clean / `17` legacy), `ForwardReturnTargetEngine` (`5d`/`21d`/`63d`), `HistGBR` Dev IC `+0.04132` (`21d`); startup 4-co `Ridge` prototype in `src/api/service.py` | Serialized approved `HistGBR`/ensemble artifacts; automated live S&P 500 EOD ingestion |
| **Component 2 — Financial Reports Pipeline** | `IMPLEMENTED (RESEARCH)` / `PARTIAL UI-API` / `NULL ALPHA` | `phase8_financial_facts.parquet` (`526,209` rows, `305` co), `Phase8FinancialReportEngine` (`17` static), `Phase8EngineeredFinancialEngine` (`34` PIT QoQ/YoY/deterioration/event), `FinancialEventGRU`; **null/negative incremental value** (`8R.2`, `8R.3A.1`, `8R.3A.2`, `8R.3A.3`) | **Phase 8R.4:** UI/API remediation (`PredictionResearchTab.jsx`, `ModelLabTab.jsx`, `service.py`); live SEC EDGAR polling |
| **Component 3 — Financial News Pipeline** | `PARTIALLY IMPLEMENTED (SCHEMA ONLY)` | `src/data/news/{schema,ingestor,validator}.py`, `src/features/news.py` (counts/recency only), `fnspid_news_processed.parquet` (`8,830` headline-only rows, `4/305` cohort overlap, rejected as primary source) | **Phase 9:** Full-cohort SEC 8-K Ex.99.1 / compliant news corpus, NLP/sentiment features, News specialist model |
| **Multi-Component Fusion (`Mkt + Fin + News`)** | `PLANNED (PHASE 10)` | Two-way `Mkt + Fin` tested in `8R.2`/`8R.3A.1`/`8R.3A.2`/`8R.3A.3` | Out-of-fold 3-component stacking fusion & 7-way ablation (**Phase 10**) |
| **Decision Policy & Risk Funnel** | `IMPLEMENTED (CORE LOGIC)` / `PARTIAL API` | `ThresholdDecisionPolicy`, `TransactionCostModel`, `RiskGateEvaluator` (`src/decision/*`); wired only to 4-co prototype in `POST /api/models/decision` | Model-aware routing for approved 3-component fusion predictions |
| **Near-Real-Time Schedulers, SQLite Logs & Monitoring** | `PLANNED (PHASES 11–13)` | `SECFetcher` (`8 req/s`), `TiingoFetcher` (`daily`), `StoragePolicy` exist as offline batch utilities | Automated polling scheduler, SQLite job/prediction/freshness store, drift & outage monitors |
| **S&P 500 Universe & Exchange Calendar** | `IMPLEMENTED (BATCH HISTORICAL)` | `sp500_universe.parquet`, `NewsIngestor` interval lookup, `MarketCalendar` (`2018–2026` EST/EDT, holidays, `13:00 ET` early closes) | Scheduled S&P 500 constituent sync manifest & live vs historical separation enforcement |

---

## 2. Agreed Three-Component Architecture

Regardless of individual empirical performance, all three components remain permanent pillars of the target architecture:

```text
                    +-------------------------------------------+
                    |      S&P 500 Universe & PIT Calendar      |
                    |  (sp500_universe + MarketCalendar ET/UTC)  |
                    +------+--------------+--------------+------+
                           |              |              |
         +-----------------+              |              +------------------+
         v                                v                                 v
+---------------------+      +-------------------------+      +-------------------------+
| COMPONENT 1: MARKET |      | COMPONENT 2: FINANCIAL  |      | COMPONENT 3: FINANCIAL  |
| OHLCV, Splits/Divs  |      | 10-K/Q/A, XBRL, 8-K     |      | News, 8-K Ex.99.1,      |
| Tech/Vol/Momentum   |      | Ratios, QoQ/YoY, Det.   |      | Events, NLP/Sentiment   |
| Specialist Model    |      | Specialist Model        |      | Specialist Model        |
+----------+----------+      +------------+------------+      +------------+------------+
           |                              |                                |
           | (P_mkt + Freshness)          | (P_fin + Freshness)            | (P_news + Freshness)
           +------------------------------+--------------------------------+
                                          |
                                          v
                    +-------------------------------------------+
                    |   Leakage-Safe OOF Fusion & Freshness     |
                    |   Gate (Partial Disclosure / Suppression) |
                    +---------------------+---------------------+
                                          |
                                          v
                    +-------------------------------------------+
                    | ThresholdDecisionPolicy + Risk Gates      |
                    | -> Research BUY / HOLD / SELL + Audit Log |
                    +-------------------------------------------+
```

1. **Component 1 — Market Intelligence:**
   - *Responsibilities:* Historical and latest valid OHLCV data, corporate actions (`split_factor`, `dividend_cash`), cleaned stationary price/volume/momentum/volatility indicators (`MarketFeatureEngine`), cross-sectional sector-neutral excess return targets (`ForwardReturnTargetEngine`), and Market specialist forecasting (`HistGradientBoostingRegressor` leading conventional baseline).
   - *Entitlement Note:* Existing Tiingo integration (`src/data/market/tiingo_fetcher.py`) targets **daily EOD** prices only; free intraday or streaming market data is **NOT verified or available**.
2. **Component 2 — Financial Reports Intelligence:**
   - *Responsibilities:* SEC Form `10-K`, `10-Q`, `10-K/A`, `10-Q/A`, structured `8-K` item events, US-GAAP XBRL facts, duration-consistent financial ratios (`Phase8FinancialReportEngine`), YTD-to-3M standalone QoQ/YoY changes, zero-threshold deterioration/improvement indicators, and periodic filing-event signals (`Phase8EngineeredFinancialEngine`).
   - *Research Retention Principle:* Phases `8R.2`–`8R.3A.3` established that periodic `10-K`/`10-Q` fundamental ratios, filing trajectories (`GRU`), and QoQ/YoY changes provide **null or negative incremental value** over Market-Only trees (`21d`). This negative finding is preserved honestly as an empirical research result — Component 2 remains a required module of the final agent (for diagnostic transparency, gating, Phase 10 3-way ablations, and 8-K/research paper completeness).
3. **Component 3 — Financial News Intelligence:**
   - *Responsibilities:* Point-in-time historical news, newly published releases, PIT company-to-CIK entity resolution (`NewsIngestor`), event taxonomy classification, sentiment/contextual NLP representations, news recency/intensity features, and a standalone News specialist model (**Phase 9**, unstarted).

---

## 3. Common Point-in-Time Data & Feature Contract

All three components share a unified record schema before feature generation so historical replay and periodic live updates enforce identical zero-lookahead invariants.

### 3.1 Conceptual Cross-Component Schema
Where a timestamp or identifier does not genuinely exist at the source, it **must remain explicitly `NULL`** rather than being backfilled or fabricated.

| Field | Semantics & Rules |
| :--- | :--- |
| `entity_id` / `ticker` | Canonical `US_CIK_<10-digit>` plus normalized exchange ticker at `event_timestamp` |
| `source_name` | Verified provider identifier (`tiingo_eod`, `sec_edgar_xbrl`, `sec_edgar_submissions`, `finnhub_news`, `rss_feed`) |
| `source_record_id` | Native deterministic source key (`accession_number`, URL hash, provider ID) |
| `event_timestamp` | When the underlying real-world corporate/market event occurred (fiscal period end, news event time) |
| `source_published_timestamp` | Vendor-reported publication UTC timestamp (`NULL` if vendor omits intraday time) |
| `source_accepted_timestamp` | Authoritative regulatory intake timestamp (`acceptanceDateTime` UTC for SEC filings; `NULL` for market/news) |
| `retrieval_timestamp` | Exact UTC timestamp when our ingestion adapter fetched the record |
| `processing_timestamp` | Exact UTC timestamp when normalization & validation completed locally |
| `feature_available_timestamp` | Earliest UTC timestamp Inference is allowed to consume derived features (includes dissemination buffer, e.g., `acceptanceDateTime + 5 min` or session-close quarantine for ambiguous/after-hours timestamps) |
| `event_type` | Structured taxonomy (`eod_bar`, `10-K`, `10-Q`, `10-K/A`, `10-Q/A`, `8-K:Item2.02`, `news_headline`, etc.) |
| `raw_data_reference` | Immutable path/hash pointer to cached public/authorized payload (or `"EPHEMERAL_MEMORY_ONLY"` on Starter tiers) |
| `data_quality_status` | Validation state (`VALID`, `QUARANTINED_MIDNIGHT`, `BAD_UNIT`, `OUT_OF_UNIVERSE`, `DUPLICATE_IGNORED`) |
| `provenance` | Structured metadata dict (CIK, accession, form, restatement version, mapping rule) |

### 3.2 Five-Timestamp Temporal Separation & Decision-Time Convention
The architecture strictly distinguishes: (1) event occurrence -> (2) public availability (`source_published` / `source_accepted`) -> (3) system retrieval -> (4) local processing -> (5) `feature_available_timestamp`.
- **US Exchange Decision Calendar:** `MarketCalendar` (`src/features/calendar.py`) governs all US sessions via `ZoneInfo("America/New_York")`, accounting for EDT (`16:00 ET = 20:00 UTC`), EST (`16:00 ET = 21:00 UTC`), NYSE/NASDAQ holidays, and `13:00 ET` early closes (verified `2018–2026`).
- **Parity Guarantee:** Online inference **must invoke the exact Python feature modules** validated in offline research (`MarketFeatureEngine`, `Phase8FinancialReportEngine`, `Phase8EngineeredFinancialEngine`, future `NewsFeatureEngine`) parameterized by frozen `SimpleImputer`/`StandardScaler` state stored alongside the approved model bundle — never reimplemented in separate SQL or frontend scripts.

---

## 4. Historical Training vs. Near-Real-Time Online Workflows

### A. Offline Research & Controlled Training Pipeline
1. Load historical Market (`phase6_9a1_market_eligible.parquet`), SEC (`phase8_financial_facts.parquet` + future 8-K/Ex.99.1), and News (Phase 9) archives.
2. Reconstruct strictly point-in-time snapshots using `feature_available_timestamp <= cutoff_utc(T)`.
3. Generate historical component features (`src/features/*`).
4. Train individual specialist models across chronological expanding/purged folds (`purge >= H` sessions).
5. Generate **strictly out-of-fold (OOF) chronological specialist predictions** across development folds.
6. Train the multi-component **Fusion Model** exclusively on leakage-free OOF specialist predictions (plus permitted availability/uncertainty flags).
7. Execute the full 7-way ablation matrix (`Section 5`) using dependence-aware Newey–West HAC inference and empirical cost simulation.
8. Approve and freeze model checkpoints, preprocessors, feature schema hash, and calibration metadata into `model_registry`.

### B. Near-Real-Time Online Data & Inference Pipeline (Planned Phases 11–13)
1. **Periodic Polling:** Scheduled adapters poll Market (post-EOD publish), SEC (`~5 min` during monitoring windows), and News (`~5 min` within free rate caps).
2. **Validate & Store:** Schema checks, unit guards, duplicate suppression, and PIT timestamp stamping -> store authorized raw/normalized payloads + SQLite job/provenance records (respecting Tiingo Starter ephemeral rules).
3. **Incremental Feature Update:** Recompute features only for affected `company_id`s using frozen training-time transformers.
4. **Freshness Gate:** Classify every component (`CURRENT`..`PROCESSING_FAILED`, `Section 7`).
5. **Inference (No Per-Poll Retraining):** Load frozen approved specialist models -> generate component predictions -> pass through approved Fusion model & `ThresholdDecisionPolicy` -> persist prediction, explanation, component timestamps, and model version to SQLite prediction audit log. Model retraining remains a separate, offline, human-verified release gate.

---

## 5. Multi-Component Specialist & Fusion Architecture

```text
[Market Features] ---------> [Market Specialist] -----> (OOF y_hat_mkt)  --+
[Fin Reports Features] ----> [Reports Specialist] ----> (OOF y_hat_fin)  --+--> [OOF Fusion Meta-Model] -> BUY/HOLD/SELL
[News Features (Ph.9)] ----> [News Specialist] -------> (OOF y_hat_news) --+
```

- **Zero-Leakage Stacking Rule:** The Fusion model may **never** be trained on in-sample specialist fitted values. Only chronological out-of-fold predictions (`P_mkt(t)`, `P_fin(t)`, `P_news(t)`) generated strictly prior to the fusion fold cutoff are eligible inputs.
- **Mandatory Phase 10 Ablation Matrix (Matched Panel, Same Purged Folds & Costs):**
  1. `Market-only` (Baseline)
  2. `Financial-only`
  3. `News-only`
  4. `Market + Financial`
  5. `Market + News`
  6. `Financial + News`
  7. `Market + Financial + News`
- Every modality is tested honestly; failure of a component or fusion variant to improve net risk-adjusted metrics or paired HAC $\Delta\text{IC}$ is documented rather than tuned away on reused benchmarks.

---

## 6. Zero-Budget Data Provider Strategy & Adapter Boundaries

All external providers are wrapped behind replaceable abstract interfaces (`BaseMarketFetcher` / `BaseMarketIngestor` patterns) so provider churn never forces pipeline rewrites. Paid fallbacks are **strictly prohibited**.

| Domain | Primary / Candidate Zero-Budget Providers | Verified Free Limits & Entitlement Reality | PIT & Storage Governance (`StoragePolicy`) |
| :--- | :--- | :--- | :--- |
| **Market (`ingestion/market`)** | **Tiingo EOD** (`TiingoFetcher` verified on `tiingo/daily`), local FNSPID/Yahoo historical baseline (`Phase 6.9A.1`) | **Tiingo Starter (`$0`):** 50 req/hr, 1,000 req/day, 1 GB/mo, **500 unique symbols/mo**, ~5 yrs depth. **Intraday IEX / streaming NOT verified/available** | Tiingo Starter **prohibits persisting raw/normalized quote tables** (`StoragePolicy: PROHIBITED`); online Starter mode must run **in-memory RAM -> derived features only**, unless replaced by an open-licensed feed |
| **Financial Reports (`ingestion/sec`)** | **SEC EDGAR REST API** (`data.sec.gov` via `SECFetcher`) | **`$0` Public Domain (`17 U.S.C. § 105`):** Max **10 req/sec** (`8 req/s` client throttle) + declared `User-Agent`; `submissions` & `companyfacts` JSONs + paginated `filings.files` | Local JSON & Parquet archiving **PERMITTED**; apply conservative `>= 5 min` buffer on `acceptanceDateTime` (`1–3 min` EDGAR dissemination lag) |
| **Financial News (`ingestion/news`)** | **Primary (Phase 9):** SEC Form 8-K **Exhibit 99.1** press releases + **Supplementary:** **Finnhub** Free (`60 req/min`), **Tiingo News** Starter, **Public RSS** feeds | **Finnhub Free:** headlines/summaries only, **1-yr lookback cap** (cannot backtest `2019–2023`). **Tiingo News:** headlines/URLs only, ~3-mo lookback, shared 500 sym/mo cap. **RSS:** live/forward collection only | **No commercial full-article persistence or redistribution.** Compute derived non-reversible NLP/sentiment features cleanly; SEC 8-K metadata & derived features allowed |

---

## 7. Near-Real-Time Operational Targets, Resilience & Freshness Contract

### 7.1 Target Polling Cadence & Reliability Requirements *(Engineering Targets — Planned Phase 11, Not SLAs)*
- **Market:** Daily refresh following official EOD provider publication (after `16:00 ET` close & adjustment settlement).
- **SEC Filings:** Poll `~every 5 minutes` during US business/extended disclosure windows (`06:00–22:00 ET`), rotating across monitored S&P 500 CIKs within `<= 8 req/s`.
- **News:** Poll `~every 5 minutes` subject strictly to free-tier quotas (e.g., Finnhub 60 req/min batching / RSS polling).
- **Feature Processing & Prediction Refresh:** Event-triggered recomputation upon material new records, plus an authoritative scheduled end-of-day refresh.
- **Required Infrastructure Properties (Phase 11):** Idempotent upsert keys (`source_record_id`), incremental delta watermarks, exponential backoff retries, token-bucket rate limiters, outage circuit breakers, duplicate suppression, and automated downtime backfill recovery.

### 7.2 Component Freshness States & Prediction Eligibility
Every generated inference payload must expose explicit per-component freshness status rather than silently masking stale data:
- **Statuses:** `CURRENT` | `DELAYED` | `STALE` | `MISSING` | `SOURCE_UNAVAILABLE` | `PROCESSING_FAILED`.
- **Required Prediction Provenance Fields:** `latest_market_ts`, `latest_filing_ts`, `latest_news_ts`, component `retrieval_timestamps`, `feature_available_timestamps`, `model_version`, `prediction_timestamp`.
- **Degraded Execution Rule:** Exact numeric staleness cutoffs will be calibrated empirically in Phases 11–12. Predictions with partial availability (e.g., `News = SOURCE_UNAVAILABLE`) may execute **only** with explicit degraded-component flags if fallback behavior is empirically validated; missing mandatory inputs (e.g., `Market = MISSING` or invalid OHLCV) must **suppress** `BUY`/`SELL` output (returning explicit `HOLD / UNAVAILABLE` reason).

---

## 8. S&P 500 Universe, Storage & Logical Module Boundaries

### 8.1 Two Distinct Universes & Survivorship Honesty
1. **Live Operational Universe:** Active S&P 500 constituents synced periodically with explicit effective dates for additions, removals, ticker renames (`FB -> META`), and dual-class rules (`GOOG` vs `GOOGL`). Note: `Tiingo Starter`'s 500-symbol/month limit leaves razor-thin headroom for ~500 active constituents plus replacements (`Phase 11` adapter check required).
2. **Historical Research Universe:** Point-in-time membership (`sp500_universe.parquet`, interval-checked via `effective_from <= d < effective_to`), retaining delisted/acquired companies where historical data exists (`TIF`, `CELG`, `TWTR`). The current `305`-company cohort (`241` unbroken `2019–2023`) is a **verified subset**, not the complete historical S&P 500, and **survivorship bias remains an explicit research limitation**.

### 8.2 Zero-Budget Storage & Logical Architecture Mapping
Initial production/shadow stack runs strictly locally at `$0` cloud cost: **Parquet** (historical/feature panels) + **SQLite** (ingestion watermarks, job runs, prediction audit logs, freshness history) + **Local Filesystem** (versioned model checkpoints/manifests) + **Rotating Local Logs**.

| Target Logical Module | Mapped Existing Repo Path (`src/`) | Current Readiness |
| :--- | :--- | :--- |
| `ingestion/market` | `src/data/market/{base,tiingo_fetcher,tiingo_ingestor,ingestor,validator,storage_policy}.py` | Offline/pilot EOD adapters exist; no scheduler |
| `ingestion/sec` | `src/data/sec/{fetcher,ingestor,point_in_time,schema,validator}.py` | Rate-limited client & PIT helpers exist; needs periodic daemon |
| `ingestion/news` | `src/data/news/{ingestor,schema,validator}.py` | Historical FNSPID schema only; no live/8-K Ex.99.1/Finnhub poller |
| `normalization` | `src/data/universe/*`, `src/features/calendar.py`, `alignment.py` | Universe intervals & 2018–2026 ET calendar implemented |
| `features/market` | `src/features/market.py`, `target.py` | Complete (15 cleaned stationary features + adjusted targets) |
| `features/financial` | `src/features/financial_reports.py`, `financial_reports_engineered.py` | Complete offline (`17` static + `34` QoQ/YoY/det/event PIT) |
| `features/news` | `src/features/news.py` | Counts/recency skeleton only; NLP/sentiment planned Phase 9 |
| `fusion` / `inference` / `decision` | `src/models/{baseline,phase8r3a1_methodology,phase8r3a2_gru}.py`, `src/decision/*`, `src/api/service.py` | Offline research & prototype API exist; **no OOF fusion or frozen inference pipeline** |
| `orchestration` / `monitoring` / `model_registry` | *(Not yet implemented — planned Phases 11–13)* | `PENDING` |

---

## 9. Research Paper & Security Governance Guarantees

- **Research Reproducibility:** Every experimental & shadow prediction preserves source provenance, SHA-256 dataset hash, feature schema version, model bundle version, purged CV fold definition, prediction timestamp, per-component outputs, fusion output, ablation metrics, freshness status, and wall-clock latency — supporting honest reporting without unfounded profitability or alpha claims.
- **Security & Secret Hygiene:** API keys reside exclusively in gitignored `.env` (`src/config.py`), while `.env.example` retains clean placeholder templates (`VERIFIED` clean on `2026-12-15`).
