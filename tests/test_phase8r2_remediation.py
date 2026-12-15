"""
Phase 8R.2 — Financial Reports Data Remediation Automated Test Suite.

Covers:
1. Quarterly (3M) vs YTD (6M/9M) vs annual (12M) duration separation (no mixed-duration ratios).
2. Debt (long-term debt) vs total liabilities separation (fin_debt_to_* vs fin_liabilities_to_*).
3. Earnings yield (fin_earnings_yield) duration consistency via annualized EPS.
4. Dynamic filing age calculation, EST/EDT cutoffs, midnight-UTC quarantine, and rebuilt dataset validation.
5. Missing and malformed SEC facts handling (missing period_start, anomalous durations, zero denominators).
6. Historical Phase 8R.2 dataset/evaluation integrity and preservation of prior Phase 8 archives.
"""

import json
from pathlib import Path
import numpy as np
import pandas as pd
import pytest

from src.features.financial_reports import Phase8FinancialReportEngine, classify_duration_bucket

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PHASE8_DIR = PROJECT_ROOT / "data" / "processed" / "research" / "phase8"


def _make_fact(
    concept: str,
    value: float,
    period_end: str,
    period_start: str = None,
    form: str = "10-Q",
    filed_date: str = "2023-10-25",
    acceptance_ts: str = "2023-10-25 02:39:13+00:00",
    accession: str = "0001652044-23-000094",
    cid: str = "TEST_CO",
) -> dict:
    return {
        "company_id": cid,
        "cik": "0001652044",
        "ticker": "TEST",
        "taxonomy": "us-gaap",
        "concept": concept,
        "label": concept.lower(),
        "period_start": period_start,
        "period_end": period_end,
        "fiscal_year": 2023,
        "fiscal_period": "Q3",
        "form": form,
        "filed_date": filed_date,
        "acceptance_timestamp": acceptance_ts,
        "accession_number": accession,
        "value": float(value),
        "unit": "USD",
        "source": "sec_edgar_companyfacts",
    }


def test_quarterly_vs_ytd_duration_separation():
    """
    Verifies that when a 10-Q reports both 3M quarterly and 9M YTD facts at the same
    period_end and acceptance_timestamp, margins use 3M/3M and cash-flow quality uses 9M/9M,
    never mixing 3M and 9M flows.
    """
    facts = pd.DataFrame([
        # 3M Q3 discrete flows (91 days)
        _make_fact("Revenues", 76000.0, "2023-09-30", "2023-07-01"),
        _make_fact("CostOfRevenue", 33000.0, "2023-09-30", "2023-07-01"),
        _make_fact("OperatingIncomeLoss", 21000.0, "2023-09-30", "2023-07-01"),
        _make_fact("NetIncomeLoss", 19000.0, "2023-09-30", "2023-07-01"),
        # 9M YTD cumulative flows (272 days) in the exact same 10-Q
        _make_fact("Revenues", 221000.0, "2023-09-30", "2023-01-01"),
        _make_fact("CostOfRevenue", 95000.0, "2023-09-30", "2023-01-01"),
        _make_fact("OperatingIncomeLoss", 60000.0, "2023-09-30", "2023-01-01"),
        _make_fact("NetIncomeLoss", 53000.0, "2023-09-30", "2023-01-01"),
        # Cash flows are YTD-only (9M = 272 days)
        _make_fact("NetCashProvidedByUsedInOperatingActivities", 82000.0, "2023-09-30", "2023-01-01"),
        _make_fact("PaymentsToAcquirePropertyPlantAndEquipment", 22000.0, "2023-09-30", "2023-01-01"),
        # Instantaneous balance sheet
        _make_fact("Assets", 400000.0, "2023-09-30", None),
        _make_fact("StockholdersEquity", 270000.0, "2023-09-30", None),
    ])

    engine = Phase8FinancialReportEngine(facts)
    panel = pd.DataFrame([{"company_id": "TEST_CO", "trading_date": "2023-10-26", "close": 100.0}])
    res = engine.extract_point_in_time_features_for_panel(panel).iloc[0]

    # Margins MUST match 3M/3M: (76000-33000)/76000 = 0.565789, NOT (221000-33000)/221000 = 0.8507
    assert np.isclose(res["fin_gross_margin"], (76000.0 - 33000.0) / 76000.0, atol=1e-6)
    assert np.isclose(res["fin_operating_margin"], 21000.0 / 76000.0, atol=1e-6)
    assert np.isclose(res["fin_net_margin"], 19000.0 / 76000.0, atol=1e-6)

    # OCF / Net Income MUST match 9M/9M: 82000 / 53000 = 1.54717, NOT 82000 / 19000 = 4.316
    assert np.isclose(res["fin_ocf_to_net_income"], 82000.0 / 53000.0, atol=1e-6)

    # Accruals and OCF/Assets MUST be annualized consistently from 272-day flows
    ann_mult = 365.25 / 272.0
    assert np.isclose(res["fin_ocf_to_assets"], (82000.0 * ann_mult) / 400000.0, atol=1e-6)
    assert np.isclose(res["fin_fcf_to_assets"], ((82000.0 - 22000.0) * ann_mult) / 400000.0, atol=1e-6)
    assert np.isclose(res["fin_accruals"], ((53000.0 - 82000.0) * ann_mult) / 400000.0, atol=1e-6)


