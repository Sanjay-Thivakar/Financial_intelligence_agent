"""
Phase 8R.4 — UI / API Cleanup and Integration Remediation Test Suite.

Covers:
- Part B: Phase 8R.2 dataset/feature mapping (17 features, manifest, Phase 5K candidates, Phase 8R.3 extensions, graceful missing/malformed artifact handling)
- Part C: America/New_York DST (EST vs EDT), weekends, market holidays, early closes, before/after SEC cutoff anti-leakage
- Part F: Runtime inference trace provenance (model_version, prediction_timestamp, freshness/warnings, 3-component non-fabrication)
"""

from pathlib import Path
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.api.app import app
from src.api.service import DashboardService, dashboard_service
from src.features.calendar import MarketCalendar

client = TestClient(app)


# ---------------------------------------------------------------------------
# PART B — Dataset & Feature Mapping
# ---------------------------------------------------------------------------

def test_phase8_research_endpoint_exposes_8r2_and_extensions():
    resp = client.get("/api/models/research/phase8")
    assert resp.status_code == 200
    data = resp.json()

    assert data["status"] == "available"
    assert "phase8r2_experiment_results.json" in (data.get("source_artifact") or "")
    assert len(data["financial_features"]) == 17
    assert "fin_liabilities_to_assets" in data["financial_features"]
    assert "fin_liabilities_to_equity" in data["financial_features"]
    assert "fin_filing_age_days" in data["financial_features"]

    # Manifest verification
    manifest = data.get("dataset_manifest")
    assert manifest is not None
    assert manifest["total_rows"] == 327103
    assert manifest["matched_evaluation_rows"] == 305924

    # Phase 8R.3 extensions with strict non-promotion guarantees
    ext = data.get("research_extensions")
    assert ext is not None
    assert ext["production_approved_models"] == []
    assert "phase8r3a1" in ext["phases"]
    assert "phase8r3a2" in ext["phases"]
    assert "phase8r3a3" in ext["phases"]
    assert ext["phases"]["phase8r3a2"]["selection_outcome"].startswith("NOT_SELECTED")
    for mk, mv in ext["phases"]["phase8r3a2"]["models"].items():
        assert mv["is_production_approved"] is False
        if mk != "train_mean":
            assert "Not Selected" in mv["status"]


def test_goog_phase8_predictions_and_invalid_date_behavior():
    """
    Reproduces and verifies the fix for GOOG having 0 predictions when queried
    on market end date 2023-12-28 vs actual valid Phase 8R.2 latest date 2023-12-20.
    """
    resp_all = client.get("/api/research/companies/GOOG/phase8_predictions?limit=50")
    assert resp_all.status_code == 200
    d_all = resp_all.json()
    assert d_all["status"] == "available"
    assert d_all["total_records"] == 976
    assert d_all["latest_date"] == "2023-12-20"
    assert "2023-12-20" in d_all["available_dates"]
    assert "2023-12-28" not in d_all["available_dates"]
    assert any("phase8r2_predictions" in s for s in d_all["source_artifacts"])
    assert len(d_all["financial_feature_names"]) == 17

    # Valid latest date returns prediction row + all 17 remediated PIT diagnostics
    resp_valid = client.get("/api/research/companies/GOOG/phase8_predictions?as_of_date=2023-12-20")
    assert resp_valid.status_code == 200
    d_valid = resp_valid.json()
    assert d_valid["total_records"] == 1
    assert len(d_valid["predictions"]) == 1
    assert d_valid["point_in_time_features"] is not None
    assert "fin_liabilities_to_assets" in d_valid["point_in_time_features"]
    assert "fin_liabilities_to_equity" in d_valid["point_in_time_features"]

    # Out-of-bounds date returns empty predictions cleanly while STILL exposing available_dates for recovery
    resp_oob = client.get("/api/research/companies/GOOG/phase8_predictions?as_of_date=2023-12-28")
    assert resp_oob.status_code == 200
    d_oob = resp_oob.json()
    assert d_oob["status"] == "empty"
    assert d_oob["total_records"] == 0
    assert d_oob["latest_date"] == "2023-12-20"
    assert "2023-12-20" in d_oob["available_dates"]


