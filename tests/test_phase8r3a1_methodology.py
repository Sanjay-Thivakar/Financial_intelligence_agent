"""
Phase 8R.3A.1 — Multi-Horizon Target, Purged Validation & Reproducibility Test Suite.

Covers:
1. 5d, 21d, and 63d adjusted forward-return target construction and trading-session indexing.
2. Corporate-action split adjustment invariance (4-for-1 split continuity).
3. Missing future observations masking at terminal horizon tail and truncated company tail.
4. Cross-sectional sector-neutral excess target correctness.
5. Horizon-appropriate purge gaps (H skipped sessions) and overlapping target-window isolation.
6. Chronological purged inner split fixing company-major splitting leakage.
7. Dependence-aware Newey-West HAC lag scaling (L = H - 1) and constant-prediction handling.
8. Train-only preprocessing isolation and deterministic reproducibility.
9. Real dataset 5d reproduction + non-destructive phase8r3a1 artifact verification (if present).
"""

import json
from pathlib import Path
import numpy as np
import pandas as pd
import pytest

from src.models.phase8r3a1_methodology import (
    FEATURE_MODALITIES,
    assert_zero_fold_leakage,
    build_horizon_fold_schedule,
    check_session_continuity,
    compute_daily_cross_sectional_ic,
    compute_horizon_targets,
    make_purged_inner_split,
    simulate_staggered_quintile_strategy,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PHASE8_DIR = PROJECT_ROOT / "data" / "processed" / "research" / "phase8"


def _make_synthetic_panel(n_days: int = 160, include_split_on_day: int = None) -> pd.DataFrame:
    dates = pd.bdate_range("2022-01-03", periods=n_days).strftime("%Y-%m-%d").tolist()
    rows = []
    for cid_idx, (cid, sec) in enumerate([("C1", "Tech"), ("C2", "Tech"), ("C3", "Health")]):
        base = 100.0 + 10.0 * cid_idx
        for i, d in enumerate(dates):
            adj_p = base * (1.001 ** i) * (1.0 + 0.002 * ((i + cid_idx) % 5))
            # Apply 4-for-1 split on unadjusted open/close starting at split day while adj_close stays smooth
            factor = 0.25 if (include_split_on_day is not None and cid == "C1" and i >= include_split_on_day) else 1.0
            rows.append({
                "company_id": cid,
                "ticker": cid,
                "trading_date": d,
                "sector": sec,
                "open": adj_p * factor * 0.999,
                "close": adj_p * factor,
                "adjusted_close": adj_p,
            })
    return pd.DataFrame(rows)


def test_horizon_target_alignment_and_terminal_masking():
    """Verifies T+1 open entry -> T+H close exit alignment and terminal H-row masking."""
    df = _make_synthetic_panel(n_days=90)
    out = compute_horizon_targets(df, horizons=[5, 21, 63])

    c1 = out[out["company_id"] == "C1"].sort_values("trading_date").reset_index(drop=True)
    assert c1["target_forward_return_5d_valid"].sum() == 85
    assert c1["target_forward_return_21d_valid"].sum() == 69
    assert c1["target_forward_return_63d_valid"].sum() == 27

    # Exact manual verification at index 0 for H=21
    entry_0 = c1.loc[1, "open"] * (c1.loc[1, "adjusted_close"] / c1.loc[1, "close"])
    exit_21 = c1.loc[21, "adjusted_close"]
    assert np.isclose(c1.loc[0, "target_forward_return_21d"], (exit_21 - entry_0) / entry_0, atol=1e-12)
    assert c1.loc[0, "target_entry_date_21d"] == c1.loc[1, "trading_date"]
    assert c1.loc[0, "target_exit_date_21d"] == c1.loc[21, "trading_date"]

    # Terminal 21 rows must be masked invalid and NaN
    assert not c1.loc[69:, "target_forward_return_21d_valid"].any()
    assert c1.loc[69:, "target_forward_return_21d"].isna().all()


def test_corporate_action_split_invariance():
    """Verifies a 4-for-1 split between entry (T+1) and exit (T+21) causes zero target jump."""
    df_clean = _make_synthetic_panel(n_days=60, include_split_on_day=None)
    df_split = _make_synthetic_panel(n_days=60, include_split_on_day=15)

    out_clean = compute_horizon_targets(df_clean, horizons=[5, 21])
    out_split = compute_horizon_targets(df_split, horizons=[5, 21])

    c1_clean = out_clean[(out_clean["company_id"] == "C1") & (out_clean["target_forward_return_21d_valid"] == True)]
    c1_split = out_split[(out_split["company_id"] == "C1") & (out_split["target_forward_return_21d_valid"] == True)]
    assert np.allclose(
        c1_clean["target_forward_return_21d"].to_numpy(),
        c1_split["target_forward_return_21d"].to_numpy(),
        atol=1e-12,
    )


def test_sector_neutral_excess_target_definition():
    """Verifies target_sec_excess_{H}d sums to ~0 within each (trading_date, sector)."""
    df = _make_synthetic_panel(n_days=40)
    out = compute_horizon_targets(df, horizons=[5, 21])
    tech = out[(out["sector"] == "Tech") & (out["target_forward_return_21d_valid"] == True)]
    grp_means = tech.groupby("trading_date")["target_sec_excess_21d"].mean()
    assert np.allclose(grp_means.to_numpy(), 0.0, atol=1e-12)


def test_horizon_specific_purge_and_leakage_guard():
    """Verifies purge schedules enforce H skipped sessions and leakage guard catches insufficient purge."""
    dates = pd.bdate_range("2019-01-02", periods=1257).strftime("%Y-%m-%d").tolist()
    d2idx = {d: i for i, d in enumerate(dates)}

    for H, expected_tier in [(5, "CONFIRMATORY_DEV_REUSED_BENCHMARK"), (21, "CONFIRMATORY_DEV_REUSED_BENCHMARK"), (63, "EXPLORATORY_UNDERPOWERED")]:
        sched = build_horizon_fold_schedule(dates, H)
        assert sched["validation_tier"] == expected_tier
        assert sched["newey_west_lag"] == H - 1
        for f in sched["dev_folds"] + [sched["benchmark_fold"]]:
            assert f["val_start_idx"] - f["train_end_idx"] == H + 1

    # Deliberately violate purge gap for H=21 (only 5 sessions skipped)
    df_tr = pd.DataFrame({"trading_date": dates[:252], "target_exit_date_21d": dates[21:273]})
    df_va_leaky = pd.DataFrame({"trading_date": dates[257:300]})
    with pytest.raises(AssertionError, match="Purge gap violated"):
        assert_zero_fold_leakage(df_tr, df_va_leaky, d2idx, horizon_sessions=21)


def test_purged_chronological_inner_split_has_zero_future_leakage():
    """Verifies inner hyperparameter split is chronological (not company-grouped) with >= H purge."""
    df = _make_synthetic_panel(n_days=252)
    dates = sorted(df["trading_date"].unique().tolist())
    d2idx = {d: i for i, d in enumerate(dates)}

    for H in (5, 21, 63):
        tr_m, va_m, meta = make_purged_inner_split(df["trading_date"], horizon_sessions=H)
        max_tr_date = df.loc[tr_m, "trading_date"].max()
        min_va_date = df.loc[va_m, "trading_date"].min()
        assert d2idx[min_va_date] - d2idx[max_tr_date] >= H + 1
        assert meta["inner_purge_sessions"] >= H


def test_session_continuity_check_flags_missing_internal_session():
    """Verifies check_session_continuity flags gaps accurately."""
    df = _make_synthetic_panel(n_days=20)
    assert check_session_continuity(df)["companies_with_internal_gaps"] == 0
    # Remove one interior session for C1
    drop_date = df.loc[df["company_id"] == "C1", "trading_date"].iloc[10]
    df_gapped = df[~((df["company_id"] == "C1") & (df["trading_date"] == drop_date))]
    res = check_session_continuity(df_gapped)
    assert res["companies_with_internal_gaps"] == 1
    assert res["max_internal_gap_sessions"] == 1


def test_constant_prediction_and_hac_lag_handling():
    """Constant predictions must return 0 IC / skip portfolio rather than silent rank ties."""
    dates = pd.bdate_range("2022-01-03", periods=40).strftime("%Y-%m-%d").tolist()
    rows = []
    for d in dates:
        for i in range(25):
            rows.append({
                "company_id": f"C{i:02d}",
                "trading_date": d,
                "pred_const": 0.001,
                "target_sec": 0.01 * (i - 12),
                "target_raw": 0.01 * (i - 12),
            })
    df_const = pd.DataFrame(rows)
    ic_res = compute_daily_cross_sectional_ic(df_const, "pred_const", "target_sec", hac_lag=20)
    assert ic_res["n_dates"] == 0
    assert ic_res["hac_pvalue"] == 1.0
    econ_res = simulate_staggered_quintile_strategy(df_const, "pred_const", "target_raw", horizon_sessions=21)
    assert "error" in econ_res


def test_real_phase8r2_continuity_and_phase8r3a1_outputs_if_present():
    """
    Verifies on real Phase 8R.2 PIT dataset: zero internal session gaps, exact 5d target match,
    and preservation of historical phase8_* and phase8r2_* files when phase8r3a1 outputs exist.
    """
    pit_path = PHASE8_DIR / "phase8_point_in_time_dataset.parquet"
    assert pit_path.exists()
    df_pit = pd.read_parquet(
        pit_path,
        columns=["company_id", "trading_date", "sector", "open", "close", "adjusted_close", "target_sec_excess", "target_forward_return_5d_valid"],
    )
    cont = check_session_continuity(df_pit)
    assert cont["companies_with_internal_gaps"] == 0

    df_5 = compute_horizon_targets(df_pit, horizons=[5])
    m = df_5["target_forward_return_5d_valid"] == True
    assert np.max(np.abs(df_5.loc[m, "target_sec_excess"] - df_5.loc[m, "target_sec_excess_5d"])) < 1e-12

    # Ensure prior baseline archives remain preserved untouched
    for fname in (
        "phase8_experiment_results.json",
        "phase8_predictions_development.parquet",
        "phase8_predictions_final_holdout.parquet",
        "phase8r2_dataset_manifest.json",
        "phase8r2_experiment_results.json",
        "phase8r2_predictions_development.parquet",
        "phase8r2_predictions_final_holdout.parquet",
    ):
        assert (PHASE8_DIR / fname).exists(), f"Preserved file missing: {fname}"

    r3_res = PHASE8_DIR / "phase8r3a1_experiment_results.json"
    if r3_res.exists():
        with open(r3_res, "r", encoding="utf-8") as f:
            payload = json.load(f)
        assert payload["phase"] == "Phase 8R.3A.1"
        assert set(payload["horizons"].keys()) == {"5d", "21d", "63d"}
        assert payload["horizons"]["63d"]["schedule"]["validation_tier"] == "EXPLORATORY_UNDERPOWERED"
        assert "realized_mtm_economics" in payload["horizons"]["21d"]["benchmark_2022_2023_results"]["hist_gbr__m_market_only"]
        assert "non_overlapping_block_sharpe" in payload["horizons"]["21d"]["benchmark_2022_2023_results"]["hist_gbr__m_market_only"]["realized_mtm_economics"]

        # Verify prediction archives for all 3 horizons exist
        for hk in (5, 21, 63):
            assert (PHASE8_DIR / f"phase8r3a1_predictions_{hk}d_development.parquet").exists()
            assert (PHASE8_DIR / f"phase8r3a1_predictions_{hk}d_benchmark_2022_2023.parquet").exists()
