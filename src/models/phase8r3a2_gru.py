"""
Phase 8R.3A.2 — Controlled GRU Temporal Models & Point-in-Time Sequence Builders.

Implements:
1. Leakage-free Market sequence builder (L=60 consecutive trading sessions ending at T,
   with 2018 historical warmup recomputed cleanly via MarketFeatureEngine).
2. Leakage-free SEC Financial Event sequence builder (up to K=10 chronological prior filings
   sorted by acceptance_timestamp <= T_close with midnight-UTC same-day quarantine,
   pure accounting ratios, missingness masks, amendment/annual flags, delta_days, and
   dynamic decision-time filing age — never repeating static daily copies).
3. Compact CPU-friendly PyTorch architectures:
   - MarketGRU (Experiment A)
   - FinancialEventGRU (Experiment B)
   - DualBranchGRU (Experiment C, supporting branch zero-mask ablations)
   - MarketStaticFinGRU (Ablation 4: Market GRU + static 17 Phase 8R.2 financial features)
   - SmallLSTMDiagnostic (Section 10 runtime/parameter comparison only)
4. Train-only preprocessing, deterministic seeded training, early stopping, CPU runtime
   telemetry, and state_dict checkpoint save/reload.
"""

from __future__ import annotations

import importlib.util
import io
import os
import random
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import psutil
import torch
import torch.nn as nn
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler

from src.features.config import DecisionTimingMode
from src.features.market import MarketFeatureConfig, MarketFeatureEngine
from src.models.phase8r3a1_methodology import (
    CLEANED_MARKET_FEATURES,
    PHASE8R2_FINANCIAL_FEATURES,
)

# Pure XBRL accounting ratios (excludes price-dependent earnings_yield and static filing_age_days)
EVENT_ACCOUNTING_RATIOS: List[str] = [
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
]

# Event vector per filing: 15 ratios + 15 missing masks + is_amended + is_annual + delta_days + age_at_T + present_mask = 35
EVENT_FEATURE_DIM: int = len(EVENT_ACCOUNTING_RATIOS) * 2 + 5

DURATION_BUCKETS: Dict[str, Tuple[int, int]] = {
    "3M": (60, 120),
    "6M": (150, 210),
    "9M": (240, 300),
    "12M": (330, 400),
}

STOCK_CONCEPTS: Dict[str, List[str]] = {
    "total_assets": ["Assets"],
    "current_assets": ["AssetsCurrent"],
    "cash_and_equivalents": ["CashAndCashEquivalentsAtCarryingValue"],
    "total_liabilities": ["Liabilities"],
    "current_liabilities": ["LiabilitiesCurrent"],
    "stockholders_equity": ["StockholdersEquity"],
    "long_term_debt": ["LongTermDebt", "LongTermDebtNoncurrent"],
}

FLOW_CONCEPTS: Dict[str, List[str]] = {
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"],
    "gross_profit": ["GrossProfit"],
    "cost_of_revenue": ["CostOfGoodsAndServicesSold", "CostOfRevenue"],
    "operating_income": ["OperatingIncomeLoss"],
    "net_income": ["NetIncomeLoss", "ProfitLoss"],
    "operating_cash_flow": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
}


