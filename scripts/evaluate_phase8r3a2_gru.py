"""
Phase 8R.3A.2 — Controlled GRU Temporal Model Evaluation (21-Trading-Day Primary Horizon).

Compares sequential GRU architectures against Phase 8R.3A.1 conventional 21d baselines
(Ridge, HistGradientBoostingRegressor, RandomForestRegressor) + Train-Mean baseline across
identical 301,236 matched eligible observations, chronological 21d-purged folds, and
reused 2022-2023 benchmark. Preserves all prior artifacts; writes only phase8r3a2_*.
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

import numpy as np
import pandas as pd
import scipy
import sklearn
import torch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.models.phase8r3a1_methodology import (
    PHASE8R2_FINANCIAL_FEATURES,
    assert_zero_fold_leakage,
    build_horizon_fold_schedule,
    check_session_continuity,
    compute_daily_cross_sectional_ic,
    compute_horizon_targets,
    compute_paired_ic_difference,
    compute_realized_mtm_and_block_economics,
    compute_regression_metrics,
    make_purged_inner_split,
)
from src.models.phase8r3a2_gru import (
    CLEANED_MARKET_FEATURES,
    EVENT_FEATURE_DIM,
    FinancialEventStore,
    build_gru_model,
    build_market_sequence_store,
    fit_fold_scalers,
    get_market_close_utc,
    predict_on_slice,
    prepare_row_indices,
    train_torch_regressor,
)

DATASET_PATH = PROJECT_ROOT / "data" / "processed" / "research" / "phase8" / "phase8_point_in_time_dataset.parquet"
MARKET_ELIGIBLE_PATH = PROJECT_ROOT / "data" / "processed" / "market" / "phase6_9a1_market_eligible.parquet"
FACTS_PATH = PROJECT_ROOT / "data" / "processed" / "sec" / "phase8" / "phase8_financial_facts.parquet"
BASE_DEV_PREDS_PATH = PROJECT_ROOT / "data" / "processed" / "research" / "phase8" / "phase8r3a1_predictions_21d_development.parquet"
BASE_BENCH_PREDS_PATH = PROJECT_ROOT / "data" / "processed" / "research" / "phase8" / "phase8r3a1_predictions_21d_benchmark_2022_2023.parquet"
OUTPUT_DIR = PROJECT_ROOT / "data" / "processed" / "research" / "phase8"
CKPT_DIR = OUTPUT_DIR / "phase8r3a2_checkpoints"

RANDOM_SEED = 42
HORIZON_SESSIONS = 21
MARKET_SEQ_LEN = 60
FINANCIAL_MAX_EVENTS = 10
BATCH_SIZE = 1024
MAX_EPOCHS = 6
EARLY_STOP_PATIENCE = 2
LEARNING_RATE = 1e-3
WEIGHT_DECAY = 1e-4

GRU_CONFIG_GRID: List[Dict[str, Any]] = [
    {"name": "h32_l1", "hidden_dim": 32, "num_layers": 1, "dropout": 0.2},
    {"name": "h64_l1", "hidden_dim": 64, "num_layers": 1, "dropout": 0.2},
]

TRAINED_ARCHITECTURES: List[str] = [
    "gru_market_only",
    "gru_financial_only",
    "gru_dual_branch",
    "gru_market_plus_static_fin",
]

ALL_GRU_REPORT_KEYS: List[str] = [
    "train_mean",
    "gru_market_only",
    "gru_financial_only",
    "gru_dual_branch",
    "gru_market_plus_static_fin",
    "gru_dual_ablate_fin",
    "gru_dual_ablate_mkt",
]


def compute_sha256(filepath: Path) -> str:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def run_fold_gru_suite(
    df_tr: pd.DataFrame,
    df_va: pd.DataFrame,
    target_col: str,
    mkt_store: Dict[str, Any],
    ev_store: FinancialEventStore,
    date_to_close_ns: Dict[str, int],
    cids_unique: List[str],
    tr_pre_idx: Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray],
    va_pre_idx: Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray],
    save_ckpt_prefix: str = "",
) -> Tuple[Dict[str, np.ndarray], Dict[str, Dict[str, Any]]]:
    """
    Runs all Phase 8R.3A.2 architectures on one purged (df_tr, df_va) split using
    pre-indexed sequence coordinates:
    1. Fits inner-train-only scalers and runs chronological purged inner validation to pick
       (best_cfg, best_epoch) via early stopping.
    2. Fits outer-train-only scalers and trains best_cfg for best_epoch epochs on full df_tr.
    3. Evaluates cleanly on df_va (never seen during training/tuning/scaling).
    """
    df_tr_s = df_tr.reset_index(drop=True)
    df_va_s = df_va.reset_index(drop=True)

    tr_in_mask, va_in_mask, inner_meta = make_purged_inner_split(
        df_tr_s["trading_date"], horizon_sessions=HORIZON_SESSIONS
    )
    tr_in_idx = np.where(tr_in_mask)[0]
    va_in_idx = np.where(va_in_mask)[0]

    cid_tr, mpos_tr, ev_idx_tr, ev_age_tr = tr_pre_idx
    cid_va, mpos_va, ev_idx_va, ev_age_va = va_pre_idx
    cids_tr = cids_unique
    cids_va = cids_unique

    # Inner and Outer train-only preprocessors (strictly fit on inner-train / outer-train)
    sc_inner = fit_fold_scalers(df_tr_s.loc[tr_in_mask], mkt_store, ev_store, date_to_close_ns)
    sc_outer = fit_fold_scalers(df_tr_s, mkt_store, ev_store, date_to_close_ns)

    stat_tr_raw = df_tr_s[PHASE8R2_FINANCIAL_FEATURES].to_numpy(dtype=np.float32)
    stat_va_raw = df_va_s[PHASE8R2_FINANCIAL_FEATURES].to_numpy(dtype=np.float32)

    stat_tr_inner = sc_inner["stat_scaler"].transform(sc_inner["stat_imputer"].transform(stat_tr_raw)).astype(np.float32)
    stat_tr_outer = sc_outer["stat_scaler"].transform(sc_outer["stat_imputer"].transform(stat_tr_raw)).astype(np.float32)
    stat_va_outer = sc_outer["stat_scaler"].transform(sc_outer["stat_imputer"].transform(stat_va_raw)).astype(np.float32)

    y_tr = df_tr_s[target_col].to_numpy(dtype=np.float32)
    preds_out: Dict[str, np.ndarray] = {}
    meta_out: Dict[str, Any] = {}

    # 1. Train-Mean baseline
    t0_tm = time.perf_counter()
    tr_mean = float(np.mean(y_tr))
    preds_out["train_mean"] = np.full(len(df_va_s), tr_mean, dtype=np.float64)
    meta_out["train_mean"] = {
        "train_mean_value": tr_mean,
        "n_params": 1,
        "train_seconds": float(time.perf_counter() - t0_tm),
        "inference_ms_per_1k": 0.0,
        "epochs_completed": 0,
        "best_epoch": 0,
        "model_size_kb": 0.0,
        "peak_rss_mb": 0.0,
        "cpu_util_pct": 0.0,
        "inner_split": inner_meta,
    }

    # 2. GRU Models + Ablations
    for arch in TRAINED_ARCHITECTURES:
        best_cfg = GRU_CONFIG_GRID[0]
        best_rmse = float("inf")
        best_ep = 1
        tuning_log = []

        for cfg in GRU_CONFIG_GRID:
            _, t_meta = train_torch_regressor(
                arch=arch,
                cfg=cfg,
                tr_in_idx=tr_in_idx,
                va_in_idx=va_in_idx,
                y_all=y_tr,
                cids_unique=cids_tr,
                cid_idx_arr=cid_tr,
                mkt_pos_arr=mpos_tr,
                scaled_mkt_mats=sc_inner["scaled_mkt_mats"],
                seq_len=MARKET_SEQ_LEN,
                ev_idx_mat=ev_idx_tr,
                ev_age_mat=ev_age_tr,
                scaled_ev_mats=sc_inner["scaled_ev_mats"],
                static_fin_scaled=stat_tr_inner,
                max_epochs=MAX_EPOCHS,
                patience=EARLY_STOP_PATIENCE,
                batch_size=BATCH_SIZE,
                lr=LEARNING_RATE,
                weight_decay=WEIGHT_DECAY,
                seed=RANDOM_SEED,
            )
            tuning_log.append({"config": cfg["name"], **t_meta})
            if t_meta["best_inner_rmse"] < best_rmse:
                best_rmse = t_meta["best_inner_rmse"]
                best_cfg = dict(cfg)
                best_ep = max(1, int(t_meta["best_epoch"]))

        # Final refit on full df_tr_s for selected best_ep epochs using outer-train-only scalers
        all_tr_idx = np.arange(len(df_tr_s))
        final_model, f_meta = train_torch_regressor(
            arch=arch,
            cfg=best_cfg,
            tr_in_idx=all_tr_idx,
            va_in_idx=va_in_idx,
            y_all=y_tr,
            cids_unique=cids_tr,
            cid_idx_arr=cid_tr,
            mkt_pos_arr=mpos_tr,
            scaled_mkt_mats=sc_outer["scaled_mkt_mats"],
            seq_len=MARKET_SEQ_LEN,
            ev_idx_mat=ev_idx_tr,
            ev_age_mat=ev_age_tr,
            scaled_ev_mats=sc_outer["scaled_ev_mats"],
            static_fin_scaled=stat_tr_outer,
            max_epochs=best_ep,
            patience=best_ep + 1,
            batch_size=BATCH_SIZE,
            lr=LEARNING_RATE,
            weight_decay=WEIGHT_DECAY,
            seed=RANDOM_SEED,
            skip_val=True,
        )

        # Inference on unseen outer df_va_s
        va_preds, ms_1k = predict_on_slice(
            model=final_model,
            arch=arch,
            n_rows=len(df_va_s),
            cids_unique=cids_va,
            cid_idx_arr=cid_va,
            mkt_pos_arr=mpos_va,
            scaled_mkt_mats=sc_outer["scaled_mkt_mats"],
            seq_len=MARKET_SEQ_LEN,
            ev_idx_mat=ev_idx_va,
            ev_age_mat=ev_age_va,
            scaled_ev_mats=sc_outer["scaled_ev_mats"],
            static_fin_scaled=stat_va_outer,
            batch_size=BATCH_SIZE,
        )
        preds_out[arch] = va_preds
        total_tune_sec = sum(x["train_seconds"] for x in tuning_log) + f_meta["train_seconds"]
        meta_out[arch] = {
            "selected_config": best_cfg,
            "best_inner_rmse": float(best_rmse),
            "best_epoch": int(best_ep),
            "epochs_completed": int(f_meta["epochs_completed"]),
            "final_refit_seconds": float(f_meta["train_seconds"]),
            "total_fold_train_seconds": float(total_tune_sec),
            "inference_ms_per_1k": float(ms_1k),
            "n_params": int(f_meta["n_params"]),
            "model_size_kb": float(f_meta["model_size_kb"]),
            "peak_rss_mb": float(f_meta["peak_rss_mb"]),
            "cpu_util_pct": float(f_meta["cpu_util_pct"]),
            "inner_split": inner_meta,
            "tuning_trials": tuning_log,
        }

        if save_ckpt_prefix:
            CKPT_DIR.mkdir(parents=True, exist_ok=True)
            ckpt_path = CKPT_DIR / f"{save_ckpt_prefix}_{arch}.pt"
            torch.save(
                {
                    "arch": arch,
                    "config": best_cfg,
                    "state_dict": final_model.state_dict(),
                    "best_epoch": best_ep,
                    "n_params": int(f_meta["n_params"]),
                },
                ckpt_path,
            )

        # Dual-branch masked ablation checks (Ablations 5 & 6) directly on trained DualBranchGRU
        if arch == "gru_dual_branch":
            p_nofin, ms_nf = predict_on_slice(
                model=final_model, arch=arch, n_rows=len(df_va_s),
                cids_unique=cids_va, cid_idx_arr=cid_va, mkt_pos_arr=mpos_va,
                scaled_mkt_mats=sc_outer["scaled_mkt_mats"], seq_len=MARKET_SEQ_LEN,
                ev_idx_mat=ev_idx_va, ev_age_mat=ev_age_va, scaled_ev_mats=sc_outer["scaled_ev_mats"],
                static_fin_scaled=None, batch_size=BATCH_SIZE, ablate_financial=True,
            )
            p_nomkt, ms_nm = predict_on_slice(
                model=final_model, arch=arch, n_rows=len(df_va_s),
                cids_unique=cids_va, cid_idx_arr=cid_va, mkt_pos_arr=mpos_va,
                scaled_mkt_mats=sc_outer["scaled_mkt_mats"], seq_len=MARKET_SEQ_LEN,
                ev_idx_mat=ev_idx_va, ev_age_mat=ev_age_va, scaled_ev_mats=sc_outer["scaled_ev_mats"],
                static_fin_scaled=None, batch_size=BATCH_SIZE, ablate_market=True,
            )
            preds_out["gru_dual_ablate_fin"] = p_nofin
            preds_out["gru_dual_ablate_mkt"] = p_nomkt
            meta_out["gru_dual_ablate_fin"] = {**meta_out[arch], "inference_ms_per_1k": ms_nf, "ablation": "zero_financial_branch"}
            meta_out["gru_dual_ablate_mkt"] = {**meta_out[arch], "inference_ms_per_1k": ms_nm, "ablation": "zero_market_branch"}

    return preds_out, meta_out


def run_lstm_runtime_diagnostic(
    df_tr_bench: pd.DataFrame,
    mkt_store: Dict[str, Any],
    ev_store: FinancialEventStore,
    date_to_close_ns: Dict[str, int],
) -> List[Dict[str, Any]]:
    """
    Section 10 CPU runtime/parameter comparison: runs 2 epochs on identical Benchmark
    inner train slice comparing MarketGRU vs SmallLSTMDiagnostic for h32_l1 and h64_l2.
    """
    df_s = df_tr_bench.sort_values(["trading_date", "company_id"]).reset_index(drop=True)
    tr_m, va_m, _ = make_purged_inner_split(df_s["trading_date"], horizon_sessions=HORIZON_SESSIONS)
    tr_idx = np.where(tr_m)[0]
    va_idx = np.where(va_m)[0]
    cids, cid_arr, mpos_arr, e_idx, e_age = prepare_row_indices(df_s, mkt_store, ev_store, date_to_close_ns)
    sc = fit_fold_scalers(df_s.loc[tr_m], mkt_store, ev_store, date_to_close_ns)
    y = df_s["target_sec_excess_21d"].to_numpy(dtype=np.float32)

    diag_rows = []
    for cfg in [
        {"name": "h32_l1", "hidden_dim": 32, "num_layers": 1, "dropout": 0.2},
        {"name": "h64_l2", "hidden_dim": 64, "num_layers": 2, "dropout": 0.2},
    ]:
        for arch in ("gru_market_only", "lstm_market_diag"):
            mod, m = train_torch_regressor(
                arch=arch, cfg=cfg, tr_in_idx=tr_idx, va_in_idx=va_idx, y_all=y,
                cids_unique=cids, cid_idx_arr=cid_arr, mkt_pos_arr=mpos_arr,
                scaled_mkt_mats=sc["scaled_mkt_mats"], seq_len=MARKET_SEQ_LEN,
                ev_idx_mat=e_idx, ev_age_mat=e_age, scaled_ev_mats=sc["scaled_ev_mats"],
                static_fin_scaled=None, max_epochs=2, patience=3, batch_size=BATCH_SIZE,
                lr=LEARNING_RATE, weight_decay=WEIGHT_DECAY, seed=RANDOM_SEED,
            )
            _, ms_1k = predict_on_slice(
                model=mod, arch=arch, n_rows=min(len(va_idx), 10000),
                cids_unique=cids, cid_idx_arr=cid_arr[va_idx[:10000]], mkt_pos_arr=mpos_arr[va_idx[:10000]],
                scaled_mkt_mats=sc["scaled_mkt_mats"], seq_len=MARKET_SEQ_LEN,
                ev_idx_mat=e_idx[va_idx[:10000]], ev_age_mat=e_age[va_idx[:10000]],
                scaled_ev_mats=sc["scaled_ev_mats"], static_fin_scaled=None, batch_size=BATCH_SIZE,
            )
            diag_rows.append(
                {
                    "arch": arch,
                    "config": cfg["name"],
                    "epochs": 2,
                    "n_train_rows": int(len(tr_idx)),
                    "n_params": m["n_params"],
                    "model_size_kb": m["model_size_kb"],
                    "train_seconds_2ep": round(m["train_seconds"], 3),
                    "inference_ms_per_1k": round(ms_1k, 3),
                    "peak_rss_mb": m["peak_rss_mb"],
                    "cpu_util_pct": m["cpu_util_pct"],
                }
            )
    return diag_rows


def summarize_predictions(
    df_preds: pd.DataFrame,
    df_base: pd.DataFrame,
    raw_col: str,
    target_col: str,
    dates: List[str],
    date_to_idx: Dict[str, int],
    cids: List[str],
    cid_to_idx: Dict[str, int],
    r_intra_piv: np.ndarray,
    r_cc_piv: np.ndarray,
    hac_lag: int = 20,
) -> Dict[str, Any]:
    """Computes predictive metrics, paired IC deltas vs conventional baselines, pred correlations, and MTM economics."""
    merged = df_preds.merge(
        df_base[
            [
                "company_id",
                "trading_date",
                "pred_ridge__m_market_only",
                "pred_hist_gbr__m_market_only",
                "pred_random_forest__m_market_only",
                "pred_ridge__m_combined",
                "pred_hist_gbr__m_combined",
                "pred_random_forest__m_combined",
            ]
        ],
        on=["company_id", "trading_date"],
        how="inner",
    )
    assert len(merged) == len(df_preds), f"Alignment row mismatch: {len(merged)} vs {len(df_preds)}"

    y_true = merged[target_col].to_numpy()
    results: Dict[str, Any] = {}
    daily_ics: Dict[str, Dict[str, float]] = {}

    base_keys = [
        "ridge__m_market_only",
        "hist_gbr__m_market_only",
        "random_forest__m_market_only",
        "ridge__m_combined",
        "hist_gbr__m_combined",
        "random_forest__m_combined",
    ]
    for bk in base_keys:
        pcol = f"pred_{bk}"
        ic = compute_daily_cross_sectional_ic(merged, pcol, target_col, hac_lag=hac_lag)
        daily_ics[bk] = ic["daily_ics"]

    for key in ALL_GRU_REPORT_KEYS:
        pcol = f"pred_{key}"
        preds = merged[pcol].to_numpy()
        reg = compute_regression_metrics(y_true, preds)
        ic = compute_daily_cross_sectional_ic(merged, pcol, target_col, hac_lag=hac_lag)
        daily_ics[key] = ic["daily_ics"]

        # Prediction correlations against conventional market baselines
        pred_corrs = {}
        if np.std(preds) > 1e-12:
            for bk in ("ridge__m_market_only", "hist_gbr__m_market_only", "random_forest__m_market_only"):
                bp = merged[f"pred_{bk}"].to_numpy()
                pred_corrs[bk] = float(np.corrcoef(preds, bp)[0, 1]) if np.std(bp) > 1e-12 else 0.0
        else:
            for bk in ("ridge__m_market_only", "hist_gbr__m_market_only", "random_forest__m_market_only"):
                pred_corrs[bk] = 0.0

        mtm = compute_realized_mtm_and_block_economics(
            merged, pcol, raw_col, HORIZON_SESSIONS, dates, date_to_idx, cids, cid_to_idx, r_intra_piv, r_cc_piv
        )
        results[key] = {
            "regression": reg,
            "ic": {k: v for k, v in ic.items() if k != "daily_ics"},
            "prediction_corr_vs_baselines": pred_corrs,
            "realized_mtm_economics": mtm,
        }

    # Paired IC deltas vs baselines & internal ablations
    deltas: Dict[str, Any] = {}
    for key in [k for k in ALL_GRU_REPORT_KEYS if k != "train_mean"]:
        for bk in ("ridge__m_market_only", "hist_gbr__m_market_only", "random_forest__m_market_only"):
            deltas[f"{key}__minus__{bk}"] = compute_paired_ic_difference(daily_ics[bk], daily_ics[key], hac_lag=hac_lag)
    deltas["gru_dual_branch__minus__gru_market_only"] = compute_paired_ic_difference(
        daily_ics["gru_market_only"], daily_ics["gru_dual_branch"], hac_lag=hac_lag
    )
    deltas["gru_dual_branch__minus__gru_market_plus_static_fin"] = compute_paired_ic_difference(
        daily_ics["gru_market_plus_static_fin"], daily_ics["gru_dual_branch"], hac_lag=hac_lag
    )
    deltas["gru_dual_branch__minus__gru_dual_ablate_fin"] = compute_paired_ic_difference(
        daily_ics["gru_dual_ablate_fin"], daily_ics["gru_dual_branch"], hac_lag=hac_lag
    )
    deltas["gru_dual_branch__minus__gru_dual_ablate_mkt"] = compute_paired_ic_difference(
        daily_ics["gru_dual_ablate_mkt"], daily_ics["gru_dual_branch"], hac_lag=hac_lag
    )

    return {"models": results, "deltas": deltas}


def run_phase8r3a2_evaluation() -> Dict[str, Any]:
    t0 = time.time()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    CKPT_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 95)
    print("PHASE 8R.3A.2 — CONTROLLED GRU TEMPORAL MODEL EVALUATION (21-TRADING-DAY HORIZON)")
    print("=" * 95)

    dataset_sha = compute_sha256(DATASET_PATH)
    df_pit = pd.read_parquet(DATASET_PATH)
    continuity = check_session_continuity(df_pit)
    assert continuity["companies_with_internal_gaps"] == 0

    print("1. Loading 21d targets and building point-in-time Market (L=60) & SEC Event (K=10) stores...")
    df_all = compute_horizon_targets(df_pit, horizons=[HORIZON_SESSIONS])
    raw_col = f"target_forward_return_{HORIZON_SESSIONS}d"
    valid_col = f"target_forward_return_{HORIZON_SESSIONS}d_valid"
    target_col = f"target_sec_excess_{HORIZON_SESSIONS}d"
    exit_col = f"target_exit_date_{HORIZON_SESSIONS}d"

    df_eval = df_all[(df_all[valid_col] == True) & (df_all["fin_core_valid"] == True)].sort_values(
        ["trading_date", "company_id"]
    ).reset_index(drop=True)

    mkt_store = build_market_sequence_store(MARKET_ELIGIBLE_PATH, seq_len=MARKET_SEQ_LEN)
    df_facts = pd.read_parquet(FACTS_PATH)
    ev_store = FinancialEventStore(df_facts, max_events=FINANCIAL_MAX_EVENTS)

    dates_full = sorted(df_all["trading_date"].astype(str).unique().tolist())
    date_to_idx = {d: i for i, d in enumerate(dates_full)}
    date_to_close_ns = {d: int(get_market_close_utc(d, "16:00:00").as_unit("ns").value) for d in dates_full}

    # Precompute daily MTM return matrices for unsmoothed portfolio simulation
    df_mtm = df_all[["company_id", "trading_date", "open", "close", "adjusted_close"]].sort_values(
        ["company_id", "trading_date"]
    ).copy()
    df_mtm["adj_open"] = df_mtm["open"] * (df_mtm["adjusted_close"] / df_mtm["close"])
    df_mtm["r_intra"] = (df_mtm["adjusted_close"] - df_mtm["adj_open"]) / df_mtm["adj_open"]
    df_mtm["r_cc"] = df_mtm.groupby("company_id")["adjusted_close"].pct_change()
    cids = sorted(df_mtm["company_id"].astype(str).unique().tolist())
    cid_to_idx = {c: i for i, c in enumerate(cids)}
    r_intra_piv = df_mtm.pivot(index="trading_date", columns="company_id", values="r_intra").reindex(index=dates_full, columns=cids).fillna(0.0).to_numpy()
    r_cc_piv = df_mtm.pivot(index="trading_date", columns="company_id", values="r_cc").reindex(index=dates_full, columns=cids).fillna(0.0).to_numpy()

    schedule = build_horizon_fold_schedule(dates_full, HORIZON_SESSIONS)
    hac_lag = schedule["newey_west_lag"]

    # Verify 100% observation parity against Phase 8R.3A.1
    df_base_dev = pd.read_parquet(BASE_DEV_PREDS_PATH)
    df_base_bench = pd.read_parquet(BASE_BENCH_PREDS_PATH)
    print(f"  Matched cohort rows: {len(df_eval):,} | Base Dev: {len(df_base_dev):,} | Base Bench: {len(df_base_bench):,}", flush=True)

    # Pre-index all 301,236 rows ONCE for O(1) slice lookups across all folds
    cids_all, cid_all, mpos_all, ev_idx_all, ev_age_all = prepare_row_indices(
        df_eval, mkt_store, ev_store, date_to_close_ns
    )
    print(f"  Pre-indexed full sequence lookup arrays ({len(df_eval):,} rows).", flush=True)

    # 2. Walk-Forward Development Folds (2020-2021)
    oos_dev_frames: List[pd.DataFrame] = []
    dev_fold_metrics: Dict[str, Dict[str, Any]] = {k: {} for k in ALL_GRU_REPORT_KEYS}
    dev_fold_meta: Dict[str, Any] = {}

    for fspec in schedule["dev_folds"]:
        fid = fspec["fold_id"]
        tr_mask = ((df_eval["trading_date"] >= fspec["train_start"]) & (df_eval["trading_date"] <= fspec["train_end"])).to_numpy()
        va_mask = ((df_eval["trading_date"] >= fspec["val_start"]) & (df_eval["trading_date"] <= fspec["val_end"])).to_numpy()
        df_tr = df_eval.loc[tr_mask]
        df_va = df_eval.loc[va_mask]
        assert_zero_fold_leakage(df_tr, df_va, date_to_idx, HORIZON_SESSIONS)

        tr_pre = (cid_all[tr_mask], mpos_all[tr_mask], ev_idx_all[tr_mask], ev_age_all[tr_mask])
        va_pre = (cid_all[va_mask], mpos_all[va_mask], ev_idx_all[va_mask], ev_age_all[va_mask])

        print(f"\n[Dev Fold {fid}] Train: {fspec['train_start']}..{fspec['train_end']} ({len(df_tr):,}) -> Purge {HORIZON_SESSIONS}d -> Val: {fspec['val_start']}..{fspec['val_end']} ({len(df_va):,})", flush=True)
        preds_map, f_meta = run_fold_gru_suite(df_tr, df_va, target_col, mkt_store, ev_store, date_to_close_ns, cids_all, tr_pre, va_pre)
        dev_fold_meta[str(fid)] = f_meta

        fold_df = df_va[
            ["company_id", "ticker", "trading_date", "sector", raw_col, target_col, exit_col]
        ].copy()
        fold_df["fold"] = fid
        for key in ALL_GRU_REPORT_KEYS:
            fold_df[f"pred_{key}"] = preds_map[key]
            ic = compute_daily_cross_sectional_ic(fold_df, f"pred_{key}", target_col, hac_lag=hac_lag)
            reg = compute_regression_metrics(fold_df[target_col].to_numpy(), preds_map[key])
            dev_fold_metrics[key][str(fid)] = {
                "regression": reg,
                "ic": {k: v for k, v in ic.items() if k != "daily_ics"},
                "meta": f_meta[key],
            }
            t_disp = f_meta[key].get("total_fold_train_seconds", f_meta[key].get("train_seconds", 0.0))
            print(
                f"  {key:<28} | IC={ic['mean_daily_ic']:+.4f} IR={ic['ic_ir_daily']:+.3f} p={ic['hac_pvalue']:.4f} "
                f"RMSE={reg['rmse']:.4f} ep={f_meta[key]['best_epoch']} t={t_disp:.1f}s",
                flush=True,
            )
        oos_dev_frames.append(fold_df)

    df_oos_dev = pd.concat(oos_dev_frames, axis=0).reset_index(drop=True)
    assert len(df_oos_dev) == len(df_base_dev), f"Dev count mismatch: {len(df_oos_dev)} vs {len(df_base_dev)}"
    dev_pred_path = OUTPUT_DIR / "phase8r3a2_predictions_21d_development.parquet"
    df_oos_dev.to_parquet(dev_pred_path, index=False)

    dev_summary = summarize_predictions(
        df_oos_dev, df_base_dev, raw_col, target_col, dates_full, date_to_idx, cids, cid_to_idx, r_intra_piv, r_cc_piv, hac_lag=hac_lag
    )

    # Fold-to-fold IC consistency summary
    fold_consistency: Dict[str, Any] = {}
    for key in ALL_GRU_REPORT_KEYS:
        f_ics = [dev_fold_metrics[key][str(i)]["ic"]["mean_daily_ic"] for i in range(1, 5)]
        fold_consistency[key] = {
            "fold_ics": f_ics,
            "mean_across_folds": float(np.mean(f_ics)),
            "std_across_folds": float(np.std(f_ics, ddof=1)),
            "positive_folds": int(sum(x > 0 for x in f_ics)),
            "total_folds": 4,
        }

    # 3. Reused Historical Benchmark (2022-2023) — NEVER used for model selection
    b_spec = schedule["benchmark_fold"]
    tr_b = ((df_eval["trading_date"] >= b_spec["train_start"]) & (df_eval["trading_date"] <= b_spec["train_end"])).to_numpy()
    va_b = ((df_eval["trading_date"] >= b_spec["val_start"]) & (df_eval["trading_date"] <= b_spec["val_end"])).to_numpy()
    df_tr_b = df_eval.loc[tr_b]
    df_va_b = df_eval.loc[va_b]
    assert_zero_fold_leakage(df_tr_b, df_va_b, date_to_idx, HORIZON_SESSIONS)

    tr_b_pre = (cid_all[tr_b], mpos_all[tr_b], ev_idx_all[tr_b], ev_age_all[tr_b])
    va_b_pre = (cid_all[va_b], mpos_all[va_b], ev_idx_all[va_b], ev_age_all[va_b])

    print(f"\n[Reused Benchmark 2022-2023] Train: {b_spec['train_start']}..{b_spec['train_end']} ({len(df_tr_b):,}) -> Purge {HORIZON_SESSIONS}d -> Eval: {df_va_b['trading_date'].min()}..{df_va_b['trading_date'].max()} ({len(df_va_b):,})", flush=True)
    b_preds, b_meta = run_fold_gru_suite(
        df_tr_b, df_va_b, target_col, mkt_store, ev_store, date_to_close_ns, cids_all, tr_b_pre, va_b_pre, save_ckpt_prefix="bench21d"
    )
    bench_df = df_va_b[
        ["company_id", "ticker", "trading_date", "sector", raw_col, target_col, exit_col]
    ].copy()
    for key in ALL_GRU_REPORT_KEYS:
        bench_df[f"pred_{key}"] = b_preds[key]
    assert len(bench_df) == len(df_base_bench), f"Bench count mismatch: {len(bench_df)} vs {len(df_base_bench)}"
    bench_pred_path = OUTPUT_DIR / "phase8r3a2_predictions_21d_benchmark_2022_2023.parquet"
    bench_df.to_parquet(bench_pred_path, index=False)

    bench_summary = summarize_predictions(
        bench_df, df_base_bench, raw_col, target_col, dates_full, date_to_idx, cids, cid_to_idx, r_intra_piv, r_cc_piv, hac_lag=hac_lag
    )
    for key in ALL_GRU_REPORT_KEYS:
        m = bench_summary["models"][key]
        mtm = m["realized_mtm_economics"]
        gsh = mtm.get("mtm_gross_sharpe", float("nan"))
        n20 = mtm.get("mtm_cost_scenarios_empirical_1way", {}).get("20bps", {}).get("net_sharpe", float("nan"))
        print(
            f"  [BENCH] {key:<28} | IC={m['ic']['mean_daily_ic']:+.4f} IR={m['ic']['ic_ir_daily']:+.3f} p={m['ic']['hac_pvalue']:.4f} "
            f"MTM GSh={gsh:+.2f} N20Sh={n20:+.2f} BlkSh={mtm.get('non_overlapping_block_sharpe', float('nan')):+.2f}",
            flush=True,
        )

    # 4. CPU Runtime / Parameter Diagnostic (MarketGRU vs SmallLSTMDiagnostic, Section 10)
    print("\nRunning Section 10 CPU runtime/parameter diagnostic (GRU vs LSTM on Benchmark inner split)...", flush=True)
    lstm_diag = run_lstm_runtime_diagnostic(df_tr_b, mkt_store, ev_store, date_to_close_ns)
    for r in lstm_diag:
        print(f"  [DIAG] {r['arch']} ({r['config']}): params={r['n_params']}, 2ep={r['train_seconds_2ep']}s, inf={r['inference_ms_per_1k']}ms/1k, rss={r['peak_rss_mb']}MB", flush=True)

    payload = {
        "phase": "Phase 8R.3A.2",
        "created_at_utc": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
        "dataset_path": str(DATASET_PATH.relative_to(PROJECT_ROOT)),
        "dataset_sha256": dataset_sha,
        "horizon_sessions": HORIZON_SESSIONS,
        "target_col": target_col,
        "raw_return_col": raw_col,
        "matched_cohort_rows": int(len(df_eval)),
        "dev_pooled_rows": int(len(df_oos_dev)),
        "dev_pooled_dates": int(df_oos_dev["trading_date"].nunique()),
        "benchmark_rows": int(len(bench_df)),
        "benchmark_dates": int(bench_df["trading_date"].nunique()),
        "sequence_config": {
            "market_seq_len": MARKET_SEQ_LEN,
            "market_features_per_step": len(CLEANED_MARKET_FEATURES),
            "financial_max_events": FINANCIAL_MAX_EVENTS,
            "financial_features_per_event": EVENT_FEATURE_DIM,
            "financial_store_total_filings": int(ev_store.total_filings),
        },
        "training_config": {
            "configs": GRU_CONFIG_GRID,
            "optimizer": "Adam",
            "learning_rate": LEARNING_RATE,
            "weight_decay": WEIGHT_DECAY,
            "batch_size": BATCH_SIZE,
            "max_epochs": MAX_EPOCHS,
            "early_stopping_patience": EARLY_STOP_PATIENCE,
            "random_seed": RANDOM_SEED,
        },
        "environment": {
            "python": sys.version.split()[0],
            "executable": sys.executable,
            "platform": platform.platform(),
            "torch": torch.__version__,
            "torch_threads": int(torch.get_num_threads()),
            "cuda_available": bool(torch.cuda.is_available()),
            "pandas": pd.__version__,
            "numpy": np.__version__,
            "scipy": scipy.__version__,
            "scikit_learn": sklearn.__version__,
        },
        "schedule": schedule,
        "development_fold_results": dev_fold_metrics,
        "development_fold_consistency": fold_consistency,
        "development_pooled_summary": dev_summary,
        "benchmark_2022_2023_meta": b_meta,
        "benchmark_2022_2023_summary": bench_summary,
        "gru_vs_lstm_cpu_diagnostic": lstm_diag,
        "total_runtime_seconds": round(time.time() - t0, 2),
    }

    res_path = OUTPUT_DIR / "phase8r3a2_experiment_results.json"
    with open(res_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    manifest = {
        "phase": "Phase 8R.3A.2",
        "created_at_utc": payload["created_at_utc"],
        "dataset_path": payload["dataset_path"],
        "dataset_sha256": dataset_sha,
        "horizon_sessions": HORIZON_SESSIONS,
        "random_seed": RANDOM_SEED,
        "sequence_config": payload["sequence_config"],
        "training_config": payload["training_config"],
        "environment": payload["environment"],
        "artifacts": {
            "development_predictions": str(dev_pred_path.relative_to(PROJECT_ROOT)),
            "benchmark_predictions": str(bench_pred_path.relative_to(PROJECT_ROOT)),
            "checkpoints_dir": str(CKPT_DIR.relative_to(PROJECT_ROOT)),
            "results_json": str(res_path.relative_to(PROJECT_ROOT)),
        },
        "total_runtime_seconds": payload["total_runtime_seconds"],
    }
    man_path = OUTPUT_DIR / "phase8r3a2_experiment_manifest.json"
    with open(man_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    print(f"\nSaved Phase 8R.3A.2 outputs in {time.time() - t0:.1f}s.")
    return payload


if __name__ == "__main__":
    run_phase8r3a2_evaluation()