def test_phase5k_endpoint_exposes_all_candidates_with_honest_governance():
    resp = client.get("/api/models/research/phase5k")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "available"
    agg = data["aggregate_model_metrics"]
    for expected in [
        "zero_baseline",
        "median_baseline",
        "ridge_regression",
        "elastic_net",
        "hist_gradient_boosting",
        "ridge_cs_demeaned",
        "ridge_cs_scaled",
        "ridge_sector_neutral",
    ]:
        assert expected in agg
        assert agg[expected]["is_production_approved"] is False
        assert "hypothesis_name" in agg[expected]
        assert "model_role" in agg[expected]


def test_graceful_handling_when_phase8r2_artifacts_missing(tmp_path, monkeypatch):
    """Ensures missing Phase 8R.2 artifacts report unavailable without silent legacy substitution."""
    import src.api.service as service_mod

    monkeypatch.setattr(service_mod, "DATA_DIR", tmp_path)
    svc = object.__new__(DashboardService)
    svc._market_data_cache = {}
    svc._feature_data_cache = {}
    svc._fitted_model = None
    svc._fitted_scaler = None
    svc._fitted_imputer = None
    svc._model_feature_cols = []
    svc._residual_uncertainty_estimator = None
    svc._phase8_initialized = False
    svc._phase8_research_summary = None
    svc._phase8_dataset_manifest = None
    svc._phase8_research_extensions = None
    svc._phase8_artifact_errors = []
    svc._phase8_predictions_df = None
    svc._phase8_pit_df = None
    svc._phase8_facts_df = None

    summary = svc.get_phase8_research_summary()
    assert summary.status == "unavailable"
    assert any("phase8r2_experiment_results.json" in note for note in summary.governance_notes)


# ---------------------------------------------------------------------------
# PART C — Exchange Calendar & Timezone (EST, EDT, Weekends, Holidays, Early Close)
# ---------------------------------------------------------------------------

def test_market_calendar_est_vs_edt_cutoffs():
    est_ctx = MarketCalendar.resolve_session_cutoff("2023-01-10")
    assert est_ctx["is_trading_session"] is True
    assert est_ctx["dst_active"] is False
    assert est_ctx["tz_abbreviation"] == "EST"
    assert est_ctx["is_early_close"] is False
    assert est_ctx["session_close_utc"] == "2023-01-10T21:00:00Z"

    edt_ctx = MarketCalendar.resolve_session_cutoff("2023-07-10")
    assert edt_ctx["is_trading_session"] is True
    assert edt_ctx["dst_active"] is True
    assert edt_ctx["tz_abbreviation"] == "EDT"
    assert edt_ctx["is_early_close"] is False
    assert edt_ctx["session_close_utc"] == "2023-07-10T20:00:00Z"


def test_market_calendar_early_close_sessions():
    # 2023-07-03: 13:00 EDT = 17:00 UTC
    july3 = MarketCalendar.resolve_session_cutoff("2023-07-03")
    assert july3["is_trading_session"] is True
    assert july3["is_early_close"] is True
    assert july3["session_close_et"] == "13:00:00 EDT"
    assert july3["session_close_utc"] == "2023-07-03T17:00:00Z"

    # 2023-11-24 (Black Friday): 13:00 EST = 18:00 UTC
    bf = MarketCalendar.resolve_session_cutoff("2023-11-24")
    assert bf["is_trading_session"] is True
    assert bf["is_early_close"] is True
    assert bf["session_close_et"] == "13:00:00 EST"
    assert bf["session_close_utc"] == "2023-11-24T18:00:00Z"


