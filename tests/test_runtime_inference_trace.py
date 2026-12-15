"""
Targeted Test Suite for Prediction Research Runtime Inference & Layer Execution Trace.

Verifies:
1. Successful supported runtime inference on AAPL with fresh runtime provenance.
2. Correct transmission and handling of ticker, model_id, and decision as_of_date.
3. Backend validation for invalid model identifiers.
4. Excluded company guardrail (AA) fails at Stage 1 and skips stages 2-8.
5. Unsupported company (CAT) returns honest unavailable status and unavailable stages.
6. Phase 8 specialist/combined model archive lookup with historical research date.
7. Phase 8 specialist/combined model unavailable status when requested without valid archive date.
8. Accurate 8-stage pipeline trace (stage_id, order 1-8, status, duration_ms, metadata, explanations).
9. Exact 17-feature technical feature requirement matching the trained Model 1 Ridge pipeline.
10. Explicit distinction between fresh_runtime_inference and archived_historical_prediction.
11. Clean retry recovery and prevention of stale state.
12. Backward compatibility of PredictionResponse schema with legacy fields.
"""

import pytest
from starlette.testclient import TestClient
from src.api.app import app
from src.api.schemas import PredictionResponse, PipelineStageExecution

client = TestClient(app)


def test_successful_fresh_runtime_inference():
    """Verifies that Model 1 runtime inference on AAPL completes all 8 stages with fresh provenance."""
    res = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "model_id": "m_market_only", "as_of_date": "2023-10-18"},
    )
    assert res.status_code == 200
    data = res.json()

    # Validate against Pydantic schema
    resp = PredictionResponse.model_validate(data)
    assert resp.status == "available"
    assert resp.inference_type == "fresh_runtime_inference"
    assert resp.ticker == "AAPL"
    assert resp.predicted_forward_return is not None
    assert resp.predicted_forward_return_pct is not None
    assert resp.total_execution_ms is not None and resp.total_execution_ms > 0

    # Verify 17 features consumed
    assert len(resp.features_used) == 17
    assert "market_return_1d" in resp.features_used
    assert "market_volatility_21d" in resp.features_used
    assert "market_rsi_14d" in resp.features_used
    assert "market_volume_ratio_20d" in resp.features_used

    # Verify all 8 pipeline stages exist and completed in order
    assert len(resp.pipeline_stages) == 8
    orders = [s.order for s in resp.pipeline_stages]
    assert orders == [1, 2, 3, 4, 5, 6, 7, 8]

    for stage in resp.pipeline_stages:
        assert stage.status == "completed"
        assert stage.duration_ms is not None
        assert len(stage.explanation) > 0

    # Check stage 1 metadata
    s1 = resp.pipeline_stages[0]
    assert s1.stage_id == "1_request_validation"
    assert s1.metadata["ticker"] == "AAPL"

    # Check stage 4 metadata
    s4 = resp.pipeline_stages[3]
    assert s4.stage_id == "4_feature_engineering_validation"
    assert s4.metadata["required_feature_count"] == 17

    # Check stage 7 metadata
    s7 = resp.pipeline_stages[6]
    assert s7.stage_id == "7_model_inference_execution"
    assert s7.metadata["inference_mode"] == "live_estimator_execution"


