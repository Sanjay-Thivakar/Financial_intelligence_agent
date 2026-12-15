# Prediction Research Runtime Inference & Financial Reports Intelligence Trace — Verification & Follow-Up Handoff

**Execution Timestamp:** 2026-10-24T12:45:00+05:30  
**Project:** Financial Intelligence Agent (Phase 8 Follow-Up)  
**Status:** **ACCEPTED & VERIFIED**  
**Protected Dataset `data.zip` SHA-256:** `099ae000f5de877c70958f2dfea7011374c25fa86ac3bbc585b84634b4fa44c2` (Verified Untouched)

---

## 1. Executive Summary & Objective

This document provides the complete technical report and verification evidence for:
1. **Initial Runtime Inference Button & Layer Trace Fix:** Restoring execution capability to the **Test Runtime Inference** button in the Prediction Research tab, implementing the 8-layer execution pipeline, truthful failure stage reporting, microsecond duration tracking, and UI stale state prevention.
2. **Follow-Up — Financial Reports Intelligence Visibility:** Extending the runtime trace so the Phase 8 Financial Reports capability is model-aware and transparently represented across all 8 layers, establishing provenance distinctions between live model execution and retrospective archive lookups, surfacing real SEC XBRL filing metadata and point-in-time (PIT) invariants, and providing distinct visual identification in the frontend.

---

## 2. Phase 8 Capability Audit: Ground Truth & Findings

An audit of the codebase, data artifacts, and execution scripts was conducted to establish ground truth without inferring runtime capabilities from historical evaluation scripts.

### 2.1 SEC XBRL Financial Facts Availability
- **Dataset File:** `data/processed/sec/phase8/phase8_financial_facts.parquet` (4.3 MB, 260+ S&P 500 companies).
- **Facts Ingestion:** Raw company facts downloaded from the SEC EDGAR companyfacts API (`CIK{cik.zfill(10)}.json`), containing quarterly and annual US-GAAP concept facts (`Revenues`, `NetIncomeLoss`, `Assets`, `StockholdersEquity`, `OperatingIncomeLoss`, `GrossProfit`, `CashAndCashEquivalentsAtCarryingValue`, `NetCashProvidedByUsedInOperatingActivities`, `PaymentsToAcquirePropertyPlantAndEquipment`, `DebtCurrent`, `LongTermDebtNoncurrent`, `LiabilitiesCurrent`).
- **Audit Verification on AAPL:**
  - Total historical SEC facts for AAPL: **2,029 facts**.
  - As of decision date `2023-10-18` (prior to cutoff): **1,984 accepted facts**.
  - Latest filing accepted prior to `2023-10-18`: **Form 10-Q**, Accession `0000320193-23-000077`, SEC acceptance timestamp `2023-08-04 02:04:43 UTC`.
  - Filing age at decision session: **0.7 days** since end of period, **75.4 days** since filing acceptance, well within the 180-day staleness threshold (`is_stale = False`).

### 2.2 Point-in-Time Feature Computation
- **Engine:** `Phase8FinancialReportEngine` in `src/features/financial_reports.py`.
- **Precomputed PIT Dataset:** `data/processed/research/phase8/phase8_point_in_time_dataset.parquet` (327,103 rows, 104 columns, 2019-01-02 to 2023-12-28).
- **15 Fundamental Feature Columns:**
  1. `fin_gross_margin`
  2. `fin_operating_margin`
  3. `fin_net_margin`
  4. `fin_roa`
  5. `fin_roe`
  6. `fin_debt_to_assets`
  7. `fin_debt_to_equity`
  8. `fin_current_ratio`
  9. `fin_cash_to_assets`
  10. `fin_ocf_to_assets`
  11. `fin_fcf_to_assets`
  12. `fin_ocf_to_net_income`
  13. `fin_accruals`
  14. `fin_earnings_yield`
  15. `fin_filing_age_days`
- **Zero Lookahead Rule:** SEC facts are filtered strictly by `acceptance_datetime_utc <= decision_cutoff_utc`. No filing information accepted after market close on the decision date is admitted.

### 2.3 Estimator Persistence & Live vs Archived Execution
- **Research Evaluation:** In `scripts/evaluate_phase8.py`, models were trained fold-by-fold using Ridge regression (`alpha` chosen from grid) within walk-forward folds and final holdouts.
- **Artifact Audit Finding:** **No serialized estimator files (`.joblib` or `.pkl`) were persisted to disk** during Phase 8 evaluation for Model 2 (Financial Reports Specialist) or Model 3 (Combined Multi-Modal).
- **Archive Files:**
  - `data/processed/research/phase8/phase8_predictions_final_holdout.parquet` (113,549 rows, 2022-01-10 to 2023-12-20).
  - `data/processed/research/phase8/phase8_predictions_development.parquet` (102,626 rows, 2020-01-08 to 2021-12-31).