def test_market_calendar_weekends_and_holidays_never_leak_forward():
    # Sunday 2023-07-09 must resolve backwards to Friday 2023-07-07, never Monday 2023-07-10
    sun = MarketCalendar.resolve_session_cutoff("2023-07-09")
    assert sun["is_trading_session"] is False
    assert sun["is_weekend"] is True
    assert sun["exchange_session_date"] == "2023-07-07"
    assert sun["session_close_utc"] == "2023-07-07T20:00:00Z"

    # Tuesday 2023-07-04 (Independence Day holiday) resolves backwards to early-close Monday 2023-07-03 17:00Z
    hol = MarketCalendar.resolve_session_cutoff("2023-07-04")
    assert hol["is_trading_session"] is False
    assert hol["is_market_holiday"] is True
    assert hol["exchange_session_date"] == "2023-07-03"
    assert hol["is_early_close"] is True
    assert hol["session_close_utc"] == "2023-07-03T17:00:00Z"


def test_sec_facts_cutoff_respects_edt_and_early_close(monkeypatch):
    """
    Verifies a filing accepted at 20:05Z (16:05 EDT) on an EDT date is excluded on that day
    (previously leaked under hardcoded 21:00Z!), and similarly for 17:05Z on early close 2023-07-03.
    """
    synthetic_facts = pd.DataFrame([
        {
            "ticker": "TESTCO",
            "form": "10-Q",
            "accession_number": "0001-before-early-close",
            "acceptance_timestamp": pd.Timestamp("2023-07-03T16:55:00Z"),
        },
        {
            "ticker": "TESTCO",
            "form": "8-K",
            "accession_number": "0002-after-early-close",
            "acceptance_timestamp": pd.Timestamp("2023-07-03T17:05:00Z"),
        },
        {
            "ticker": "TESTCO",
            "form": "10-Q",
            "accession_number": "0003-after-edt-close",
            "acceptance_timestamp": pd.Timestamp("2023-07-10T20:05:00Z"),
        },
    ])

    dashboard_service._ensure_phase8_initialized()
    monkeypatch.setattr(dashboard_service, "_phase8_facts_df", synthetic_facts)

    # On early close 2023-07-03 (13:00 EDT = 17:00Z), only the 16:55Z fact is visible
    res_ec = dashboard_service._get_sec_facts_summary("TESTCO", "2023-07-03")
    assert res_ec["facts_count"] == 1
    assert res_ec["latest_accession"] == "0001-before-early-close"

    # On 2023-07-10 (16:00 EDT = 20:00Z), the 20:05Z filing MUST NOT leak despite < 21:00Z
    res_edt = dashboard_service._get_sec_facts_summary("TESTCO", "2023-07-10")
    assert res_edt["facts_count"] == 2
    assert res_edt["latest_accession"] == "0002-after-early-close"

    # On 2023-07-11 (next trading session), the 20:05Z filing enters point-in-time view
    res_next = dashboard_service._get_sec_facts_summary("TESTCO", "2023-07-11")
    assert res_next["facts_count"] == 3
    assert res_next["latest_accession"] == "0003-after-edt-close"


# ---------------------------------------------------------------------------
# PART F — Runtime Inference Trace & 3-Component Governance
# ---------------------------------------------------------------------------

def test_runtime_trace_exposes_version_timestamp_calendar_and_three_components():
    # EDT session check: 2023-07-10 close is 20:00:00Z
    res = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "model_id": "m_market_only", "as_of_date": "2023-07-10"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "available"
    assert data["as_of_timestamp"] == "2023-07-10T20:00:00Z"
    assert data["model_version"]
    assert data["prediction_timestamp"]
    assert data["calendar_context"]["tz_abbreviation"] == "EDT"
    assert data["data_freshness"]["sec_financial_facts_used"] is False

    comps = data["component_statuses"]
    assert comps["market_intelligence"]["utilized"] is True
    assert comps["financial_reports_intelligence"]["utilized"] is False
    assert comps["financial_news_intelligence"]["utilized"] is False
    assert comps["financial_news_intelligence"]["status"] == "unavailable"


def test_runtime_trace_invalid_date_format_handled_gracefully():
    res = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "model_id": "m_market_only", "as_of_date": "2023/10/18-bad"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "unavailable"
    assert data["inference_type"] == "failed"
    assert data["pipeline_stages"][0]["status"] == "failed"