def test_selected_decision_date_handling():
    """Verifies that a valid historical date is correctly resolved in Stage 2 and stamped in Stage 3."""
    target_date = "2023-05-15"
    res = client.post(
        "/api/models/predict",
        json={"ticker": "JPM", "model_id": "m_market_only", "as_of_date": target_date},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "available"
    assert data["as_of_timestamp"].startswith(target_date)

    stage2 = data["pipeline_stages"][1]
    assert stage2["order"] == 2
    assert stage2["status"] == "completed"
    assert stage2["metadata"]["session_date"] == target_date


def test_excluded_company_guardrail_stage1():
    """Verifies that querying excluded ticker AA triggers failure at Stage 1 and skips subsequent stages."""
    res = client.post(
        "/api/models/predict",
        json={"ticker": "AA", "model_id": "m_market_only"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "unavailable"
    assert data["inference_type"] == "failed"

    stages = data["pipeline_stages"]
    assert len(stages) == 8
    assert stages[0]["order"] == 1
    assert stages[0]["status"] == "failed"
    assert stages[0]["error_message"] is not None
    assert "excluded" in stages[0]["error_message"].lower()

    # Stages 2 through 8 must be skipped
    for s in stages[1:]:
        assert s["status"] == "skipped"


def test_invalid_model_id_rejection():
    """Verifies that invalid model identifier fails at Stage 1."""
    res = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "model_id": "unsupported_deep_learning_v99"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "unavailable"
    assert data["inference_type"] == "failed"
    assert data["pipeline_stages"][0]["status"] == "failed"
    assert data["pipeline_stages"][1]["status"] == "skipped"


def test_unsupported_company_outside_pilot():
    """Verifies that tickers outside the 4-company prototype catalog return honest unavailable status."""
    res = client.post(
        "/api/models/predict",
        json={"ticker": "CAT", "model_id": "m_market_only"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "unavailable"
    assert data["inference_type"] == "unavailable"
    assert data["pipeline_stages"][0]["status"] == "unavailable"
    for s in data["pipeline_stages"][1:]:
        assert s["status"] == "unavailable"


def test_missing_trading_session_date():
    """Verifies that a weekend or holiday date returns unavailable at Stage 2."""
    res = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "model_id": "m_market_only", "as_of_date": "2023-01-01"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "unavailable"
    assert data["inference_type"] == "unavailable"
    # Stage 1 succeeds
    assert data["pipeline_stages"][0]["status"] == "completed"
    # Stage 2 is unavailable
    assert data["pipeline_stages"][1]["status"] == "unavailable"
    # Subsequent stages are unavailable
    for s in data["pipeline_stages"][2:]:
        assert s["status"] == "unavailable"


def test_phase8_specialist_historical_archive_lookup():
    """Verifies that Phase 8 specialist model queries return archived_historical_prediction with verified data."""
    # 2023-10-18 is a valid trading date within the Phase 8 research panel
    res = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "model_id": "m_financial_specialist", "as_of_date": "2023-10-18"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "available"
    assert data["inference_type"] == "archived_historical_prediction"
    assert "Phase 8R.2" in data["model_id"]
    assert len(data["features_used"]) == 17  # 17 Phase 8R.2 XBRL financial features

    # Check that Stage 5 resolved Phase 8R.2 archive
    s5 = data["pipeline_stages"][4]
    assert s5["order"] == 5
    assert s5["status"] == "completed"
    assert "phase8r2_predictions_final_holdout.parquet" in s5["metadata"]["archive_source"]

    # Check Stage 7 indicates archived record
    s7 = data["pipeline_stages"][6]
    assert s7["status"] == "completed"
    assert s7["metadata"]["inference_mode"] == "archived_historical_record"


def test_phase8_combined_model_archive_lookup():
    """Verifies that Phase 8 combined model queries return archived_historical_prediction with 30 features."""
    res = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "model_id": "m_combined", "as_of_date": "2023-10-18"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "available"
    assert data["inference_type"] == "archived_historical_prediction"
    assert len(data["features_used"]) == 32  # 15 market + 17 financial features


def test_phase8_model_without_date_returns_unavailable():
    """Verifies that querying Phase 8 models without a historical date honestly reports unavailable status."""
    res = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "model_id": "m_financial_specialist"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "unavailable"
    assert data["inference_type"] == "unavailable"
    # Stage 5 indicates live estimator was not serialized
    s5 = data["pipeline_stages"][4]
    assert s5["status"] == "unavailable"
    assert s5["metadata"]["live_estimator_persisted"] is False


def test_retry_after_error_recovery():
    """Verifies that an error request does not corrupt server state for a subsequent valid request."""
    # 1. Trigger failure with invalid model
    res1 = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "model_id": "invalid_model_abc"},
    )
    assert res1.json()["status"] == "unavailable"
    assert res1.json()["inference_type"] == "failed"

    # 2. Immediately retry with valid request
    res2 = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "model_id": "m_market_only"},
    )
    assert res2.status_code == 200
    data2 = res2.json()
    assert data2["status"] == "available"
    assert data2["inference_type"] == "fresh_runtime_inference"
    assert len(data2["pipeline_stages"]) == 8
    assert all(s["status"] == "completed" for s in data2["pipeline_stages"])


def test_prediction_response_backward_compatibility():
    """Verifies that all legacy fields in PredictionResponse remain intact for existing callers."""
    res = client.post(
        "/api/models/predict",
        json={"ticker": "TSLA", "model_id": "m_market_only"},
    )
    assert res.status_code == 200
    data = res.json()
    # Check legacy fields
    for field in [
        "status",
        "ticker",
        "company_id",
        "as_of_timestamp",
        "target_horizon",
        "predicted_forward_return",
        "predicted_forward_return_pct",
        "model_id",
        "features_used",
        "message",
        "limitations",
        "is_experimental",
    ]:
        assert field in data, f"Missing legacy field {field}"

    # Check new observability fields
    for field in ["inference_type", "pipeline_stages", "total_execution_ms"]:
        assert field in data, f"Missing observability field {field}"


def test_stage3_pit_temporal_classification_and_target_leak_safeguard():
    """Verifies that Stage 3 executes target leakage validation and stamps temporal window."""
    # Test out-of-sample forward observation (2023-10-18 > 2020-03-23)
    res_oos = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "model_id": "m_market_only", "as_of_date": "2023-10-18"},
    )
    assert res_oos.status_code == 200
    s3_oos = res_oos.json()["pipeline_stages"][2]
    assert s3_oos["order"] == 3
    assert s3_oos["status"] == "completed"
    assert s3_oos["metadata"]["temporal_classification"] == "OUT_OF_SAMPLE_FORWARD"
    assert s3_oos["metadata"]["forward_leakage_check"] == "PASSED_NO_TARGET_COLUMNS"

    # Test in-sample training fold observation (2019-06-14 <= 2020-03-23)
    res_ins = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "model_id": "m_market_only", "as_of_date": "2019-06-14"},
    )
    assert res_ins.status_code == 200
    s3_ins = res_ins.json()["pipeline_stages"][2]
    assert s3_ins["metadata"]["temporal_classification"] == "IN_SAMPLE_TRAINING_FOLD"