- **Architectural Decision:** 
  - Model 1 (Market-Only Prototype) executes a live in-memory Ridge estimator fitted at startup on the Fold 3 training slice (2019-01-02 to 2020-03-23).
  - Model 2 and Model 3 are **truthfully reported as Archived Historical Forecasts**. When queried for dates within the research archive (2020–2023), predictions are resolved from the verified holdout archive. If queried without a date or outside the archive window, the API returns `status="unavailable"` and `inference_type="archived_lookup_unavailable"`, refusing to fabricate synthetic predictions or substitute market-only outputs.

---

## 3. Model-Aware Eight-Layer Trace Architecture

The runtime trace was refactored in `src/api/service.py` to adapt dynamically to the active model candidate while preserving the standardized 8-layer structure:

| Layer # | Layer Name (Market-Only) | Layer Name (Financial Specialist) | Layer Name (Combined Multi-Modal) | Real SEC / Provenance Metadata |
|---|---|---|---|---|
| **1** | Request & Model Validation | Request & Model Validation | Request & Model Validation | Model ID, modalities requested, ticker, decision date |
| **2** | Historical Market Data Retrieval & Session Resolution | SEC XBRL Financial Facts Retrieval & Session Resolution | Multi-Modal Data Retrieval (Market OHLCV + SEC XBRL Facts) | **Market:** `sec_financial_facts_used: False`<br>**Fin:** `sec_facts_count`, `latest_form`, `latest_acceptance_utc`, `fact_source`<br>**Combined:** `both_modalities_present: True` |
| **3** | Point-in-Time Eligibility & Temporal Safeguards | Point-in-Time SEC Filing Eligibility & Temporal Invariants | Point-in-Time Multi-Modal Eligibility & Temporal Safeguards | **Market:** `sec_filing_pit_enforced: False`<br>**Fin:** `zero_lookahead_verified: True`, `filing_age_days`, `is_stale_180: False`<br>**Combined:** Dual market timing & SEC zero-lookahead |
| **4** | Feature Completeness & Alignment Check | Financial Fundamental Feature Completeness Check | Multi-Modal Feature Completeness Check | **Market:** 17 technical features<br>**Fin:** 15 fundamental features, `nan_count`<br>**Combined:** 30 features (15 market + 15 financial) |
| **5** | Model & Artifact Resolution | Model & Artifact Resolution (Archive Verification) | Model & Artifact Resolution (Archive Verification) | **Market:** In-memory prototype Fold 3<br>**Fin & Combined:** `live_estimator_persisted: False`, `archive_record_verified: True` |
| **6** | Feature Normalization & Preprocessing | Feature Normalization & Imputation (Fold Isolation) | Feature Normalization & Imputation (Fold Isolation) | Preprocessor isolation notes, fold-level standardization |
| **7** | Model Prediction Execution | Historical Prediction Archive Lookup (Phase 8) | Historical Prediction Archive Lookup (Phase 8) | **Market:** `is_live_inference: True`<br>**Fin & Combined:** `is_live_inference: False`, `inference_mode: "archived_historical_record"` |
| **8** | Output Calibration & Audit Packaging | Output Calibration & Audit Packaging | Output Calibration & Audit Packaging | Final prediction scalar, execution timing invariant, provenance summary |

---

## 4. Required Statuses, Metadata & Honest Failure Modes

### 4.1 Strict Status Reporting
All stages report real, un-fabricated statuses:
- `completed`: The layer executed genuine operations and verified preconditions.
- `failed`: A strict assertion or required boundary condition failed (e.g. target leakage, policy exclusion, missing features).
- `skipped`: Downstream stages skipped due to an upstream failure.
- `unavailable`: Data not present in historical session cache or outside research archive.

### 4.2 Prevented Failure & Misleading Scenarios
1. **No Fabrication of Live Inference:** Whenever Model 2 or 3 is executed, Stage 5 and Stage 7 clearly display `is_live_inference: False` and `inference_mode: "archived_historical_record"`. The model candidate label explicitly states `[Historical Archive Only]`.
2. **Missing Dates Rejected Honestly:** If a user requests Model 2 or 3 without specifying an `as_of_date`, Stage 5 reports `status="unavailable"`, `live_estimator_persisted=False`, and returns:
   `"Phase 8 Financial Reports models are historical walk-forward research models and require an as_of_date to query the historical prediction archive. Live serialized estimator inference is not supported for this candidate."`
3. **Zero Lookahead Enforced:** For financial models, any SEC filing with `acceptance_datetime_utc > decision_cutoff_utc` is rejected. If no filings precede the cutoff, the request returns `status="unavailable"`.
4. **No Fallback Substitution:** If financial data or archive predictions are unavailable, the system never silently substitutes a market-only prediction.

---

## 5. UI Enhancements: Prediction Research Tab

The `PredictionResearchTab.jsx` component was updated to provide visual clarity:
1. **Candidate Dropdown Clarification:**
   - Option 1: `Model 1: Market-Only Technical Baseline (17 features) [Live Prototype]`
   - Option 2: `Model 2: Financial Reports Specialist (15 XBRL features) [Historical Archive Only]`
   - Option 3: `Model 3: Combined Market + Financial Model (30 features) [Historical Archive Only]`