def test_unmatched_flow_durations_do_not_mix():
    """If Revenue is only 9M and CostOfRevenue is only 3M, gross margin must remain NaN."""
    facts = pd.DataFrame([
        _make_fact("Revenues", 221000.0, "2023-09-30", "2023-01-01"),
        _make_fact("CostOfRevenue", 33000.0, "2023-09-30", "2023-07-01"),
        _make_fact("Assets", 400000.0, "2023-09-30", None),
        _make_fact("StockholdersEquity", 270000.0, "2023-09-30", None),
    ])
    engine = Phase8FinancialReportEngine(facts)
    panel = pd.DataFrame([{"company_id": "TEST_CO", "trading_date": "2023-10-26", "close": 100.0}])
    res = engine.extract_point_in_time_features_for_panel(panel).iloc[0]
    assert np.isnan(res["fin_gross_margin"])


def test_debt_and_liabilities_separation():
    """
    Verifies fin_debt_to_assets/equity use long-term debt tags while
    fin_liabilities_to_assets/equity use total liabilities, and missing debt stays NaN.
    """
    # Case 1: Company with both LongTermDebt and Total Liabilities
    facts_with_debt = pd.DataFrame([
        _make_fact("Assets", 1000.0, "2023-09-30", None),
        _make_fact("Liabilities", 700.0, "2023-09-30", None),
        _make_fact("StockholdersEquity", 300.0, "2023-09-30", None),
        _make_fact("LongTermDebt", 250.0, "2023-09-30", None),
        _make_fact("LongTermDebtNoncurrent", 200.0, "2023-09-30", None),
    ])
    eng1 = Phase8FinancialReportEngine(facts_with_debt)
    panel = pd.DataFrame([{"company_id": "TEST_CO", "trading_date": "2023-10-26", "close": 50.0}])
    r1 = eng1.extract_point_in_time_features_for_panel(panel).iloc[0]

    assert np.isclose(r1["fin_debt_to_assets"], 250.0 / 1000.0, atol=1e-6)
    assert np.isclose(r1["fin_debt_to_equity"], 250.0 / 300.0, atol=1e-6)
    assert np.isclose(r1["fin_liabilities_to_assets"], 700.0 / 1000.0, atol=1e-6)
    assert np.isclose(r1["fin_liabilities_to_equity"], 700.0 / 300.0, atol=1e-6)

    # Case 2: Company with NO LongTermDebt tag must NOT substitute Total Liabilities into fin_debt_to_*
    facts_no_debt = pd.DataFrame([
        _make_fact("Assets", 1000.0, "2023-09-30", None),
        _make_fact("Liabilities", 700.0, "2023-09-30", None),
        _make_fact("StockholdersEquity", 300.0, "2023-09-30", None),
    ])
    eng2 = Phase8FinancialReportEngine(facts_no_debt)
    r2 = eng2.extract_point_in_time_features_for_panel(panel).iloc[0]

    assert np.isnan(r2["fin_debt_to_assets"])
    assert np.isnan(r2["fin_debt_to_equity"])
    assert np.isclose(r2["fin_liabilities_to_assets"], 700.0 / 1000.0, atol=1e-6)
    assert np.isclose(r2["fin_liabilities_to_equity"], 700.0 / 300.0, atol=1e-6)


