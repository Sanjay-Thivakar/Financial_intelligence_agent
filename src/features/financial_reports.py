"""
Phase 8 / 8R.2 — Financial Reports Intelligence Feature Engine.

Extracts point-in-time fundamental accounting features, financial ratios,
cash flow quality metrics, and disclosure diagnostics from SEC EDGAR XBRL facts.

Invariants:
1. Zero lookahead: Only filings with acceptance_timestamp <= decision_timestamp_utc.
   Ambiguous midnight-UTC timestamps require filed_date < trading_date.
2. Market close alignment: Session T close (16:00 America/New_York -> UTC, DST-aware).
3. Restatement isolation: 10-K/A or 10-Q/A filed after decision cutoff are ignored;
   amendments filed before cutoff supersede prior reports for that period.
4. Flow-duration consistency: Income-statement and cash-flow items never mix
   discrete quarterly (3M), YTD (6M/9M), and annual (12M) durations within a ratio.
   Flow-to-stock ratios and diluted EPS are annualized via (365.25 / duration_days).
5. Debt vs. liabilities separation: fin_debt_to_assets and fin_debt_to_equity strictly
   use long-term debt tags; total liabilities are exposed separately via
   fin_liabilities_to_assets and fin_liabilities_to_equity.
6. Dynamic staleness diagnostics: Computes filing age per trading session from
   latest_accept_ts (never cached across dates) and flags age > max_staleness_days.
"""

from typing import Dict, List, Any, Optional, Tuple
import numpy as np
import pandas as pd

from src.data.sec.point_in_time import get_market_close_utc


# Duration classification bounds in calendar days for US-GAAP flow facts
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
    # Prefer total LongTermDebt over noncurrent-only when both exist for same period_end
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
    "diluted_eps": ["EarningsPerShareDiluted", "EarningsPerShareBasic"],
}


def classify_duration_bucket(dur_days: float) -> Optional[str]:
    """Maps a flow period length in days to a canonical reporting bucket (3M/6M/9M/12M)."""
    if dur_days is None or np.isnan(dur_days):
        return None
    for bucket, (lo, hi) in DURATION_BUCKETS.items():
        if lo <= dur_days <= hi:
            return bucket
    return None


