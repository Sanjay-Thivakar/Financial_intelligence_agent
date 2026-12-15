"""
Phase 8R.3A.3 — Controlled Financial-Report Feature Engineering & Provenance Engine.

Constructs leakage-free, accession-tracked point-in-time (PIT) features from
SEC EDGAR XBRL facts (`phase8_financial_facts.parquet`):
- Family A (19 features): Quarter-over-quarter (QoQ) & year-over-year (YoY)
  changes plus earnings quality divergences, built from canonical standalone 3M
  quarters (direct 3M preferred; YTD 6M-Q1, 9M-6M, Q4=12M-9M reconstructed ONLY
  within matching fiscal-year starts and valid 60..125 day subperiods) and
  aligned balance-sheet instants.
- Family B (9 features): Financial deterioration and improvement indicators with
  zero-threshold economic direction rules (no benchmark/validation tuning).
- Family C (6 features): Periodic SEC filing-event intelligence (`10-K`/`10-Q`
  cadence, amendments, post-filing windows, and prior-period revision magnitude).

Strict PIT Invariants:
1. Decision cutoff = 16:00 America/New_York converted to UTC (DST-aware).
2. Only filings with acceptance_timestamp <= cutoff_utc are visible; ambiguous
   00:00:00Z timestamps require filed_date < trading_date.
3. Unit isolation: USD strictly for monetary tags; USD/shares strictly for EPS.
4. No retrospective mutation: historical snapshots reflect only facts accepted
   at or before the trading session close T; comparative restatements in newer
   filings are isolated as explicit revision signals when those filings arrive.
5. Exact denominator & missingness classification: distinguishes `not_yet_reported`,
   `not_applicable`, `genuinely_unavailable`, and `invalid_or_unreconstructable`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
import pandas as pd

from src.data.sec.point_in_time import get_market_close_utc


# Duration buckets in calendar days
DURATION_BUCKETS: Dict[str, Tuple[int, int]] = {
    "3M": (60, 120),
    "6M": (150, 210),
    "9M": (240, 300),
    "12M": (330, 400),
}

STOCK_CONCEPTS: Dict[str, Tuple[str, ...]] = {
    "total_assets": ("Assets",),
    "current_assets": ("AssetsCurrent",),
    "cash_and_equivalents": ("CashAndCashEquivalentsAtCarryingValue",),
    "total_liabilities": ("Liabilities",),
    "current_liabilities": ("LiabilitiesCurrent",),
    "stockholders_equity": ("StockholdersEquity",),
    "long_term_debt": ("LongTermDebt", "LongTermDebtNoncurrent"),
}

FLOW_CONCEPTS: Dict[str, Tuple[str, ...]] = {
    "revenue": ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"),
    "gross_profit": ("GrossProfit",),
    "cost_of_revenue": ("CostOfGoodsAndServicesSold", "CostOfRevenue"),
    "operating_income": ("OperatingIncomeLoss",),
    "net_income": ("NetIncomeLoss", "ProfitLoss"),
    "operating_cash_flow": ("NetCashProvidedByUsedInOperatingActivities",),
    "capex": ("PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"),
    "diluted_eps": ("EarningsPerShareDiluted", "EarningsPerShareBasic"),
}

CONCEPT_TO_GROUP: Dict[str, str] = {}
for _grp, _tags in STOCK_CONCEPTS.items():
    for _t in _tags:
        CONCEPT_TO_GROUP[_t] = _grp
for _grp, _tags in FLOW_CONCEPTS.items():
    for _t in _tags:
        CONCEPT_TO_GROUP[_t] = _grp

TAG_PRIORITY: Dict[str, int] = {}
for _tags in list(STOCK_CONCEPTS.values()) + list(FLOW_CONCEPTS.values()):
    for _i, _t in enumerate(_tags):
        TAG_PRIORITY[_t] = _i


FAMILY_A_QOQ_YOY_FEATURES: List[str] = [
    "fin_rev_growth_qoq",
    "fin_rev_growth_yoy",
    "fin_gp_change_qoq",
    "fin_gp_change_yoy",
    "fin_op_margin_chg_yoy",
    "fin_net_margin_chg_yoy",
    "fin_roa_chg_yoy",
    "fin_roe_chg_yoy",
    "fin_ocf_chg_qoq_assets",
    "fin_ocf_chg_yoy_assets",
    "fin_fcf_chg_qoq_assets",
    "fin_fcf_chg_yoy_assets",
    "fin_curr_ratio_chg_yoy",
    "fin_debt_to_eq_chg_yoy",
    "fin_liab_to_assets_chg_yoy",
    "fin_cash_to_assets_chg_yoy",
    "fin_ni_ocf_divergence",
    "fin_accruals_chg_yoy",
    "fin_fcf_ni_divergence",
]

FAMILY_B_DETERIORATION_FEATURES: List[str] = [
    "fin_rev_accel_qoq_diff",
    "fin_det_rev_decel",
    "fin_det_op_margin_contraction",
    "fin_det_ocf_deteriorating",
    "fin_det_fcf_neg_or_declining",
    "fin_det_increasing_leverage",
    "fin_det_liquidity_deteriorating",
    "fin_det_earnings_without_ocf",
    "fin_deterioration_score",
]

FAMILY_C_FILING_EVENT_FEATURES: List[str] = [
    "fin_evt_age_days",
    "fin_evt_is_10k",
    "fin_evt_is_amended",
    "fin_evt_filed_within_21d",
    "fin_evt_days_between_filings",
    "fin_evt_metric_revision_ratio",
]

ENGINEERED_ALL_ACCOUNTING_FEATURES: List[str] = FAMILY_A_QOQ_YOY_FEATURES + FAMILY_B_DETERIORATION_FEATURES
ENGINEERED_ALL_FEATURES: List[str] = (
    FAMILY_A_QOQ_YOY_FEATURES + FAMILY_B_DETERIORATION_FEATURES + FAMILY_C_FILING_EVENT_FEATURES
)

# Minimum denominator scales (USD) for ordinary growth vs scaled-change ratios
MIN_SCALE_USD = 1e5
MIN_ASSETS_USD = 1e6


def classify_duration_bucket(dur_days: float) -> Optional[str]:
    if dur_days is None or np.isnan(dur_days):
        return None
    for bucket, (lo, hi) in DURATION_BUCKETS.items():
        if lo <= dur_days <= hi:
            return bucket
    return None


def safe_growth_rate(curr: float, prev: float, min_denom: float = MIN_SCALE_USD, lo: float = -1.0, hi: float = 3.0) -> Tuple[float, str]:
    """
    Computes (curr / prev) - 1 only when prev is strictly positive above min_denom.
    Returns (value, status_code) where status_code in {'valid', 'invalid_denominator', 'missing_value'}.
    """
    if curr is None or prev is None or np.isnan(curr) or np.isnan(prev):
        return np.nan, "missing_value"
    if prev <= min_denom:
        return np.nan, "invalid_denominator"
    return float(np.clip((curr / prev) - 1.0, lo, hi)), "valid"


def safe_asset_scaled_diff(curr: float, prev: float, assets: float, min_assets: float = MIN_ASSETS_USD, lo: float = -0.5, hi: float = 0.5) -> Tuple[float, str]:
    """Computes (curr - prev) / assets safely without exploding on negative/zero flow bases."""
    if curr is None or prev is None or assets is None or np.isnan(curr) or np.isnan(prev) or np.isnan(assets):
        return np.nan, "missing_value"
    if assets <= min_assets:
        return np.nan, "invalid_denominator"
    return float(np.clip((curr - prev) / assets, lo, hi)), "valid"


def safe_ratio_pos_denom(num: float, denom: float, min_denom: float, lo: float, hi: float) -> Tuple[float, str]:
    if num is None or denom is None or np.isnan(num) or np.isnan(denom):
        return np.nan, "missing_value"
    if denom <= min_denom:
        return np.nan, "invalid_denominator"
    return float(np.clip(num / denom, lo, hi)), "valid"


@dataclass(frozen=True)
class StandaloneQuarter:
    period_start_ord: int
    period_end_ord: int
    dur_days: int
    value: float
    method: str  # 'direct_3m' | 'ytd_6m_minus_3m' | 'ytd_9m_minus_6m' | 'ytd_12m_minus_9m' | 'derived_12m_minus_sum3'
    accession_number: str
    acceptance_ns: int


def reconstruct_standalone_quarters(
    bucket_map: Dict[Tuple[str, int], Tuple[int, int, float, str, int]],
) -> Dict[int, StandaloneQuarter]:
    """
    Reconstructs a dictionary keyed by period_end_ord -> StandaloneQuarter from
    as-of-T deduplicated (bucket, period_end_ord) -> (period_start_ord, dur_days, value, accession, acceptance_ns).

    Invariants:
    - Prefer direct 3M standalone quarters when reported.
    - Reconstruct missing Q2 (6M - 3M), Q3 (9M - 6M), Q4 (12M - 9M, or 12M - Q1 - Q2 - Q3)
      ONLY when cumulative periods share the same fiscal-year start (abs(ps_diff) <= 5 days)
      and the implied standalone quarter span is 60..125 calendar days.
    - Never use raw 6M, 9M, or 12M cumulative values as standalone quarters.
    """
    by_bucket: Dict[str, Dict[int, Tuple[int, int, float, str, int]]] = {
        "3M": {}, "6M": {}, "9M": {}, "12M": {}
    }
    for (bucket, pe_ord), payload in bucket_map.items():
        if bucket in by_bucket:
            by_bucket[bucket][pe_ord] = payload

    out: Dict[int, StandaloneQuarter] = {}

    # 1. Direct standalone 3M observations
    for pe_ord, (ps_ord, dur_days, val, acc, acc_ns) in by_bucket["3M"].items():
        out[pe_ord] = StandaloneQuarter(
            period_start_ord=ps_ord,
            period_end_ord=pe_ord,
            dur_days=dur_days,
            value=val,
            method="direct_3m",
            accession_number=acc,
            acceptance_ns=acc_ns,
        )

    def _find_prev_cum(prev_dict: Dict[int, Tuple[int, int, float, str, int]], ps_target: int, pe_curr: int):
        best = None
        best_gap = 10**9
        for pe_prev, (ps_prev, dur_prev, v_prev, acc_prev, ns_prev) in prev_dict.items():
            if pe_prev >= pe_curr:
                continue
            if abs(ps_target - ps_prev) > 5:
                continue
            q_dur = pe_curr - pe_prev
            if 60 <= q_dur <= 125 and q_dur < best_gap:
                best_gap = q_dur
                best = (pe_prev, q_dur, v_prev, acc_prev, ns_prev)
        return best

    # 2. Reconstruct Q2 = 6M - Q1
    for pe_6, (ps_6, _, v_6, acc_6, ns_6) in by_bucket["6M"].items():
        if pe_6 in out:
            continue
        prev = _find_prev_cum(by_bucket["3M"], ps_6, pe_6)
        if prev is not None:
            pe_prev, q_dur, v_prev, _, ns_prev = prev
            out[pe_6] = StandaloneQuarter(
                period_start_ord=pe_prev + 1,
                period_end_ord=pe_6,
                dur_days=q_dur,
                value=float(v_6 - v_prev),
                method="ytd_6m_minus_3m",
                accession_number=acc_6,
                acceptance_ns=max(ns_6, ns_prev),
            )

    # 3. Reconstruct Q3 = 9M - 6M
    for pe_9, (ps_9, _, v_9, acc_9, ns_9) in by_bucket["9M"].items():
        if pe_9 in out:
            continue
        prev = _find_prev_cum(by_bucket["6M"], ps_9, pe_9)
        if prev is not None:
            pe_prev, q_dur, v_prev, _, ns_prev = prev
            out[pe_9] = StandaloneQuarter(
                period_start_ord=pe_prev + 1,
                period_end_ord=pe_9,
                dur_days=q_dur,
                value=float(v_9 - v_prev),
                method="ytd_9m_minus_6m",
                accession_number=acc_9,
                acceptance_ns=max(ns_9, ns_prev),
            )

    # 4. Reconstruct Q4 = 12M - 9M (preferred) or 12M - (Q1 + Q2 + Q3)
    for pe_12, (ps_12, _, v_12, acc_12, ns_12) in by_bucket["12M"].items():
        if pe_12 in out:
            continue
        prev = _find_prev_cum(by_bucket["9M"], ps_12, pe_12)
        if prev is not None:
            pe_prev, q_dur, v_prev, _, ns_prev = prev
            out[pe_12] = StandaloneQuarter(
                period_start_ord=pe_prev + 1,
                period_end_ord=pe_12,
                dur_days=q_dur,
                value=float(v_12 - v_prev),
                method="ytd_12m_minus_9m",
                accession_number=acc_12,
                acceptance_ns=max(ns_12, ns_prev),
            )
            continue

        # Fallback: sum of 3 reconstructed/direct quarters ending before pe_12 within same fiscal year
        fy_qs = sorted(
            [q for pe_q, q in out.items() if (ps_12 - 5) <= q.period_start_ord < pe_q < pe_12],
            key=lambda q: q.period_end_ord,
        )
        if len(fy_qs) == 3:
            contiguous = (
                abs(fy_qs[0].period_start_ord - ps_12) <= 5
                and 0 <= (fy_qs[1].period_start_ord - fy_qs[0].period_end_ord) <= 7
                and 0 <= (fy_qs[2].period_start_ord - fy_qs[1].period_end_ord) <= 7
            )
            q4_dur = pe_12 - fy_qs[2].period_end_ord
            if contiguous and 60 <= q4_dur <= 125:
                q_sum = fy_qs[0].value + fy_qs[1].value + fy_qs[2].value
                out[pe_12] = StandaloneQuarter(
                    period_start_ord=fy_qs[2].period_end_ord + 1,
                    period_end_ord=pe_12,
                    dur_days=q4_dur,
                    value=float(v_12 - q_sum),
                    method="derived_12m_minus_sum3",
                    accession_number=acc_12,
                    acceptance_ns=max(ns_12, *(q.acceptance_ns for q in fy_qs)),
                )

    return out


class Phase8EngineeredFinancialEngine:
    """
    Fast, strictly point-in-time SEC fundamental change, deterioration, and
    filing-event feature extractor with explicit missingness & provenance tracking.
    """

    def __init__(self, df_facts: pd.DataFrame):
        df = df_facts.copy()
        if df.empty:
            self._company_data: Dict[str, Any] = {}
            self.company_sector_has_concept: Dict[str, set] = {}
            return

        # 1. Strict Unit & Concept filtering (reject EUR/mixed units)
        df = df[df["concept"].isin(CONCEPT_TO_GROUP)].copy()
        is_eps = df["concept"].isin(FLOW_CONCEPTS["diluted_eps"])
        unit_ok = np.where(is_eps, df["unit"] == "USD/shares", df["unit"] == "USD")
        df = df.loc[unit_ok].copy()

        # 2. Timestamp & Date Normalization (explicit nanosecond UTC resolution for pandas 3+)
        df["acceptance_timestamp"] = (
            pd.to_datetime(df["acceptance_timestamp"], utc=True)
            .astype("datetime64[ns, UTC]")
        )
        df["filed_date"] = df["filed_date"].astype(str).str[:10]
        ps_dt = pd.to_datetime(df["period_start"], errors="coerce")
        pe_dt = pd.to_datetime(df["period_end"], errors="coerce")
        df = df.loc[pe_dt.notna()].copy()
        ps_dt = ps_dt.loc[df.index]
        pe_dt = pe_dt.loc[df.index]

        dur_days = (pe_dt - ps_dt).dt.days
        df["_group"] = df["concept"].map(CONCEPT_TO_GROUP)
        df["_tag_prio"] = df["concept"].map(TAG_PRIORITY)
        df["_is_stock"] = df["_group"].isin(STOCK_CONCEPTS)
        df["_ps_ord"] = np.where(ps_dt.notna(), (ps_dt.astype("datetime64[s]").astype("int64") // 86400), -1)
        df["_pe_ord"] = (pe_dt.astype("datetime64[s]").astype("int64") // 86400)
        df["_pe_str"] = pe_dt.dt.strftime("%Y-%m-%d")
        df["_dur_days"] = np.where(dur_days.notna(), dur_days.fillna(-1).astype(int), -1)
        df["_bucket"] = [
            classify_duration_bucket(float(d)) if (not is_s and d > 0) else ("STOCK" if is_s else None)
            for is_s, d in zip(df["_is_stock"], df["_dur_days"])
        ]
        # Drop invalid flow buckets while preserving all stock instants
        df = df.loc[df["_bucket"].notna()].copy()

        # 3. Explicit deduplication per (company_id, accession_number, group, bucket, ps_ord, pe_ord)
        # Keep preferred tag priority within identical accession
        df = df.sort_values(
            ["company_id", "acceptance_timestamp", "accession_number", "_tag_prio"],
            ascending=[True, True, True, False],
        )
        df = df.drop_duplicates(
            subset=["company_id", "accession_number", "_group", "_bucket", "_ps_ord", "_pe_ord"],
            keep="last",
        ).reset_index(drop=True)

        df["_acc_ns"] = df["acceptance_timestamp"].astype("int64")
        acc_dt = df["acceptance_timestamp"]
        df["_is_midnight"] = (acc_dt.dt.hour == 0) & (acc_dt.dt.minute == 0) & (acc_dt.dt.second == 0)

        self.df_clean = df
        self.company_concepts_ever: Dict[str, set] = {
            cid: set(grp["_group"].unique()) for cid, grp in df.groupby("company_id")
        }
        self._company_states: Dict[str, Dict[str, Any]] = {}
        for cid, grp in df.groupby("company_id", sort=False):
            self._company_states[cid] = self._build_company_timeline(cid, grp)

    def _build_company_timeline(self, cid: str, grp: pd.DataFrame) -> Dict[str, Any]:
        """
        Precomputes exact PIT feature states after each chronological SEC filing event
        (and caches alternate states only if ambiguous midnight-UTC rows exist).
        """
        grp = grp.sort_values(["_acc_ns", "accession_number", "_tag_prio"], ascending=[True, True, False]).reset_index(drop=True)
        # Group into filing events preserving exact chronological order
        filing_order: List[Tuple[str, int, str, str]] = []
        seen_acc = set()
        acc_ns_arr = grp["_acc_ns"].tolist()
        acc_num_arr = grp["accession_number"].tolist()
        form_arr = grp["form"].tolist()
        fdate_arr = grp["filed_date"].tolist()
        mid_arr = grp["_is_midnight"].tolist()

        for acc_ns, acc_num, form, fd in zip(acc_ns_arr, acc_num_arr, form_arr, fdate_arr):
            if acc_num not in seen_acc:
                seen_acc.add(acc_num)
                filing_order.append((acc_num, int(acc_ns), str(form), str(fd)))

        has_any_midnight = any(mid_arr)
        row_groups = grp.groupby("accession_number", sort=False).indices

        # Step through filings sequentially building snapshot per filing event
        # State stores
        stock_state: Dict[str, Dict[int, Tuple[float, str, int, int, float]]] = {}  # grp -> {pe_ord: (val, acc, ns, prio, first_val)}
        flow_state: Dict[str, Dict[Tuple[str, int], Tuple[int, int, float, str, int, int, float]]] = {}
        # first_seen values per (grp, bucket, pe_ord) to isolate restatements without lookahead
        first_flow_val: Dict[Tuple[str, str, int], float] = {}
        first_stock_val: Dict[Tuple[str, int], float] = {}

        filing_accept_ns: List[int] = []
        filing_snapshots: List[Dict[str, Any]] = []

        grp_col = grp["_group"].tolist()
        bkt_col = grp["_bucket"].tolist()
        ps_col = grp["_ps_ord"].tolist()
        pe_col = grp["_pe_ord"].tolist()
        val_col = grp["value"].tolist()
        prio_col = grp["_tag_prio"].tolist()

        prev_filing_ns: Optional[int] = None
        for idx_f, (acc_num, acc_ns, form, fd) in enumerate(filing_order):
            row_idxs = row_groups[acc_num]
            revised_ni_abs = 0.0
            revised_rev_abs = 0.0

            for ri in row_idxs:
                g = grp_col[ri]
                b = bkt_col[ri]
                ps_o = int(ps_col[ri])
                pe_o = int(pe_col[ri])
                v = float(val_col[ri])
                pr = int(prio_col[ri])

                if b == "STOCK":
                    gd = stock_state.setdefault(g, {})
                    k_fs = (g, pe_o)
                    if k_fs not in first_stock_val:
                        first_stock_val[k_fs] = v
                    prev_entry = gd.get(pe_o)
                    # Replace if strictly newer filing OR same filing with better tag priority
                    if prev_entry is None or acc_ns > prev_entry[2] or (acc_ns == prev_entry[2] and pr <= prev_entry[3]):
                        gd[pe_o] = (v, acc_num, acc_ns, pr, first_stock_val[k_fs])
                else:
                    gd = flow_state.setdefault(g, {})
                    k_ff = (g, b, pe_o)
                    if k_ff not in first_flow_val:
                        first_flow_val[k_ff] = v
                    prev_entry = gd.get((b, pe_o))
                    if prev_entry is None or acc_ns > prev_entry[4] or (acc_ns == prev_entry[4] and pr <= prev_entry[5]):
                        # Record prior-period revision magnitude if this later filing updates an earlier period
                        if prev_entry is not None and acc_ns > prev_entry[4]:
                            fv = first_flow_val[k_ff]
                            if g == "net_income":
                                revised_ni_abs = max(revised_ni_abs, abs(v - fv))
                            elif g == "revenue":
                                revised_rev_abs = max(revised_rev_abs, abs(v - fv))
                        gd[(b, pe_o)] = (ps_o, int(pe_o - ps_o), v, acc_num, acc_ns, pr, first_flow_val[k_ff])

            days_between = np.nan
            if prev_filing_ns is not None:
                days_between = float((acc_ns - prev_filing_ns) / 86400e9)
            prev_filing_ns = acc_ns

            snap = self._compute_features_from_state(
                cid=cid,
                stock_state=stock_state,
                flow_state=flow_state,
                latest_acc_num=acc_num,
                latest_acc_ns=acc_ns,
                latest_form=form,
                latest_filed_date=fd,
                days_between_filings=days_between,
                revised_ni_abs=revised_ni_abs,
                revised_rev_abs=revised_rev_abs,
            )
            filing_accept_ns.append(acc_ns)
            filing_snapshots.append(snap)

        return {
            "grp_df": grp if has_any_midnight else None,
            "has_any_midnight": has_any_midnight,
            "filing_order": filing_order,
            "filing_accept_ns": np.array(filing_accept_ns, dtype=np.int64),
            "filing_snapshots": filing_snapshots,
        }

    def _compute_features_from_state(
        self,
        cid: str,
        stock_state: Dict[str, Dict[int, Tuple[float, str, int, int, float]]],
        flow_state: Dict[str, Dict[Tuple[str, int], Tuple[int, int, float, str, int, int, float]]],
        latest_acc_num: str,
        latest_acc_ns: int,
        latest_form: str,
        latest_filed_date: str,
        days_between_filings: float,
        revised_ni_abs: float,
        revised_rev_abs: float,
    ) -> Dict[str, Any]:
        concepts_ever = self.company_concepts_ever.get(cid, set())
        miss_reasons: Dict[str, str] = {}

        # Helper to get latest stock & YoY prior stock aligned by period_end
        def _stock_series(group: str) -> List[Tuple[int, float]]:
            d = stock_state.get(group)
            if not d:
                return []
            return sorted((pe, tup[0]) for pe, tup in d.items())

        def _latest_and_yoy_stock(group: str) -> Tuple[Optional[Tuple[int, float]], Optional[Tuple[int, float]]]:
            pts = _stock_series(group)
            if not pts:
                return None, None
            curr_pe, curr_val = pts[-1]
            yoy_pt = None
            best_diff = 10**9
            for pe, val in pts[:-1]:
                delta = curr_pe - pe
                if 330 <= delta <= 400 and abs(delta - 365) < best_diff:
                    best_diff = abs(delta - 365)
                    yoy_pt = (pe, val)
            return (curr_pe, curr_val), yoy_pt

        # Reconstruct standalone 3M quarters per flow concept
        def _build_3m_map(group: str) -> Dict[int, StandaloneQuarter]:
            raw = flow_state.get(group, {})
            if not raw:
                return {}
            trimmed = {k: (v[0], v[1], v[2], v[3], v[4]) for k, v in raw.items()}
            return reconstruct_standalone_quarters(trimmed)

        rev_3m = _build_3m_map("revenue")
        gp_raw_3m = _build_3m_map("gross_profit")
        cor_3m = _build_3m_map("cost_of_revenue")
        op_3m = _build_3m_map("operating_income")
        ni_3m = _build_3m_map("net_income")
        ocf_3m = _build_3m_map("operating_cash_flow")
        capex_3m = _build_3m_map("capex")

        # Derive standalone Gross Profit = Revenue - CostOfRevenue where direct GP absent
        gp_3m: Dict[int, StandaloneQuarter] = dict(gp_raw_3m)
        for pe_r, rq in rev_3m.items():
            if pe_r not in gp_3m and pe_r in cor_3m:
                cq = cor_3m[pe_r]
                gp_3m[pe_r] = StandaloneQuarter(
                    period_start_ord=rq.period_start_ord,
                    period_end_ord=pe_r,
                    dur_days=rq.dur_days,
                    value=float(rq.value - cq.value),
                    method="derived_rev_minus_cor",
                    accession_number=rq.accession_number,
                    acceptance_ns=max(rq.acceptance_ns, cq.acceptance_ns),
                )

        # Derive standalone FCF = OCF - CapEx ONLY where both standalone OCF & CapEx exist for same pe
        fcf_3m: Dict[int, StandaloneQuarter] = {}
        for pe_o, oq in ocf_3m.items():
            if pe_o in capex_3m:
                xq = capex_3m[pe_o]
                fcf_3m[pe_o] = StandaloneQuarter(
                    period_start_ord=oq.period_start_ord,
                    period_end_ord=pe_o,
                    dur_days=oq.dur_days,
                    value=float(oq.value - xq.value),
                    method=f"fcf_({oq.method})",
                    accession_number=oq.accession_number,
                    acceptance_ns=max(oq.acceptance_ns, xq.acceptance_ns),
                )

        def _get_aligned_quarters(qmap: Dict[int, StandaloneQuarter]) -> Tuple[Optional[StandaloneQuarter], Optional[StandaloneQuarter], Optional[StandaloneQuarter]]:
            """Returns (Q_t, Q_{t-1} (60..125d prior), Q_{t-4} (330..400d prior))."""
            if not qmap:
                return None, None, None
            pes = sorted(qmap.keys())
            q_t = qmap[pes[-1]]
            pe_t = q_t.period_end_ord

            q_prev = None
            best_qoq = 10**9
            q_yoy = None
            best_yoy = 10**9
            for pe in pes[:-1]:
                gap = pe_t - pe
                if 60 <= gap <= 125 and abs(gap - 91) < best_qoq:
                    best_qoq = abs(gap - 91)
                    q_prev = qmap[pe]
                if 330 <= gap <= 400 and abs(gap - 365) < best_yoy:
                    best_yoy = abs(gap - 365)
                    q_yoy = qmap[pe]
            return q_t, q_prev, q_yoy

        def _get_quarter_yoy_chain(qmap: Dict[int, StandaloneQuarter]) -> Tuple[Optional[StandaloneQuarter], Optional[StandaloneQuarter], Optional[StandaloneQuarter], Optional[StandaloneQuarter]]:
            """Returns (Q_t, Q_{t-1}, Q_{t-4}, Q_{t-5}) for YoY growth acceleration."""
            q_t, q_t1, q_t4 = _get_aligned_quarters(qmap)
            q_t5 = None
            if q_t1 is not None:
                best_y5 = 10**9
                for pe, q in qmap.items():
                    gap = q_t1.period_end_ord - pe
                    if 330 <= gap <= 400 and abs(gap - 365) < best_y5:
                        best_y5 = abs(gap - 365)
                        q_t5 = q
            return q_t, q_t1, q_t4, q_t5

        def _classify_miss(group_deps: Tuple[str, ...], has_curr: bool, has_prior: bool, raw_status: str) -> str:
            if raw_status == "valid":
                return "valid"
            for gd in group_deps:
                if gd not in concepts_ever and gd != "gross_profit":
                    return "not_applicable"
            if "gross_profit" in group_deps and "gross_profit" not in concepts_ever and "cost_of_revenue" not in concepts_ever:
                return "not_applicable"
            if raw_status == "invalid_denominator":
                return "invalid_or_unreconstructable"
            if has_curr and not has_prior:
                return "not_yet_reported"
            if not has_curr and len(flow_state.get(group_deps[0], {})) == 0 and len(stock_state.get(group_deps[0], {})) == 0:
                return "not_yet_reported"
            return "genuinely_unavailable"

        # Latest stocks + Assets series indexed by period_end
        assets_pts = dict(_stock_series("total_assets"))
        eq_pts = dict(_stock_series("stockholders_equity"))
        ca_pts = dict(_stock_series("current_assets"))
        cl_pts = dict(_stock_series("current_liabilities"))
        liab_pts = dict(_stock_series("total_liabilities"))
        ltd_pts = dict(_stock_series("long_term_debt"))
        cash_pts = dict(_stock_series("cash_and_equivalents"))

        # Infer liabilities = Assets - Equity strictly when liabilities absent
        for pe_a, a_val in assets_pts.items():
            if pe_a not in liab_pts and pe_a in eq_pts:
                liab_pts[pe_a] = a_val - eq_pts[pe_a]

        def _nearest_stock_at_pe(sdict: Dict[int, float], target_pe: int) -> Optional[float]:
            if target_pe in sdict:
                return sdict[target_pe]
            # tolerate minor 1-3 day end alignment between flow and instant period_end
            for off in (-1, 1, -2, 2, -3, 3):
                if (target_pe + off) in sdict:
                    return sdict[target_pe + off]
            return None

        assets_curr_pt, assets_yoy_pt = _latest_and_yoy_stock("total_assets")
        latest_assets = assets_curr_pt[1] if assets_curr_pt is not None else np.nan

        # 1. Revenue & Gross Profit QoQ/YoY
        rev_t, rev_t1, rev_t4, rev_t5 = _get_quarter_yoy_chain(rev_3m)
        if rev_t is not None and rev_t1 is not None:
            fin_rev_growth_qoq, st = safe_growth_rate(rev_t.value, rev_t1.value, MIN_SCALE_USD, -1.0, 2.0)
        else:
            fin_rev_growth_qoq, st = np.nan, "missing_value"
        miss_reasons["fin_rev_growth_qoq"] = _classify_miss(("revenue",), rev_t is not None, rev_t1 is not None, st)

        if rev_t is not None and rev_t4 is not None:
            fin_rev_growth_yoy, st = safe_growth_rate(rev_t.value, rev_t4.value, MIN_SCALE_USD, -1.0, 3.0)
        else:
            fin_rev_growth_yoy, st = np.nan, "missing_value"
        miss_reasons["fin_rev_growth_yoy"] = _classify_miss(("revenue",), rev_t is not None, rev_t4 is not None, st)

        # Prior quarter YoY growth for revenue acceleration
        fin_rev_accel_qoq_diff = np.nan
        if rev_t1 is not None and rev_t5 is not None and not np.isnan(fin_rev_growth_yoy):
            prev_yoy_g, st_py = safe_growth_rate(rev_t1.value, rev_t5.value, MIN_SCALE_USD, -1.0, 3.0)
            if not np.isnan(prev_yoy_g):
                fin_rev_accel_qoq_diff = float(np.clip(fin_rev_growth_yoy - prev_yoy_g, -2.0, 2.0))
        miss_reasons["fin_rev_accel_qoq_diff"] = _classify_miss(("revenue",), rev_t is not None, rev_t5 is not None, "valid" if not np.isnan(fin_rev_accel_qoq_diff) else "missing_value")

        gp_t, gp_t1, gp_t4 = _get_aligned_quarters(gp_3m)
        if gp_t is not None and gp_t1 is not None:
            fin_gp_change_qoq, st = safe_growth_rate(gp_t.value, gp_t1.value, MIN_SCALE_USD, -1.0, 2.0)
        else:
            fin_gp_change_qoq, st = np.nan, "missing_value"
        miss_reasons["fin_gp_change_qoq"] = _classify_miss(("gross_profit", "revenue"), gp_t is not None, gp_t1 is not None, st)

        if gp_t is not None and gp_t4 is not None:
            fin_gp_change_yoy, st = safe_growth_rate(gp_t.value, gp_t4.value, MIN_SCALE_USD, -1.0, 3.0)
        else:
            fin_gp_change_yoy, st = np.nan, "missing_value"
        miss_reasons["fin_gp_change_yoy"] = _classify_miss(("gross_profit", "revenue"), gp_t is not None, gp_t4 is not None, st)

        # 2. Profitability Margin & Return Changes (YoY aligned standalone quarters)
        op_t, _, op_t4 = _get_aligned_quarters(op_3m)
        fin_op_margin_chg_yoy = np.nan
        if op_t is not None and rev_t is not None and op_t.period_end_ord == rev_t.period_end_ord:
            rev_yoy_q = rev_3m.get(op_t4.period_end_ord) if op_t4 is not None else None
            if op_t4 is not None and rev_yoy_q is not None:
                m_c, s_c = safe_ratio_pos_denom(op_t.value, rev_t.value, MIN_SCALE_USD, -1.0, 1.0)
                m_p, s_p = safe_ratio_pos_denom(op_t4.value, rev_yoy_q.value, MIN_SCALE_USD, -1.0, 1.0)
                if not np.isnan(m_c) and not np.isnan(m_p):
                    fin_op_margin_chg_yoy = float(np.clip(m_c - m_p, -1.0, 1.0))
        miss_reasons["fin_op_margin_chg_yoy"] = _classify_miss(("operating_income", "revenue"), op_t is not None, op_t4 is not None, "valid" if not np.isnan(fin_op_margin_chg_yoy) else "missing_value")

        ni_t, ni_t1, ni_t4 = _get_aligned_quarters(ni_3m)
        fin_net_margin_chg_yoy = np.nan
        if ni_t is not None and rev_t is not None and ni_t.period_end_ord == rev_t.period_end_ord and ni_t4 is not None:
            rev_yoy_q = rev_3m.get(ni_t4.period_end_ord)
            if rev_yoy_q is not None:
                m_c, _ = safe_ratio_pos_denom(ni_t.value, rev_t.value, MIN_SCALE_USD, -2.0, 2.0)
                m_p, _ = safe_ratio_pos_denom(ni_t4.value, rev_yoy_q.value, MIN_SCALE_USD, -2.0, 2.0)
                if not np.isnan(m_c) and not np.isnan(m_p):
                    fin_net_margin_chg_yoy = float(np.clip(m_c - m_p, -1.0, 1.0))
        miss_reasons["fin_net_margin_chg_yoy"] = _classify_miss(("net_income", "revenue"), ni_t is not None, ni_t4 is not None, "valid" if not np.isnan(fin_net_margin_chg_yoy) else "missing_value")

        fin_roa_chg_yoy = np.nan
        fin_roe_chg_yoy = np.nan
        if ni_t is not None and ni_t4 is not None:
            a_t = _nearest_stock_at_pe(assets_pts, ni_t.period_end_ord)
            a_4 = _nearest_stock_at_pe(assets_pts, ni_t4.period_end_ord)
            if a_t is not None and a_4 is not None and ni_t.dur_days > 0 and ni_t4.dur_days > 0:
                roa_t, _ = safe_ratio_pos_denom(ni_t.value * (365.25 / ni_t.dur_days), a_t, MIN_ASSETS_USD, -1.0, 1.0)
                roa_4, _ = safe_ratio_pos_denom(ni_t4.value * (365.25 / ni_t4.dur_days), a_4, MIN_ASSETS_USD, -1.0, 1.0)
                if not np.isnan(roa_t) and not np.isnan(roa_4):
                    fin_roa_chg_yoy = float(np.clip(roa_t - roa_4, -1.0, 1.0))

            e_t = _nearest_stock_at_pe(eq_pts, ni_t.period_end_ord)
            e_4 = _nearest_stock_at_pe(eq_pts, ni_t4.period_end_ord)
            if e_t is not None and e_4 is not None and ni_t.dur_days > 0 and ni_t4.dur_days > 0:
                roe_t, _ = safe_ratio_pos_denom(ni_t.value * (365.25 / ni_t.dur_days), e_t, MIN_SCALE_USD, -2.0, 2.0)
                roe_4, _ = safe_ratio_pos_denom(ni_t4.value * (365.25 / ni_t4.dur_days), e_4, MIN_SCALE_USD, -2.0, 2.0)
                if not np.isnan(roe_t) and not np.isnan(roe_4):
                    fin_roe_chg_yoy = float(np.clip(roe_t - roe_4, -2.0, 2.0))
        miss_reasons["fin_roa_chg_yoy"] = _classify_miss(("net_income", "total_assets"), ni_t is not None, ni_t4 is not None, "valid" if not np.isnan(fin_roa_chg_yoy) else "missing_value")
        miss_reasons["fin_roe_chg_yoy"] = _classify_miss(("net_income", "stockholders_equity"), ni_t is not None, ni_t4 is not None, "valid" if not np.isnan(fin_roe_chg_yoy) else "invalid_denominator")

        # 3. Cash Flow QoQ / YoY (asset-scaled)
        ocf_t, ocf_t1, ocf_t4 = _get_aligned_quarters(ocf_3m)
        if ocf_t is not None and ocf_t1 is not None:
            fin_ocf_chg_qoq_assets, st = safe_asset_scaled_diff(ocf_t.value, ocf_t1.value, latest_assets)
        else:
            fin_ocf_chg_qoq_assets, st = np.nan, "missing_value"
        miss_reasons["fin_ocf_chg_qoq_assets"] = _classify_miss(("operating_cash_flow", "total_assets"), ocf_t is not None, ocf_t1 is not None, st)

        if ocf_t is not None and ocf_t4 is not None:
            fin_ocf_chg_yoy_assets, st = safe_asset_scaled_diff(ocf_t.value, ocf_t4.value, latest_assets)
        else:
            fin_ocf_chg_yoy_assets, st = np.nan, "missing_value"
        miss_reasons["fin_ocf_chg_yoy_assets"] = _classify_miss(("operating_cash_flow", "total_assets"), ocf_t is not None, ocf_t4 is not None, st)

        fcf_t, fcf_t1, fcf_t4 = _get_aligned_quarters(fcf_3m)
        if fcf_t is not None and fcf_t1 is not None:
            fin_fcf_chg_qoq_assets, st = safe_asset_scaled_diff(fcf_t.value, fcf_t1.value, latest_assets)
        else:
            fin_fcf_chg_qoq_assets, st = np.nan, "missing_value"
        miss_reasons["fin_fcf_chg_qoq_assets"] = _classify_miss(("operating_cash_flow", "capex"), fcf_t is not None, fcf_t1 is not None, st)

        if fcf_t is not None and fcf_t4 is not None:
            fin_fcf_chg_yoy_assets, st = safe_asset_scaled_diff(fcf_t.value, fcf_t4.value, latest_assets)
        else:
            fin_fcf_chg_yoy_assets, st = np.nan, "missing_value"
        miss_reasons["fin_fcf_chg_yoy_assets"] = _classify_miss(("operating_cash_flow", "capex"), fcf_t is not None, fcf_t4 is not None, st)

        # 4. Balance Sheet & Leverage Changes (YoY aligned period_end instants)
        ca_c, ca_y = _latest_and_yoy_stock("current_assets")
        cl_c, cl_y = _latest_and_yoy_stock("current_liabilities")
        fin_curr_ratio_chg_yoy = np.nan
        if ca_c is not None and ca_y is not None:
            cl_cv = _nearest_stock_at_pe(cl_pts, ca_c[0])
            cl_yv = _nearest_stock_at_pe(cl_pts, ca_y[0])
            cr_c, _ = safe_ratio_pos_denom(ca_c[1], cl_cv, MIN_SCALE_USD, 0.0, 10.0)
            cr_y, _ = safe_ratio_pos_denom(ca_y[1], cl_yv, MIN_SCALE_USD, 0.0, 10.0)
            if not np.isnan(cr_c) and not np.isnan(cr_y):
                fin_curr_ratio_chg_yoy = float(np.clip(cr_c - cr_y, -5.0, 5.0))
        miss_reasons["fin_curr_ratio_chg_yoy"] = _classify_miss(("current_assets", "current_liabilities"), ca_c is not None, ca_y is not None, "valid" if not np.isnan(fin_curr_ratio_chg_yoy) else "missing_value")

        ltd_c, ltd_y = _latest_and_yoy_stock("long_term_debt")
        fin_debt_to_eq_chg_yoy = np.nan
        if ltd_c is not None and ltd_y is not None:
            eq_cv = _nearest_stock_at_pe(eq_pts, ltd_c[0])
            eq_yv = _nearest_stock_at_pe(eq_pts, ltd_y[0])
            de_c, _ = safe_ratio_pos_denom(ltd_c[1], eq_cv, MIN_SCALE_USD, 0.0, 10.0)
            de_y, _ = safe_ratio_pos_denom(ltd_y[1], eq_yv, MIN_SCALE_USD, 0.0, 10.0)
            if not np.isnan(de_c) and not np.isnan(de_y):
                fin_debt_to_eq_chg_yoy = float(np.clip(de_c - de_y, -5.0, 5.0))
        miss_reasons["fin_debt_to_eq_chg_yoy"] = _classify_miss(("long_term_debt", "stockholders_equity"), ltd_c is not None, ltd_y is not None, "valid" if not np.isnan(fin_debt_to_eq_chg_yoy) else "invalid_denominator")

        fin_liab_to_assets_chg_yoy = np.nan
        if assets_curr_pt is not None and assets_yoy_pt is not None:
            l_cv = _nearest_stock_at_pe(liab_pts, assets_curr_pt[0])
            l_yv = _nearest_stock_at_pe(liab_pts, assets_yoy_pt[0])
            la_c, _ = safe_ratio_pos_denom(l_cv, assets_curr_pt[1], MIN_ASSETS_USD, 0.0, 5.0)
            la_y, _ = safe_ratio_pos_denom(l_yv, assets_yoy_pt[1], MIN_ASSETS_USD, 0.0, 5.0)
            if not np.isnan(la_c) and not np.isnan(la_y):
                fin_liab_to_assets_chg_yoy = float(np.clip(la_c - la_y, -1.0, 1.0))
        miss_reasons["fin_liab_to_assets_chg_yoy"] = _classify_miss(("total_assets",), assets_curr_pt is not None, assets_yoy_pt is not None, "valid" if not np.isnan(fin_liab_to_assets_chg_yoy) else "missing_value")

        cash_c, cash_y = _latest_and_yoy_stock("cash_and_equivalents")
        fin_cash_to_assets_chg_yoy = np.nan
        if cash_c is not None and cash_y is not None:
            ac_v = _nearest_stock_at_pe(assets_pts, cash_c[0])
            ay_v = _nearest_stock_at_pe(assets_pts, cash_y[0])
            ca1, _ = safe_ratio_pos_denom(cash_c[1], ac_v, MIN_ASSETS_USD, 0.0, 1.0)
            ca0, _ = safe_ratio_pos_denom(cash_y[1], ay_v, MIN_ASSETS_USD, 0.0, 1.0)
            if not np.isnan(ca1) and not np.isnan(ca0):
                fin_cash_to_assets_chg_yoy = float(np.clip(ca1 - ca0, -1.0, 1.0))
        miss_reasons["fin_cash_to_assets_chg_yoy"] = _classify_miss(("cash_and_equivalents", "total_assets"), cash_c is not None, cash_y is not None, "valid" if not np.isnan(fin_cash_to_assets_chg_yoy) else "missing_value")

        # 5. Earnings Quality & Divergences (same-quarter NI vs OCF & FCF)
        fin_ni_ocf_divergence = np.nan
        fin_accruals_chg_yoy = np.nan
        if ocf_t is not None and ocf_t.period_end_ord in ni_3m:
            ni_matched_t = ni_3m[ocf_t.period_end_ord]
            a_o = _nearest_stock_at_pe(assets_pts, ocf_t.period_end_ord)
            if a_o is not None and a_o > MIN_ASSETS_USD:
                fin_ni_ocf_divergence = float(np.clip((ni_matched_t.value - ocf_t.value) / a_o, -0.5, 0.5))
                if ocf_t4 is not None and ocf_t4.period_end_ord in ni_3m:
                    ni_matched_4 = ni_3m[ocf_t4.period_end_ord]
                    a_o4 = _nearest_stock_at_pe(assets_pts, ocf_t4.period_end_ord)
                    if a_o4 is not None and a_o4 > MIN_ASSETS_USD and ocf_t.dur_days > 0 and ocf_t4.dur_days > 0:
                        acc_c = ((ni_matched_t.value - ocf_t.value) * (365.25 / ocf_t.dur_days)) / a_o
                        acc_4 = ((ni_matched_4.value - ocf_t4.value) * (365.25 / ocf_t4.dur_days)) / a_o4
                        fin_accruals_chg_yoy = float(np.clip(acc_c - acc_4, -1.0, 1.0))

        fin_fcf_ni_divergence = np.nan
        if fcf_t is not None and fcf_t.period_end_ord in ni_3m:
            ni_matched_f = ni_3m[fcf_t.period_end_ord]
            a_f = _nearest_stock_at_pe(assets_pts, fcf_t.period_end_ord)
            if a_f is not None and a_f > MIN_ASSETS_USD:
                fin_fcf_ni_divergence = float(np.clip((fcf_t.value - ni_matched_f.value) / a_f, -0.5, 0.5))

        # 6. Family B — Deterioration & Improvement Indicators (strict zero-threshold economic sign)
        det_rev_decel = float(fin_rev_accel_qoq_diff < 0.0) if not np.isnan(fin_rev_accel_qoq_diff) else np.nan
        det_op_margin = float(fin_op_margin_chg_yoy < 0.0) if not np.isnan(fin_op_margin_chg_yoy) else np.nan
        det_ocf = float(fin_ocf_chg_yoy_assets < 0.0) if not np.isnan(fin_ocf_chg_yoy_assets) else np.nan
        det_fcf = (
            float((fcf_t.value < 0.0) or (fin_fcf_chg_yoy_assets < 0.0))
            if (fcf_t is not None and not np.isnan(fin_fcf_chg_yoy_assets))
            else np.nan
        )
        det_lev = (
            float(fin_liab_to_assets_chg_yoy > 0.0)
            if not np.isnan(fin_liab_to_assets_chg_yoy)
            else (float(fin_debt_to_eq_chg_yoy > 0.0) if not np.isnan(fin_debt_to_eq_chg_yoy) else np.nan)
        )
        det_liq = float(fin_curr_ratio_chg_yoy < 0.0) if not np.isnan(fin_curr_ratio_chg_yoy) else np.nan
        det_earn_no_ocf = (
            float((ni_t.value > ni_t4.value) and (ocf_t.value <= ocf_t4.value))
            if (ni_t is not None and ni_t4 is not None and ocf_t is not None and ocf_t4 is not None)
            else np.nan
        )
        det_flags = [det_rev_decel, det_op_margin, det_ocf, det_fcf, det_lev, det_liq, det_earn_no_ocf]
        valid_det = [f for f in det_flags if not np.isnan(f)]
        fin_deterioration_score = float(np.mean(valid_det)) if len(valid_det) >= 4 else np.nan

        # 7. Family C — Filing-Event Static Attributes
        is_10k = float(latest_form in ("10-K", "10-K/A"))
        is_amended = float(latest_form in ("10-K/A", "10-Q/A"))
        rev_ratio = (
            float(np.clip((revised_ni_abs + revised_rev_abs) / latest_assets, 0.0, 0.5))
            if (latest_assets is not None and not np.isnan(latest_assets) and latest_assets > MIN_ASSETS_USD)
            else 0.0
        )

        # Provenance summary for verification and inspection
        prov_summary = {
            "latest_accession": latest_acc_num,
            "latest_form": latest_form,
            "latest_filed_date": latest_filed_date,
            "rev_recon_method": rev_t.method if rev_t is not None else None,
            "ocf_recon_method": ocf_t.method if ocf_t is not None else None,
            "rev_pe_curr": rev_t.period_end_ord if rev_t is not None else None,
            "rev_pe_qoq": rev_t1.period_end_ord if rev_t1 is not None else None,
            "rev_pe_yoy": rev_t4.period_end_ord if rev_t4 is not None else None,
        }

        return {
            "_latest_acc_ns": int(latest_acc_ns),
            "_miss_reasons": miss_reasons,
            "_provenance": prov_summary,
            # Family A (19)
            "fin_rev_growth_qoq": fin_rev_growth_qoq,
            "fin_rev_growth_yoy": fin_rev_growth_yoy,
            "fin_gp_change_qoq": fin_gp_change_qoq,
            "fin_gp_change_yoy": fin_gp_change_yoy,
            "fin_op_margin_chg_yoy": fin_op_margin_chg_yoy,
            "fin_net_margin_chg_yoy": fin_net_margin_chg_yoy,
            "fin_roa_chg_yoy": fin_roa_chg_yoy,
            "fin_roe_chg_yoy": fin_roe_chg_yoy,
            "fin_ocf_chg_qoq_assets": fin_ocf_chg_qoq_assets,
            "fin_ocf_chg_yoy_assets": fin_ocf_chg_yoy_assets,
            "fin_fcf_chg_qoq_assets": fin_fcf_chg_qoq_assets,
            "fin_fcf_chg_yoy_assets": fin_fcf_chg_yoy_assets,
            "fin_curr_ratio_chg_yoy": fin_curr_ratio_chg_yoy,
            "fin_debt_to_eq_chg_yoy": fin_debt_to_eq_chg_yoy,
            "fin_liab_to_assets_chg_yoy": fin_liab_to_assets_chg_yoy,
            "fin_cash_to_assets_chg_yoy": fin_cash_to_assets_chg_yoy,
            "fin_ni_ocf_divergence": fin_ni_ocf_divergence,
            "fin_accruals_chg_yoy": fin_accruals_chg_yoy,
            "fin_fcf_ni_divergence": fin_fcf_ni_divergence,
            # Family B (9)
            "fin_rev_accel_qoq_diff": fin_rev_accel_qoq_diff,
            "fin_det_rev_decel": det_rev_decel,
            "fin_det_op_margin_contraction": det_op_margin,
            "fin_det_ocf_deteriorating": det_ocf,
            "fin_det_fcf_neg_or_declining": det_fcf,
            "fin_det_increasing_leverage": det_lev,
            "fin_det_liquidity_deteriorating": det_liq,
            "fin_det_earnings_without_ocf": det_earn_no_ocf,
            "fin_deterioration_score": fin_deterioration_score,
            # Family C static (dynamic age added per session)
            "fin_evt_is_10k": is_10k,
            "fin_evt_is_amended": is_amended,
            "fin_evt_days_between_filings": days_between_filings,
            "fin_evt_metric_revision_ratio": rev_ratio,
        }

    def _empty_record(self, cid: str, trading_date: str) -> Dict[str, Any]:
        rec: Dict[str, Any] = {"company_id": cid, "trading_date": trading_date}
        for col in ENGINEERED_ALL_FEATURES:
            rec[col] = np.nan
        rec["_provenance"] = None
        return rec

    def extract_for_panel(
        self,
        df_panel: pd.DataFrame,
        include_provenance: bool = False,
    ) -> Tuple[pd.DataFrame, Dict[str, Any]]:
        """
        Extracts point-in-time Family A, B, and C features matching every
        (company_id, trading_date) row of df_panel, plus an aggregate
        missingness-classification & provenance summary dictionary.
        """
        unique_dates = sorted(df_panel["trading_date"].astype(str).unique().tolist())
        date_to_close_ns = {
            d: int(get_market_close_utc(d, close_time_str="16:00:00").value)
            for d in unique_dates
        }

        records: List[Dict[str, Any]] = []
        miss_counts: Dict[str, Dict[str, int]] = {}
        recon_method_counts: Dict[str, Dict[str, int]] = {"revenue": {}, "ocf": {}}
        alt_midnight_cache: Dict[Tuple[str, Tuple[str, ...]], Dict[str, Any]] = {}

        for cid, c_sub in df_panel.groupby("company_id", sort=False):
            c_dates = c_sub["trading_date"].astype(str).tolist()
            state = self._company_states.get(cid)
            if state is None or len(state["filing_accept_ns"]) == 0:
                for d in c_dates:
                    records.append(self._empty_record(cid, d))
                continue

            acc_ns_arr = state["filing_accept_ns"]
            snaps = state["filing_snapshots"]
            has_mid = state["has_any_midnight"]
            f_order = state["filing_order"]

            for d in c_dates:
                cutoff_ns = date_to_close_ns[d]
                idx = int(np.searchsorted(acc_ns_arr, cutoff_ns, side="right"))
                if idx == 0:
                    records.append(self._empty_record(cid, d))
                    continue

                if has_mid:
                    # Quarantine any ambiguous 00:00:00Z filing whose filed_date >= d
                    bad_accs = tuple(
                        f_order[k][0]
                        for k in range(idx)
                        if (pd.Timestamp(f_order[k][1], unit="ns", tz="UTC").hour == 0
                            and pd.Timestamp(f_order[k][1], unit="ns", tz="UTC").minute == 0
                            and pd.Timestamp(f_order[k][1], unit="ns", tz="UTC").second == 0
                            and f_order[k][3] >= d)
                    )
                    if bad_accs:
                        cache_k = (cid, bad_accs)
                        if cache_k not in alt_midnight_cache:
                            sub_grp = state["grp_df"]
                            sub_grp = sub_grp[(sub_grp["_acc_ns"] <= cutoff_ns) & (~sub_grp["accession_number"].isin(bad_accs))]
                            if sub_grp.empty:
                                alt_midnight_cache[cache_k] = None
                            else:
                                alt_state = self._build_company_timeline(cid, sub_grp)
                                alt_midnight_cache[cache_k] = alt_state["filing_snapshots"][-1]
                        snap = alt_midnight_cache[cache_k]
                        if snap is None:
                            records.append(self._empty_record(cid, d))
                            continue
                    else:
                        snap = snaps[idx - 1]
                else:
                    snap = snaps[idx - 1]

                latest_acc_ns = snap["_latest_acc_ns"]
                age_days = float((cutoff_ns - latest_acc_ns) / 86400e9)
                out_rec: Dict[str, Any] = {
                    "company_id": cid,
                    "trading_date": d,
                }
                for col in FAMILY_A_QOQ_YOY_FEATURES + FAMILY_B_DETERIORATION_FEATURES:
                    out_rec[col] = snap[col]

                out_rec["fin_evt_age_days"] = round(age_days, 2)
                out_rec["fin_evt_is_10k"] = snap["fin_evt_is_10k"]
                out_rec["fin_evt_is_amended"] = snap["fin_evt_is_amended"]
                out_rec["fin_evt_filed_within_21d"] = float(age_days <= 21.0)
                out_rec["fin_evt_days_between_filings"] = snap["fin_evt_days_between_filings"]
                out_rec["fin_evt_metric_revision_ratio"] = snap["fin_evt_metric_revision_ratio"]
                if include_provenance:
                    out_rec["_provenance"] = snap["_provenance"]
                records.append(out_rec)

                # Tally missingness classification & reconstruction provenance
                for fk, reason in snap["_miss_reasons"].items():
                    md = miss_counts.setdefault(fk, {})
                    md[reason] = md.get(reason, 0) + 1
                prov = snap["_provenance"]
                if prov["rev_recon_method"]:
                    rm = prov["rev_recon_method"]
                    recon_method_counts["revenue"][rm] = recon_method_counts["revenue"].get(rm, 0) + 1
                if prov["ocf_recon_method"]:
                    om = prov["ocf_recon_method"]
                    recon_method_counts["ocf"][om] = recon_method_counts["ocf"].get(om, 0) + 1

        df_out = pd.DataFrame(records)
        # Preserve exact row alignment to input df_panel order via merge on (company_id, trading_date)
        ordered = df_panel[["company_id", "trading_date"]].merge(
            df_out, on=["company_id", "trading_date"], how="left", sort=False
        )
        audit = {
            "panel_rows": int(len(ordered)),
            "missingness_classification_counts": miss_counts,
            "reconstruction_method_panel_counts": recon_method_counts,
        }
        return ordered, audit
