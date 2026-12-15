"""
Phase 8R.3A.1 — Multi-Horizon Target, Purged Validation, and Evaluation Methodology.

Provides reproducible, leakage-free utilities for:
1. Horizon-consistent adjusted return targets (5, 21, and 63 trading sessions) with
   cross-sectional sector-neutral excess return construction.
2. Horizon-appropriate walk-forward fold generation with H-session purge gaps
   (val_start_idx - train_end_idx >= H + 1) and chronological purged inner tuning splits.
3. Dependence-aware evaluation metrics (daily cross-sectional Spearman IC, IC IR,
   Newey-West HAC with lag L = H - 1, RMSE/MAE/hit rate/pred std) and staggered
   H-tranche quintile portfolio simulation with empirical turnover and 10/20/30 bps costs.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple
import numpy as np
import pandas as pd
from scipy.stats import spearmanr, t as student_t

from src.features.target import ForwardReturnTargetEngine, TargetConfig

CLEANED_MARKET_FEATURES: List[str] = [
    "market_return_1d",
    "market_return_5d",
    "market_return_21d",
    "market_volatility_5d",
    "market_volatility_21d",
    "market_volatility_63d",
    "market_momentum_63d",
    "market_distance_sma20",
    "market_distance_sma50",
    "market_sma_ratio",
    "market_zscore_20d",
    "market_zscore_50d",
    "market_rsi_14d",
    "market_volume_change_1d",
    "market_volume_ratio_20d",
]

PHASE8R2_FINANCIAL_FEATURES: List[str] = [
    "fin_gross_margin",
    "fin_operating_margin",
    "fin_net_margin",
    "fin_roa",
    "fin_roe",
    "fin_debt_to_assets",
    "fin_debt_to_equity",
    "fin_liabilities_to_assets",
    "fin_liabilities_to_equity",
    "fin_current_ratio",
    "fin_cash_to_assets",
    "fin_ocf_to_assets",
    "fin_fcf_to_assets",
    "fin_ocf_to_net_income",
    "fin_accruals",
    "fin_earnings_yield",
    "fin_filing_age_days",
]

FEATURE_MODALITIES: Dict[str, List[str]] = {
    "m_market_only": CLEANED_MARKET_FEATURES,
    "m_financial_specialist": PHASE8R2_FINANCIAL_FEATURES,
    "m_combined": CLEANED_MARKET_FEATURES + PHASE8R2_FINANCIAL_FEATURES,
}


def compute_horizon_targets(
    df: pd.DataFrame,
    horizons: List[int] = (5, 21, 63),
) -> pd.DataFrame:
    """
    Constructs leakage-free H-trading-session forward returns and contemporaneous
    cross-sectional market-neutral / sector-neutral excess targets.

    Assumes df has contiguous active trading sessions per company_id (verified via
    check_session_continuity) and positive open, close, adjusted_close.
    """
    base = df.sort_values(["company_id", "trading_date"]).reset_index(drop=True).copy()
    if "adjusted_open" not in base.columns or base["adjusted_open"].isna().any():
        base["adjusted_open"] = base["open"] * (base["adjusted_close"] / base["close"])

    for h in horizons:
        col_raw = f"target_forward_return_{h}d"
        col_valid = f"target_forward_return_{h}d_valid"
        entry_col = f"target_entry_date_{h}d"
        exit_col = f"target_exit_date_{h}d"
        mkt_col = f"target_mkt_excess_{h}d"
        sec_col = f"target_sec_excess_{h}d"

        cfg = TargetConfig(
            horizon_sessions=int(h),
            allow_derived_adjusted_open=True,
            target_column_name=col_raw,
            target_valid_column_name=col_valid,
        )
        engine = ForwardReturnTargetEngine(cfg)
        cols_in = ["company_id", "trading_date", "open", "close", "adjusted_close", "adjusted_open"]
        t_df = engine.add_target(base[cols_in]).rename(
            columns={
                "target_entry_date": entry_col,
                "target_exit_date": exit_col,
            }
        )
        drop_existing = [c for c in (col_raw, col_valid, entry_col, exit_col) if c in base.columns]
        if drop_existing:
            base = base.drop(columns=drop_existing)
        base = base.merge(
            t_df[["company_id", "trading_date", col_raw, col_valid, entry_col, exit_col]],
            on=["company_id", "trading_date"],
            how="left",
        )

        valid_mask = base[col_valid] == True
        base[mkt_col] = np.nan
        base[sec_col] = np.nan

        valid_sub = base.loc[valid_mask, ["trading_date", "sector", col_raw]]
        mkt_mean = valid_sub.groupby("trading_date")[col_raw].transform("mean")
        sec_mean = valid_sub.groupby(["trading_date", "sector"])[col_raw].transform("mean")
        base.loc[valid_mask, mkt_col] = valid_sub[col_raw] - mkt_mean
        base.loc[valid_mask, sec_col] = valid_sub[col_raw] - sec_mean

    return base


def check_session_continuity(df: pd.DataFrame) -> Dict[str, Any]:
    """Verifies whether every company has zero internal gaps against global trading dates."""
    dates = sorted(df["trading_date"].unique().tolist())
    date_to_idx = {d: i for i, d in enumerate(dates)}
    g = df.groupby("company_id")["trading_date"].agg(["min", "max", "count"])
    span = g["max"].map(date_to_idx) - g["min"].map(date_to_idx) + 1
    missing = span - g["count"]
    companies_with_gaps = int((missing > 0).sum())
    return {
        "total_companies": int(len(g)),
        "total_global_dates": int(len(dates)),
        "companies_with_internal_gaps": companies_with_gaps,
        "max_internal_gap_sessions": int(missing.max()) if len(missing) else 0,
    }


def build_horizon_fold_schedule(
    unique_dates: List[str],
    horizon_sessions: int,
) -> Dict[str, Any]:
    """
    Constructs strictly purged chronological development folds and reused 2022-2023
    benchmark partition tailored to horizon_sessions.

    Invariant: v_start_idx - t_end_idx >= horizon_sessions + 1 (exact H skipped sessions),
    meaning every training sample exits at T_train + H <= t_end_idx + H < v_start_idx.
    """
    dates = sorted(unique_dates)
    d2idx = {d: i for i, d in enumerate(dates)}
    H = int(horizon_sessions)

    def _make_fold(fold_id: Any, tr_start: str, tr_end_target: str, va_end_target: str) -> Dict[str, Any]:
        tr_end = max(d for d in dates if d <= tr_end_target)
        tr_end_idx = d2idx[tr_end]
        va_start_idx = tr_end_idx + H + 1
        va_start = dates[va_start_idx]
        va_end = max(d for d in dates if d <= va_end_target)
        return {
            "fold_id": fold_id,
            "train_start": tr_start,
            "train_end": tr_end,
            "val_start": va_start,
            "val_end": va_end,
            "purge_skipped_sessions": H,
            "train_end_idx": tr_end_idx,
            "val_start_idx": va_start_idx,
        }

    if H in (5, 21):
        validation_tier = "CONFIRMATORY_DEV_REUSED_BENCHMARK"
        schedule_type = "4_semi_annual_expanding"
        dev_specs = [
            (1, "2019-01-02", "2019-12-31", "2020-06-30"),
            (2, "2019-01-02", "2020-06-30", "2020-12-31"),
            (3, "2019-01-02", "2020-12-31", "2021-06-30"),
            (4, "2019-01-02", "2021-06-30", "2021-12-31"),
        ]
    elif H == 63:
        # 6-month folds shrink to ~62 sessions under 63d purge (T <= L = 62);
        # use 2 annual dev folds and explicitly flag low effective independent sample size.
        validation_tier = "EXPLORATORY_UNDERPOWERED"
        schedule_type = "2_annual_expanding"
        dev_specs = [
            (1, "2019-01-02", "2019-12-31", "2020-12-31"),
            (2, "2019-01-02", "2020-12-31", "2021-12-31"),
        ]
    else:
        raise ValueError(f"Unsupported horizon_sessions: {H}")

    dev_folds = [_make_fold(*spec) for spec in dev_specs]
    benchmark_fold = _make_fold("reused_benchmark_2022_2023", "2019-01-02", "2021-12-31", dates[-1])

    return {
        "horizon_sessions": H,
        "purge_skipped_sessions": H,
        "newey_west_lag": H - 1,
        "validation_tier": validation_tier,
        "schedule_type": schedule_type,
        "dev_folds": dev_folds,
        "benchmark_fold": benchmark_fold,
    }


def make_purged_inner_split(
    train_dates_series: pd.Series,
    horizon_sessions: int,
    min_inner_train_dates: int = 60,
) -> Tuple[np.ndarray, np.ndarray, Dict[str, Any]]:
    """
    Generates chronological purged inner train/validation boolean masks over training dates
    to prevent cross-company or overlapping-target leakage during hyperparameter selection.
    """
    unique_tr_dates = sorted(train_dates_series.unique().tolist())
    n_dates = len(unique_tr_dates)
    H = int(horizon_sessions)

    val_len = max(H, int(0.25 * n_dates))
    tr_end_idx = n_dates - H - val_len - 1
    if tr_end_idx + 1 < min_inner_train_dates:
        # Preserve H purge gap while allocating >= H inner val dates
        remaining = n_dates - H - 1
        if remaining < 2 * H:
            raise ValueError(
                f"Insufficient training dates ({n_dates}) for purged inner split at H={H}."
            )
        tr_end_idx = max(H, int(remaining * 0.65)) - 1
        val_start_idx = tr_end_idx + H + 1
    else:
        val_start_idx = tr_end_idx + H + 1

    tr_in_dates = set(unique_tr_dates[: tr_end_idx + 1])
    va_in_dates = set(unique_tr_dates[val_start_idx:])

    tr_mask = train_dates_series.isin(tr_in_dates).to_numpy()
    va_mask = train_dates_series.isin(va_in_dates).to_numpy()

    meta = {
        "inner_train_dates": len(tr_in_dates),
        "inner_purge_sessions": val_start_idx - tr_end_idx - 1,
        "inner_val_dates": len(va_in_dates),
        "inner_train_range": [unique_tr_dates[0], unique_tr_dates[tr_end_idx]],
        "inner_val_range": [unique_tr_dates[val_start_idx], unique_tr_dates[-1]],
    }
    return tr_mask, va_mask, meta


def assert_zero_fold_leakage(
    df_tr: pd.DataFrame,
    df_va: pd.DataFrame,
    date_to_idx: Dict[str, int],
    horizon_sessions: int,
) -> None:
    """Asserts both index-level H-session purge and target exit date < val decision date."""
    tr_max = str(df_tr["trading_date"].max())
    va_min = str(df_va["trading_date"].min())
    diff = date_to_idx[va_min] - date_to_idx[tr_max]
    if diff < horizon_sessions + 1:
        raise AssertionError(
            f"Purge gap violated for H={horizon_sessions}: val_start({va_min}) - train_end({tr_max}) = {diff} < {horizon_sessions + 1}"
        )
    exit_col = f"target_exit_date_{horizon_sessions}d"
    if exit_col in df_tr.columns:
        max_exit = str(df_tr[exit_col].dropna().max())
        if date_to_idx[max_exit] >= date_to_idx[va_min]:
            raise AssertionError(
                f"Overlapping target leakage: max train target_exit_date={max_exit} >= val_start={va_min}"
            )


def compute_regression_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> Dict[str, float]:
    rmse = float(np.sqrt(np.mean((y_true - y_pred) ** 2)))
    mae = float(np.mean(np.abs(y_true - y_pred)))
    valid_mask = (y_true != 0) & (y_pred != 0)
    hit_rate = (
        float(np.mean(np.sign(y_true[valid_mask]) == np.sign(y_pred[valid_mask])))
        if valid_mask.sum() > 0
        else 0.5
    )
    return {
        "rmse": rmse,
        "mae": mae,
        "hit_rate": hit_rate,
        "pred_std": float(np.std(y_pred)),
    }


def _newey_west_summary(vals: np.ndarray, lag: int) -> Dict[str, Any]:
    T_dates = len(vals)
    mean_v = float(np.mean(vals))
    median_v = float(np.median(vals))
    std_v = float(np.std(vals, ddof=1)) if T_dates > 1 else 0.0
    ic_ir = float(mean_v / std_v) if std_v > 1e-12 else 0.0
    pct_pos = float(np.mean(vals > 0) * 100.0)

    gamma_0 = float(np.var(vals, ddof=1)) if T_dates > 1 else 0.0
    L = min(int(lag), max(T_dates - 2, 0))
    if T_dates > 2 and L >= 1:
        gammas = [float(np.cov(vals[:-l], vals[l:])[0, 1]) for l in range(1, L + 1)]
        v_hac = gamma_0 + 2.0 * sum((1.0 - (l / (L + 1.0))) * gammas[l - 1] for l in range(1, L + 1))
    else:
        v_hac = gamma_0

    eff_n = float((T_dates * gamma_0) / max(v_hac, 1e-12)) if (T_dates > 0 and gamma_0 > 0) else float(T_dates)
    se_hac = float(np.sqrt(max(v_hac, 1e-12) / T_dates)) if T_dates > 0 else 0.0
    t_hac = float(mean_v / se_hac) if se_hac > 0 else 0.0
    p_hac = float(2.0 * (1.0 - student_t.cdf(abs(t_hac), df=max(T_dates - 1, 1)))) if se_hac > 0 else 1.0

    return {
        "n_dates": int(T_dates),
        "hac_lag": int(L),
        "effective_n_approx": round(eff_n, 2),
        "mean_daily_ic": mean_v,
        "median_daily_ic": median_v,
        "std_daily_ic": std_v,
        "ic_ir_daily": ic_ir,
        "ic_ir_annualized_exploratory": float(ic_ir * np.sqrt(252.0)),
        "pct_positive_ic_days": pct_pos,
        "hac_se": se_hac,
        "hac_tstat": t_hac,
        "hac_pvalue": p_hac,
    }


def compute_daily_cross_sectional_ic(
    df_pred: pd.DataFrame,
    pred_col: str,
    target_col: str,
    hac_lag: int,
) -> Dict[str, Any]:
    daily_records: List[Tuple[str, float]] = []
    for d, d_sub in df_pred.groupby("trading_date", sort=True):
        if len(d_sub) >= 10:
            preds = d_sub[pred_col].to_numpy()
            if np.std(preds) < 1e-12:
                continue
            c, _ = spearmanr(d_sub[target_col].to_numpy(), preds)
            if not np.isnan(c):
                daily_records.append((str(d), float(c)))

    if not daily_records:
        return {
            "n_dates": 0,
            "hac_lag": int(hac_lag),
            "effective_n_approx": 0.0,
            "mean_daily_ic": 0.0,
            "median_daily_ic": 0.0,
            "std_daily_ic": 0.0,
            "ic_ir_daily": 0.0,
            "ic_ir_annualized_exploratory": 0.0,
            "pct_positive_ic_days": 0.0,
            "hac_se": 0.0,
            "hac_tstat": 0.0,
            "hac_pvalue": 1.0,
            "daily_ics": {},
        }

    ic_vals = np.array([r[1] for r in daily_records], dtype=float)
    summary = _newey_west_summary(ic_vals, lag=hac_lag)
    summary["daily_ics"] = dict(daily_records)
    return summary


def compute_paired_ic_difference(
    daily_ics_a: Dict[str, float],
    daily_ics_b: Dict[str, float],
    hac_lag: int,
) -> Dict[str, Any]:
    """Computes paired Model B - Model A IC difference with Newey-West HAC at lag L."""
    common_dates = sorted(set(daily_ics_a.keys()).intersection(set(daily_ics_b.keys())))
    if len(common_dates) < 10:
        return {"n_dates": len(common_dates), "hac_lag": int(hac_lag), "delta_mean_ic": 0.0, "delta_hac_pvalue": 1.0}

    diffs = np.array([daily_ics_b[d] - daily_ics_a[d] for d in common_dates], dtype=float)
    nw = _newey_west_summary(diffs, lag=hac_lag)
    return {
        "n_dates": nw["n_dates"],
        "hac_lag": nw["hac_lag"],
        "delta_mean_ic": nw["mean_daily_ic"],
        "delta_median_ic": nw["median_daily_ic"],
        "pct_improved_dates": nw["pct_positive_ic_days"],
        "delta_hac_se": nw["hac_se"],
        "delta_hac_tstat": nw["hac_tstat"],
        "delta_hac_pvalue": nw["hac_pvalue"],
    }


def simulate_staggered_quintile_strategy(
    df_pred: pd.DataFrame,
    pred_col: str,
    return_col: str,
    horizon_sessions: int,
) -> Dict[str, Any]:
    """
    Simulates an equal-weighted H-tranche dollar-neutral Q5 Long / Q1 Short strategy.
    Computes exact staggered portfolio empirical 1-way & 2-way turnover as well as
    standardized (1/H tranche) baseline turnover, and net returns across 10/20/30 bps.
    """
    H = int(horizon_sessions)
    dates = sorted(df_pred["trading_date"].unique().tolist())
    all_cids = sorted(df_pred["company_id"].unique().tolist())
    cid_to_idx = {cid: i for i, cid in enumerate(all_cids)}
    n_assets = len(all_cids)

    daily_gross: List[float] = []
    tranche_weights: List[np.ndarray] = []
    book_weights: Optional[np.ndarray] = None
    emp_one_way_turnovers: List[float] = []
    emp_two_way_turnovers: List[float] = []
    prev_book: Optional[np.ndarray] = None

    for d in dates:
        sub = df_pred[df_pred["trading_date"] == d]
        if len(sub) < 20 or float(sub[pred_col].std()) < 1e-12:
            continue

        ranks = sub[pred_col].rank(pct=True)
        long_leg = sub[ranks >= 0.80]
        short_leg = sub[ranks <= 0.20]
        if long_leg.empty or short_leg.empty:
            continue

        ls_spread_hd = float(long_leg[return_col].mean() - short_leg[return_col].mean())
        daily_gross.append(ls_spread_hd / float(H))

        w = np.zeros(n_assets, dtype=np.float32)
        w_l = 1.0 / len(long_leg)
        w_s = -1.0 / len(short_leg)
        for cid in long_leg["company_id"]:
            w[cid_to_idx[cid]] = w_l
        for cid in short_leg["company_id"]:
            w[cid_to_idx[cid]] = w_s

        tranche_weights.append(w)
        if len(tranche_weights) > H:
            tranche_weights.pop(0)
        book_weights = np.sum(tranche_weights, axis=0) / float(H)

        if prev_book is not None:
            two_way = float(np.sum(np.abs(book_weights - prev_book)))
            emp_two_way_turnovers.append(two_way)
            emp_one_way_turnovers.append(0.5 * two_way)
        prev_book = book_weights.copy()

    if len(daily_gross) < 5:
        return {"error": "Insufficient valid daily observations or degenerate constant predictions"}

    gross_arr = np.array(daily_gross, dtype=float)
    cum_gross = float(np.prod(1.0 + gross_arr) - 1.0)
    ann_gross_ret = float(np.mean(gross_arr) * 252.0)
    ann_vol = float(np.std(gross_arr, ddof=1) * np.sqrt(252.0))
    gross_sharpe = float(ann_gross_ret / ann_vol) if ann_vol > 1e-12 else 0.0

    wealth = np.cumprod(1.0 + gross_arr)
    peaks = np.maximum.accumulate(wealth)
    max_dd = float(np.min((wealth - peaks) / peaks))

    emp_one_way = float(np.mean(emp_one_way_turnovers)) if emp_one_way_turnovers else 0.0
    emp_two_way = float(np.mean(emp_two_way_turnovers)) if emp_two_way_turnovers else 0.0

    # Standardized conservative turnover aligned with Phase 8R.1: 0.40 for 5d, scaled as 2.0/H for Hd
    std_two_way = 0.40 if H == 5 else float(2.0 / H)
    std_one_way = 0.5 * std_two_way

    def _cost_dict(turnover_rate: float) -> Dict[str, Dict[str, float]]:
        out: Dict[str, Dict[str, float]] = {}
        for bps in (10, 20, 30):
            cost_rate = (bps / 10000.0) * turnover_rate
            net_arr = gross_arr - cost_rate
            cum_net = float(np.prod(1.0 + net_arr) - 1.0)
            ann_net = float(np.mean(net_arr) * 252.0)
            net_sh = float(ann_net / ann_vol) if ann_vol > 1e-12 else 0.0
            out[f"{bps}bps"] = {
                "cum_net_return": cum_net,
                "ann_net_return": ann_net,
                "net_sharpe": net_sh,
            }
        return out

    return {
        "n_sessions": int(len(gross_arr)),
        "cum_gross_return": cum_gross,
        "ann_gross_return": ann_gross_ret,
        "ann_volatility": ann_vol,
        "gross_sharpe": gross_sharpe,
        "max_drawdown": max_dd,
        "return_distribution": {
            "mean_daily": float(np.mean(gross_arr)),
            "std_daily": float(np.std(gross_arr, ddof=1)),
            "min_daily": float(np.min(gross_arr)),
            "p05_daily": float(np.quantile(gross_arr, 0.05)),
            "median_daily": float(np.median(gross_arr)),
            "p95_daily": float(np.quantile(gross_arr, 0.95)),
            "max_daily": float(np.max(gross_arr)),
        },
        "empirical_staggered_one_way_turnover": emp_one_way,
        "empirical_staggered_two_way_turnover": emp_two_way,
        "standardized_phase8_turnover_param": std_two_way,
        "standardized_one_way_turnover_param": std_one_way,
        "cost_scenarios_empirical_1way": _cost_dict(emp_one_way),
        "cost_scenarios_standardized_legacy": _cost_dict(std_two_way),
    }


def compute_realized_mtm_and_block_economics(
    df_pred: pd.DataFrame,
    pred_col: str,
    raw_return_col: str,
    horizon_sessions: int,
    dates_ordered: List[str],
    date_to_idx: Dict[str, int],
    cids_ordered: List[str],
    cid_to_idx: Dict[str, int],
    r_intra_piv: np.ndarray,
    r_cc_piv: np.ndarray,
) -> Dict[str, Any]:
    """
    Computes unsmoothed portfolio performance metrics over saved daily predictions:
    1. Realized daily mark-to-market (MTM) return of the H-tranche staggered book
       (day 1 intraday open-to-close + days 2..H close-to-close carry), avoiding the
       volatility-smoothing artifact present in ls_spread_Hd / H.
    2. Disjoint non-overlapping H-day block Sharpe ratio (step = H trading sessions).
    """
    H = int(horizon_sessions)
    n_assets = len(cids_ordered)
    tranches: Dict[str, np.ndarray] = {}
    p_dates = sorted(df_pred["trading_date"].unique().tolist())

    for d, sub in df_pred.groupby("trading_date", sort=True):
        if len(sub) < 20 or float(sub[pred_col].std()) < 1e-12:
            continue
        rk = sub[pred_col].rank(pct=True)
        lg = sub[rk >= 0.80]["company_id"].tolist()
        sh = sub[rk <= 0.20]["company_id"].tolist()
        if not lg or not sh:
            continue
        w = np.zeros(n_assets, dtype=np.float64)
        w[[cid_to_idx[c] for c in lg]] = 1.0 / len(lg)
        w[[cid_to_idx[c] for c in sh]] = -1.0 / len(sh)
        tranches[str(d)] = w

    if not tranches:
        return {"error": "No valid prediction cross-sections"}

    i0 = date_to_idx[min(tranches)] + 1
    i1 = min(len(dates_ordered) - 1, date_to_idx[max(tranches)] + H)
    daily_mtm: List[float] = []
    book_hist: List[np.ndarray] = []

    for si in range(i0, i1 + 1):
        ret = 0.0
        book = np.zeros(n_assets, dtype=np.float64)
        if si - 1 >= 0 and dates_ordered[si - 1] in tranches:
            w_ent = tranches[dates_ordered[si - 1]]
            ret += float(np.dot(w_ent, r_intra_piv[si])) / float(H)
            book += w_ent / float(H)
        for k in range(2, H + 1):
            if si - k >= 0 and dates_ordered[si - k] in tranches:
                w_car = tranches[dates_ordered[si - k]]
                ret += float(np.dot(w_car, r_cc_piv[si])) / float(H)
                book += w_car / float(H)
        daily_mtm.append(ret)
        book_hist.append(book)

    arr = np.array(daily_mtm, dtype=float)
    if len(arr) < 5:
        return {"error": "Insufficient MTM sessions"}

    ann_ret = float(np.mean(arr) * 252.0)
    ann_vol = float(np.std(arr, ddof=1) * np.sqrt(252.0))
    mtm_sh = float(ann_ret / ann_vol) if ann_vol > 1e-12 else 0.0
    cum_gross = float(np.prod(1.0 + arr) - 1.0)
    wealth = np.cumprod(1.0 + arr)
    peaks = np.maximum.accumulate(wealth)
    max_dd = float(np.min((wealth - peaks) / peaks))

    # Empirical staggered 1-way turnover from actual active MTM book weights
    one_way_to = [
        0.5 * float(np.sum(np.abs(book_hist[j] - book_hist[j - 1])))
        for j in range(1, len(book_hist))
    ]
    emp_1way = float(np.mean(one_way_to)) if one_way_to else 0.0

    # Two-way round-trip assumption aligned cleanly to 1-way turnover * 2 * bps or 1-way * bps
    # Match Phase 8R.1 empirical formulation: daily cost_rate = (bps / 10000) * emp_1way
    mtm_costs: Dict[str, Dict[str, float]] = {}
    for bps in (10, 20, 30):
        cost = (bps / 10000.0) * emp_1way
        net_arr = arr - cost
        ann_net = float(np.mean(net_arr) * 252.0)
        mtm_costs[f"{bps}bps"] = {
            "cum_net_return": float(np.prod(1.0 + net_arr) - 1.0),
            "ann_net_return": ann_net,
            "net_sharpe": float(ann_net / ann_vol) if ann_vol > 1e-12 else 0.0,
        }

    # Non-overlapping H-day block Sharpe
    blk_rets: List[float] = []
    for idx_b in range(0, len(p_dates), H):
        d = p_dates[idx_b]
        sub = df_pred[df_pred["trading_date"] == d]
        if len(sub) < 20 or float(sub[pred_col].std()) < 1e-12:
            continue
        rk = sub[pred_col].rank(pct=True)
        lg = sub[rk >= 0.80]
        sh = sub[rk <= 0.20]
        if not lg.empty and not sh.empty:
            blk_rets.append(float(lg[raw_return_col].mean() - sh[raw_return_col].mean()))
    blk_arr = np.array(blk_rets, dtype=float)
    blk_sh = (
        float((np.mean(blk_arr) / np.std(blk_arr, ddof=1)) * np.sqrt(252.0 / float(H)))
        if len(blk_arr) > 2 and np.std(blk_arr, ddof=1) > 1e-12
        else 0.0
    )

    return {
        "n_mtm_sessions": int(len(arr)),
        "mtm_cum_gross_return": cum_gross,
        "mtm_ann_gross_return": ann_ret,
        "mtm_ann_volatility": ann_vol,
        "mtm_gross_sharpe": mtm_sh,
        "mtm_max_drawdown": max_dd,
        "mtm_empirical_1way_turnover": emp_1way,
        "mtm_cost_scenarios_empirical_1way": mtm_costs,
        "non_overlapping_blocks": int(len(blk_arr)),
        "non_overlapping_block_sharpe": blk_sh,
    }
