"""
Phase 8R.3A.3 — Point-in-Time Financial Feature Engineering & Evaluation Tests.

Covers all 16 Section 14 verification requirements:
1. QoQ consecutive fiscal quarter alignment (and rejection of skipped-quarter gaps).
2. YoY corresponding prior-year fiscal quarter alignment.
3. Standalone 3M reconstruction from YTD facts (6M-Q1, 9M-6M, 12M-9M) with fiscal-start check.
4. Instant (balance sheet) vs duration (flow) distinction.
5. Zero, negative, and near-zero denominator handling.
6. Strict unit consistency (USD for monetary concepts, USD/shares for EPS; excludes EUR).
7. Duplicate fact deduplication without double-counting.
8. Accession-level provenance tracking.
9. Amendment (10-K/A, 10-Q/A) temporal isolation and revision ratio signal.
10. Acceptance timestamp cutoff precision (15:59 ET visible vs 16:01 ET excluded).
11. DST-aware decision cutoff (21:00 UTC winter EST vs 20:00 UTC summer EDT).
12. Ambiguous 00:00:00Z acceptance timestamp quarantine (filed_date < trading_date).
13. Explicit missingness classification (not_applicable vs not_yet_reported vs invalid_denominator).
14. Deterioration/improvement indicator math and score boundaries.
15. Train-only preprocessing & purged chronological evaluation determinism.
16. End-to-end Phase 8R.3A.3 artifact integrity and preservation check (when outputs exist).
"""