def test_future_date_rejection_cannot_produce_prediction():
    """Verifies that a future date outside available data bounds cannot produce a successful prediction."""
    res = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "model_id": "m_market_only", "as_of_date": "2026-10-24"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "unavailable"
    assert data["inference_type"] == "unavailable"
    assert data["predicted_forward_return"] is None

    # Stage 1 completed, Stage 2 unavailable, remaining unavailable
    assert data["pipeline_stages"][0]["status"] == "completed"
    assert data["pipeline_stages"][1]["status"] == "unavailable"
    for s in data["pipeline_stages"][2:]:
        assert s["status"] == "unavailable"


def test_stage5_prototype_estimator_transparency_metadata():
    """Verifies that Stage 5 explicitly discloses the in-memory prototype status of the Model 1 estimator."""
    res = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "model_id": "m_market_only"},
    )
    assert res.status_code == 200
    data = res.json()
    s5 = data["pipeline_stages"][4]
    assert s5["order"] == 5
    assert s5["metadata"]["is_serialized_research_model"] is False
    assert "prototype" in s5["metadata"]["source"].lower()
    assert "prototype" in s5["explanation"].lower()


def test_stage4_failure_skips_later_stages():
    """Verifies that feature validation failure marks Stage 4 failed and stages 5-8 skipped."""
    from src.api.service import dashboard_service
    # Temporarily set dummy feature columns requiring a non-existent column
    original_cols = dashboard_service._model_feature_cols
    try:
        dashboard_service._model_feature_cols = [f"non_existent_feature_{i}" for i in range(10)]
        res = client.post(
            "/api/models/predict",
            json={"ticker": "AAPL", "model_id": "m_market_only", "as_of_date": "2023-10-18"},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "unavailable"
        assert data["inference_type"] == "failed"
        assert data["predicted_forward_return"] is None

        # Stage 4 must be failed
        s4 = data["pipeline_stages"][3]
        assert s4["order"] == 4
        assert s4["status"] == "failed"
        assert s4["error_message"] is not None

        # Stages 5 through 8 must be skipped
        for s in data["pipeline_stages"][4:]:
            assert s["status"] == "skipped"
    finally:
        dashboard_service._model_feature_cols = original_cols


def test_market_only_trace_shows_financial_inputs_not_used():
    """Verifies that Market-Only inference trace explicitly documents that SEC financial features were not used."""
    res = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "model_id": "m_market_only", "as_of_date": "2023-10-18"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["modalities_used"] == ["market_price_volume"]
    assert data["inference_type"] == "fresh_runtime_inference"

    # Stage 2 metadata confirms no SEC facts used
    s2 = data["pipeline_stages"][1]
    assert s2["metadata"]["sec_financial_facts_used"] is False
    assert s2["metadata"]["financial_features_used"] is False
    assert "not used" in s2["explanation"].lower()

    # Stage 3 confirms SEC PIT timing not required
    s3 = data["pipeline_stages"][2]
    assert s3["metadata"]["sec_filing_pit_enforced"] is False

    # Stage 4 confirms 17 technical features and 0 financial features
    s4 = data["pipeline_stages"][3]
    assert s4["metadata"]["technical_features_count"] == 17
    assert s4["metadata"]["financial_features_count"] == 0
    assert s4["metadata"]["financial_features_used"] is False


def test_financial_specialist_trace_exposes_sec_facts_and_pit_status():
    """Verifies that Model 2 exposes authentic SEC XBRL facts, PIT filing diagnostics, and 15 fundamental features."""
    res = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "model_id": "m_financial_specialist", "as_of_date": "2023-10-18"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "available"
    assert data["inference_type"] == "archived_historical_prediction"
    assert data["modalities_used"] == ["sec_xbrl_financial_reports"]

    # Stage 2: SEC XBRL facts retrieval
    s2 = data["pipeline_stages"][1]
    assert "SEC XBRL Financial Facts Retrieval" in s2["stage_name"]
    assert s2["status"] == "completed"
    assert s2["metadata"]["facts_count"] > 1000  # AAPL has ~1984 facts before cutoff
    assert s2["metadata"]["latest_form"] in ("10-K", "10-Q")
    assert s2["metadata"]["market_technical_indicators_used"] is False

    # Stage 3: PIT filing eligibility & staleness diagnostics
    s3 = data["pipeline_stages"][2]
    assert "Point-in-Time SEC Filing Eligibility" in s3["stage_name"]
    assert s3["status"] == "completed"
    assert s3["metadata"]["zero_lookahead_verified"] is True
    assert s3["metadata"]["filing_age_days"] is not None
    assert s3["metadata"]["is_stale_180"] is False

    # Stage 4: 17 Fundamental Financial Features
    s4 = data["pipeline_stages"][3]
    assert "SEC Financial Reports Feature Engineering" in s4["stage_name"]
    assert s4["status"] == "completed"
    assert s4["metadata"]["required_feature_count"] == 17
    assert s4["metadata"]["technical_features_count"] == 0
    assert s4["metadata"]["financial_features_count"] == 17
    assert len(s4["metadata"]["financial_features"]) == 17
    assert s4["metadata"]["missing_feature_count"] == 0

    # Stage 7: Truthful archive lookup (never labeled live inference)
    s7 = data["pipeline_stages"][6]
    assert "Historical Prediction Archive Lookup" in s7["stage_name"]
    assert s7["status"] == "completed"
    assert s7["metadata"]["inference_mode"] == "archived_historical_record"
    assert s7["metadata"]["is_live_inference"] is False


def test_combined_model_trace_exposes_both_market_and_financial_inputs():
    """Verifies that Model 3 exposes both market OHLCV and SEC financial inputs across all layers."""
    res = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "model_id": "m_combined", "as_of_date": "2023-10-18"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "available"
    assert data["modalities_used"] == ["market_price_volume", "sec_xbrl_financial_reports"]

    # Stage 2: Multi-Modal Data Retrieval
    s2 = data["pipeline_stages"][1]
    assert "Multi-Modal Data Retrieval" in s2["stage_name"]
    assert s2["metadata"]["both_modalities_present"] is True
    assert s2["metadata"]["close_price"] > 0
    assert s2["metadata"]["facts_count"] > 1000

    # Stage 3: Dual PIT Safeguards
    s3 = data["pipeline_stages"][2]
    assert "Multi-Modal Eligibility" in s3["stage_name"]
    assert s3["metadata"]["zero_lookahead_verified"] is True

    # Stage 4: 32 Combined Features (15 market + 17 financial)
    s4 = data["pipeline_stages"][3]
    assert "Combined Multi-Modal Feature Engineering" in s4["stage_name"]
    assert s4["metadata"]["required_feature_count"] == 32
    assert s4["metadata"]["technical_features_count"] == 15
    assert s4["metadata"]["financial_features_count"] == 17

    # Stage 7: Archive Lookup
    s7 = data["pipeline_stages"][6]
    assert s7["metadata"]["inference_mode"] == "archived_historical_record"
    assert s7["metadata"]["is_live_inference"] is False


def test_missing_sec_facts_or_missing_archive_reported_honestly_without_fallback():
    """Verifies that missing archive dates or missing SEC facts return unavailable and never substitute a market prediction."""
    res = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "model_id": "m_financial_specialist", "as_of_date": "2026-10-24"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "unavailable"
    assert data["inference_type"] == "unavailable"
    assert data["predicted_forward_return"] is None
    # Never substitutes market-only prediction
    assert data["predicted_forward_return_pct"] is None