def _load_get_market_close_utc():
    """Loads get_market_close_utc directly to avoid Python 3.11 annotation issues in unrelated fetcher.py."""
    pit_path = Path(__file__).resolve().parent.parent / "data" / "sec" / "point_in_time.py"
    spec = importlib.util.spec_from_file_location("_phase8r3a2_pit", pit_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(mod)
    return mod.get_market_close_utc


get_market_close_utc = _load_get_market_close_utc()


def set_deterministic_seed(seed: int = 42) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def _classify_duration(dur_days: float) -> Optional[str]:
    if dur_days is None or np.isnan(dur_days):
        return None
    for b, (lo, hi) in DURATION_BUCKETS.items():
        if lo <= dur_days <= hi:
            return b
    return None


def _select_latest_stock(avail_df: pd.DataFrame, tags: List[str]) -> Optional[float]:
    matches = avail_df[avail_df["concept"].isin(tags)]
    if matches.empty:
        return None
    max_pe = matches["period_end"].max()
    sub = matches[matches["period_end"] == max_pe].copy()
    rank = {t: i for i, t in enumerate(tags)}
    sub["_prio"] = sub["concept"].map(rank).fillna(len(tags))
    row = sub.sort_values(
        by=["acceptance_timestamp", "accession_number", "_prio"],
        ascending=[True, True, False],
    ).iloc[-1]
    return float(row["value"])


def _extract_flow_buckets(period_df: pd.DataFrame, tags: List[str]) -> Dict[str, Tuple[float, float]]:
    rank = {t: i for i, t in enumerate(tags)}
    out: Dict[str, Tuple[float, float]] = {}
    for bucket, grp in period_df.groupby("_dur_bucket"):
        row = grp.assign(_prio=grp["concept"].map(rank).fillna(len(tags))).sort_values(
            by=["acceptance_timestamp", "accession_number", "_prio"],
            ascending=[True, True, False],
        ).iloc[-1]
        out[str(bucket)] = (float(row["value"]), float(row["_dur_days"]))
    return out


def _compute_filing_ratios(avail_df: pd.DataFrame) -> Dict[str, float]:
    """Computes pure XBRL accounting ratios from facts available up to a single SEC filing event."""
    stocks: Dict[str, float] = {}
    for s_name, tags in STOCK_CONCEPTS.items():
        val = _select_latest_stock(avail_df, tags)
        if val is not None:
            stocks[s_name] = val

    flow_latest: Dict[str, Tuple[Dict[str, Tuple[float, float]], str]] = {}
    for f_name, tags in FLOW_CONCEPTS.items():
        matches = avail_df[avail_df["concept"].isin(tags) & avail_df["_dur_bucket"].notna()]
        if not matches.empty:
            max_pe = matches["period_end"].max()
            p_sub = matches[matches["period_end"] == max_pe]
            flow_latest[f_name] = (_extract_flow_buckets(p_sub, tags), str(max_pe))

    assets = stocks.get("total_assets")
    ca = stocks.get("current_assets")
    cash = stocks.get("cash_and_equivalents")
    liab = stocks.get("total_liabilities")
    cl = stocks.get("current_liabilities")
    eq = stocks.get("stockholders_equity")
    ltd = stocks.get("long_term_debt")
    if liab is None and assets is not None and eq is not None:
        liab = assets - eq

    def safe_div(num, den, lo, hi):
        if num is not None and den is not None and not np.isnan(num) and not np.isnan(den) and den > 0:
            return float(np.clip(num / den, lo, hi))
        return np.nan

    def buckets_for_pe(tags: List[str], pe: str) -> Dict[str, Tuple[float, float]]:
        m = avail_df[avail_df["concept"].isin(tags) & (avail_df["period_end"] == pe) & avail_df["_dur_bucket"].notna()]
        return {} if m.empty else _extract_flow_buckets(m, tags)

    gm, om, nm = np.nan, np.nan, np.nan
    if "revenue" in flow_latest:
        rev_b, rev_pe = flow_latest["revenue"]
        gp_b = buckets_for_pe(FLOW_CONCEPTS["gross_profit"], rev_pe)
        cor_b = buckets_for_pe(FLOW_CONCEPTS["cost_of_revenue"], rev_pe)
        op_b = buckets_for_pe(FLOW_CONCEPTS["operating_income"], rev_pe)
        ni_b = buckets_for_pe(FLOW_CONCEPTS["net_income"], rev_pe)
        for b in ("3M", "12M", "9M", "6M"):
            if b not in rev_b:
                continue
            rv = rev_b[b][0]
            if np.isnan(gm):
                if b in gp_b:
                    gm = safe_div(gp_b[b][0], rv, -1.0, 1.0)
                elif b in cor_b:
                    gm = safe_div(rv - cor_b[b][0], rv, -1.0, 1.0)
            if np.isnan(om) and b in op_b:
                om = safe_div(op_b[b][0], rv, -1.0, 1.0)
            if np.isnan(nm) and b in ni_b:
                nm = safe_div(ni_b[b][0], rv, -2.0, 2.0)

    roa, roe = np.nan, np.nan
    if "net_income" in flow_latest:
        ni_b, _ = flow_latest["net_income"]
        for b in ("3M", "12M", "9M", "6M"):
            if b in ni_b:
                ni_ann = ni_b[b][0] * (365.25 / ni_b[b][1])
                roa = safe_div(ni_ann, assets, -1.0, 1.0)
                roe = safe_div(ni_ann, eq, -2.0, 2.0)
                break

    ocf_a, fcf_a, ocf_ni, accr = np.nan, np.nan, np.nan, np.nan
    if "operating_cash_flow" in flow_latest:
        ocf_b, ocf_pe = flow_latest["operating_cash_flow"]
        for b in ("12M", "3M", "9M", "6M"):
            if b in ocf_b:
                ocf_v, ocf_d = ocf_b[b]
                mult = 365.25 / ocf_d
                ocf_a = safe_div(ocf_v * mult, assets, -1.0, 1.0)
                cap_b = buckets_for_pe(FLOW_CONCEPTS["capex"], ocf_pe)
                if b in cap_b:
                    fcf_a = safe_div((ocf_v - cap_b[b][0]) * mult, assets, -1.0, 1.0)
                ni_same = buckets_for_pe(FLOW_CONCEPTS["net_income"], ocf_pe)
                if b in ni_same:
                    ni_v = ni_same[b][0]
                    if not np.isnan(ocf_v) and not np.isnan(ni_v) and abs(ni_v) > 1e-4:
                        ocf_ni = float(np.clip(ocf_v / ni_v, -10.0, 10.0))
                    if assets is not None and not np.isnan(assets) and assets > 0:
                        accr = float(np.clip(((ni_v - ocf_v) * mult) / assets, -2.0, 2.0))
                break

    return {
        "fin_gross_margin": gm,
        "fin_operating_margin": om,
        "fin_net_margin": nm,
        "fin_roa": roa,
        "fin_roe": roe,
        "fin_debt_to_assets": safe_div(ltd, assets, 0.0, 5.0),
        "fin_debt_to_equity": safe_div(ltd, eq, -5.0, 10.0),
        "fin_liabilities_to_assets": safe_div(liab, assets, 0.0, 5.0),
        "fin_liabilities_to_equity": safe_div(liab, eq, -5.0, 10.0),
        "fin_current_ratio": safe_div(ca, cl, 0.0, 10.0),
        "fin_cash_to_assets": safe_div(cash, assets, 0.0, 1.0),
        "fin_ocf_to_assets": ocf_a,
        "fin_fcf_to_assets": fcf_a,
        "fin_ocf_to_net_income": ocf_ni,
        "fin_accruals": accr,
    }


def build_market_sequence_store(
    market_parquet_path: Path,
    seq_len: int = 60,
    warmup_start_date: str = "2017-06-01",
) -> Dict[str, Any]:
    """
    Recomputes the 15 cleaned stationary market features from raw adjusted OHLCV starting
    in mid-2017 so that every session in 2019-2023 has a complete seq_len=60 history.
    Returns per-company chronological float32 feature matrices and (cid, date) -> pos lookup.
    """
    df_m = pd.read_parquet(market_parquet_path)
    df_w = df_m[df_m["trading_date"] >= warmup_start_date].sort_values(["company_id", "trading_date"]).copy()
    engine = MarketFeatureEngine(MarketFeatureConfig(decision_timing=DecisionTimingMode.MARKET_CLOSE))
    df_f = engine.compute_features(df_w)
    df_f["market_distance_sma20"] = (df_f["close"] / df_f["market_sma_20d"]) - 1.0
    df_f["market_distance_sma50"] = (df_f["close"] / df_f["market_sma_50d"]) - 1.0
    df_f["market_sma_ratio"] = (df_f["market_sma_20d"] / df_f["market_sma_50d"]) - 1.0

    # Keep from 2018-01-01 onward so every 2019-01-02 decision has >= 251 sessions (> 60)
    df_f = df_f[df_f["trading_date"] >= "2018-01-01"].sort_values(["company_id", "trading_date"]).reset_index(drop=True)

    company_matrices: Dict[str, np.ndarray] = {}
    company_dates: Dict[str, List[str]] = {}
    company_date_to_pos: Dict[str, Dict[str, int]] = {}

    for cid, grp in df_f.groupby("company_id", sort=False):
        cid_s = str(cid)
        dates = grp["trading_date"].astype(str).tolist()
        mat = grp[CLEANED_MARKET_FEATURES].to_numpy(dtype=np.float32)
        company_matrices[cid_s] = mat
        company_dates[cid_s] = dates
        company_date_to_pos[cid_s] = {d: i for i, d in enumerate(dates)}

    return {
        "seq_len": int(seq_len),
        "feature_names": list(CLEANED_MARKET_FEATURES),
        "company_matrices": company_matrices,
        "company_dates": company_dates,
        "company_date_to_pos": company_date_to_pos,
    }


class FinancialEventStore:
    """
    Precomputes chronological per-filing accounting feature snapshots for all unique SEC
    filings per company, enforcing strict acceptance_timestamp <= decision_cutoff_utc and
    midnight-UTC next-day quarantine when slicing historical sequences [f_{t-K+1}..f_t].
    """

    def __init__(self, df_facts: pd.DataFrame, max_events: int = 10):
        self.max_events = int(max_events)
        facts = df_facts.copy()
        facts["acceptance_timestamp"] = pd.to_datetime(facts["acceptance_timestamp"], utc=True).astype("datetime64[ns, UTC]")
        facts["filed_date"] = facts["filed_date"].astype(str).str[:10] if "filed_date" in facts.columns else ""

        if "period_start" in facts.columns and "period_end" in facts.columns:
            ps = pd.to_datetime(facts["period_start"], errors="coerce")
            pe = pd.to_datetime(facts["period_end"], errors="coerce")
            dur = (pe - ps).dt.days.astype(float)
        else:
            dur = pd.Series(np.nan, index=facts.index, dtype=float)
        facts["_dur_days"] = dur
        facts["_dur_bucket"] = [_classify_duration(d) for d in dur]

        acc = facts["acceptance_timestamp"]
        facts["_is_midnight_utc"] = (acc.dt.hour == 0) & (acc.dt.minute == 0) & (acc.dt.second == 0)

        self.company_events: Dict[str, Dict[str, Any]] = {}
        self.total_filings = 0

        stock_concepts_set = {t for tags in STOCK_CONCEPTS.values() for t in tags}
        flow_concepts_set = {t for tags in FLOW_CONCEPTS.values() for t in tags}

        def _compute_from_state(
            stock_state: Dict[str, Dict[str, Tuple[float, int]]],
            flow_state: Dict[str, Dict[str, Dict[str, Tuple[float, float, int]]]],
        ) -> Dict[str, float]:
            stocks: Dict[str, float] = {}
            for s_name, tags in STOCK_CONCEPTS.items():
                best_pe = None
                for t in tags:
                    pe_dict = stock_state.get(t)
                    if pe_dict:
                        m_pe = max(pe_dict.keys())
                        if best_pe is None or m_pe > best_pe:
                            best_pe = m_pe
                if best_pe is not None:
                    best_key = None
                    best_val = np.nan
                    for prio, t in enumerate(tags):
                        pe_dict = stock_state.get(t)
                        if pe_dict and best_pe in pe_dict:
                            val, ev_num = pe_dict[best_pe]
                            cand = (ev_num, -prio)
                            if best_key is None or cand > best_key:
                                best_key = cand
                                best_val = val
                    if best_key is not None:
                        stocks[s_name] = best_val

            def _buckets_for_pe_state(tags: List[str], pe: str) -> Dict[str, Tuple[float, float]]:
                out: Dict[str, Tuple[float, float]] = {}
                best_keys: Dict[str, Tuple[int, int]] = {}
                for prio, t in enumerate(tags):
                    pe_b = flow_state.get(t, {}).get(pe)
                    if not pe_b:
                        continue
                    for b, (val, dur_d, ev_num) in pe_b.items():
                        cand = (ev_num, -prio)
                        if b not in best_keys or cand > best_keys[b]:
                            best_keys[b] = cand
                            out[b] = (val, dur_d)
                return out

            flow_latest: Dict[str, Tuple[Dict[str, Tuple[float, float]], str]] = {}
            for f_name, tags in FLOW_CONCEPTS.items():
                best_pe = None
                for t in tags:
                    f_pes = flow_state.get(t)
                    if f_pes:
                        m_pe = max(f_pes.keys())
                        if best_pe is None or m_pe > best_pe:
                            best_pe = m_pe
                if best_pe is not None:
                    flow_latest[f_name] = (_buckets_for_pe_state(tags, best_pe), best_pe)

            assets = stocks.get("total_assets")
            ca = stocks.get("current_assets")
            cash = stocks.get("cash_and_equivalents")
            liab = stocks.get("total_liabilities")
            cl = stocks.get("current_liabilities")
            eq = stocks.get("stockholders_equity")
            ltd = stocks.get("long_term_debt")
            if liab is None and assets is not None and eq is not None:
                liab = assets - eq

            def safe_div(num, den, lo, hi):
                if num is not None and den is not None and not np.isnan(num) and not np.isnan(den) and den > 0:
                    return float(np.clip(num / den, lo, hi))
                return np.nan

            gm, om, nm = np.nan, np.nan, np.nan
            if "revenue" in flow_latest:
                rev_b, rev_pe = flow_latest["revenue"]
                gp_b = _buckets_for_pe_state(FLOW_CONCEPTS["gross_profit"], rev_pe)
                cor_b = _buckets_for_pe_state(FLOW_CONCEPTS["cost_of_revenue"], rev_pe)
                op_b = _buckets_for_pe_state(FLOW_CONCEPTS["operating_income"], rev_pe)
                ni_b = _buckets_for_pe_state(FLOW_CONCEPTS["net_income"], rev_pe)
                for b in ("3M", "12M", "9M", "6M"):
                    if b not in rev_b:
                        continue
                    rv = rev_b[b][0]
                    if np.isnan(gm):
                        if b in gp_b:
                            gm = safe_div(gp_b[b][0], rv, -1.0, 1.0)
                        elif b in cor_b:
                            gm = safe_div(rv - cor_b[b][0], rv, -1.0, 1.0)
                    if np.isnan(om) and b in op_b:
                        om = safe_div(op_b[b][0], rv, -1.0, 1.0)
                    if np.isnan(nm) and b in ni_b:
                        nm = safe_div(ni_b[b][0], rv, -2.0, 2.0)

            roa, roe = np.nan, np.nan
            if "net_income" in flow_latest:
                ni_b, _ = flow_latest["net_income"]
                for b in ("3M", "12M", "9M", "6M"):
                    if b in ni_b:
                        ni_ann = ni_b[b][0] * (365.25 / ni_b[b][1])
                        roa = safe_div(ni_ann, assets, -1.0, 1.0)
                        roe = safe_div(ni_ann, eq, -2.0, 2.0)
                        break

            ocf_a, fcf_a, ocf_ni, accr = np.nan, np.nan, np.nan, np.nan
            if "operating_cash_flow" in flow_latest:
                ocf_b, ocf_pe = flow_latest["operating_cash_flow"]
                for b in ("12M", "3M", "9M", "6M"):
                    if b in ocf_b:
                        ocf_v, ocf_d = ocf_b[b]
                        mult = 365.25 / ocf_d
                        ocf_a = safe_div(ocf_v * mult, assets, -1.0, 1.0)
                        cap_b = _buckets_for_pe_state(FLOW_CONCEPTS["capex"], ocf_pe)
                        if b in cap_b:
                            fcf_a = safe_div((ocf_v - cap_b[b][0]) * mult, assets, -1.0, 1.0)
                        ni_same = _buckets_for_pe_state(FLOW_CONCEPTS["net_income"], ocf_pe)
                        if b in ni_same:
                            ni_v = ni_same[b][0]
                            if not np.isnan(ocf_v) and not np.isnan(ni_v) and abs(ni_v) > 1e-4:
                                ocf_ni = float(np.clip(ocf_v / ni_v, -10.0, 10.0))
                            if assets is not None and not np.isnan(assets) and assets > 0:
                                accr = float(np.clip(((ni_v - ocf_v) * mult) / assets, -2.0, 2.0))
                        break

            return {
                "fin_gross_margin": gm,
                "fin_operating_margin": om,
                "fin_net_margin": nm,
                "fin_roa": roa,
                "fin_roe": roe,
                "fin_debt_to_assets": safe_div(ltd, assets, 0.0, 5.0),
                "fin_debt_to_equity": safe_div(ltd, eq, -5.0, 10.0),
                "fin_liabilities_to_assets": safe_div(liab, assets, 0.0, 5.0),
                "fin_liabilities_to_equity": safe_div(liab, eq, -5.0, 10.0),
                "fin_current_ratio": safe_div(ca, cl, 0.0, 10.0),
                "fin_cash_to_assets": safe_div(cash, assets, 0.0, 1.0),
                "fin_ocf_to_assets": ocf_a,
                "fin_fcf_to_assets": fcf_a,
                "fin_ocf_to_net_income": ocf_ni,
                "fin_accruals": accr,
            }

        for cid, grp in facts.groupby("company_id", sort=False):
            cid_s = str(cid)
            grp_sorted = grp.sort_values(["acceptance_timestamp", "accession_number"]).reset_index(drop=True)
            filings_meta = (
                grp_sorted.drop_duplicates(subset=["accession_number"], keep="last")
                .sort_values(["acceptance_timestamp", "accession_number"])
                .reset_index(drop=True)
            )
            accn_to_idx = {a: i for i, a in enumerate(filings_meta["accession_number"].tolist())}
            ev_indices = grp_sorted["accession_number"].map(accn_to_idx).to_numpy()
            concepts_arr = grp_sorted["concept"].tolist()
            pe_arr = grp_sorted["period_end"].astype(str).tolist()
            buck_arr = grp_sorted["_dur_bucket"].tolist()
            dur_arr = grp_sorted["_dur_days"].to_numpy()
            val_arr = grp_sorted["value"].to_numpy(dtype=float)

            # Group fact row positions by filing index for O(N_facts) incremental scan
            rows_by_ev: List[List[int]] = [[] for _ in range(len(filings_meta))]
            for r_i, e_i in enumerate(ev_indices):
                rows_by_ev[int(e_i)].append(r_i)

            n_ev = len(filings_meta)
            self.total_filings += n_ev
            ratios_mat = np.full((n_ev, len(EVENT_ACCOUNTING_RATIOS)), np.nan, dtype=np.float32)
            flags_mat = np.zeros((n_ev, 3), dtype=np.float32)
            ts_ns = filings_meta["acceptance_timestamp"].astype("datetime64[ns, UTC]").astype("int64").to_numpy()
            filed_dates = filings_meta["filed_date"].tolist()
            is_midnight = filings_meta["_is_midnight_utc"].to_numpy(dtype=bool)

            stock_state: Dict[str, Dict[str, Tuple[float, int]]] = {}
            flow_state: Dict[str, Dict[str, Dict[str, Tuple[float, float, int]]]] = {}
            prev_ts = None

            for ev_i in range(n_ev):
                for r_i in rows_by_ev[ev_i]:
                    c_name = concepts_arr[r_i]
                    pe = pe_arr[r_i]
                    v = float(val_arr[r_i])
                    if c_name in stock_concepts_set:
                        stock_state.setdefault(c_name, {})[pe] = (v, ev_i)
                    if c_name in flow_concepts_set:
                        b = buck_arr[r_i]
                        if b is not None and isinstance(b, str):
                            flow_state.setdefault(c_name, {}).setdefault(pe, {})[b] = (v, float(dur_arr[r_i]), ev_i)

                ratios = _compute_from_state(stock_state, flow_state)
                ratios_mat[ev_i] = np.array([ratios[k] for k in EVENT_ACCOUNTING_RATIOS], dtype=np.float32)
                form = str(filings_meta.loc[ev_i, "form"])
                cur_ts = filings_meta.loc[ev_i, "acceptance_timestamp"]
                delta_days = 0.0 if prev_ts is None else max(0.0, float((cur_ts - prev_ts).total_seconds() / 86400.0))
                prev_ts = cur_ts
                flags_mat[ev_i, 0] = 1.0 if form in ("10-K/A", "10-Q/A") else 0.0
                flags_mat[ev_i, 1] = 1.0 if form in ("10-K", "10-K/A") else 0.0
                flags_mat[ev_i, 2] = float(np.log1p(min(delta_days, 730.0)))

            self.company_events[cid_s] = {
                "ts_ns": ts_ns,
                "filed_dates": filed_dates,
                "is_midnight": is_midnight,
                "ratios_raw": ratios_mat,
                "flags": flags_mat,
            }

    def get_eligible_indices(self, cid: str, cutoff_ns: int, date_str: str) -> np.ndarray:
        """Returns chronological array of eligible event indices <= cutoff_ns (midnight-UTC safe)."""
        rec = self.company_events.get(cid)
        if rec is None:
            return np.empty(0, dtype=np.int64)
        idx = int(np.searchsorted(rec["ts_ns"], cutoff_ns, side="right"))
        if idx == 0:
            return np.empty(0, dtype=np.int64)
        is_mid = rec["is_midnight"][:idx]
        if not is_mid.any():
            return np.arange(max(0, idx - self.max_events), idx, dtype=np.int64)
        fd = rec["filed_dates"]
        valid = [i for i in range(idx) if not (is_mid[i] and fd[i] >= date_str)]
        if len(valid) > self.max_events:
            valid = valid[-self.max_events :]
        return np.array(valid, dtype=np.int64)

    def fit_transform_fold(
        self,
        train_cids_dates: List[Tuple[str, str]],
        date_to_close_ns: Dict[str, int],
    ) -> Dict[str, Any]:
        """
        Fits train-only median imputer + StandardScaler on unique eligible training filing events
        for companies/dates in train split. Never sees validation/benchmark filings.
        """
        seen_events: set = set()
        train_ratio_rows: List[np.ndarray] = []
        train_delta_vals: List[float] = []

        for cid, d in train_cids_dates:
            c_ns = date_to_close_ns[d]
            ev_ids = self.get_eligible_indices(cid, c_ns, d)
            if len(ev_ids) == 0:
                continue
            rec = self.company_events[cid]
            for ei in ev_ids:
                key = (cid, int(ei))
                if key not in seen_events:
                    seen_events.add(key)
                    train_ratio_rows.append(rec["ratios_raw"][ei])
                    train_delta_vals.append(float(rec["flags"][ei, 2]))

        X_tr_ratios = np.vstack(train_ratio_rows) if train_ratio_rows else np.zeros((1, len(EVENT_ACCOUNTING_RATIOS)), dtype=np.float32)
        imp = SimpleImputer(strategy="median", keep_empty_features=True)
        scl = StandardScaler()
        scl.fit(imp.fit_transform(X_tr_ratios))

        delta_arr = np.array(train_delta_vals, dtype=np.float32)
        d_mean = float(np.mean(delta_arr)) if len(delta_arr) else 0.0
        d_std = float(np.std(delta_arr)) if len(delta_arr) and float(np.std(delta_arr)) > 1e-6 else 1.0

        scaled_by_company: Dict[str, np.ndarray] = {}
        for cid, rec in self.company_events.items():
            raw = rec["ratios_raw"]
            nan_mask = np.isnan(raw).astype(np.float32)
            normed = scl.transform(imp.transform(raw)).astype(np.float32)
            # Zero out missing values after standardization so missingness mask carries indicator cleanly
            normed = np.where(nan_mask > 0.5, 0.0, normed).astype(np.float32)
            flags = rec["flags"].copy()
            flags[:, 2] = ((flags[:, 2] - d_mean) / d_std).astype(np.float32)
            scaled_by_company[cid] = np.hstack([normed, nan_mask, flags]).astype(np.float32)  # (N_ev, 33)

        return {
            "imputer": imp,
            "scaler": scl,
            "delta_mean": d_mean,
            "delta_std": d_std,
            "scaled_by_company": scaled_by_company,
        }


class MarketGRU(nn.Module):
    def __init__(self, input_dim: int = 15, hidden_dim: int = 32, num_layers: int = 1, dropout: float = 0.2):
        super().__init__()
        self.gru = nn.GRU(
            input_size=input_dim,
            hidden_size=hidden_dim,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )
        self.head = nn.Sequential(
            nn.Dropout(dropout),
            nn.Linear(hidden_dim, 1),
        )

    def encode(self, x_mkt: torch.Tensor) -> torch.Tensor:
        _, h_n = self.gru(x_mkt)
        return h_n[-1]

    def forward(self, x_mkt: torch.Tensor) -> torch.Tensor:
        return self.head(self.encode(x_mkt)).squeeze(-1)


class FinancialEventGRU(nn.Module):
    def __init__(self, input_dim: int = EVENT_FEATURE_DIM, hidden_dim: int = 32, num_layers: int = 1, dropout: float = 0.2):
        super().__init__()
        self.gru = nn.GRU(
            input_size=input_dim,
            hidden_size=hidden_dim,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )
        self.head = nn.Sequential(
            nn.Dropout(dropout),
            nn.Linear(hidden_dim, 1),
        )

    def encode(self, x_fin: torch.Tensor) -> torch.Tensor:
        _, h_n = self.gru(x_fin)
        return h_n[-1]

    def forward(self, x_fin: torch.Tensor) -> torch.Tensor:
        return self.head(self.encode(x_fin)).squeeze(-1)


class DualBranchGRU(nn.Module):
    def __init__(
        self,
        mkt_dim: int = 15,
        fin_dim: int = EVENT_FEATURE_DIM,
        hidden_dim: int = 32,
        num_layers: int = 1,
        dropout: float = 0.2,
    ):
        super().__init__()
        self.mkt_gru = nn.GRU(
            input_size=mkt_dim,
            hidden_size=hidden_dim,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )
        self.fin_gru = nn.GRU(
            input_size=fin_dim,
            hidden_size=hidden_dim,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )
        self.fusion = nn.Sequential(
            nn.Dropout(dropout),
            nn.Linear(hidden_dim * 2, 32),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(32, 1),
        )

    def forward(
        self,
        x_mkt: torch.Tensor,
        x_fin: torch.Tensor,
        ablate_market: bool = False,
        ablate_financial: bool = False,
    ) -> torch.Tensor:
        _, hm = self.mkt_gru(x_mkt)
        _, hf = self.fin_gru(x_fin)
        zm = hm[-1] if not ablate_market else torch.zeros_like(hm[-1])
        zf = hf[-1] if not ablate_financial else torch.zeros_like(hf[-1])
        return self.fusion(torch.cat([zm, zf], dim=-1)).squeeze(-1)


class MarketStaticFinGRU(nn.Module):
    """Ablation 4: Market GRU branch combined with static 17 Phase 8R.2 financial features."""

    def __init__(
        self,
        mkt_dim: int = 15,
        static_fin_dim: int = 17,
        hidden_dim: int = 32,
        num_layers: int = 1,
        dropout: float = 0.2,
    ):
        super().__init__()
        self.mkt_gru = nn.GRU(
            input_size=mkt_dim,
            hidden_size=hidden_dim,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )
        self.fusion = nn.Sequential(
            nn.Dropout(dropout),
            nn.Linear(hidden_dim + static_fin_dim, 32),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(32, 1),
        )

    def forward(self, x_mkt: torch.Tensor, x_static_fin: torch.Tensor) -> torch.Tensor:
        _, hm = self.mkt_gru(x_mkt)
        return self.fusion(torch.cat([hm[-1], x_static_fin], dim=-1)).squeeze(-1)


class SmallLSTMDiagnostic(nn.Module):
    """Section 10 CPU speed/parameter diagnostic counterpart to MarketGRU (not a full benchmark)."""

    def __init__(self, input_dim: int = 15, hidden_dim: int = 32, num_layers: int = 1, dropout: float = 0.2):
        super().__init__()
        self.lstm = nn.LSTM(
            input_size=input_dim,
            hidden_size=hidden_dim,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )
        self.head = nn.Sequential(
            nn.Dropout(dropout),
            nn.Linear(hidden_dim, 1),
        )

    def forward(self, x_mkt: torch.Tensor) -> torch.Tensor:
        _, (h_n, _) = self.lstm(x_mkt)
        return self.head(h_n[-1]).squeeze(-1)


def count_trainable_parameters(model: nn.Module) -> int:
    return int(sum(p.numel() for p in model.parameters() if p.requires_grad))


def model_size_bytes(model: nn.Module) -> int:
    buf = io.BytesIO()
    torch.save(model.state_dict(), buf)
    return int(buf.tell())


def prepare_row_indices(
    df_slice: pd.DataFrame,
    mkt_store: Dict[str, Any],
    ev_store: FinancialEventStore,
    date_to_close_ns: Dict[str, int],
) -> Tuple[List[str], np.ndarray, np.ndarray, np.ndarray]:
    """
    Maps each row in df_slice to:
    - company_id list (mapped to integer company index via company list)
    - market end positions in mkt_store['company_matrices'][cid]
    - padded SEC filing event index table (N, K) where -1 marks left-padding
    - filing age at decision close table (N, K) normalized log1p(age_days)
    """
    cids_unique = sorted(mkt_store["company_matrices"].keys())
    cid_to_i = {c: i for i, c in enumerate(cids_unique)}
    K = ev_store.max_events
    L = mkt_store["seq_len"]

    n = len(df_slice)
    cid_idx_arr = np.empty(n, dtype=np.int32)
    mkt_pos_arr = np.empty(n, dtype=np.int32)
    ev_idx_mat = np.full((n, K), -1, dtype=np.int32)
    ev_age_mat = np.zeros((n, K), dtype=np.float32)

    d_map = mkt_store["company_date_to_pos"]
    c_col = df_slice["company_id"].astype(str).tolist()
    d_col = df_slice["trading_date"].astype(str).tolist()

    for i, (cid, d) in enumerate(zip(c_col, d_col)):
        cid_idx_arr[i] = cid_to_i[cid]
        pos = d_map[cid][d]
        if pos < L - 1:
            raise ValueError(f"Insufficient market sequence history for {cid} on {d}: pos={pos} < {L - 1}")
        mkt_pos_arr[i] = pos

        c_ns = date_to_close_ns[d]
        ev_ids = ev_store.get_eligible_indices(cid, c_ns, d)
        m_len = len(ev_ids)
        if m_len > 0:
            ev_idx_mat[i, K - m_len :] = ev_ids
            ts_ns = ev_store.company_events[cid]["ts_ns"][ev_ids]
            age_days = np.maximum(0.0, (c_ns - ts_ns) / (86400.0 * 1e9))
            ev_age_mat[i, K - m_len :] = np.log1p(age_days).astype(np.float32)

    return cids_unique, cid_idx_arr, mkt_pos_arr, ev_idx_mat, ev_age_mat


def build_flat_market_array(
    scaled_mkt_mats: Dict[str, np.ndarray],
    cids_unique: List[str],
    cid_idx_arr: np.ndarray,
    mkt_pos_arr: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    """Packs per-company scaled market matrices into one contiguous array for vectorized batch slicing."""
    offsets = {}
    chunks = []
    cur = 0
    for cid in cids_unique:
        mat = scaled_mkt_mats[cid]
        offsets[cid] = cur
        chunks.append(mat)
        cur += len(mat)
    big_mkt = np.vstack(chunks).astype(np.float32)
    off_arr = np.array([offsets[c] for c in cids_unique], dtype=np.int64)
    flat_pos = off_arr[cid_idx_arr] + mkt_pos_arr.astype(np.int64)
    return big_mkt, flat_pos


def build_flat_event_array(
    scaled_ev_mats: Dict[str, np.ndarray],
    cids_unique: List[str],
    cid_idx_arr: np.ndarray,
    ev_idx_mat: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    """Packs per-company scaled SEC filing matrices into one array (row 0 = padding) for vectorized gather."""
    offsets: Dict[str, int] = {}
    first_mat = next(iter(scaled_ev_mats.values()))
    chunks = [np.zeros((1, first_mat.shape[1]), dtype=np.float32)]  # row 0 = zero padding
    cur = 1
    for cid in cids_unique:
        mat = scaled_ev_mats.get(cid)
        offsets[cid] = cur
        if mat is not None and len(mat) > 0:
            chunks.append(mat)
            cur += len(mat)
    big_ev = np.vstack(chunks).astype(np.float32)
    off_arr = np.array([offsets[c] for c in cids_unique], dtype=np.int64)
    # Map (-1 padding -> 0) and valid local indices -> global offset + ev_idx
    flat_ev = np.where(ev_idx_mat >= 0, ev_idx_mat.astype(np.int64) + off_arr[cid_idx_arr, None], 0)
    return big_ev, flat_ev


def materialize_batch_tensors(
    batch_rows: np.ndarray,
    cids_unique: List[str],
    cid_idx_arr: np.ndarray,
    mkt_pos_arr: np.ndarray,
    scaled_mkt_mats: Dict[str, np.ndarray],
    seq_len: int,
    ev_idx_mat: np.ndarray,
    ev_age_mat: np.ndarray,
    scaled_ev_mats: Dict[str, np.ndarray],
    need_market: bool,
    need_fin: bool,
    static_fin_mat: Optional[np.ndarray] = None,
    big_mkt: Optional[np.ndarray] = None,
    flat_mkt_pos: Optional[np.ndarray] = None,
    big_ev: Optional[np.ndarray] = None,
    flat_ev_idx: Optional[np.ndarray] = None,
) -> Tuple[Optional[torch.Tensor], Optional[torch.Tensor], Optional[torch.Tensor]]:
    bs = len(batch_rows)
    x_mkt_t = None
    x_fin_t = None
    x_stat_t = None

    if need_market:
        if big_mkt is not None and flat_mkt_pos is not None:
            win_idx = flat_mkt_pos[batch_rows, None] + np.arange(-seq_len + 1, 1, dtype=np.int64)[None, :]
            arr_m = big_mkt[win_idx]
        else:
            arr_m = np.empty((bs, seq_len, len(CLEANED_MARKET_FEATURES)), dtype=np.float32)
            for bi, ri in enumerate(batch_rows):
                cid = cids_unique[cid_idx_arr[ri]]
                pos = mkt_pos_arr[ri]
                arr_m[bi] = scaled_mkt_mats[cid][pos - seq_len + 1 : pos + 1]
        x_mkt_t = torch.from_numpy(arr_m)

    if need_fin:
        K = ev_idx_mat.shape[1]
        if big_ev is not None and flat_ev_idx is not None:
            f_idx = flat_ev_idx[batch_rows]  # (bs, K)
            arr_f = np.empty((bs, K, EVENT_FEATURE_DIM), dtype=np.float32)
            arr_f[:, :, :33] = big_ev[f_idx]
            arr_f[:, :, 33] = ev_age_mat[batch_rows]
            arr_f[:, :, 34] = (f_idx > 0).astype(np.float32)
        else:
            arr_f = np.zeros((bs, K, EVENT_FEATURE_DIM), dtype=np.float32)
            for bi, ri in enumerate(batch_rows):
                cid = cids_unique[cid_idx_arr[ri]]
                evs = ev_idx_mat[ri]
                valid = evs >= 0
                if valid.any():
                    ev_feats = scaled_ev_mats[cid][evs[valid]]  # (m, 33)
                    arr_f[bi, valid, :33] = ev_feats
                    arr_f[bi, valid, 33] = ev_age_mat[ri, valid]
                    arr_f[bi, valid, 34] = 1.0  # present_mask
        x_fin_t = torch.from_numpy(arr_f)

    if static_fin_mat is not None:
        x_stat_t = torch.from_numpy(static_fin_mat[batch_rows])

    return x_mkt_t, x_fin_t, x_stat_t


def build_gru_model(arch: str, hidden_dim: int, num_layers: int, dropout: float) -> nn.Module:
    if arch == "gru_market_only":
        return MarketGRU(input_dim=len(CLEANED_MARKET_FEATURES), hidden_dim=hidden_dim, num_layers=num_layers, dropout=dropout)
    if arch == "gru_financial_only":
        return FinancialEventGRU(input_dim=EVENT_FEATURE_DIM, hidden_dim=hidden_dim, num_layers=num_layers, dropout=dropout)
    if arch == "gru_dual_branch":
        return DualBranchGRU(mkt_dim=len(CLEANED_MARKET_FEATURES), fin_dim=EVENT_FEATURE_DIM, hidden_dim=hidden_dim, num_layers=num_layers, dropout=dropout)
    if arch == "gru_market_plus_static_fin":
        return MarketStaticFinGRU(mkt_dim=len(CLEANED_MARKET_FEATURES), static_fin_dim=len(PHASE8R2_FINANCIAL_FEATURES), hidden_dim=hidden_dim, num_layers=num_layers, dropout=dropout)
    if arch == "lstm_market_diag":
        return SmallLSTMDiagnostic(input_dim=len(CLEANED_MARKET_FEATURES), hidden_dim=hidden_dim, num_layers=num_layers, dropout=dropout)
    raise ValueError(f"Unsupported architecture: {arch}")


def fit_fold_scalers(
    df_tr: pd.DataFrame,
    mkt_store: Dict[str, Any],
    ev_store: FinancialEventStore,
    date_to_close_ns: Dict[str, int],
) -> Dict[str, Any]:
    """Fits Market, SEC Event, and Static-Financial preprocessors strictly inside df_tr."""
    # 1. Market train-only imputer + scaler on unique historical sessions <= max(df_tr['trading_date'])
    max_tr_date = str(df_tr["trading_date"].max())
    tr_mkt_rows = []
    for cid, dates in mkt_store["company_dates"].items():
        # Include 2018..max_tr_date strictly for companies in train (all <= max_tr_date)
        idx_valid = [i for i, d in enumerate(dates) if d <= max_tr_date]
        if idx_valid:
            tr_mkt_rows.append(mkt_store["company_matrices"][cid][idx_valid])
    X_mkt_tr = np.vstack(tr_mkt_rows)
    mkt_imp = SimpleImputer(strategy="median")
    mkt_scl = StandardScaler()
    mkt_scl.fit(mkt_imp.fit_transform(X_mkt_tr))

    scaled_mkt_mats: Dict[str, np.ndarray] = {}
    for cid, mat in mkt_store["company_matrices"].items():
        scaled_mkt_mats[cid] = np.clip(mkt_scl.transform(mkt_imp.transform(mat)), -10.0, 10.0).astype(np.float32)

    # 2. Financial Event train-only scaler
    cids_dates = list(zip(df_tr["company_id"].astype(str).tolist(), df_tr["trading_date"].astype(str).tolist()))
    ev_fit = ev_store.fit_transform_fold(cids_dates, date_to_close_ns)

    # 3. Static 17 financial features train-only imputer + scaler
    stat_imp = SimpleImputer(strategy="median")
    stat_scl = StandardScaler()
    stat_scl.fit(stat_imp.fit_transform(df_tr[PHASE8R2_FINANCIAL_FEATURES].to_numpy(dtype=np.float32)))

    return {
        "scaled_mkt_mats": scaled_mkt_mats,
        "scaled_ev_mats": ev_fit["scaled_by_company"],
        "mkt_imputer": mkt_imp,
        "mkt_scaler": mkt_scl,
        "ev_imputer": ev_fit["imputer"],
        "ev_scaler": ev_fit["scaler"],
        "stat_imputer": stat_imp,
        "stat_scaler": stat_scl,
    }


def predict_on_slice(
    model: nn.Module,
    arch: str,
    n_rows: int,
    cids_unique: List[str],
    cid_idx_arr: np.ndarray,
    mkt_pos_arr: np.ndarray,
    scaled_mkt_mats: Dict[str, np.ndarray],
    seq_len: int,
    ev_idx_mat: np.ndarray,
    ev_age_mat: np.ndarray,
    scaled_ev_mats: Dict[str, np.ndarray],
    static_fin_scaled: Optional[np.ndarray],
    batch_size: int = 1024,
    ablate_market: bool = False,
    ablate_financial: bool = False,
) -> Tuple[np.ndarray, float]:
    """Runs deterministic CPU inference returning predictions and ms per 1,000 rows."""
    need_m = arch in ("gru_market_only", "gru_dual_branch", "gru_market_plus_static_fin", "lstm_market_diag")
    need_f = arch in ("gru_financial_only", "gru_dual_branch")
    need_s = arch == "gru_market_plus_static_fin"
    big_mkt, flat_pos = build_flat_market_array(scaled_mkt_mats, cids_unique, cid_idx_arr, mkt_pos_arr) if need_m else (None, None)
    big_ev, flat_ev = build_flat_event_array(scaled_ev_mats, cids_unique, cid_idx_arr, ev_idx_mat) if need_f else (None, None)

    model.eval()
    preds = np.empty(n_rows, dtype=np.float64)
    t0 = time.perf_counter()
    with torch.no_grad():
        for start in range(0, n_rows, batch_size):
            end = min(n_rows, start + batch_size)
            idx = np.arange(start, end)
            xm, xf, xs = materialize_batch_tensors(
                idx, cids_unique, cid_idx_arr, mkt_pos_arr, scaled_mkt_mats, seq_len,
                ev_idx_mat, ev_age_mat, scaled_ev_mats,
                need_market=need_m, need_fin=need_f,
                static_fin_mat=static_fin_scaled if need_s else None,
                big_mkt=big_mkt, flat_mkt_pos=flat_pos, big_ev=big_ev, flat_ev_idx=flat_ev,
            )
            if arch in ("gru_market_only", "lstm_market_diag"):
                out = model(xm)
            elif arch == "gru_financial_only":
                out = model(xf)
            elif arch == "gru_dual_branch":
                out = model(xm, xf, ablate_market=ablate_market, ablate_financial=ablate_financial)
            elif arch == "gru_market_plus_static_fin":
                out = model(xm, xs)
            else:
                raise ValueError(arch)
            preds[start:end] = out.numpy().astype(np.float64)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    ms_per_1k = (elapsed_ms / max(n_rows, 1)) * 1000.0
    return preds, float(ms_per_1k)


def train_torch_regressor(
    arch: str,
    cfg: Dict[str, Any],
    tr_in_idx: np.ndarray,
    va_in_idx: np.ndarray,
    y_all: np.ndarray,
    cids_unique: List[str],
    cid_idx_arr: np.ndarray,
    mkt_pos_arr: np.ndarray,
    scaled_mkt_mats: Dict[str, np.ndarray],
    seq_len: int,
    ev_idx_mat: np.ndarray,
    ev_age_mat: np.ndarray,
    scaled_ev_mats: Dict[str, np.ndarray],
    static_fin_scaled: Optional[np.ndarray],
    max_epochs: int = 15,
    patience: int = 3,
    batch_size: int = 512,
    lr: float = 1e-3,
    weight_decay: float = 1e-4,
    seed: int = 42,
    skip_val: bool = False,
) -> Tuple[nn.Module, Dict[str, Any]]:
    """Trains PyTorch regressor on tr_in_idx with early stopping on purged va_in_idx."""
    set_deterministic_seed(seed)
    proc = psutil.Process(os.getpid())
    rss_start = proc.memory_info().rss
    proc.cpu_percent(interval=None)
    t_start = time.perf_counter()

    model = build_gru_model(arch, hidden_dim=cfg["hidden_dim"], num_layers=cfg["num_layers"], dropout=cfg["dropout"])
    opt = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=weight_decay)
    criterion = nn.MSELoss()

    need_m = arch in ("gru_market_only", "gru_dual_branch", "gru_market_plus_static_fin", "lstm_market_diag")
    need_f = arch in ("gru_financial_only", "gru_dual_branch")
    need_s = arch == "gru_market_plus_static_fin"
    big_mkt, flat_pos = build_flat_market_array(scaled_mkt_mats, cids_unique, cid_idx_arr, mkt_pos_arr) if need_m else (None, None)
    big_ev, flat_ev = build_flat_event_array(scaled_ev_mats, cids_unique, cid_idx_arr, ev_idx_mat) if need_f else (None, None)

    rng = np.random.default_rng(seed)
    best_val_rmse = float("inf")
    best_state = {k: v.clone() for k, v in model.state_dict().items()}
    best_epoch = 0
    epochs_run = 0
    no_improve = 0
    peak_rss = rss_start

    for ep in range(1, max_epochs + 1):
        epochs_run = ep
        model.train()
        perm = rng.permutation(tr_in_idx)
        for start in range(0, len(perm), batch_size):
            b_idx = perm[start : start + batch_size]
            xm, xf, xs = materialize_batch_tensors(
                b_idx, cids_unique, cid_idx_arr, mkt_pos_arr, scaled_mkt_mats, seq_len,
                ev_idx_mat, ev_age_mat, scaled_ev_mats,
                need_market=need_m, need_fin=need_f,
                static_fin_mat=static_fin_scaled if need_s else None,
                big_mkt=big_mkt, flat_mkt_pos=flat_pos, big_ev=big_ev, flat_ev_idx=flat_ev,
            )
            yb = torch.from_numpy(y_all[b_idx].astype(np.float32))
            opt.zero_grad()
            if arch in ("gru_market_only", "lstm_market_diag"):
                pred = model(xm)
            elif arch == "gru_financial_only":
                pred = model(xf)
            elif arch == "gru_dual_branch":
                pred = model(xm, xf)
            else:
                pred = model(xm, xs)
            loss = criterion(pred, yb)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()

        peak_rss = max(peak_rss, proc.memory_info().rss)
        if skip_val:
            best_state = {k: v.clone() for k, v in model.state_dict().items()}
            best_epoch = ep
            continue

        # Purged inner validation RMSE
        model.eval()
        val_preds = np.empty(len(va_in_idx), dtype=np.float64)
        with torch.no_grad():
            for start in range(0, len(va_in_idx), 1024):
                end = min(len(va_in_idx), start + 1024)
                b_idx = va_in_idx[start:end]
                xm, xf, xs = materialize_batch_tensors(
                    b_idx, cids_unique, cid_idx_arr, mkt_pos_arr, scaled_mkt_mats, seq_len,
                    ev_idx_mat, ev_age_mat, scaled_ev_mats,
                    need_market=need_m, need_fin=need_f,
                    static_fin_mat=static_fin_scaled if need_s else None,
                    big_mkt=big_mkt, flat_mkt_pos=flat_pos, big_ev=big_ev, flat_ev_idx=flat_ev,
                )
                if arch in ("gru_market_only", "lstm_market_diag"):
                    out = model(xm)
                elif arch == "gru_financial_only":
                    out = model(xf)
                elif arch == "gru_dual_branch":
                    out = model(xm, xf)
                else:
                    out = model(xm, xs)
                val_preds[start:end] = out.numpy()

        val_rmse = float(np.sqrt(np.mean((y_all[va_in_idx] - val_preds) ** 2)))
        peak_rss = max(peak_rss, proc.memory_info().rss)
        if val_rmse < best_val_rmse - 1e-6:
            best_val_rmse = val_rmse
            best_state = {k: v.clone() for k, v in model.state_dict().items()}
            best_epoch = ep
            no_improve = 0
        else:
            no_improve += 1
            if no_improve >= patience:
                break

    model.load_state_dict(best_state)
    train_sec = time.perf_counter() - t_start
    cpu_pct = proc.cpu_percent(interval=None)

    return model, {
        "best_inner_rmse": float(best_val_rmse),
        "best_epoch": int(best_epoch),
        "epochs_completed": int(epochs_run),
        "train_seconds": float(train_sec),
        "n_params": count_trainable_parameters(model),
        "model_size_kb": round(model_size_bytes(model) / 1024.0, 2),
        "peak_rss_mb": round(peak_rss / (1024.0 * 1024.0), 1),
        "cpu_util_pct": float(cpu_pct),
    }