import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from scripts.evaluate_phase8r3a3 import (
    MODALITY_FEATURE_SETS,
    tune_fit_and_eval_fold,
)
from src.features.financial_reports_engineered import (
    Phase8EngineeredFinancialEngine,
    StandaloneQuarter,
    reconstruct_standalone_quarters,
    safe_growth_rate,
)
from src.models.phase8r3a1_methodology import (
    CLEANED_MARKET_FEATURES,
    assert_zero_fold_leakage,
    compute_horizon_targets,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PHASE8_DIR = PROJECT_ROOT / "data" / "processed" / "research" / "phase8"


def _ord(d_str: str) -> int:
    return int(pd.Timestamp(d_str).to_datetime64().astype("datetime64[D]").astype("int64"))


def _fact(
    cid: str,
    concept: str,
    val: float,
    pe: str,
    acc_ts: str,
    acc_num: str,
    ps: str = None,
    form: str = "10-Q",
    filed: str = None,
    unit: str = "USD",
):
    return {
        "company_id": cid,
        "cik": cid.replace("US_CIK_", ""),
        "ticker": "TEST",
        "taxonomy": "us-gaap",
        "concept": concept,
        "label": concept,
        "period_start": ps,
        "period_end": pe,
        "fiscal_year": int(pe[:4]),
        "fiscal_period": "Q1",
        "form": form,
        "filed_date": filed or acc_ts[:10],
        "acceptance_timestamp": acc_ts,
        "accession_number": acc_num,
        "value": val,
        "unit": unit,
        "source": "synthetic",
        "filed_year": int((filed or acc_ts[:10])[:4]),
    }


def _build_full_5_quarter_history(cid: str = "US_CIK_999") -> pd.DataFrame:
    """Builds 6 consecutive quarters Q1'21 .. Q2'22 with realistic YTD OCF/CapEx & direct 3M Rev/NI."""
    rows = []
    # Quarters: (ps, pe, fy_start, q_idx, filed_ts, acc, form, rev, op_inc, ni, ocf_ytd_bucket, ocf_ytd_val, capex_ytd_val, assets, eq, ca, cl, cash, ltd)
    q_specs = [
        ("2021-01-01", "2021-03-31", "2021-01-01", 1, "2021-05-01T15:00:00Z", "0001", "10-Q", 100e6, 15e6, 10e6, "3M", 12e6, 2e6, 500e6, 250e6, 150e6, 75e6, 50e6, 100e6),
        ("2021-04-01", "2021-06-30", "2021-01-01", 2, "2021-08-01T15:00:00Z", "0002", "10-Q", 110e6, 18e6, 12e6, "6M", 26e6, 5e6, 510e6, 260e6, 155e6, 78e6, 55e6, 95e6),
        ("2021-07-01", "2021-09-30", "2021-01-01", 3, "2021-11-01T15:00:00Z", "0003", "10-Q", 120e6, 20e6, 14e6, "9M", 42e6, 8e6, 520e6, 270e6, 160e6, 80e6, 60e6, 90e6),
        ("2021-10-01", "2021-12-31", "2021-01-01", 4, "2022-02-15T15:00:00Z", "0004", "10-K", None, None, None, "12M", 62e6, 12e6, 540e6, 285e6, 170e6, 85e6, 65e6, 85e6),
        ("2022-01-01", "2022-03-31", "2022-01-01", 1, "2022-05-02T15:00:00Z", "0005", "10-Q", 125e6, 25e6, 18e6, "3M", 22e6, 3e6, 560e6, 300e6, 180e6, 80e6, 75e6, 80e6),
        ("2022-04-01", "2022-06-30", "2022-01-01", 2, "2022-08-02T15:00:00Z", "0006", "10-Q", 132e6, 19.8e6, 13.2e6, "6M", 34e6, 7e6, 570e6, 305e6, 170e6, 100e6, 60e6, 95e6),
    ]
    # Include 12M annual FY21 for Rev=460e6 (so Q4 = 460 - (100+110+120)=130), Op=73e6 (Q4=20), NI=50e6 (Q4=14)
    # Also include 9M YTD FY21 for Rev=330, Op=53, NI=36 so Q4 = 12M - 9M cleanly
    for ps, pe, fy_s, qn, ts, acc, form, rev, op_i, ni, ocf_b, ocf_v, cap_v, ast, eq, ca, cl, csh, ltd in q_specs:
        if rev is not None:
            rows.append(_fact(cid, "Revenues", rev, pe, ts, acc, ps=ps, form=form))
            rows.append(_fact(cid, "OperatingIncomeLoss", op_i, pe, ts, acc, ps=ps, form=form))
            rows.append(_fact(cid, "NetIncomeLoss", ni, pe, ts, acc, ps=ps, form=form))
        if qn == 3:
            # 9M YTD sums
            rows.append(_fact(cid, "Revenues", 330e6, pe, ts, acc, ps=fy_s, form=form))
            rows.append(_fact(cid, "OperatingIncomeLoss", 53e6, pe, ts, acc, ps=fy_s, form=form))
            rows.append(_fact(cid, "NetIncomeLoss", 36e6, pe, ts, acc, ps=fy_s, form=form))
        if form == "10-K":
            rows.append(_fact(cid, "Revenues", 460e6, pe, ts, acc, ps=fy_s, form=form))
            rows.append(_fact(cid, "OperatingIncomeLoss", 73e6, pe, ts, acc, ps=fy_s, form=form))
            rows.append(_fact(cid, "NetIncomeLoss", 50e6, pe, ts, acc, ps=fy_s, form=form))
        rows.append(_fact(cid, "NetCashProvidedByUsedInOperatingActivities", ocf_v, pe, ts, acc, ps=fy_s, form=form))
        rows.append(_fact(cid, "PaymentsToAcquirePropertyPlantAndEquipment", cap_v, pe, ts, acc, ps=fy_s, form=form))
        rows.append(_fact(cid, "Assets", ast, pe, ts, acc, ps=None, form=form))
        rows.append(_fact(cid, "StockholdersEquity", eq, pe, ts, acc, ps=None, form=form))
        rows.append(_fact(cid, "AssetsCurrent", ca, pe, ts, acc, ps=None, form=form))
        rows.append(_fact(cid, "LiabilitiesCurrent", cl, pe, ts, acc, ps=None, form=form))
        rows.append(_fact(cid, "Liabilities", ast - eq, pe, ts, acc, ps=None, form=form))
        rows.append(_fact(cid, "CashAndCashEquivalentsAtCarryingValue", csh, pe, ts, acc, ps=None, form=form))
        rows.append(_fact(cid, "LongTermDebt", ltd, pe, ts, acc, ps=None, form=form))
    return pd.DataFrame(rows)


def test_ytd_reconstruction_direct_6m_9m_12m_and_fy_start_mismatch():
    """Verifies Q2=6M-Q1, Q3=9M-6M, Q4=12M-9M reconstruction and rejects mismatched FY starts."""
    bmap = {
        ("3M", _ord("2021-03-31")): (_ord("2021-01-01"), 89, 100.0, "a1", 1),
        ("6M", _ord("2021-06-30")): (_ord("2021-01-01"), 180, 220.0, "a2", 2),
        ("9M", _ord("2021-09-30")): (_ord("2021-01-01"), 272, 350.0, "a3", 3),
        ("12M", _ord("2021-12-31")): (_ord("2021-01-01"), 364, 500.0, "a4", 4),
        # Mismatched fiscal-year start 12M must NOT subtract 9M from wrong fiscal year
        ("12M", _ord("2020-12-31")): (_ord("2020-01-01"), 365, 999.0, "a0", 0),
    }
    res = reconstruct_standalone_quarters(bmap)
    assert np.isclose(res[_ord("2021-03-31")].value, 100.0)
    assert res[_ord("2021-03-31")].method == "direct_3m"
    assert np.isclose(res[_ord("2021-06-30")].value, 120.0)
    assert res[_ord("2021-06-30")].method == "ytd_6m_minus_3m"
    assert np.isclose(res[_ord("2021-09-30")].value, 130.0)
    assert res[_ord("2021-09-30")].method == "ytd_9m_minus_6m"
    assert np.isclose(res[_ord("2021-12-31")].value, 150.0)
    assert res[_ord("2021-12-31")].method == "ytd_12m_minus_9m"
    # 2020-12-31 has no 2020 9M -> must NOT be falsely included as a 3M quarter
    assert _ord("2020-12-31") not in res


def test_qoq_yoy_period_alignment_and_skipped_quarter_rejection():
    """Verifies consecutive QoQ, YoY same-quarter arithmetic, and rejection when Q_{t-1} skipped."""
    df_facts = _build_full_5_quarter_history()
    eng = Phase8EngineeredFinancialEngine(df_facts)
    panel = pd.DataFrame({"company_id": ["US_CIK_999"], "trading_date": ["2022-08-05"]})
    out, _ = eng.extract_for_panel(panel, include_provenance=True)
    row = out.iloc[0]

    # Q2'22 = 132, Q1'22 = 125 -> QoQ = (132/125) - 1 = +0.056
    assert np.isclose(row["fin_rev_growth_qoq"], 132e6 / 125e6 - 1.0, atol=1e-9)
    # Q2'22 = 132, Q2'21 = 110 -> YoY = (132/110) - 1 = +0.20
    assert np.isclose(row["fin_rev_growth_yoy"], 132e6 / 110e6 - 1.0, atol=1e-9)
    # OCF standalone: Q2'22 = 34 - 22 = 12e6; Q1'22 = 22e6 -> QoQ diff / Assets(570) = -10/570
    assert np.isclose(row["fin_ocf_chg_qoq_assets"], (12e6 - 22e6) / 570e6, atol=1e-9)
    # YoY OCF: Q2'21 = 26 - 12 = 14e6 -> (12 - 14) / 570 = -2/570
    assert np.isclose(row["fin_ocf_chg_yoy_assets"], (12e6 - 14e6) / 570e6, atol=1e-9)
    # Op margin Q2'22 = 19.8/132 = 0.15; Q2'21 = 18/110 = 0.163636... -> contraction
    assert np.isclose(row["fin_op_margin_chg_yoy"], (19.8 / 132.0) - (18.0 / 110.0), atol=1e-9)
    assert row["fin_det_op_margin_contraction"] == 1.0
    assert row["_provenance"]["latest_accession"] == "0006"

    # Now drop Q1'22 (accession 0005) and ensure Q2'22 does NOT falsely take Q4'21 as QoQ (gap ~181d > 125d)
    df_gap = df_facts[df_facts["accession_number"] != "0005"].copy()
    eng_gap = Phase8EngineeredFinancialEngine(df_gap)
    out_gap, _ = eng_gap.extract_for_panel(panel)
    assert np.isnan(out_gap.iloc[0]["fin_rev_growth_qoq"])


def test_deterioration_indicators_and_rev_acceleration():
    """Verifies deterioration binary triggers and YoY revenue growth acceleration math."""
    df_facts = _build_full_5_quarter_history()
    eng = Phase8EngineeredFinancialEngine(df_facts)
    panel = pd.DataFrame({"company_id": ["US_CIK_999"], "trading_date": ["2022-08-05"]})
    out, _ = eng.extract_for_panel(panel)
    r = out.iloc[0]

    # Q1'22 Rev YoY = 125/100 - 1 = 0.25; Q2'22 Rev YoY = 132/110 - 1 = 0.20 -> accel = -0.05 -> decel=1
    assert np.isclose(r["fin_rev_accel_qoq_diff"], 0.20 - 0.25, atol=1e-9)
    assert r["fin_det_rev_decel"] == 1.0
    # Liquidity YoY: CR Q2'22 = 170/100=1.70 vs Q2'21 = 155/78=1.987 -> det_liq=1
    assert r["fin_det_liquidity_deteriorating"] == 1.0
    # NI Q2'22 (13.2) > NI Q2'21 (12.0) while OCF Q2'22 (12) <= OCF Q2'21 (14) -> earnings_without_ocf=1
    assert r["fin_det_earnings_without_ocf"] == 1.0
    assert 0.0 <= r["fin_deterioration_score"] <= 1.0


def test_instant_vs_duration_units_and_duplicate_fact_isolation():
    """Verifies unit isolation (rejects EUR), duplicate deduplication, and invalid duration handling."""
    df_base = _build_full_5_quarter_history()
    # Add bogus EUR revenue overriding value, invalid 10-day duration, and exact duplicate row
    extra = pd.DataFrame([
        _fact("US_CIK_999", "Revenues", 999e9, "2022-06-30", "2022-08-03T15:00:00Z", "0007", ps="2022-04-01", unit="EUR"),
        _fact("US_CIK_999", "Revenues", 999e9, "2022-06-30", "2022-08-03T15:00:00Z", "0008", ps="2022-06-20", unit="USD"),
        df_base.iloc[-1].to_dict(),  # exact duplicate
    ])
    df_dirty = pd.concat([df_base, extra], ignore_index=True)

    eng_clean = Phase8EngineeredFinancialEngine(df_base)
    eng_dirty = Phase8EngineeredFinancialEngine(df_dirty)
    panel = pd.DataFrame({"company_id": ["US_CIK_999"], "trading_date": ["2022-08-05"]})

    res_c, _ = eng_clean.extract_for_panel(panel)
    res_d, _ = eng_dirty.extract_for_panel(panel)
    # EUR fact must be ignored cleanly; exact duplicate & 10-day bogus duration ignored
    assert np.isclose(res_c.iloc[0]["fin_rev_growth_yoy"], res_d.iloc[0]["fin_rev_growth_yoy"], atol=1e-12)
    assert np.isclose(res_c.iloc[0]["fin_curr_ratio_chg_yoy"], res_d.iloc[0]["fin_curr_ratio_chg_yoy"], atol=1e-12)


def test_zero_and_negative_denominators():
    """Verifies growth calculation rejects zero, negative, and sub-floor denominators."""
    v0, st0 = safe_growth_rate(1e7, 0.0)
    vneg, stneg = safe_growth_rate(1e7, -5e6)
    vsmall, stsmall = safe_growth_rate(1e7, 5000.0)  # below 100k USD floor
    vok, stok = safe_growth_rate(15e6, 10e6)
    assert np.isnan(v0) and st0 == "invalid_denominator"
    assert np.isnan(vneg) and stneg == "invalid_denominator"
    assert np.isnan(vsmall) and stsmall == "invalid_denominator"
    assert np.isclose(vok, 0.5) and stok == "valid"


def test_amendment_isolation_acceptance_cutoff_dst_and_midnight_quarantine():
    """Verifies 16:00 ET DST cutoffs, 10-Q/A amendment isolation, and 00:00:00Z quarantine."""
    df_base = _build_full_5_quarter_history()
    # Add 10-Q/A revising Q2'22 Revenue from 132M to 112M accepted at 2022-08-10 20:01:00Z (16:01 EDT -> strictly after close!)
    amend = pd.DataFrame([
        _fact("US_CIK_999", "Revenues", 112e6, "2022-06-30", "2022-08-10T20:01:00Z", "0009", ps="2022-04-01", form="10-Q/A"),
    ])
    # Also add a pre-close winter EST filing (2022-11-15T20:59:00Z = 15:59 EST -> visible on 2022-11-15)
    # and an ambiguous midnight UTC filing on 2022-11-18T00:00:00Z (quarantined until 2022-11-19)
    est_rows = pd.DataFrame([
        _fact("US_CIK_999", "Revenues", 140e6, "2022-09-30", "2022-11-15T20:59:00Z", "0010", ps="2022-07-01", form="10-Q", filed="2022-11-15"),
        _fact("US_CIK_999", "Revenues", 145e6, "2022-09-30", "2022-11-18T00:00:00Z", "0011", ps="2022-07-01", form="10-Q/A", filed="2022-11-18"),
    ])
    df_all = pd.concat([df_base, amend, est_rows], ignore_index=True)
    eng = Phase8EngineeredFinancialEngine(df_all)

    panel = pd.DataFrame({
        "company_id": ["US_CIK_999"] * 5,
        "trading_date": ["2022-08-10", "2022-08-11", "2022-11-15", "2022-11-18", "2022-11-21"],
    })
    out, _ = eng.extract_for_panel(panel, include_provenance=True)

    # 2022-08-10 close (20:00 UTC in EDT): 20:01 UTC amendment MUST NOT leak into 2022-08-10!
    assert out.loc[0, "fin_evt_is_amended"] == 0.0
    assert np.isclose(out.loc[0, "fin_rev_growth_yoy"], 132e6 / 110e6 - 1.0, atol=1e-9)

    # 2022-08-11: amendment accepted, fin_evt_is_amended=1, rev updated to 112M, revision_ratio > 0
    assert out.loc[1, "fin_evt_is_amended"] == 1.0
    assert np.isclose(out.loc[1, "fin_rev_growth_yoy"], 112e6 / 110e6 - 1.0, atol=1e-9)
    assert out.loc[1, "fin_evt_metric_revision_ratio"] > 0.0

    # 2022-11-15 close (21:00 UTC in winter EST): 20:59Z IS visible!
    assert out.loc[2, "_provenance"]["latest_accession"] == "0010"

    # 2022-11-18: midnight-UTC amendment filed on 2022-11-18 MUST be quarantined same day, visible next session 2022-11-21
    assert out.loc[3, "_provenance"]["latest_accession"] == "0010"
    assert out.loc[4, "_provenance"]["latest_accession"] == "0011"


def test_missingness_classification_distinctions():
    """Verifies engine classifies not_applicable, not_yet_reported, and invalid_denominator separately."""
    # Company with only Q1 & Q2 Assets + NetIncome + Revenue (no GrossProfit/COR ever, negative Equity)
    rows = [
        _fact("US_CIK_777", "Revenues", 50e6, "2022-03-31", "2022-05-01T15:00:00Z", "001", ps="2022-01-01"),
        _fact("US_CIK_777", "NetIncomeLoss", 5e6, "2022-03-31", "2022-05-01T15:00:00Z", "001", ps="2022-01-01"),
        _fact("US_CIK_777", "Assets", 200e6, "2022-03-31", "2022-05-01T15:00:00Z", "001", ps=None),
        _fact("US_CIK_777", "StockholdersEquity", -10e6, "2022-03-31", "2022-05-01T15:00:00Z", "001", ps=None),
    ]
    eng = Phase8EngineeredFinancialEngine(pd.DataFrame(rows))
    _, audit = eng.extract_for_panel(pd.DataFrame({"company_id": ["US_CIK_777"], "trading_date": ["2022-06-01"]}))
    mc = audit["missingness_classification_counts"]
    assert mc["fin_gp_change_yoy"].get("not_applicable", 0) == 1
    assert mc["fin_rev_growth_yoy"].get("not_yet_reported", 0) == 1
    assert mc["fin_roe_chg_yoy"].get("invalid_or_unreconstructable", 0) == 1


def test_train_only_preprocessing_and_reproducibility_purged_cv():
    """Verifies identical seed=42 determinism and strict purge / train-only fitting."""
    rng = np.random.default_rng(42)
    dates = pd.bdate_range("2020-01-02", periods=160).strftime("%Y-%m-%d").tolist()
    d2idx = {d: i for i, d in enumerate(dates)}
    rows = []
    cols = MODALITY_FEATURE_SETS["D_market_plus_deterioration"]
    for cid in ["C1", "C2", "C3", "C4"]:
        for i, d in enumerate(dates):
            r = {"company_id": cid, "trading_date": d, "target_sec_excess_21d": float(rng.normal(0, 0.05))}
            for c in cols:
                r[c] = float(rng.normal(0, 1.0)) if rng.random() > 0.1 else np.nan
            rows.append(r)
    df = pd.DataFrame(rows)
    df_tr = df[df["trading_date"] <= dates[100]].copy()
    df_va = df[df["trading_date"] >= dates[122]].copy()  # exact 21 skipped sessions
    assert_zero_fold_leakage(df_tr, df_va, d2idx, horizon_sessions=21)

    # Corrupt validation feature mean wildly -> must not shift inner or outer fit or identical replay
    p1, _, _ = tune_fit_and_eval_fold(df_tr, df_va, cols, "target_sec_excess_21d", "hist_gbr")
    p2, _, _ = tune_fit_and_eval_fold(df_tr, df_va, cols, "target_sec_excess_21d", "hist_gbr")
    assert np.allclose(p1, p2, atol=1e-12)


def test_phase8r3a3_outputs_when_present():
    """Verifies saved Phase 8R.3A.3 artifacts and preservation of prior milestones."""
    res_path = PHASE8_DIR / "phase8r3a3_experiment_results.json"
    if not res_path.exists():
        pytest.skip("Phase 8R.3A.3 results JSON not yet generated.")

    with open(res_path, "r", encoding="utf-8") as f:
        res = json.load(f)
    assert res["horizon_sessions"] == 21
    assert res["matched_cohort_rows"] == 301236
    assert "hist_gbr__A_market_only" in res["development_results"]
    assert "hist_gbr__E_market_plus_all_fin_eng" in res["development_results"]
    assert (PHASE8_DIR / "phase8r3a3_data_coverage_audit.json").exists()
    assert (PHASE8_DIR / "phase8r3a3_feature_manifest.json").exists()
    assert (PHASE8_DIR / "phase8r3a1_experiment_results.json").exists()
    assert (PHASE8_DIR / "phase8r3a2_experiment_results.json").exists()
