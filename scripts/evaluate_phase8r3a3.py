"""
Phase 8R.3A.3 — Controlled Financial Feature Engineering & Incremental Value Evaluation.

Evaluates whether point-in-time QoQ/YoY changes (Family A), deterioration/improvement
indicators (Family B), and periodic SEC filing-event signals (Family C) improve
21-trading-day sector-neutral excess-return predictions (`target_sec_excess_21d`)
over the Phase 8R.3A.1 Market-Only baseline across identical matched observations
and purged chronological splits.

Strictly preserves all phase8_*, phase8r2_*, phase8r3a1_*, phase8r3a2_* artifacts
and writes only to phase8r3a3_* inside data/processed/research/phase8/.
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
from sklearn.inspection import permutation_importance
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.features.financial_reports_engineered import (
    ENGINEERED_ALL_ACCOUNTING_FEATURES,
    ENGINEERED_ALL_FEATURES,
    FAMILY_A_QOQ_YOY_FEATURES,
    FAMILY_B_DETERIORATION_FEATURES,
    FAMILY_C_FILING_EVENT_FEATURES,
    Phase8EngineeredFinancialEngine,
)
from src.models.phase8r3a1_methodology import (
    CLEANED_MARKET_FEATURES,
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
FACTS_PATH = PROJECT_ROOT / "data" / "processed" / "sec" / "phase8" / "phase8_financial_facts.parquet"
OLD_8K_PATH = PROJECT_ROOT / "data" / "processed" / "sec" / "phase6_9c" / "phase6_9c_8k_events_consolidated_v2.parquet"
RAW_SUBMISSIONS_DIR = PROJECT_ROOT / "data" / "raw" / "sec" / "submissions"
OUTPUT_DIR = PROJECT_ROOT / "data" / "processed" / "research" / "phase8"

HORIZON_SESSIONS = 21
RANDOM_SEED = 42

QOQ_ONLY_FEATURES: List[str] = [
    "fin_rev_growth_qoq",
    "fin_gp_change_qoq",
    "fin_ocf_chg_qoq_assets",
    "fin_fcf_chg_qoq_assets",
    "fin_rev_accel_qoq_diff",
]
YOY_ONLY_FEATURES: List[str] = [
    f for f in FAMILY_A_QOQ_YOY_FEATURES if f not in QOQ_ONLY_FEATURES
]

MODALITY_FEATURE_SETS: Dict[str, List[str]] = {
    "A_market_only": CLEANED_MARKET_FEATURES,
    "B_fin_engineered_only": ENGINEERED_ALL_FEATURES,
    "C_market_plus_qoq_yoy": CLEANED_MARKET_FEATURES + FAMILY_A_QOQ_YOY_FEATURES,
    "D_market_plus_deterioration": CLEANED_MARKET_FEATURES + FAMILY_B_DETERIORATION_FEATURES,
    "E_market_plus_all_fin_eng": CLEANED_MARKET_FEATURES + ENGINEERED_ALL_ACCOUNTING_FEATURES,
    "F_market_plus_filing_events": CLEANED_MARKET_FEATURES + FAMILY_C_FILING_EVENT_FEATURES,
    "G_market_plus_all_eng_and_events": CLEANED_MARKET_FEATURES + ENGINEERED_ALL_FEATURES,
}

ABLATION_FEATURE_SETS: Dict[str, List[str]] = {
    "ABL_market_plus_qoq_only": CLEANED_MARKET_FEATURES + QOQ_ONLY_FEATURES,
    "ABL_market_plus_yoy_only": CLEANED_MARKET_FEATURES + YOY_ONLY_FEATURES,
}

MODEL_GRIDS: Dict[str, List[Dict[str, Any]]] = {
    "ridge": [{"alpha": a} for a in (0.01, 0.1, 1.0, 10.0, 100.0, 1000.0, 10000.0)],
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


def compute_sha256(filepath: Path) -> str:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def build_estimator(family: str, params: Dict[str, Any]):
    if family == "ridge":
        return Ridge(**params)
    if family == "hist_gbr":
        return HistGradientBoostingRegressor(**params)
    if family == "random_forest":
        return RandomForestRegressor(**params)
    raise ValueError(f"Unknown model family: {family}")


def build_data_coverage_audit(
    df_facts: pd.DataFrame,
    df_pit: pd.DataFrame,
    eng_audit: Dict[str, Any],
) -> Dict[str, Any]:
    """Produces verifiable coverage statistics distinguishing raw submissions, XBRL facts, and features."""
    cohort = df_pit[["company_id", "ticker"]].drop_duplicates().sort_values("ticker")
    cohort["cik"] = cohort["company_id"].str.replace("US_CIK_", "", regex=False).str.zfill(10)

    df_f = df_facts.copy()
    df_f["ps"] = pd.to_datetime(df_f["period_start"], errors="coerce")
    df_f["pe"] = pd.to_datetime(df_f["period_end"], errors="coerce")
    df_f["dur"] = (df_f["pe"] - df_f["ps"]).dt.days

    # Validate YTD -> 3M subtraction accuracy empirically where both exist
    ytd_validation: Dict[str, Any] = {}
    for concept in ("Revenues", "OperatingIncomeLoss", "NetIncomeLoss", "NetCashProvidedByUsedInOperatingActivities"):
        sub = df_f[(df_f["concept"] == concept) & (df_f["unit"] == "USD") & df_f["dur"].notna()].copy()
        sub["b"] = np.where(
            (sub["dur"] >= 60) & (sub["dur"] <= 120),
            "3M",
            np.where(
                (sub["dur"] >= 150) & (sub["dur"] <= 210),
                "6M",
                np.where((sub["dur"] >= 240) & (sub["dur"] <= 300), "9M", "OTHER"),
            ),
        )
        ded = (
            sub[sub["b"] != "OTHER"]
            .sort_values("acceptance_timestamp")
            .drop_duplicates(subset=["company_id", "b", "period_start", "period_end"], keep="last")
        )
        s3 = ded[ded["b"] == "3M"]
        s6 = ded[ded["b"] == "6M"]
        s9 = ded[ded["b"] == "9M"]

        m2 = s6.merge(s3, on=["company_id", "period_start"], suffixes=("_6m", "_q1"))
        m2 = m2[m2["pe_q1"] < m2["pe_6m"]]
        m2 = m2.merge(s3, left_on=["company_id", "period_end_6m"], right_on=["company_id", "period_end"], suffixes=("", "_q2"))
        gap2 = (m2["ps"] - m2["pe_q1"]).dt.days
        m2 = m2[(gap2 >= 0) & (gap2 <= 7)]
        err2 = np.abs((m2["value_6m"] - m2["value_q1"]) - m2["value"]) / np.maximum(np.abs(m2["value"]), 1.0)

        m3 = s9.merge(s6, on=["company_id", "period_start"], suffixes=("_9m", "_6m"))
        m3 = m3[m3["pe_6m"] < m3["pe_9m"]]
        m3 = m3.merge(s3, left_on=["company_id", "period_end_9m"], right_on=["company_id", "period_end"], suffixes=("", "_q3"))
        gap3 = (m3["ps"] - m3["pe_6m"]).dt.days
        m3 = m3[(gap3 >= 0) & (gap3 <= 7)]
        err3 = np.abs((m3["value_9m"] - m3["value_6m"]) - m3["value"]) / np.maximum(np.abs(m3["value"]), 1.0)

        ytd_validation[concept] = {
            "q2_matched_triples": int(len(m2)),
            "q2_pct_within_1pct_of_direct_3m": round(float((err2 < 0.01).mean() * 100.0), 2) if len(err2) else None,
            "q3_matched_triples": int(len(m3)),
            "q3_pct_within_1pct_of_direct_3m": round(float((err3 < 0.01).mean() * 100.0), 2) if len(err3) else None,
        }

    # Check local Form 8-K combined coverage vs overflow pagination blind gap
    df_8k_v2 = pd.read_parquet(OLD_8K_PATH) if OLD_8K_PATH.exists() else pd.DataFrame()
    old_max_by_cid = df_8k_v2.groupby("company_id")["filing_date"].max().to_dict() if not df_8k_v2.empty else {}
    complete_8k = 0
    gap_tickers: List[str] = []
    for _, row in cohort.iterrows():
        fp = RAW_SUBMISSIONS_DIR / f"CIK{row['cik']}.json"
        if not fp.exists():
            gap_tickers.append(str(row["ticker"]))
            continue
        with open(fp, "r", encoding="utf-8") as f:
            d = json.load(f)
        fdates = d.get("filings", {}).get("recent", {}).get("filingDate", [])
        min_recent = min(fdates) if fdates else "9999-99-99"
        old_max = old_max_by_cid.get(row["company_id"], "0000-00-00")
        if min_recent > "2020-06-15" and min_recent > old_max:
            gap_tickers.append(str(row["ticker"]))
        else:
            complete_8k += 1

    filings = df_f[df_f["form"].isin(["10-Q", "10-K", "10-Q/A", "10-K/A"])][
        ["company_id", "accession_number", "form", "filed_date"]
    ].drop_duplicates(subset=["company_id", "accession_number"])

    acc_ts = pd.to_datetime(df_f["acceptance_timestamp"], utc=True)
    n_midnight = int(((acc_ts.dt.hour == 0) & (acc_ts.dt.minute == 0) & (acc_ts.dt.second == 0)).sum())

    return {
        "cohort_companies": int(len(cohort)),
        "xbrl_facts_total_rows": int(len(df_f)),
        "unique_periodic_accessions": int(len(filings)),
        "companies_with_10q": int(df_f[df_f["form"].isin(["10-Q", "10-Q/A"])]["company_id"].nunique()),
        "companies_with_10k": int(df_f[df_f["form"].isin(["10-K", "10-K/A"])]["company_id"].nunique()),
        "form_row_counts": {str(k): int(v) for k, v in df_f["form"].value_counts(dropna=False).to_dict().items()},
        "unit_counts": {str(k): int(v) for k, v in df_f["unit"].value_counts(dropna=False).to_dict().items()},
        "non_usd_monetary_rows_excluded": int((df_f["unit"] == "EUR").sum()),
        "corrupted_xbrl_fiscal_year_rows_ignored": int(((df_f["fiscal_year"] < 2000) | (df_f["fiscal_year"] > 2025)).sum()),
        "missing_acceptance_timestamps": int(df_f["acceptance_timestamp"].isna().sum()),
        "midnight_utc_acceptance_rows": n_midnight,
        "filed_date_range": [str(df_f["filed_date"].min()), str(df_f["filed_date"].max())],
        "ytd_to_3m_empirical_validation": ytd_validation,
        "form_8k_local_audit": {
            "consolidated_v2_rows": int(len(df_8k_v2)),
            "consolidated_v2_date_range": [
                str(df_8k_v2["filing_date"].min()) if not df_8k_v2.empty else None,
                str(df_8k_v2["filing_date"].max()) if not df_8k_v2.empty else None,
            ],
            "local_combined_complete_companies": int(complete_8k),
            "post_2020_06_15_pagination_blind_gap_companies": int(len(gap_tickers)),
            "sample_gap_tickers": gap_tickers[:20],
            "decision": "DEFERRED_8K_UNPAGINATED: 48/305 mostly large-cap/bank heavy filers overflowed SEC recent JSON array; periodic 10-Q/10-K filing-event modality covers 305/305 without network download or size-skewed bias.",
        },
        "panel_reconstruction_counts": eng_audit["reconstruction_method_panel_counts"],
        "missingness_classification_counts": eng_audit["missingness_classification_counts"],
    }


def build_feature_manifest(df_eval: pd.DataFrame) -> Dict[str, Any]:
    """Documents every engineered feature definition, unit, bounds, and eval coverage."""
    defs: Dict[str, Dict[str, Any]] = {}
    groups = [
        ("Family A: QoQ/YoY Changes & Earnings Quality", FAMILY_A_QOQ_YOY_FEATURES),
        ("Family B: Deterioration & Improvement Indicators", FAMILY_B_DETERIORATION_FEATURES),
        ("Family C: Periodic Filing-Event Intelligence (10-K/10-Q)", FAMILY_C_FILING_EVENT_FEATURES),
    ]
    for grp_name, cols in groups:
        for c in cols:
            s = df_eval[c]
            defs[c] = {
                "group": grp_name,
                "valid_pct": round(float(s.notna().mean() * 100.0), 2),
                "mean": round(float(s.mean()), 6) if s.notna().any() else None,
                "std": round(float(s.std()), 6) if s.notna().any() else None,
                "p50": round(float(s.median()), 6) if s.notna().any() else None,
            }
    return {
        "phase": "Phase 8R.3A.3",
        "decision_cutoff": "16:00 America/New_York converted to UTC (DST-aware)",
        "unit_policy": "USD strictly for monetary tags; USD/shares strictly for diluted EPS",
        "quarter_reconstruction_policy": "Direct 3M preferred; YTD subtraction Q2=6M-Q1, Q3=9M-6M, Q4=12M-9M (or 12M-sum(Q1..Q3)) strictly within matching fiscal-year start (abs<=5d) and 60..125d subperiod duration",
        "growth_denominator_floor_usd": 100000.0,
        "assets_denominator_floor_usd": 1000000.0,
        "modalities": MODALITY_FEATURE_SETS,
        "features": defs,
    }


def tune_fit_and_eval_fold(
    df_tr: pd.DataFrame,
    df_va: pd.DataFrame,
    feature_cols: List[str],
    target_col: str,
    family: str,
    compute_perm_importance: bool = False,
) -> Tuple[np.ndarray, Dict[str, Any], Optional[Dict[str, float]]]:
    """
    Strictly chronological purged inner tuning + outer train-only imputer/scaler fit.
    Optionally computes out-of-sample permutation importance on df_va.
    """
    tr_sorted = df_tr.sort_values(["trading_date", "company_id"]).reset_index(drop=True)
    tr_in_mask, va_in_mask, inner_meta = make_purged_inner_split(
        tr_sorted["trading_date"], horizon_sessions=HORIZON_SESSIONS
    )

    X_tr_all = tr_sorted[feature_cols].to_numpy(dtype=np.float32)
    y_tr_all = tr_sorted[target_col].to_numpy(dtype=np.float32)
    X_va_out = df_va[feature_cols].to_numpy(dtype=np.float32)
    y_va_out = df_va[target_col].to_numpy(dtype=np.float32)

    imp_in = SimpleImputer(strategy="median", keep_empty_features=True)
    scl_in = StandardScaler()
    X_in_tr = scl_in.fit_transform(imp_in.fit_transform(X_tr_all[tr_in_mask]))
    y_in_tr = y_tr_all[tr_in_mask]
    X_in_va = scl_in.transform(imp_in.transform(X_tr_all[va_in_mask]))
    y_in_va = y_tr_all[va_in_mask]

    best_params = dict(MODEL_GRIDS[family][0])
    best_rmse = float("inf")
    for cfg in MODEL_GRIDS[family]:
        est = build_estimator(family, cfg)
        est.fit(X_in_tr, y_in_tr)
        preds_in = est.predict(X_in_va)
        rmse_in = float(np.sqrt(np.mean((y_in_va - preds_in) ** 2)))
        if rmse_in < best_rmse:
            best_rmse = rmse_in
            best_params = dict(cfg)

    imp_out = SimpleImputer(strategy="median", keep_empty_features=True)
    scl_out = StandardScaler()
    X_tr_scl = scl_out.fit_transform(imp_out.fit_transform(X_tr_all))
    X_va_scl = scl_out.transform(imp_out.transform(X_va_out))

    final_est = build_estimator(family, best_params)
    final_est.fit(X_tr_scl, y_tr_all)
    val_preds = final_est.predict(X_va_scl).astype(np.float64)

    perm_imp: Optional[Dict[str, float]] = None
    if compute_perm_importance:
        pi = permutation_importance(
            final_est,
            X_va_scl,
            y_va_out,
            n_repeats=3,
            random_state=RANDOM_SEED,
            scoring="neg_root_mean_squared_error",
        )
        perm_imp = {
            col: round(float(m), 6)
            for col, m in sorted(zip(feature_cols, pi.importances_mean), key=lambda x: -abs(x[1]))
        }

    meta = {
        "best_params": best_params,
        "best_inner_rmse": best_rmse,
        "n_train": int(len(tr_sorted)),
        "n_val": int(len(df_va)),
        "inner_split": inner_meta,
    }
    return val_preds, meta, perm_imp


def run_phase8r3a3_evaluation() -> Dict[str, Any]:
    t0 = time.time()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    H = HORIZON_SESSIONS
    dataset_sha = compute_sha256(DATASET_PATH)
    facts_sha = compute_sha256(FACTS_PATH)

    print("=" * 98)
    print("PHASE 8R.3A.3 — CONTROLLED FINANCIAL FEATURE ENGINEERING & INCREMENTAL VALUE (H=21d)")
    print("=" * 98)
    print(f"Dataset SHA-256: {dataset_sha}")
    print(f"Facts   SHA-256: {facts_sha}")

    df_pit = pd.read_parquet(DATASET_PATH)
    continuity = check_session_continuity(df_pit)
    assert continuity["companies_with_internal_gaps"] == 0, f"Continuity gaps: {continuity}"

    df_facts = pd.read_parquet(FACTS_PATH)
    t_eng = time.time()
    eng = Phase8EngineeredFinancialEngine(df_facts)
    df_eng, eng_audit = eng.extract_for_panel(df_pit[["company_id", "trading_date"]])
    print(f"Engineered {len(ENGINEERED_ALL_FEATURES)} PIT financial features in {time.time() - t_eng:.2f}s")

    # Merge engineered features cleanly on original index alignment
    assert len(df_eng) == len(df_pit)
    for col in ENGINEERED_ALL_FEATURES:
        df_pit[col] = df_eng[col].to_numpy()

    # Construct 21d horizon target identically to Phase 8R.3A.1
    df_targets = compute_horizon_targets(df_pit, horizons=[H])
    target_col = f"target_sec_excess_{H}d"
    raw_col = f"target_forward_return_{H}d"
    valid_col = f"target_forward_return_{H}d_valid"
    exit_col = f"target_exit_date_{H}d"

    df_eval = df_targets[(df_targets[valid_col] == True) & (df_targets["fin_core_valid"] == True)].copy()
    df_eval = df_eval.sort_values(["trading_date", "company_id"]).reset_index(drop=True)
    print(f"Matched 21d eligible cohort rows: {len(df_eval):,} (companies: {df_eval['company_id'].nunique()})")

    # Build and save data coverage audit & feature manifest
    coverage_audit = build_data_coverage_audit(df_facts, df_pit, eng_audit)
    audit_path = OUTPUT_DIR / "phase8r3a3_data_coverage_audit.json"
    with open(audit_path, "w", encoding="utf-8") as f:
        json.dump(coverage_audit, f, indent=2)

    feature_manifest = build_feature_manifest(df_eval)
    manifest_path = OUTPUT_DIR / "phase8r3a3_feature_manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(feature_manifest, f, indent=2)

    dates = sorted(df_targets["trading_date"].unique().tolist())
    date_to_idx = {d: i for i, d in enumerate(dates)}
    schedule = build_horizon_fold_schedule(dates, H)
    hac_lag = schedule["newey_west_lag"]

    # Precompute daily realized MTM matrices cleanly (identical to 8R.3A.1/3A.2)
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

    families = ["ridge", "hist_gbr", "random_forest"]
    all_specs: Dict[str, List[str]] = {**MODALITY_FEATURE_SETS, **ABLATION_FEATURE_SETS}

    # 1. Development Walk-Forward Evaluation (2020-2021)
    oos_dev_frames: List[pd.DataFrame] = []
    dev_results: Dict[str, Dict[str, Any]] = {
        f"{fam}__{mod}": {"family": fam, "modality": mod, "n_features": len(cols), "folds": {}, "pooled": {}}
        for fam in families
        for mod, cols in all_specs.items()
    }
    perm_importances: Dict[str, Dict[str, Dict[str, float]]] = {}

    for fspec in schedule["dev_folds"]:
        fid = fspec["fold_id"]
        tr_mask = (df_eval["trading_date"] >= fspec["train_start"]) & (df_eval["trading_date"] <= fspec["train_end"])
        va_mask = (df_eval["trading_date"] >= fspec["val_start"]) & (df_eval["trading_date"] <= fspec["val_end"])
        df_tr = df_eval.loc[tr_mask]
        df_va = df_eval.loc[va_mask]
        assert_zero_fold_leakage(df_tr, df_va, date_to_idx, H)

        fold_df = df_va[["company_id", "ticker", "trading_date", "sector", raw_col, target_col, exit_col]].copy()
        fold_df["fold"] = fid
        print(f"\n  [Dev Fold {fid}] Train {fspec['train_start']}..{fspec['train_end']} ({len(df_tr):,}) -> Val {fspec['val_start']}..{fspec['val_end']} ({len(df_va):,})")

        for fam in families:
            for mod, cols in all_specs.items():
                key = f"{fam}__{mod}"
                pred_col = f"pred_{key}"
                want_pi = (fam == "hist_gbr" and mod in ("E_market_plus_all_fin_eng", "G_market_plus_all_eng_and_events", "B_fin_engineered_only"))
                t_fit = time.time()
                preds, meta, p_imp = tune_fit_and_eval_fold(
                    df_tr, df_va, cols, target_col, fam, compute_perm_importance=want_pi
                )
                fold_df[pred_col] = preds
                reg = compute_regression_metrics(fold_df[target_col].to_numpy(), preds)
                ic = compute_daily_cross_sectional_ic(fold_df, pred_col, target_col, hac_lag=hac_lag)
                dev_results[key]["folds"][str(fid)] = {
                    "regression": reg,
                    "ic": {k: v for k, v in ic.items() if k != "daily_ics"},
                    "meta": meta,
                }
                if p_imp is not None:
                    perm_importances.setdefault(key, {})[str(fid)] = p_imp
                print(
                    f"    {key:<48} | IC={ic['mean_daily_ic']:+.4f} IR={ic['ic_ir_daily']:+.3f} "
                    f"p={ic['hac_pvalue']:.4f} RMSE={reg['rmse']:.4f} ({time.time()-t_fit:.1f}s)"
                )

        oos_dev_frames.append(fold_df)

    df_oos_dev = pd.concat(oos_dev_frames, axis=0).reset_index(drop=True)
    dev_daily_ics: Dict[str, Dict[str, float]] = {}

    for key, store in dev_results.items():
        pred_col = f"pred_{key}"
        reg = compute_regression_metrics(df_oos_dev[target_col].to_numpy(), df_oos_dev[pred_col].to_numpy())
        ic = compute_daily_cross_sectional_ic(df_oos_dev, pred_col, target_col, hac_lag=hac_lag)
        econ = simulate_staggered_quintile_strategy(df_oos_dev, pred_col, raw_col, horizon_sessions=H)
        mtm = compute_realized_mtm_and_block_economics(
            df_oos_dev, pred_col, raw_col, H, dates, date_to_idx, cids, cid_to_idx, r_intra_piv, r_cc_piv
        )
        dev_daily_ics[key] = ic["daily_ics"]
        fold_ics = [store["folds"][str(i)]["ic"]["mean_daily_ic"] for i in range(1, 5)]
        store["pooled"] = {
            "regression": reg,
            "ic": {k: v for k, v in ic.items() if k != "daily_ics"},
            "fold_ic_mean": float(np.mean(fold_ics)),
            "fold_ic_std": float(np.std(fold_ics, ddof=1)),
            "positive_folds": int(sum(x > 0 for x in fold_ics)),
            "economic_sim": econ,
            "realized_mtm_economics": mtm,
        }

    dev_deltas: Dict[str, Any] = {}
    for fam in families:
        mkt_key = f"{fam}__A_market_only"
        for mod in list(all_specs.keys()):
            if mod == "A_market_only":
                continue
            cand_key = f"{fam}__{mod}"
            dev_deltas[f"{cand_key}__minus__market_only"] = compute_paired_ic_difference(
                dev_daily_ics[mkt_key], dev_daily_ics[cand_key], hac_lag=hac_lag
            )
            if fam != "hist_gbr" and mod != "B_fin_engineered_only":
                dev_deltas[f"{cand_key}__minus__hist_gbr_market_only"] = compute_paired_ic_difference(
                    dev_daily_ics["hist_gbr__A_market_only"], dev_daily_ics[cand_key], hac_lag=hac_lag
                )

    dev_pred_path = OUTPUT_DIR / "phase8r3a3_predictions_21d_development.parquet"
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

    print(f"\n  [Reused Benchmark 2022-2023] Train {b_spec['train_start']}..{b_spec['train_end']} ({len(df_tr_b):,}) -> Eval {df_va_b['trading_date'].min()}..{df_va_b['trading_date'].max()} ({len(df_va_b):,})")
    for fam in families:
        for mod, cols in all_specs.items():
            key = f"{fam}__{mod}"
            pred_col = f"pred_{key}"
            t_fit = time.time()
            preds, meta, _ = tune_fit_and_eval_fold(df_tr_b, df_va_b, cols, target_col, fam, compute_perm_importance=False)
            bench_df[pred_col] = preds
            reg = compute_regression_metrics(bench_df[target_col].to_numpy(), preds)
            ic = compute_daily_cross_sectional_ic(bench_df, pred_col, target_col, hac_lag=hac_lag)
            econ = simulate_staggered_quintile_strategy(bench_df, pred_col, raw_col, horizon_sessions=H)
            mtm = compute_realized_mtm_and_block_economics(
                bench_df, pred_col, raw_col, H, dates, date_to_idx, cids, cid_to_idx, r_intra_piv, r_cc_piv
            )
            bench_daily_ics[key] = ic["daily_ics"]
            bench_results[key] = {
                "family": fam,
                "modality": mod,
                "n_features": len(cols),
                "meta": meta,
                "regression": reg,
                "ic": {k: v for k, v in ic.items() if k != "daily_ics"},
                "economic_sim": econ,
                "realized_mtm_economics": mtm,
            }
            print(
                f"    {key:<48} | IC={ic['mean_daily_ic']:+.4f} p={ic['hac_pvalue']:.4f} "
                f"MTM_GSh={mtm.get('mtm_gross_sharpe', float('nan')):+.2f} "
                f"N20={mtm.get('mtm_cost_scenarios_empirical_1way', {}).get('20bps', {}).get('net_sharpe', float('nan')):+.2f} "
                f"({time.time()-t_fit:.1f}s)"
            )

    bench_deltas: Dict[str, Any] = {}
    for fam in families:
        mkt_key = f"{fam}__A_market_only"
        for mod in list(all_specs.keys()):
            if mod == "A_market_only":
                continue
            cand_key = f"{fam}__{mod}"
            bench_deltas[f"{cand_key}__minus__market_only"] = compute_paired_ic_difference(
                bench_daily_ics[mkt_key], bench_daily_ics[cand_key], hac_lag=hac_lag
            )

    bench_pred_path = OUTPUT_DIR / "phase8r3a3_predictions_21d_benchmark_2022_2023.parquet"
    bench_df.to_parquet(bench_pred_path, index=False)

    # Feature-target Spearman correlation diagnostics (Training slice 2019-2021 only — zero holdout peeking!)
    tr_diag = df_eval[df_eval["trading_date"] <= b_spec["train_end"]]
    spearman_diag = {}
    for col in ENGINEERED_ALL_FEATURES:
        sub = tr_diag[[col, target_col]].dropna()
        r_sp = float(scipy.stats.spearmanr(sub[col], sub[target_col]).statistic) if len(sub) > 100 else np.nan
        spearman_diag[col] = {
            "n_valid_train": int(len(sub)),
            "spearman_with_target_21d": round(r_sp, 6) if not np.isnan(r_sp) else None,
        }

    # Summarize fold-average permutation importance stability
    perm_summary: Dict[str, Any] = {}
    for key, fdict in perm_importances.items():
        all_cols = list(next(iter(fdict.values())).keys())
        rows_pi = []
        for col in all_cols:
            vals = [fdict[str(fid)].get(col, 0.0) for fid in range(1, 5)]
            rows_pi.append({
                "feature": col,
                "mean_importance": round(float(np.mean(vals)), 6),
                "std_importance": round(float(np.std(vals, ddof=1)), 6),
                "positive_folds": int(sum(v > 0 for v in vals)),
                "fold_values": vals,
            })
        perm_summary[key] = sorted(rows_pi, key=lambda x: -x["mean_importance"])[:15]

    payload = {
        "phase": "Phase 8R.3A.3",
        "created_at_utc": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
        "dataset_path": str(DATASET_PATH.relative_to(PROJECT_ROOT)),
        "dataset_sha256": dataset_sha,
        "facts_path": str(FACTS_PATH.relative_to(PROJECT_ROOT)),
        "facts_sha256": facts_sha,
        "horizon_sessions": H,
        "target_col": target_col,
        "random_seed": RANDOM_SEED,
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
        "train_feature_target_spearman": spearman_diag,
        "dev_fold_permutation_importance_top15": perm_summary,
        "artifacts": {
            "data_coverage_audit": str(audit_path.relative_to(PROJECT_ROOT)),
            "feature_manifest": str(manifest_path.relative_to(PROJECT_ROOT)),
            "development_predictions": str(dev_pred_path.relative_to(PROJECT_ROOT)),
            "benchmark_predictions": str(bench_pred_path.relative_to(PROJECT_ROOT)),
        },
        "total_runtime_seconds": round(float(time.time() - t0), 2),
        "software_versions": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "pandas": pd.__version__,
            "numpy": np.__version__,
            "scipy": scipy.__version__,
            "scikit_learn": sklearn.__version__,
        },
    }

    res_path = OUTPUT_DIR / "phase8r3a3_experiment_results.json"
    with open(res_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    print(f"\nCompleted Phase 8R.3A.3 evaluation in {time.time() - t0:.1f}s -> {res_path.name}")
    return payload


if __name__ == "__main__":
    run_phase8r3a3_evaluation()
