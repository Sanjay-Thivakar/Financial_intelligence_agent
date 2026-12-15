"""
Phase 8R.3A.1 — Controlled Multi-Horizon & Multi-Model Baseline Evaluation.

Executes a fair, leakage-free baseline evaluation across:
- Horizons: 5d, 21d (4 semi-annual dev folds + 2022-2023 reused benchmark),
            and 63d (2 annual dev folds + 2022-2023 reused benchmark, EXPLORATORY_UNDERPOWERED).
- Model Families: Ridge, ElasticNet, HistGradientBoostingRegressor, RandomForestRegressor.
- Modalities: Market-Only (15), Financial-Reports-Only (17), Combined (32).
- Strictly preserves all phase8_* and phase8r2_* files; writes only to phase8r3a1_*.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

os.environ.setdefault("LOKY_MAX_CPU_COUNT", str(min(8, os.cpu_count() or 4)))

import numpy as np
import pandas as pd
import scipy
import sklearn
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import ElasticNet, Ridge
from sklearn.preprocessing import StandardScaler

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.models.phase8r3a1_methodology import (
    FEATURE_MODALITIES,
    assert_zero_fold_leakage,
    build_horizon_fold_schedule,
    check_session_continuity,
    compute_daily_cross_sectional_ic,
    compute_horizon_targets,
    compute_paired_ic_difference,
    compute_realized_mtm_and_block_economics,
    compute_regression_metrics,
    make_purged_inner_split,
    simulate_staggered_quintile_strategy,
)

DATASET_PATH = PROJECT_ROOT / "data" / "processed" / "research" / "phase8" / "phase8_point_in_time_dataset.parquet"
OUTPUT_DIR = PROJECT_ROOT / "data" / "processed" / "research" / "phase8"
RANDOM_SEED = 42


def compute_sha256(filepath: Path) -> str:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


MODEL_GRIDS: Dict[str, List[Dict[str, Any]]] = {
    "ridge": [{"alpha": a} for a in (0.01, 0.1, 1.0, 10.0, 100.0, 1000.0, 10000.0)],
    "elastic_net": [
        {"alpha": a, "l1_ratio": l1, "max_iter": 1500, "tol": 1e-4, "random_state": RANDOM_SEED}
        for a in (1e-4, 5e-4, 1e-3, 5e-3, 1e-2)
        for l1 in (0.2, 0.8)
    ],
    "hist_gbr": [
        {
            "max_depth": d,
            "learning_rate": 0.05,
            "max_iter": 100,
            "min_samples_leaf": 100,
            "l2_regularization": l2,
            "random_state": RANDOM_SEED,
        }
        for d in (3, 5)
        for l2 in (1.0, 20.0)
    ],
    "random_forest": [
        {
            "n_estimators": 80,
            "max_depth": d,
            "min_samples_leaf": leaf,
            "max_features": "sqrt",
            "max_samples": 0.4,
            "n_jobs": -1,
            "random_state": RANDOM_SEED,
        }
        for d in (6, 10)
        for leaf in (100, 250)
    ],
}


def build_estimator(family: str, params: Dict[str, Any]):
    if family == "ridge":
        return Ridge(**params)
    if family == "elastic_net":
        return ElasticNet(**params)
    if family == "hist_gbr":
        return HistGradientBoostingRegressor(**params)
    if family == "random_forest":
        return RandomForestRegressor(**params)
    raise ValueError(f"Unknown model family: {family}")


def tune_and_fit_fold(
    df_tr: pd.DataFrame,
    df_va: pd.DataFrame,
    feature_cols: List[str],
    target_col: str,
    family: str,
    horizon_sessions: int,
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """
    Chronologically sorts df_tr, runs purged inner hyperparameter selection using
    train-only imputation/scaling, then refits on full df_tr with train-only preprocessing.
    """
    tr_sorted = df_tr.sort_values(["trading_date", "company_id"]).reset_index(drop=True)
    tr_in_mask, va_in_mask, inner_meta = make_purged_inner_split(
        tr_sorted["trading_date"], horizon_sessions=horizon_sessions
    )

    X_tr_all = tr_sorted[feature_cols].to_numpy(dtype=np.float32)
    y_tr_all = tr_sorted[target_col].to_numpy(dtype=np.float32)
    X_va_out = df_va[feature_cols].to_numpy(dtype=np.float32)

    # Inner tuning preprocessing fit STRICTLY on inner train
    imp_in = SimpleImputer(strategy="median")
    scl_in = StandardScaler()
    X_in_tr = scl_in.fit_transform(imp_in.fit_transform(X_tr_all[tr_in_mask]))
    y_in_tr = y_tr_all[tr_in_mask]
    X_in_va = scl_in.transform(imp_in.transform(X_tr_all[va_in_mask]))
    y_in_va = y_tr_all[va_in_mask]

    best_params: Dict[str, Any] = MODEL_GRIDS[family][0]
    best_rmse = float("inf")
    for cfg in MODEL_GRIDS[family]:
        est = build_estimator(family, cfg)
        est.fit(X_in_tr, y_in_tr)
        preds_in = est.predict(X_in_va)
        rmse_in = float(np.sqrt(np.mean((y_in_va - preds_in) ** 2)))
        if rmse_in < best_rmse:
            best_rmse = rmse_in
            best_params = dict(cfg)

    # Outer fold preprocessing fit STRICTLY on full outer training slice
    imp_out = SimpleImputer(strategy="median")
    scl_out = StandardScaler()
    X_tr_scl = scl_out.fit_transform(imp_out.fit_transform(X_tr_all))
    X_va_scl = scl_out.transform(imp_out.transform(X_va_out))

    final_est = build_estimator(family, best_params)
    final_est.fit(X_tr_scl, y_tr_all)
    val_preds = final_est.predict(X_va_scl).astype(np.float64)

    meta = {
        "best_params": best_params,
        "best_inner_rmse": best_rmse,
        "n_train": int(len(tr_sorted)),
        "n_val": int(len(df_va)),
        "inner_split": inner_meta,
    }
    return val_preds, meta


def evaluate_horizon(
    df_all: pd.DataFrame,
    date_to_idx: Dict[str, int],
    horizon_sessions: int,
) -> Dict[str, Any]:
    H = int(horizon_sessions)
    t_h = time.time()
    target_col = f"target_sec_excess_{H}d"
    raw_col = f"target_forward_return_{H}d"
    valid_col = f"target_forward_return_{H}d_valid"
    exit_col = f"target_exit_date_{H}d"

    df_eval = df_all[(df_all[valid_col] == True) & (df_all["fin_core_valid"] == True)].copy()
    df_eval = df_eval.sort_values(["trading_date", "company_id"]).reset_index(drop=True)

    schedule = build_horizon_fold_schedule(sorted(df_all["trading_date"].unique().tolist()), H)
    hac_lag = schedule["newey_west_lag"]

    print(f"\n{'=' * 95}")
    print(f"HORIZON H={H} TRADING SESSIONS ({schedule['validation_tier']}, {schedule['schedule_type']}, Purge={H}d, NW Lag={hac_lag})")
    print(f"Matched cohort rows: {len(df_eval):,}")
    print(f"{'=' * 95}")

    model_families = ["ridge", "elastic_net", "hist_gbr", "random_forest"]
    modalities = ["m_market_only", "m_financial_specialist", "m_combined"]

    # 1. Development Walk-Forward Evaluation (2020-2021)
    oos_dev_frames: List[pd.DataFrame] = []
    dev_results: Dict[str, Dict[str, Any]] = {
        f"{fam}__{mod}": {"family": fam, "modality": mod, "folds": {}, "pooled": {}}
        for fam in model_families
        for mod in modalities
    }

    for fspec in schedule["dev_folds"]:
        fid = fspec["fold_id"]
        tr_mask = (df_eval["trading_date"] >= fspec["train_start"]) & (df_eval["trading_date"] <= fspec["train_end"])
        va_mask = (df_eval["trading_date"] >= fspec["val_start"]) & (df_eval["trading_date"] <= fspec["val_end"])
        df_tr = df_eval.loc[tr_mask]
        df_va = df_eval.loc[va_mask]
        assert_zero_fold_leakage(df_tr, df_va, date_to_idx, H)

        fold_df = df_va[["company_id", "ticker", "trading_date", "sector", raw_col, target_col, exit_col]].copy()
        fold_df["fold"] = fid

        print(f"\n  [H={H} Dev Fold {fid}] Train: {fspec['train_start']}..{fspec['train_end']} ({len(df_tr):,}) -> Purge {H}d -> Val: {fspec['val_start']}..{fspec['val_end']} ({len(df_va):,})")

        for fam in model_families:
            for mod in modalities:
                key = f"{fam}__{mod}"
                pred_col = f"pred_{key}"
                t_fit = time.time()
                preds, meta = tune_and_fit_fold(df_tr, df_va, FEATURE_MODALITIES[mod], target_col, fam, H)
                fold_df[pred_col] = preds
                reg = compute_regression_metrics(fold_df[target_col].to_numpy(), preds)
                ic = compute_daily_cross_sectional_ic(fold_df, pred_col, target_col, hac_lag=hac_lag)
                dev_results[key]["folds"][str(fid)] = {
                    "regression": reg,
                    "ic": {k: v for k, v in ic.items() if k != "daily_ics"},
                    "meta": meta,
                }
                print(
                    f"    {key:<38} | RMSE={reg['rmse']:.4f} IC={ic['mean_daily_ic']:+.4f} "
                    f"IR={ic['ic_ir_daily']:+.3f} p={ic['hac_pvalue']:.4f} std={reg['pred_std']:.5f} ({time.time()-t_fit:.1f}s)"
                )

        oos_dev_frames.append(fold_df)

    df_oos_dev = pd.concat(oos_dev_frames, axis=0).reset_index(drop=True)
    dev_daily_ics: Dict[str, Dict[str, float]] = {}

    for key, store in dev_results.items():
        pred_col = f"pred_{key}"
        reg = compute_regression_metrics(df_oos_dev[target_col].to_numpy(), df_oos_dev[pred_col].to_numpy())
        ic = compute_daily_cross_sectional_ic(df_oos_dev, pred_col, target_col, hac_lag=hac_lag)
        econ = simulate_staggered_quintile_strategy(df_oos_dev, pred_col, raw_col, horizon_sessions=H)
        dev_daily_ics[key] = ic["daily_ics"]
        store["pooled"] = {
            "regression": reg,
            "ic": {k: v for k, v in ic.items() if k != "daily_ics"},
            "economic_sim": econ,
        }

    # Incremental delta (m_combined - m_market_only) per family & vs Ridge market reference
    dev_deltas: Dict[str, Any] = {}
    for fam in model_families:
        dev_deltas[f"{fam}__combined_minus_market"] = compute_paired_ic_difference(
            dev_daily_ics[f"{fam}__m_market_only"],
            dev_daily_ics[f"{fam}__m_combined"],
            hac_lag=hac_lag,
        )
        if fam != "ridge":
            for mod in modalities:
                dev_deltas[f"{fam}__{mod}_minus_ridge_{mod}"] = compute_paired_ic_difference(
                    dev_daily_ics[f"ridge__{mod}"],
                    dev_daily_ics[f"{fam}__{mod}"],
                    hac_lag=hac_lag,
                )

    dev_pred_path = OUTPUT_DIR / f"phase8r3a1_predictions_{H}d_development.parquet"
    df_oos_dev.to_parquet(dev_pred_path, index=False)

    # 2. Reused Historical Benchmark (2022-2023)
    b_spec = schedule["benchmark_fold"]
    tr_b = (df_eval["trading_date"] >= b_spec["train_start"]) & (df_eval["trading_date"] <= b_spec["train_end"])
    va_b = (df_eval["trading_date"] >= b_spec["val_start"]) & (df_eval["trading_date"] <= b_spec["val_end"])
    df_tr_b = df_eval.loc[tr_b]
    df_va_b = df_eval.loc[va_b]
    assert_zero_fold_leakage(df_tr_b, df_va_b, date_to_idx, H)

    bench_df = df_va_b[["company_id", "ticker", "trading_date", "sector", raw_col, target_col, exit_col]].copy()
    bench_results: Dict[str, Any] = {}
    bench_daily_ics: Dict[str, Dict[str, float]] = {}

    print(f"\n  [H={H} Reused Benchmark 2022-2023] Train: {b_spec['train_start']}..{b_spec['train_end']} ({len(df_tr_b):,}) -> Purge {H}d -> Eval: {df_va_b['trading_date'].min()}..{df_va_b['trading_date'].max()} ({len(df_va_b):,}, {df_va_b['trading_date'].nunique()}d)")

    for fam in model_families:
        for mod in modalities:
            key = f"{fam}__{mod}"
            pred_col = f"pred_{key}"
            t_fit = time.time()
            preds, meta = tune_and_fit_fold(df_tr_b, df_va_b, FEATURE_MODALITIES[mod], target_col, fam, H)
            bench_df[pred_col] = preds
            reg = compute_regression_metrics(bench_df[target_col].to_numpy(), preds)
            ic = compute_daily_cross_sectional_ic(bench_df, pred_col, target_col, hac_lag=hac_lag)
            econ = simulate_staggered_quintile_strategy(bench_df, pred_col, raw_col, horizon_sessions=H)
            bench_daily_ics[key] = ic["daily_ics"]
            bench_results[key] = {
                "family": fam,
                "modality": mod,
                "meta": meta,
                "regression": reg,
                "ic": {k: v for k, v in ic.items() if k != "daily_ics"},
                "economic_sim": econ,
            }
            g_sh = econ.get("gross_sharpe", float("nan"))
            n10_emp = econ.get("cost_scenarios_empirical_1way", {}).get("10bps", {}).get("net_sharpe", float("nan"))
            emp_to = econ.get("empirical_staggered_one_way_turnover", float("nan"))
            print(
                f"    {key:<38} | IC={ic['mean_daily_ic']:+.4f} p={ic['hac_pvalue']:.4f} "
                f"GSh={g_sh:+.2f} N10Sh(emp)={n10_emp:+.2f} Emp1WayTO={emp_to*100:.2f}% ({time.time()-t_fit:.1f}s)"
            )

    bench_deltas: Dict[str, Any] = {}
    for fam in model_families:
        bench_deltas[f"{fam}__combined_minus_market"] = compute_paired_ic_difference(
            bench_daily_ics[f"{fam}__m_market_only"],
            bench_daily_ics[f"{fam}__m_combined"],
            hac_lag=hac_lag,
        )
        if fam != "ridge":
            for mod in modalities:
                bench_deltas[f"{fam}__{mod}_minus_ridge_{mod}"] = compute_paired_ic_difference(
                    bench_daily_ics[f"ridge__{mod}"],
                    bench_daily_ics[f"{fam}__{mod}"],
                    hac_lag=hac_lag,
                )

    bench_pred_path = OUTPUT_DIR / f"phase8r3a1_predictions_{H}d_benchmark_2022_2023.parquet"
    bench_df.to_parquet(bench_pred_path, index=False)

    print(f"Completed H={H} in {time.time() - t_h:.1f}s.")
    return {
        "horizon_sessions": H,
        "target_col": target_col,
        "raw_return_col": raw_col,
        "matched_cohort_rows": int(len(df_eval)),
        "dev_pooled_rows": int(len(df_oos_dev)),
        "dev_pooled_dates": int(df_oos_dev["trading_date"].nunique()),
        "benchmark_rows": int(len(bench_df)),
        "benchmark_dates": int(bench_df["trading_date"].nunique()),
        "schedule": schedule,
        "development_results": dev_results,
        "development_deltas": dev_deltas,
        "benchmark_2022_2023_results": bench_results,
        "benchmark_2022_2023_deltas": bench_deltas,
        "artifacts": {
            "development_predictions": str(dev_pred_path.relative_to(PROJECT_ROOT)),
            "benchmark_predictions": str(bench_pred_path.relative_to(PROJECT_ROOT)),
        },
    }


def run_phase8r3a1_evaluation() -> Dict[str, Any]:
    t0 = time.time()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    dataset_sha = compute_sha256(DATASET_PATH)

    print("=" * 95)
    print("PHASE 8R.3A.1 — MULTI-HORIZON & MULTI-MODEL BASELINE EVALUATION")
    print("=" * 95)
    print(f"Dataset: {DATASET_PATH.relative_to(PROJECT_ROOT)} (SHA-256: {dataset_sha})")

    df = pd.read_parquet(DATASET_PATH)
    continuity = check_session_continuity(df)
    assert continuity["companies_with_internal_gaps"] == 0, f"Session continuity gaps detected: {continuity}"

    df_targets = compute_horizon_targets(df, horizons=[5, 21, 63])
    # Reproduce check for 5d target vs existing Phase 8R.2 column
    m5 = df_targets["target_forward_return_5d_valid"] == True
    max_5d_sec_diff = float(np.max(np.abs(df_targets.loc[m5, "target_sec_excess"] - df_targets.loc[m5, "target_sec_excess_5d"])))
    assert max_5d_sec_diff < 1e-12, f"5d sector target mismatch: {max_5d_sec_diff}"
    print(f"Verified 5d sector-neutral target reproduction max_diff = {max_5d_sec_diff:.2e}")

    dates = sorted(df_targets["trading_date"].unique().tolist())
    date_to_idx = {d: i for i, d in enumerate(dates)}

    # Precompute daily mark-to-market return matrices for unsmoothed portfolio simulation
    df_mtm = df_targets[["company_id", "trading_date", "open", "close", "adjusted_close"]].sort_values(
        ["company_id", "trading_date"]
    ).copy()
    df_mtm["adj_open"] = df_mtm["open"] * (df_mtm["adjusted_close"] / df_mtm["close"])
    df_mtm["r_intra"] = (df_mtm["adjusted_close"] - df_mtm["adj_open"]) / df_mtm["adj_open"]
    df_mtm["r_cc"] = df_mtm.groupby("company_id")["adjusted_close"].pct_change()
    cids = sorted(df_mtm["company_id"].unique().tolist())
    cid_to_idx = {c: i for i, c in enumerate(cids)}
    r_intra_piv = df_mtm.pivot(index="trading_date", columns="company_id", values="r_intra").reindex(index=dates, columns=cids).fillna(0.0).to_numpy()
    r_cc_piv = df_mtm.pivot(index="trading_date", columns="company_id", values="r_cc").reindex(index=dates, columns=cids).fillna(0.0).to_numpy()

    horizon_outputs = {}
    for h in (5, 21, 63):
        h_out = evaluate_horizon(df_targets, date_to_idx, h)
        dev_df = pd.read_parquet(OUTPUT_DIR / f"phase8r3a1_predictions_{h}d_development.parquet")
        bench_df = pd.read_parquet(OUTPUT_DIR / f"phase8r3a1_predictions_{h}d_benchmark_2022_2023.parquet")
        raw_col = f"target_forward_return_{h}d"
        for key in h_out["development_results"]:
            p_col = f"pred_{key}"
            h_out["development_results"][key]["pooled"]["realized_mtm_economics"] = compute_realized_mtm_and_block_economics(
                dev_df, p_col, raw_col, h, dates, date_to_idx, cids, cid_to_idx, r_intra_piv, r_cc_piv
            )
            h_out["benchmark_2022_2023_results"][key]["realized_mtm_economics"] = compute_realized_mtm_and_block_economics(
                bench_df, p_col, raw_col, h, dates, date_to_idx, cids, cid_to_idx, r_intra_piv, r_cc_piv
            )
        horizon_outputs[f"{h}d"] = h_out

    payload = {
        "phase": "Phase 8R.3A.1",
        "created_at_utc": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
        "dataset_path": str(DATASET_PATH.relative_to(PROJECT_ROOT)),
        "dataset_sha256": dataset_sha,
        "random_seed": RANDOM_SEED,
        "session_continuity": continuity,
        "target_5d_reproduction_max_diff": max_5d_sec_diff,
        "feature_sets": FEATURE_MODALITIES,
        "model_grids": MODEL_GRIDS,
        "preprocessing": {
            "imputer": "SimpleImputer(strategy='median')",
            "scaler": "StandardScaler()",
            "fit_boundary": "Fit strictly inside outer training fold and inner chronological training slice",
        },
        "software_versions": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "pandas": pd.__version__,
            "numpy": np.__version__,
            "scipy": scipy.__version__,
            "scikit_learn": sklearn.__version__,
        },
        "horizons": horizon_outputs,
    }

    results_path = OUTPUT_DIR / "phase8r3a1_experiment_results.json"
    with open(results_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    manifest = {
        "phase": "Phase 8R.3A.1",
        "created_at_utc": payload["created_at_utc"],
        "dataset_path": payload["dataset_path"],
        "dataset_sha256": dataset_sha,
        "random_seed": RANDOM_SEED,
        "horizons": {
            hk: {
                "validation_tier": hv["schedule"]["validation_tier"],
                "schedule_type": hv["schedule"]["schedule_type"],
                "purge_skipped_sessions": hv["schedule"]["purge_skipped_sessions"],
                "newey_west_lag": hv["schedule"]["newey_west_lag"],
                "matched_cohort_rows": hv["matched_cohort_rows"],
                "dev_pooled_rows": hv["dev_pooled_rows"],
                "dev_pooled_dates": hv["dev_pooled_dates"],
                "benchmark_rows": hv["benchmark_rows"],
                "benchmark_dates": hv["benchmark_dates"],
                "artifacts": hv["artifacts"],
            }
            for hk, hv in horizon_outputs.items()
        },
        "results_json": str(results_path.relative_to(PROJECT_ROOT)),
        "software_versions": payload["software_versions"],
    }
    manifest_path = OUTPUT_DIR / "phase8r3a1_experiment_manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    print(f"\nSaved Phase 8R.3A.1 results & manifest in {time.time() - t0:.1f}s.")
    return payload


if __name__ == "__main__":
    run_phase8r3a1_evaluation()