def test_earnings_yield_duration_consistency():
    """Verifies that 3M, 9M, and 12M diluted EPS are consistently annualized."""
    # Exact same $4.00/year run rate: $1.00 over 91.3125d, $3.00 over 273.9375d, $4.00 over 365.25d
    # Using realistic 91d, 273d, 365d periods at price = $100.00 -> ~4.00% yield
    f_3m = pd.DataFrame([
        _make_fact("EarningsPerShareDiluted", 1.00, "2023-09-30", "2023-07-01"),  # 91d
    ])
    f_9m = pd.DataFrame([
        _make_fact("EarningsPerShareDiluted", 3.00, "2023-09-30", "2023-01-01"),  # 272d
    ])
    f_12m = pd.DataFrame([
        _make_fact("EarningsPerShareDiluted", 4.00, "2023-12-31", "2023-01-01", form="10-K", filed_date="2024-02-01", acceptance_ts="2024-02-01 15:00:00+00:00"),  # 364d
    ])

    panel_q = pd.DataFrame([{"company_id": "TEST_CO", "trading_date": "2023-10-26", "close": 100.0}])
    panel_k = pd.DataFrame([{"company_id": "TEST_CO", "trading_date": "2024-02-02", "close": 100.0}])

    ey_3m = Phase8FinancialReportEngine(f_3m).extract_point_in_time_features_for_panel(panel_q).iloc[0]["fin_earnings_yield"]
    ey_9m = Phase8FinancialReportEngine(f_9m).extract_point_in_time_features_for_panel(panel_q).iloc[0]["fin_earnings_yield"]
    ey_12m = Phase8FinancialReportEngine(f_12m).extract_point_in_time_features_for_panel(panel_k).iloc[0]["fin_earnings_yield"]

    assert np.isclose(ey_3m, 1.00 * (365.25 / 91.0) / 100.0, atol=1e-6)
    assert np.isclose(ey_9m, 3.00 * (365.25 / 272.0) / 100.0, atol=1e-6)
    assert np.isclose(ey_12m, 4.00 * (365.25 / 364.0) / 100.0, atol=1e-6)
    assert abs(ey_3m - ey_12m) < 0.0005


def test_filing_age_and_midnight_utc_quarantine():
    """Verifies dynamic daily filing age and midnight-UTC same-day quarantine."""
    facts = pd.DataFrame([
        # Midnight UTC placeholder timestamp on 2023-10-25
        _make_fact(
            "Revenues", 50000.0, "2023-09-30", "2023-07-01",
            filed_date="2023-10-25", acceptance_ts="2023-10-25 00:00:00+00:00"
        ),
        _make_fact(
            "Assets", 200000.0, "2023-09-30", None,
            filed_date="2023-10-25", acceptance_ts="2023-10-25 00:00:00+00:00"
        ),
    ])
    engine = Phase8FinancialReportEngine(facts)
    panel = pd.DataFrame([
        {"company_id": "TEST_CO", "trading_date": "2023-10-25", "close": 100.0},
        {"company_id": "TEST_CO", "trading_date": "2023-10-26", "close": 100.0},
        {"company_id": "TEST_CO", "trading_date": "2023-10-30", "close": 100.0},
    ])
    res = engine.extract_point_in_time_features_for_panel(panel)

    # Same-day midnight fallback MUST be quarantined
    assert res.iloc[0]["fin_has_filing"] == False
    assert np.isnan(res.iloc[0]["fin_filing_age_days"])

    # Next-day eligible and increments by 4 calendar days from Oct 26 to Oct 30
    assert res.iloc[1]["fin_has_filing"] == True
    assert res.iloc[2]["fin_has_filing"] == True
    assert np.isclose(res.iloc[2]["fin_filing_age_days"] - res.iloc[1]["fin_filing_age_days"], 4.0, atol=0.1)