# ---------------------------------------------------------------------------
# Phase 8R.4.1 — Final Polish & Pre-Checkpoint Regression Tests
# ---------------------------------------------------------------------------

def test_market_calendar_includes_2025_carter_mourning_closure():
    assert MarketCalendar.is_trading_session("2025-01-09") is False
    ctx = MarketCalendar.resolve_session_cutoff("2025-01-09")
    assert ctx["is_trading_session"] is False
    assert ctx["is_market_holiday"] is True
    assert ctx["exchange_session_date"] == "2025-01-08"
    assert ctx["session_close_utc"] == "2025-01-08T21:00:00Z"


def test_sec_facts_midnight_utc_date_only_guard(monkeypatch):
    """Verifies date-only 00:00:00Z fallback timestamps are quarantined until next trading session while timestamped rows remain exact."""
    synthetic_facts = pd.DataFrame([
        {
            "ticker": "MIDCO",
            "form": "10-Q",
            "filed_date": "2023-07-07",
            "accession_number": "0001-timestamped-friday",
            "acceptance_timestamp": pd.Timestamp("2023-07-07T15:30:00Z"),
        },
        {
            "ticker": "MIDCO",
            "form": "8-K",
            "filed_date": "2023-07-10",
            "accession_number": "0002-midnight-dateonly-monday",
            "acceptance_timestamp": pd.Timestamp("2023-07-10T00:00:00Z"),
        },
        {
            "ticker": "MIDCO",
            "form": "10-Q",
            "filed_date": "2023-07-10",
            "accession_number": "0003-timestamped-monday-intraday",
            "acceptance_timestamp": pd.Timestamp("2023-07-10T18:00:00Z"),
        },
    ])

    dashboard_service._ensure_phase8_initialized()
    monkeypatch.setattr(dashboard_service, "_phase8_facts_df", synthetic_facts)

    # On 2023-07-10: timestamped intraday filing (18:00Z <= 20:00Z EDT) IS eligible,
    # whereas midnight-UTC date-only filing (filed 2023-07-10) is quarantined!
    res_same = dashboard_service._get_sec_facts_summary("MIDCO", "2023-07-10")
    assert res_same["facts_count"] == 2
    assert res_same["midnight_utc_quarantined_count"] == 1
    assert res_same["latest_accession"] == "0003-timestamped-monday-intraday"

    # On 2023-07-11: filed_date (2023-07-10) < session_date (2023-07-11), so midnight-UTC record enters cleanly
    res_next = dashboard_service._get_sec_facts_summary("MIDCO", "2023-07-11")
    assert res_next["facts_count"] == 3
    assert res_next["midnight_utc_quarantined_count"] == 0


def test_manifest_reconciliation_16_plus_1_and_msft_scope_boundary():
    import json
    from pathlib import Path

    # Confirm disk manifest remains untouched (16 ratio columns + filing_age_summary)
    p_disk = Path(__file__).resolve().parent.parent / "data" / "processed" / "research" / "phase8" / "phase8r2_dataset_manifest.json"
    disk_manifest = json.loads(p_disk.read_text(encoding="utf-8"))
    assert len(disk_manifest["financial_features"]) == 16

    # API exposes reconciliation note accurately without mutating source file
    resp = client.get("/api/models/research/phase8")
    assert resp.status_code == 200
    data = resp.json()
    rec = data["dataset_manifest"]["financial_feature_reconciliation"]
    assert rec["manifest_ratio_features_count"] == 16
    assert rec["evaluation_model_features_count"] == 17
    assert rec["difference_feature"] == "fin_filing_age_days"

    # MSFT: outside 4-co runtime prototype catalog, yet explicitly points to 305-co archive availability
    msft_pred = client.post(
        "/api/models/predict",
        json={"ticker": "MSFT", "model_id": "m_financial_specialist", "as_of_date": "2023-12-20"},
    ).json()
    assert msft_pred["status"] == "unavailable"
    assert "/api/research/companies/MSFT/phase8_predictions" in msft_pred["message"]
    assert msft_pred["component_statuses"]["financial_reports_intelligence"]["status"] == "archived_lookup_available_elsewhere"