class Phase8FinancialReportEngine:
    """Computes point-in-time financial report features from Phase 8 XBRL facts."""

    def __init__(self, df_facts: pd.DataFrame, max_staleness_days: int = 180):
        self.max_staleness_days = max_staleness_days
        self.df_facts = df_facts.copy()

        if "acceptance_timestamp" in self.df_facts.columns:
            self.df_facts["acceptance_timestamp"] = pd.to_datetime(
                self.df_facts["acceptance_timestamp"], utc=True
            )
        if "filed_date" in self.df_facts.columns:
            self.df_facts["filed_date"] = self.df_facts["filed_date"].astype(str).str[:10]
        else:
            self.df_facts["filed_date"] = ""

        # Precompute flow duration in days and canonical duration bucket
        if "period_start" in self.df_facts.columns and "period_end" in self.df_facts.columns:
            p_start = pd.to_datetime(self.df_facts["period_start"], errors="coerce")
            p_end = pd.to_datetime(self.df_facts["period_end"], errors="coerce")
            dur_days = (p_end - p_start).dt.days.astype(float)
        else:
            dur_days = pd.Series(np.nan, index=self.df_facts.index, dtype=float)

        self.df_facts["_dur_days"] = dur_days
        self.df_facts["_dur_bucket"] = [classify_duration_bucket(d) for d in dur_days]

        # Identify ambiguous midnight-UTC timestamps requiring date-only next-day quarantine
        if "acceptance_timestamp" in self.df_facts.columns and not self.df_facts.empty:
            acc = self.df_facts["acceptance_timestamp"]
            self.df_facts["_is_midnight_utc"] = (
                (acc.dt.hour == 0) & (acc.dt.minute == 0) & (acc.dt.second == 0)
            )
        else:
            self.df_facts["_is_midnight_utc"] = False

        # Index facts by company_id sorted chronologically by acceptance_timestamp
        self._company_facts: Dict[str, pd.DataFrame] = {
            cid: grp.sort_values(by=["acceptance_timestamp", "accession_number"]).reset_index(drop=True)
            for cid, grp in self.df_facts.groupby("company_id")
        }

    def extract_point_in_time_features_for_panel(
        self,
        df_panel: pd.DataFrame,
    ) -> pd.DataFrame:
        """
        Extracts point-in-time financial features for each observation in df_panel.
        Requires 'company_id', 'trading_date', 'close' in df_panel.
        """
        unique_dates = sorted(df_panel["trading_date"].unique().tolist())
        date_to_close_utc = {
            d: get_market_close_utc(d, close_time_str="16:00:00")
            for d in unique_dates
        }

        unique_cids = df_panel["company_id"].unique().tolist()
        records = []

        for cid in unique_cids:
            c_sub = df_panel[df_panel["company_id"] == cid]
            c_dates = c_sub["trading_date"].tolist()
            c_closes = c_sub["close"].tolist()
            comp_facts = self._company_facts.get(cid)

            if comp_facts is None or comp_facts.empty:
                for d, _ in zip(c_dates, c_closes):
                    records.append(self._empty_feature_record(cid, d))
                continue

            accept_times = comp_facts["acceptance_timestamp"].tolist()
            has_any_midnight = bool(comp_facts["_is_midnight_utc"].any())
            filed_dates_arr = comp_facts["filed_date"].tolist() if has_any_midnight else None
            midnight_arr = comp_facts["_is_midnight_utc"].tolist() if has_any_midnight else None
            f_cache: Dict[Any, Dict[str, Any]] = {}

            for d, cl in zip(c_dates, c_closes):
                cutoff_utc = date_to_close_utc[d]
                idx = int(np.searchsorted(accept_times, cutoff_utc, side="right"))
                if idx == 0:
                    records.append(self._empty_feature_record(cid, d))
                    continue

                # If ambiguous midnight-UTC records exist in slice, quarantine same-day ones
                d_str = str(d)[:10]
                if has_any_midnight:
                    excluded_positions = tuple(
                        i for i in range(idx)
                        if midnight_arr[i] and filed_dates_arr[i] >= d_str
                    )
                    cache_key: Any = (idx, excluded_positions)
                    if len(excluded_positions) == idx:
                        records.append(self._empty_feature_record(cid, d))
                        continue
                else:
                    excluded_positions = ()
                    cache_key = idx

                if cache_key not in f_cache:
                    avail_df = comp_facts.iloc[:idx]
                    if excluded_positions:
                        keep_mask = np.ones(idx, dtype=bool)
                        keep_mask[list(excluded_positions)] = False
                        avail_df = avail_df.iloc[keep_mask]
                    f_cache[cache_key] = self._compute_snapshot_features(cid, avail_df)

                snap = dict(f_cache[cache_key])
                snap["company_id"] = cid
                snap["trading_date"] = d

                # Dynamically compute filing age per trading session (never cached across dates)
                latest_accept_ts = snap.pop("_latest_accept_ts", None)
                if latest_accept_ts is not None and pd.notna(latest_accept_ts):
                    age_days = float((cutoff_utc - latest_accept_ts).total_seconds() / 86400.0)
                    snap["fin_filing_age_days"] = round(age_days, 1)
                    snap["fin_is_stale_180"] = bool(age_days > self.max_staleness_days)
                else:
                    snap["fin_filing_age_days"] = np.nan
                    snap["fin_is_stale_180"] = True

                # Annualized diluted EPS / current session close price
                ann_eps = snap.get("diluted_eps", np.nan)
                if not np.isnan(ann_eps) and cl is not None and not np.isnan(cl) and cl > 0:
                    snap["fin_earnings_yield"] = float(np.clip(ann_eps / cl, -0.5, 0.5))
                else:
                    snap["fin_earnings_yield"] = np.nan

                records.append(snap)

        return pd.DataFrame(records)

    def _empty_feature_record(self, cid: str, trading_date: str) -> Dict[str, Any]:
        return {
            "company_id": cid,
            "trading_date": trading_date,
            "fin_has_filing": False,
            "fin_filing_age_days": np.nan,
            "fin_is_stale_180": True,
            "fin_is_amended": 0,
            # Profitability
            "fin_gross_margin": np.nan,
            "fin_operating_margin": np.nan,
            "fin_net_margin": np.nan,
            "fin_roa": np.nan,
            "fin_roe": np.nan,
            # Genuine Debt Leverage (long-term debt tags)
            "fin_debt_to_assets": np.nan,
            "fin_debt_to_equity": np.nan,
            # Total Balance-Sheet Liabilities Leverage
            "fin_liabilities_to_assets": np.nan,
            "fin_liabilities_to_equity": np.nan,
            # Liquidity
            "fin_current_ratio": np.nan,
            "fin_cash_to_assets": np.nan,
            # Cash Flow & Quality (duration-consistent & annualized)
            "fin_ocf_to_assets": np.nan,
            "fin_fcf_to_assets": np.nan,
            "fin_ocf_to_net_income": np.nan,
            "fin_accruals": np.nan,
            # Per share & valuation (annualized diluted EPS)
            "diluted_eps": np.nan,
            "fin_earnings_yield": np.nan,
        }

    @staticmethod
    def _select_latest_stock(avail_df: pd.DataFrame, tags: List[str]) -> Optional[Tuple[float, pd.Timestamp, str]]:
        """
        Selects the most recent instantaneous balance-sheet fact for a canonical stock concept.
        Prioritizes latest period_end, then latest acceptance_timestamp, then tag order.
        """
        matches = avail_df[avail_df["concept"].isin(tags)]
        if matches.empty:
            return None

        max_period = matches["period_end"].max()
        period_matches = matches[matches["period_end"] == max_period].copy()
        tag_rank = {t: i for i, t in enumerate(tags)}
        period_matches["_tag_prio"] = period_matches["concept"].map(tag_rank).fillna(len(tags))
        # Latest acceptance wins; break ties on identical filing timestamp using preferred tag order
        latest_match = period_matches.sort_values(
            by=["acceptance_timestamp", "accession_number", "_tag_prio"],
            ascending=[True, True, False],
        ).iloc[-1]
        return (
            float(latest_match["value"]),
            latest_match["acceptance_timestamp"],
            str(latest_match["form"]),
        )

    @staticmethod
    def _select_latest_flow_buckets(
        avail_df: pd.DataFrame,
        tags: List[str],
    ) -> Optional[Tuple[str, Dict[str, Tuple[float, float, pd.Timestamp, str]]]]:
        """
        For a flow concept, selects the latest period_end that has at least one valid
        reporting duration (3M/6M/9M/12M) and returns {bucket: (val, dur_days, acc_ts, form)}.
        """
        matches = avail_df[avail_df["concept"].isin(tags) & avail_df["_dur_bucket"].notna()]
        if matches.empty:
            return None

        max_period = matches["period_end"].max()
        period_matches = matches[matches["period_end"] == max_period]
        return Phase8FinancialReportEngine._extract_buckets_for_period(period_matches, tags), max_period

    @staticmethod
    def _select_flow_buckets_for_period(
        avail_df: pd.DataFrame,
        tags: List[str],
        period_end: str,
    ) -> Dict[str, Tuple[float, float, pd.Timestamp, str]]:
        """Extracts latest accepted {bucket: (val, dur_days, acc_ts, form)} for a specific period_end."""
        matches = avail_df[
            avail_df["concept"].isin(tags)
            & (avail_df["period_end"] == period_end)
            & avail_df["_dur_bucket"].notna()
        ]
        if matches.empty:
            return {}
        return Phase8FinancialReportEngine._extract_buckets_for_period(matches, tags)

    @staticmethod
    def _extract_buckets_for_period(
        period_df: pd.DataFrame,
        tags: List[str],
    ) -> Dict[str, Tuple[float, float, pd.Timestamp, str]]:
        tag_rank = {t: i for i, t in enumerate(tags)}
        out: Dict[str, Tuple[float, float, pd.Timestamp, str]] = {}
        for bucket, b_grp in period_df.groupby("_dur_bucket"):
            b_sorted = b_grp.assign(
                _tag_prio=b_grp["concept"].map(tag_rank).fillna(len(tags))
            ).sort_values(
                by=["acceptance_timestamp", "accession_number", "_tag_prio"],
                ascending=[True, True, False],
            )
            row = b_sorted.iloc[-1]
            out[str(bucket)] = (
                float(row["value"]),
                float(row["_dur_days"]),
                row["acceptance_timestamp"],
                str(row["form"]),
            )
        return out

    @staticmethod
    def _pick_preferred_bucket(
        buckets: Dict[str, Tuple[float, float, pd.Timestamp, str]],
        preference: Tuple[str, ...] = ("3M", "12M", "9M", "6M"),
    ) -> Optional[Tuple[str, Tuple[float, float, pd.Timestamp, str]]]:
        for b in preference:
            if b in buckets:
                return b, buckets[b]
        return None

    def _compute_snapshot_features(
        self,
        cid: str,
        avail_df: pd.DataFrame,
    ) -> Dict[str, Any]:
        """
        Extracts latest valid fact per canonical concept and computes accounting-consistent
        financial ratios with strict duration matching and restatement isolation.
        """
        stock_vals: Dict[str, float] = {}
        latest_accept_ts: Optional[pd.Timestamp] = None
        latest_form: Optional[str] = None

        def _track_ts(ts: pd.Timestamp, form: str) -> None:
            nonlocal latest_accept_ts, latest_form
            if latest_accept_ts is None or ts > latest_accept_ts:
                latest_accept_ts = ts
                latest_form = form

        # 1. Extract instantaneous balance-sheet stocks
        for s_name, tags in STOCK_CONCEPTS.items():
            res = self._select_latest_stock(avail_df, tags)
            if res is not None:
                val, ts, form = res
                stock_vals[s_name] = val
                _track_ts(ts, form)

        # 2. Extract duration-bucketed flow concepts at their latest period_end
        flow_latest: Dict[str, Tuple[Dict[str, Tuple[float, float, pd.Timestamp, str]], str]] = {}
        for f_name, tags in FLOW_CONCEPTS.items():
            res = self._select_latest_flow_buckets(avail_df, tags)
            if res is not None:
                buckets_dict, p_end = res
                flow_latest[f_name] = (buckets_dict, p_end)
                for _, _, ts, form in buckets_dict.values():
                    _track_ts(ts, form)

        if (not stock_vals and not flow_latest) or latest_accept_ts is None:
            return self._empty_feature_record(cid, "")

        is_amended = int(latest_form in ("10-K/A", "10-Q/A")) if latest_form else 0

        # Stock quantities
        assets = stock_vals.get("total_assets")
        ca = stock_vals.get("current_assets")
        cash = stock_vals.get("cash_and_equivalents")
        liab = stock_vals.get("total_liabilities")
        cl = stock_vals.get("current_liabilities")
        eq = stock_vals.get("stockholders_equity")
        ltd = stock_vals.get("long_term_debt")

        # Accounting identity for Total Liabilities ONLY (never conflated with Long-Term Debt)
        if liab is None and assets is not None and eq is not None:
            liab = assets - eq

        def safe_div(num, den, lo, hi):
            if num is not None and den is not None and not np.isnan(num) and not np.isnan(den) and den > 0:
                return float(np.clip(num / den, lo, hi))
            return np.nan

        # 3. Duration-matched Margins (on latest revenue period_end)
        gross_margin = np.nan
        operating_margin = np.nan
        net_margin = np.nan

        if "revenue" in flow_latest:
            rev_buckets, rev_pe = flow_latest["revenue"]
            gp_same_pe = self._select_flow_buckets_for_period(avail_df, FLOW_CONCEPTS["gross_profit"], rev_pe)
            cor_same_pe = self._select_flow_buckets_for_period(avail_df, FLOW_CONCEPTS["cost_of_revenue"], rev_pe)
            op_same_pe = self._select_flow_buckets_for_period(avail_df, FLOW_CONCEPTS["operating_income"], rev_pe)
            ni_same_pe = self._select_flow_buckets_for_period(avail_df, FLOW_CONCEPTS["net_income"], rev_pe)

            for b in ("3M", "12M", "9M", "6M"):
                if b not in rev_buckets:
                    continue
                rev_val = rev_buckets[b][0]
                if np.isnan(gross_margin):
                    if b in gp_same_pe:
                        gross_margin = safe_div(gp_same_pe[b][0], rev_val, -1.0, 1.0)
                    elif b in cor_same_pe:
                        gross_margin = safe_div(rev_val - cor_same_pe[b][0], rev_val, -1.0, 1.0)
                if np.isnan(operating_margin) and b in op_same_pe:
                    operating_margin = safe_div(op_same_pe[b][0], rev_val, -1.0, 1.0)
                if np.isnan(net_margin) and b in ni_same_pe:
                    net_margin = safe_div(ni_same_pe[b][0], rev_val, -2.0, 2.0)

        # 4. Annualized ROA and ROE (prefer discrete 3M quarterly or 12M annual, annualized by 365.25/dur)
        roa = np.nan
        roe = np.nan
        if "net_income" in flow_latest:
            ni_buckets, _ = flow_latest["net_income"]
            picked = self._pick_preferred_bucket(ni_buckets, ("3M", "12M", "9M", "6M"))
            if picked is not None:
                _, (ni_val, ni_dur, _, _) = picked
                ni_ann = ni_val * (365.25 / ni_dur)
                roa = safe_div(ni_ann, assets, -1.0, 1.0)
                roe = safe_div(ni_ann, eq, -2.0, 2.0)

        # 5. Leverage & Liquidity: Separate Genuine Debt from Total Liabilities
        debt_to_assets = safe_div(ltd, assets, 0.0, 5.0)
        debt_to_equity = safe_div(ltd, eq, -5.0, 10.0)
        liabilities_to_assets = safe_div(liab, assets, 0.0, 5.0)
        liabilities_to_equity = safe_div(liab, eq, -5.0, 10.0)
        current_ratio = safe_div(ca, cl, 0.0, 10.0)
        cash_to_assets = safe_div(cash, assets, 0.0, 1.0)

        # 6. Cash Flow & Accruals Quality (strict same-period, same-duration pairing + annualization)
        ocf_to_assets = np.nan
        fcf_to_assets = np.nan
        ocf_to_ni = np.nan
        accruals = np.nan

        if "operating_cash_flow" in flow_latest:
            ocf_buckets, ocf_pe = flow_latest["operating_cash_flow"]
            picked_ocf = self._pick_preferred_bucket(ocf_buckets, ("12M", "3M", "9M", "6M"))
            if picked_ocf is not None:
                ocf_bucket, (ocf_val, ocf_dur, _, _) = picked_ocf
                ann_mult = 365.25 / ocf_dur
                ocf_ann = ocf_val * ann_mult
                ocf_to_assets = safe_div(ocf_ann, assets, -1.0, 1.0)

                capex_same_pe = self._select_flow_buckets_for_period(avail_df, FLOW_CONCEPTS["capex"], ocf_pe)
                if ocf_bucket in capex_same_pe:
                    capex_val = capex_same_pe[ocf_bucket][0]
                    fcf_ann = (ocf_val - capex_val) * ann_mult
                    fcf_to_assets = safe_div(fcf_ann, assets, -1.0, 1.0)

                ni_same_pe = self._select_flow_buckets_for_period(avail_df, FLOW_CONCEPTS["net_income"], ocf_pe)
                if ocf_bucket in ni_same_pe:
                    ni_matched = ni_same_pe[ocf_bucket][0]
                    if not np.isnan(ocf_val) and not np.isnan(ni_matched) and abs(ni_matched) > 1e-4:
                        ocf_to_ni = float(np.clip(ocf_val / ni_matched, -10.0, 10.0))
                    if assets is not None and not np.isnan(assets) and assets > 0:
                        accruals_ann = (ni_matched - ocf_val) * ann_mult
                        accruals = float(np.clip(accruals_ann / assets, -2.0, 2.0))

        # 7. Annualized Diluted EPS (prefer discrete 3M quarterly or 12M annual, scaled by 365.25/dur)
        eps_ann = np.nan
        if "diluted_eps" in flow_latest:
            eps_buckets, _ = flow_latest["diluted_eps"]
            picked_eps = self._pick_preferred_bucket(eps_buckets, ("3M", "12M", "9M", "6M"))
            if picked_eps is not None:
                _, (eps_val, eps_dur, _, _) = picked_eps
                eps_ann = float(eps_val * (365.25 / eps_dur))

        return {
            "fin_has_filing": True,
            "_latest_accept_ts": latest_accept_ts,
            "fin_is_amended": is_amended,
            "fin_gross_margin": gross_margin,
            "fin_operating_margin": operating_margin,
            "fin_net_margin": net_margin,
            "fin_roa": roa,
            "fin_roe": roe,
            "fin_debt_to_assets": debt_to_assets,
            "fin_debt_to_equity": debt_to_equity,
            "fin_liabilities_to_assets": liabilities_to_assets,
            "fin_liabilities_to_equity": liabilities_to_equity,
            "fin_current_ratio": current_ratio,
            "fin_cash_to_assets": cash_to_assets,
            "fin_ocf_to_assets": ocf_to_assets,
            "fin_fcf_to_assets": fcf_to_assets,
            "fin_ocf_to_net_income": ocf_to_ni,
            "fin_accruals": accruals,
            "diluted_eps": eps_ann,
        }