2. **Data Modalities Badge in Section A:**
   - Clearly states which data modalities influence the result:
     - Technical: `Technical: Market Price / Volume Only (SEC Facts Excluded)`
     - Fundamental: `Fundamental: SEC XBRL Financial Reports Only`
     - Multi-Modal: `Multi-Modal: Market OHLCV + SEC XBRL Facts`
3. **Features Utilized Visual Separation:**
   - Fundamental SEC XBRL features render with distinctive **purple badges** (`border-purple-500/40 bg-purple-950/20 text-purple-300`) and a `SEC XBRL Fundamentals Active` badge.
   - Market technical features render with **blue badges** (`border-blue-500/40 bg-blue-950/20 text-blue-300`).
4. **Stale State Prevention:**
   - Any ticker change, model change, or inference trigger immediately resets `prediction` and `decision` state to `null` before initiating the network request, preventing prior model results from lingering on screen.

---

## 6. Comprehensive Verification Results

### 6.1 Pytest Test Suite
All 43 tests pass cleanly:
```bash
python -m pytest tests/test_runtime_inference_trace.py tests/test_api.py tests/test_phase8i_integration.py -v
```
**Results:** **43 passed, 0 failed in 6.75s** (100% pass rate).

Key tests added in `tests/test_runtime_inference_trace.py`:
- `test_market_only_trace_shows_financial_inputs_not_used`: Asserts Layer 2 explicitly sets `sec_financial_facts_used=False`, Layer 3 sets `sec_filing_pit_enforced=False`, and Layer 4 reports `financial_features_count=0`.
- `test_financial_specialist_trace_exposes_sec_facts_and_pit_status`: Asserts Layer 2 reports >1,000 SEC facts, latest form `10-Q`, UTC acceptance timestamp; Layer 3 confirms zero-lookahead and filing age; Layer 4 validates 15 features; Layer 5/7 report archive lookup without claiming live inference.
- `test_combined_model_trace_exposes_both_market_and_financial_inputs`: Asserts Layer 2 reports both market OHLCV and SEC facts; Layer 3 enforces dual safeguards; Layer 4 validates 30 features (15 market + 15 financial).
- `test_missing_sec_facts_or_missing_archive_reported_honestly_without_fallback`: Asserts invalid dates (`1999-01-01`) return `status="unavailable"` without falling back to market-only models.

### 6.2 Frontend Production Build
```bash
cd frontend && npm run build
```
**Results:** **Built successfully in 916ms with 0 errors**.
- `dist/index.html`: 0.77 kB
- `dist/assets/index-BwgHh2R4.css`: 10.33 kB
- `dist/assets/index-nRw3xuIF.js`: 179.35 kB

### 6.3 Browser Subagent Verification
- **Recorded Session:** `financial_trace_visibility_1792825778011.webp`
- **Verification Workflow:**
  1. Tested Model 1 (Market-Only) on `AAPL` @ `2023-10-18`: Verified 17 blue technical feature chips, Layer 2 indicating SEC facts excluded.
  2. Tested Model 2 (Financial Specialist) on `AAPL` @ `2023-10-18`: Verified 15 purple SEC fundamental feature chips, Section A "Fundamental: SEC XBRL Financial Reports Only" modality tag, Layer 2 showing 1,984 SEC facts and Form 10-Q, Layer 7 showing Historical Prediction Archive Lookup.
  3. Tested Model 3 (Combined Multi-Modal) on `AAPL` @ `2023-10-18`: Verified 30 features (15 blue market + 15 purple financial), Section A "Multi-Modal: Market OHLCV + SEC XBRL Facts", dual data retrieval.
  4. Tested Model 2 without a date: Verified immediate and truthful `unavailable` stage reporting with clear explanation.

---

## 7. Data Integrity Confirmation

The protected `data.zip` file was inspected using PowerShell `Get-FileHash`:
- **Expected SHA-256:** `099ae000f5de877c70958f2dfea7011374c25fa86ac3bbc585b84634b4fa44c2`
- **Observed SHA-256:** `099AE000F5DE877C70958F2DFEA7011374C25FA86AC3BBC585B84634B4FA44C2`
- **Status:** **IDENTICAL MATCH — VERIFIED UNTOUCHED**.

---

## 8. Summary of Remaining Limitations & Next Steps

1. **Phase 8 Estimator Serialization:** Research evaluation code evaluated Ridge models per fold without writing binary `.joblib` files to disk. Live inference for Models 2 & 3 would require serializing frozen estimators with their exact training-fold scalers. This is intentionally deferred to avoid retraining during an observability fix.
2. **Phase 9 Scope:** Financial News Intelligence (sentiment, entity extraction) is strictly out of scope and untouched.
3. **Repository State:** All modified files are clean, no files have been committed or pushed to Git, preserving exact repository state for final review.
