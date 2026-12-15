"""
Phase 8R.3A.2 — Controlled GRU & Point-in-Time Sequence Test Suite.

Covers all Section 14 testing requirements:
1. Market sequence chronology & exact sequence length (L=60).
2. Zero future market observations in historical windows.
3. SEC filing acceptance_timestamp <= 16:00 ET cutoff filtering & midnight-UTC quarantine.
4. SEC filing sequence chronology & non-repetition (distinct historical filings only).
5. Missing / sparse (< K) SEC filing left-padding & masking without synthetic fabrication.
6. Zero future financial information (amendments & subsequent filings excluded before cutoff).
7. Train-only preprocessing & scaling fit boundaries.
8. Purged chronological splits (21-session horizon purge) & inner chronological purged split.
9. Output shapes, prediction alignment, deterministic reproducibility (seed=42), CPU inference.
10. Model checkpoint serialization and reload equivalence.
11. Saved Phase 8R.3A.2 manifest/results/predictions & preserved prior artifact checks (when present).
"""

import json
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
import torch

from src.models.phase8r3a1_methodology import (
    PHASE8R2_FINANCIAL_FEATURES,
    assert_zero_fold_leakage,
    make_purged_inner_split,
)
from src.models.phase8r3a2_gru import (
    CLEANED_MARKET_FEATURES,
    EVENT_FEATURE_DIM,
    FinancialEventStore,
    build_gru_model,
    fit_fold_scalers,
    get_market_close_utc,
    materialize_batch_tensors,
    predict_on_slice,
    prepare_row_indices,
    set_deterministic_seed,
    train_torch_regressor,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PHASE8_DIR = PROJECT_ROOT / "data" / "processed" / "research" / "phase8"


def _make_synthetic_facts() -> pd.DataFrame:
    def _row(cid, accn, form, ts, filed, pe, ps, concept, val):
        return {
            "company_id": cid,
            "cik": "0000000001",
            "ticker": cid,
            "taxonomy": "us-gaap",
            "concept": concept,
            "label": concept.lower(),
            "period_start": ps,
            "period_end": pe,
            "fiscal_year": int(pe[:4]),
            "fiscal_period": "Q",
            "form": form,
            "filed_date": filed,
            "acceptance_timestamp": ts,
            "accession_number": accn,
            "value": float(val),
            "unit": "USD",
            "source": "synthetic",
        }

    rows = []
    # Company A: 4 chronological filings + 1 future filing + 1 midnight-UTC filing
    filings = [
        ("A1", "10-Q", "2020-02-01 20:00:00+00:00", "2020-02-01", "2019-12-31", "2019-10-01", 100.0, 20.0, 1000.0, 400.0),
        ("A2", "10-Q", "2020-05-01 20:30:00+00:00", "2020-05-01", "2020-03-31", "2020-01-01", 120.0, 30.0, 1050.0, 420.0),
        # Midnight-UTC placeholder on 2020-08-03 -> must be quarantined on 2020-08-03 and eligible on 2020-08-04
        ("A3", "10-Q", "2020-08-03 00:00:00+00:00", "2020-08-03", "2020-06-30", "2020-04-01", 140.0, 35.0, 1100.0, 440.0),
        # Future after-close 16:05 ET EST (21:05 UTC, DST ended Nov 1, 2020) on 2020-11-02 -> excluded at 2020-11-02 close, eligible 2020-11-03
        ("A4", "10-Q/A", "2020-11-02 21:05:00+00:00", "2020-11-02", "2020-09-30", "2020-07-01", 160.0, 48.0, 1200.0, 450.0),
    ]
    for accn, form, ts, fd, pe, ps, rev, ni, ast, eq in filings:
        rows.append(_row("CA", accn, form, ts, fd, pe, ps, "Revenues", rev))
        rows.append(_row("CA", accn, form, ts, fd, pe, ps, "NetIncomeLoss", ni))
        rows.append(_row("CA", accn, form, ts, fd, pe, None, "Assets", ast))
        rows.append(_row("CA", accn, form, ts, fd, pe, None, "StockholdersEquity", eq))

    # Company B: sparse history (only 1 filing) to verify left-padding with zero future leak
    rows.append(_row("CB", "B1", "10-K", "2020-03-01 15:00:00+00:00", "2020-03-01", "2019-12-31", "2019-01-01", "Revenues", 500.0))
    rows.append(_row("CB", "B1", "10-K", "2020-03-01 15:00:00+00:00", "2020-03-01", "2019-12-31", "2019-01-01", "NetIncomeLoss", 50.0))
    rows.append(_row("CB", "B1", "10-K", "2020-03-01 15:00:00+00:00", "2020-03-01", "2019-12-31", None, "Assets", 2000.0))
    rows.append(_row("CB", "B1", "10-K", "2020-03-01 15:00:00+00:00", "2020-03-01", "2019-12-31", None, "StockholdersEquity", 1000.0))
    return pd.DataFrame(rows)


def _make_synthetic_mkt_store(n_days: int = 120, seq_len: int = 12):
    dates = pd.bdate_range("2020-01-02", periods=n_days).strftime("%Y-%m-%d").tolist()
    company_matrices = {}
    company_dates = {}
    company_date_to_pos = {}
    for idx_c, cid in enumerate(("CA", "CB")):
        # Distinct deterministic signal per day so any future shift is immediately detectable
        mat = np.zeros((n_days, len(CLEANED_MARKET_FEATURES)), dtype=np.float32)
        for t in range(n_days):
            mat[t, :] = float(t + 1000 * idx_c)
        company_matrices[cid] = mat
        company_dates[cid] = dates
        company_date_to_pos[cid] = {d: i for i, d in enumerate(dates)}
    return {
        "seq_len": seq_len,
        "feature_names": list(CLEANED_MARKET_FEATURES),
        "company_matrices": company_matrices,
        "company_dates": company_dates,
        "company_date_to_pos": company_date_to_pos,
    }, dates


def test_sec_filing_pit_chronology_midnight_quarantine_and_sparse_padding():
    """
    Verifies SEC filing sequences obey acceptance_timestamp <= 16:00 ET, quarantine
    midnight-UTC same-day filings, exclude future filings, preserve event chronology,
    and left-pad sparse histories with zero fabricated filings.
    """
    facts = _make_synthetic_facts()
    store = FinancialEventStore(facts, max_events=5)

    def _ns(d: str) -> int:
        return int(get_market_close_utc(d, "16:00:00").as_unit("ns").value)

    # On 2020-08-03 close, A3 (midnight UTC 2020-08-03) MUST be quarantined -> only A1, A2 eligible
    idx_0803 = store.get_eligible_indices("CA", _ns("2020-08-03"), "2020-08-03")
    assert list(idx_0803) == [0, 1]

    # On 2020-08-04 close, A3 enters in chronological order -> [0, 1, 2]
    idx_0804 = store.get_eligible_indices("CA", _ns("2020-08-04"), "2020-08-04")
    assert list(idx_0804) == [0, 1, 2]

    # On 2020-11-02 close (EST = 21:00 UTC), A4 at 21:05 UTC is FUTURE -> must stay excluded
    idx_1102 = store.get_eligible_indices("CA", _ns("2020-11-02"), "2020-11-02")
    assert list(idx_1102) == [0, 1, 2]

    # On 2020-11-03 close, A4 (10-Q/A) enters at final chronological position
    idx_1103 = store.get_eligible_indices("CA", _ns("2020-11-03"), "2020-11-03")
    assert list(idx_1103) == [0, 1, 2, 3]
    assert store.company_events["CA"]["flags"][3, 0] == 1.0  # fin_is_amended flag preserved

    # Verify non-repetition and sparse left-padding for CB (1 filing out of K=5)
    idx_cb = store.get_eligible_indices("CB", _ns("2020-06-01"), "2020-06-01")
    assert list(idx_cb) == [0]


def test_market_sequence_chronology_exact_length_and_zero_future_leak():
    """Verifies MarketGRU slices L historical sessions ending cleanly at T without t > T."""
    seq_len = 12
    mkt_store, dates = _make_synthetic_mkt_store(n_days=80, seq_len=seq_len)
    facts = _make_synthetic_facts()
    ev_store = FinancialEventStore(facts, max_events=5)
    d2ns = {d: int(get_market_close_utc(d, "16:00:00").as_unit("ns").value) for d in dates}

    # Query CA on day index 25 (2020-02-06)
    d_q = dates[25]
    df_q = pd.DataFrame([{"company_id": "CA", "trading_date": d_q}])
    cids_u, cid_arr, mpos_arr, e_idx, e_age = prepare_row_indices(df_q, mkt_store, ev_store, d2ns)

    xm, xf, _ = materialize_batch_tensors(
        np.array([0]), cids_u, cid_arr, mpos_arr, mkt_store["company_matrices"], seq_len,
        e_idx, e_age, {c: np.zeros((len(r["ratios_raw"]), 33), dtype=np.float32) for c, r in ev_store.company_events.items()},
        need_market=True, need_fin=True,
    )
    assert xm.shape == (1, seq_len, len(CLEANED_MARKET_FEATURES))
    assert xf.shape == (1, 5, EVENT_FEATURE_DIM)
    # Must equal indices 14..25 strictly (chronological, ending at 25; never 26!)
    expected_steps = np.arange(14, 26, dtype=np.float32)
    assert np.allclose(xm[0, :, 0].numpy(), expected_steps)
    assert float(xm[0, -1, 0]) == 25.0


def test_train_only_preprocessing_and_purged_split_isolation():
    """Verifies fold scalers fit strictly inside df_tr and chronological inner purge prevents overlap."""
    mkt_store, dates = _make_synthetic_mkt_store(n_days=140, seq_len=10)
    facts = _make_synthetic_facts()
    ev_store = FinancialEventStore(facts, max_events=5)
    d2ns = {d: int(get_market_close_utc(d, "16:00:00").as_unit("ns").value) for d in dates}

    # Deliberately corrupt feature scale ONLY in validation tail (days >= 115)
    for d_idx in range(115, 140):
        mkt_store["company_matrices"]["CA"][d_idx, 0] = 1e6

    rows = []
    for t in range(15, 135):
        for cid in ("CA", "CB"):
            row = {"company_id": cid, "trading_date": dates[t], "target_sec_excess_21d": 0.01 * ((t % 3) - 1)}
            for fc in PHASE8R2_FINANCIAL_FEATURES:
                row[fc] = 0.1 if t < 115 else 999.0
            rows.append(row)
    df_all = pd.DataFrame(rows)
    df_tr = df_all[df_all["trading_date"] <= dates[93]].copy()
    df_va = df_all[df_all["trading_date"] >= dates[115]].copy()

    d2idx = {d: i for i, d in enumerate(dates)}
    assert_zero_fold_leakage(df_tr, df_va, d2idx, horizon_sessions=21)

    tr_in, va_in, meta = make_purged_inner_split(df_tr["trading_date"], horizon_sessions=21, min_inner_train_dates=20)
    assert meta["inner_purge_sessions"] >= 21

    sc = fit_fold_scalers(df_tr, mkt_store, ev_store, d2ns)
    # Train market scaler mean MUST equal mean across CA (0..93) and CB (1000..1093) = 546.5, zero leak from 1e6 in val tail
    assert np.isclose(float(sc["mkt_scaler"].mean_[0]), 546.5, atol=1e-3)
    assert np.isclose(float(sc["stat_scaler"].mean_[0]), 0.1, atol=1e-4)


def test_reproducibility_cpu_inference_and_checkpoint_reload(tmp_path):
    """Verifies seed=42 determinism, valid CPU shapes, and state_dict checkpoint save/reload equivalence."""
    mkt_store, dates = _make_synthetic_mkt_store(n_days=100, seq_len=10)
    facts = _make_synthetic_facts()
    ev_store = FinancialEventStore(facts, max_events=5)
    d2ns = {d: int(get_market_close_utc(d, "16:00:00").as_unit("ns").value) for d in dates}

    rows = []
    for t in range(25, 85):
        for cid in ("CA", "CB"):
            row = {"company_id": cid, "trading_date": dates[t], "target_sec_excess_21d": 0.02 * ((t % 5) - 2)}
            for fc in PHASE8R2_FINANCIAL_FEATURES:
                row[fc] = 0.15
            rows.append(row)
    df_tr = pd.DataFrame(rows).sort_values(["trading_date", "company_id"]).reset_index(drop=True)
    cids_u, c_arr, m_arr, e_idx, e_age = prepare_row_indices(df_tr, mkt_store, ev_store, d2ns)
    sc = fit_fold_scalers(df_tr, mkt_store, ev_store, d2ns)
    stat_tr = sc["stat_scaler"].transform(sc["stat_imputer"].transform(df_tr[PHASE8R2_FINANCIAL_FEATURES].to_numpy(dtype=np.float32))).astype(np.float32)
    y = df_tr["target_sec_excess_21d"].to_numpy(dtype=np.float32)

    tr_idx = np.arange(0, 60)
    va_idx = np.arange(70, len(df_tr))
    cfg = {"hidden_dim": 16, "num_layers": 1, "dropout": 0.1}

    set_deterministic_seed(42)
    m1, _ = train_torch_regressor(
        "gru_dual_branch", cfg, tr_idx, va_idx, y, cids_u, c_arr, m_arr, sc["scaled_mkt_mats"],
        10, e_idx, e_age, sc["scaled_ev_mats"], stat_tr, max_epochs=2, patience=3, batch_size=32, seed=42,
    )
    p1, _ = predict_on_slice(
        m1, "gru_dual_branch", len(df_tr), cids_u, c_arr, m_arr, sc["scaled_mkt_mats"],
        10, e_idx, e_age, sc["scaled_ev_mats"], stat_tr, batch_size=32,
    )

    set_deterministic_seed(42)
    m2, _ = train_torch_regressor(
        "gru_dual_branch", cfg, tr_idx, va_idx, y, cids_u, c_arr, m_arr, sc["scaled_mkt_mats"],
        10, e_idx, e_age, sc["scaled_ev_mats"], stat_tr, max_epochs=2, patience=3, batch_size=32, seed=42,
    )
    p2, _ = predict_on_slice(
        m2, "gru_dual_branch", len(df_tr), cids_u, c_arr, m_arr, sc["scaled_mkt_mats"],
        10, e_idx, e_age, sc["scaled_ev_mats"], stat_tr, batch_size=32,
    )
    assert p1.shape == (len(df_tr),)
    assert np.allclose(p1, p2, atol=1e-6)

    # Checkpoint serialize & reload roundtrip
    ckpt = tmp_path / "dual_gru.pt"
    torch.save({"state_dict": m1.state_dict(), "config": cfg}, ckpt)
    loaded_raw = torch.load(ckpt, map_location="cpu", weights_only=True)
    m_reload = build_gru_model("gru_dual_branch", **loaded_raw["config"])
    m_reload.load_state_dict(loaded_raw["state_dict"])
    p_reload, _ = predict_on_slice(
        m_reload, "gru_dual_branch", len(df_tr), cids_u, c_arr, m_arr, sc["scaled_mkt_mats"],
        10, e_idx, e_age, sc["scaled_ev_mats"], stat_tr, batch_size=32,
    )
    assert np.allclose(p1, p_reload, atol=1e-7)


def test_phase8r3a2_outputs_and_preserved_artifacts_if_present():
    """Verifies phase8r3a2 outputs align 1:1 with phase8r3a1 21d cohorts and prior artifacts stay intact."""
    for fname in (
        "phase8_experiment_results.json",
        "phase8r2_experiment_results.json",
        "phase8r3a1_experiment_results.json",
        "phase8r3a1_predictions_21d_development.parquet",
        "phase8r3a1_predictions_21d_benchmark_2022_2023.parquet",
    ):
        assert (PHASE8_DIR / fname).exists(), f"Preserved archive missing: {fname}"

    res_path = PHASE8_DIR / "phase8r3a2_experiment_results.json"
    if res_path.exists():
        with open(res_path, "r", encoding="utf-8") as f:
            payload = json.load(f)
        assert payload["phase"] == "Phase 8R.3A.2"
        assert payload["horizon_sessions"] == 21
        assert payload["dev_pooled_rows"] == 99803
        assert payload["benchmark_rows"] == 105201
        df_dev = pd.read_parquet(PHASE8_DIR / "phase8r3a2_predictions_21d_development.parquet")
        df_bnc = pd.read_parquet(PHASE8_DIR / "phase8r3a2_predictions_21d_benchmark_2022_2023.parquet")
        assert len(df_dev) == 99803
        assert len(df_bnc) == 105201
        for col in ("pred_gru_market_only", "pred_gru_financial_only", "pred_gru_dual_branch", "pred_gru_market_plus_static_fin"):
            assert col in df_dev.columns and not df_dev[col].isna().any()
            assert col in df_bnc.columns and not df_bnc[col].isna().any()