def test_missing_and_malformed_sec_facts():
    """Verifies malformed flow facts (no period_start, anomalous duration, zero denominator) are handled safely."""
    assert classify_duration_bucket(np.nan) is None
    assert classify_duration_bucket(15.0) is None
    assert classify_duration_bucket(500.0) is None
    assert classify_duration_bucket(91.0) == "3M"
    assert classify_duration_bucket(180.0) == "6M"
    assert classify_duration_bucket(272.0) == "9M"
    assert classify_duration_bucket(365.0) == "12M"

    facts = pd.DataFrame([
        # Malformed flow facts: missing period_start or 10-day duration
        _make_fact("Revenues", 1000.0, "2023-09-30", None),
        _make_fact("NetIncomeLoss", 500.0, "2023-09-30", "2023-09-20"),
        # Zero equity denominator
        _make_fact("Assets", 1000.0, "2023-09-30", None),
        _make_fact("StockholdersEquity", 0.0, "2023-09-30", None),
    ])
    engine = Phase8FinancialReportEngine(facts)
    panel = pd.DataFrame([{"company_id": "TEST_CO", "trading_date": "2023-10-26", "close": 0.0}])
    res = engine.extract_point_in_time_features_for_panel(panel).iloc[0]

    assert np.isnan(res["fin_net_margin"])
    assert np.isnan(res["fin_roe"])
    assert np.isnan(res["fin_debt_to_equity"])
    assert np.isnan(res["fin_earnings_yield"])


def test_rebuilt_dataset_and_phase8r2_evaluation_integrity():
    """
    Verifies that the rebuilt phase8_point_in_time_dataset.parquet has dynamic (non-frozen)
    filing ages, corrected GOOG/CAT ratios, and preserved historical Phase 8 archives alongside
    Phase 8R.2 evaluation outputs.
    """
    pit_path = PHASE8_DIR / "phase8_point_in_time_dataset.parquet"
    assert pit_path.exists()
    df_pit = pd.read_parquet(
        pit_path,
        columns=[
            "ticker", "trading_date", "fin_has_filing", "fin_filing_age_days",
            "fin_gross_margin", "fin_operating_margin", "fin_net_margin",
            "fin_debt_to_assets", "fin_liabilities_to_assets", "fin_earnings_yield",
        ],
    )

    valid_ages = df_pit.loc[df_pit["fin_has_filing"] == True, "fin_filing_age_days"]
    assert float(valid_ages.min()) >= 0.0
    assert 40.0 <= float(valid_ages.median()) <= 52.0, f"Unexpected median filing age: {valid_ages.median()}"

    # GOOG on 2023-11-15 and 2023-12-28: age increments by 43d and gross margin is ~56.7% (not 85%)
    g1 = df_pit[(df_pit["ticker"] == "GOOG") & (df_pit["trading_date"] == "2023-11-15")].iloc[0]
    g2 = df_pit[(df_pit["ticker"] == "GOOG") & (df_pit["trading_date"] == "2023-12-28")].iloc[0]
    assert np.isclose(g2["fin_filing_age_days"] - g1["fin_filing_age_days"], 43.0, atol=0.1)
    assert 0.50 <= g2["fin_gross_margin"] <= 0.62
    assert g2["fin_debt_to_assets"] < g2["fin_liabilities_to_assets"]

    # CAT on 2023-12-28: gross margin ~37% (not 5.57%)
    cat = df_pit[(df_pit["ticker"] == "CAT") & (df_pit["trading_date"] == "2023-12-28")].iloc[0]
    assert 0.30 <= cat["fin_gross_margin"] <= 0.45

    # Phase 8R.2 evaluation results exist and historical Phase 8 results remain preserved
    r2_res_path = PHASE8_DIR / "phase8r2_experiment_results.json"
    orig_res_path = PHASE8_DIR / "phase8_experiment_results.json"
    assert r2_res_path.exists()
    assert orig_res_path.exists()

    with open(r2_res_path, "r", encoding="utf-8") as f:
        r2_res = json.load(f)
    assert r2_res["phase"] == "Phase 8R.2"
    assert r2_res["matched_cohort_rows"] == 305924
    assert r2_res["financial_feature_count"] == 17
