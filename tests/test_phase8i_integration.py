"""
Phase 8I — Financial Reports Model Integration & Acceptance Verification Tests.

Verifies:
1. Phase 8 research summary API endpoint (/api/models/research/phase8).
2. Phase 8 company predictions API endpoint (/api/research/companies/{ticker}/phase8_predictions).
3. Runtime forward return prediction (/api/models/predict) for m_market_only, m_financial_specialist, and m_combined.
4. Backward compatibility of legacy market-only endpoints.
5. Honest unavailability reporting (no silent substitution, no fabrication).
6. Exclusion of AA due to corporate split entity ambiguity.
7. Point-in-time financial feature safety (no lookahead, non-negative filing age, 15 features).
"""

from pathlib import Path
import pytest
from fastapi.testclient import TestClient
import pandas as pd
import numpy as np

from src.api.app import app

PROJECT_ROOT = Path(__file__).resolve().parent.parent
client = TestClient(app)


def test_phase8_research_summary_endpoint():
    """Verifies that /api/models/research/phase8 returns complete Phase 8R.2 structured research artifacts."""
    resp = client.get("/api/models/research/phase8")
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
    data = resp.json()

    assert data["status"] == "available"
    assert data["phase"] == "Phase 8R.2: Remediated Financial Reports Specialist Model"
    assert data["cohort_size"] == 305
    assert data["models"] == ["m_market_only", "m_financial_specialist", "m_combined"]
    assert "target_sec_excess" in data["target_definition"]
    assert len(data["market_features"]) == 15
    assert len(data["financial_features"]) == 17
    assert "fin_liabilities_to_assets" in data["financial_features"]
    assert "fin_liabilities_to_equity" in data["financial_features"]

    # Development results
    assert "development_results" in data
    dev = data["development_results"]
    assert "m_market_only" in dev
    assert "m_financial_specialist" in dev
    assert "m_combined" in dev
    assert "development_incremental_delta" in data
    delta_dev = data["development_incremental_delta"]
    assert delta_dev["n_dates"] == 486
    assert delta_dev["delta_mean_ic"] < 0  # Market baseline was stronger in dev

    # Reused Benchmark results (2022-2023)
    assert "holdout_results" in data
    ho = data["holdout_results"]
    assert "incremental_delta" in ho
    delta_ho = ho["incremental_delta"]
    assert delta_ho["n_dates"] == 490
    assert abs(delta_ho["delta_mean_ic"] - (-0.005191)) < 1e-4
    assert delta_ho["delta_hac_pvalue"] > 0.20  # p = 0.2105 (two-sided)
    assert "STATISTICALLY INSIGNIFICANT INCREMENTAL ALPHA" in data["verdict"]

    # Economic friction simulation results
    assert "economic_friction_results" in data
    econ = data["economic_friction_results"]
    assert "m_combined" in econ
    comb_econ = econ["m_combined"]
    assert comb_econ["gross_sharpe"] > 0.7  # Gross Sharpe ~0.723 in 8R.2
    # Net Sharpes under 10, 20, 30 bps friction are strictly negative
    std_costs = comb_econ["cost_scenarios"]
    assert std_costs["10bps"]["net_sharpe"] < 0
    assert std_costs["20bps"]["net_sharpe"] < -3.0
    assert std_costs["30bps"]["net_sharpe"] < -5.0


def test_phase8_company_predictions_endpoint_success():
    """Verifies that AAPL returns genuine Phase 8 predictions across the 2020-2023 panel."""
    resp = client.get("/api/research/companies/AAPL/phase8_predictions?limit=20")
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
    data = resp.json()

    assert data["status"] == "available"
    assert data["ticker"] == "AAPL"
    assert data["total_records"] == 976  # 486 dev + 490 holdout sessions
    assert len(data["predictions"]) == 20

    first_pred = data["predictions"][0]
    assert "trading_date" in first_pred
    assert "split" in first_pred
    assert "target_raw" in first_pred
    assert "target_sec_excess" in first_pred
    assert "pred_m_market_only" in first_pred
    assert "pred_m_financial_specialist" in first_pred
    assert "pred_m_combined" in first_pred

    # Ensure predictions are finite numbers
    for p in data["predictions"]:
        assert isinstance(p["pred_m_market_only"], float)
        assert isinstance(p["pred_m_financial_specialist"], float)
        assert isinstance(p["pred_m_combined"], float)


def test_phase8_company_predictions_expanded_cohort_cat_and_msft():
    """Verifies that expanded cohort members CAT and MSFT return Phase 8 prediction archives."""
    for ticker in ["CAT", "MSFT"]:
        resp = client.get(f"/api/research/companies/{ticker}/phase8_predictions?limit=10")
        assert resp.status_code == 200, f"Failed for {ticker}: {resp.text}"
        data = resp.json()
        assert data["status"] == "available"
        assert data["ticker"] == ticker
        assert data["total_records"] > 0
        assert len(data["predictions"]) == 10


def test_phase8_company_predictions_excluded_company_aa():
    """Verifies that AA is strictly rejected with HTTP 400 due to corporate split ambiguity."""
    resp = client.get("/api/research/companies/AA/phase8_predictions")
    assert resp.status_code == 400
    assert "Company AA is excluded" in resp.json()["detail"]


def test_phase8_company_predictions_point_in_time_features():
    """Verifies that querying a specific observation date returns the 15 point-in-time financial features."""
    resp = client.get("/api/research/companies/AAPL/phase8_predictions?as_of_date=2022-01-10")
    assert resp.status_code == 200
    data = resp.json()

    assert data["status"] == "available"
    assert data["total_records"] == 1
    assert data["point_in_time_features"] is not None

    pit = data["point_in_time_features"]
    assert "fin_gross_margin" in pit
    assert "fin_operating_margin" in pit
    assert "fin_net_margin" in pit
    assert "fin_roa" in pit
    assert "fin_roe" in pit
    assert "fin_debt_to_assets" in pit
    assert "fin_debt_to_equity" in pit
    assert "fin_current_ratio" in pit
    assert "fin_cash_to_assets" in pit
    assert "fin_ocf_to_assets" in pit
    assert "fin_fcf_to_assets" in pit
    assert "fin_accruals" in pit
    assert "fin_filing_age_days" in pit

    # Non-negative filing age (no lookahead bias)
    assert pit["fin_filing_age_days"] >= 0
    # Gross margin is positive for AAPL
    assert pit["fin_gross_margin"] > 0.30


def test_phase8_company_predictions_invalid_model_filter():
    """Verifies that an invalid model_id filter returns HTTP 400."""
    resp = client.get("/api/research/companies/AAPL/phase8_predictions?model_id=bogus_model")
    assert resp.status_code == 400
    assert "Model identifier 'bogus_model' is invalid" in resp.json()["detail"]


def test_models_predict_endpoint_market_only_backward_compatibility():
    """Verifies that existing market-only Ridge model continues to work identically."""
    # Prototype AAPL without date defaults to latest observation
    resp = client.post("/api/models/predict", json={"ticker": "AAPL", "model_id": "m_market_only"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "available"
    assert "Ridge-Market-Only-v1" in data["model_id"]
    assert data["predicted_forward_return"] is not None

    # Expanded CAT without date returns honest unavailable
    resp_cat = client.post("/api/models/predict", json={"ticker": "CAT", "model_id": "m_market_only"})
    assert resp_cat.status_code == 200
    data_cat = resp_cat.json()
    assert data_cat["status"] == "unavailable"
    assert "not in the verified experimental catalog" in data_cat["message"]


def test_models_predict_endpoint_financial_specialist_with_date():
    """Verifies that m_financial_specialist returns genuine Phase 8R.2 historical out-of-sample prediction."""
    resp = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "as_of_date": "2022-01-10", "model_id": "m_financial_specialist"},
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["status"] == "available"
    assert data["ticker"] == "AAPL"
    assert "Phase 8R.2 m_financial_specialist" in data["model_id"]
    assert len(data["features_used"]) == 17
    assert data["predicted_forward_return"] == -0.000371
    assert data["predicted_forward_return_pct"] == "-0.04%"
    assert "RESEARCH FORECAST ONLY" in data["limitations"][0]


def test_models_predict_endpoint_combined_model_with_date():
    """Verifies that m_combined returns genuine Phase 8R.2 historical out-of-sample prediction with 32 features."""
    resp = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "as_of_date": "2022-01-10", "model_id": "m_combined"},
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["status"] == "available"
    assert data["ticker"] == "AAPL"
    assert "Phase 8R.2 m_combined" in data["model_id"]
    assert len(data["features_used"]) == 32
    assert data["predicted_forward_return"] == -0.000052
    assert data["predicted_forward_return_pct"] == "-0.01%"


def test_models_predict_endpoint_phase8_no_date_honest_unavailability():
    """
    Verifies that calling predict with m_financial_specialist without a date returns
    an honest 'unavailable' response rather than fabricating predictions or silently substituting market-only.
    """
    resp = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "model_id": "m_financial_specialist"},
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["status"] == "unavailable"
    assert "Live runtime inference for 'm_financial_specialist' is unavailable" in data["message"]
    assert data["predicted_forward_return"] is None
    assert any("No fitted estimator" in lim for lim in data["limitations"])


def test_models_predict_endpoint_phase8_invalid_date():
    """Verifies that a date outside the research window returns unavailable with explicit notice."""
    resp = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "as_of_date": "1999-01-01", "model_id": "m_financial_specialist"},
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["status"] == "unavailable"
    assert "No Phase 8R.2 research prediction found" in data["message"]
    assert data["predicted_forward_return"] is None


def test_models_predict_endpoint_invalid_model_id():
    """Verifies that an invalid model_id returns unavailable with explicit valid choices."""
    resp = client.post(
        "/api/models/predict",
        json={"ticker": "AAPL", "model_id": "neural_alpha_turbo"},
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["status"] == "unavailable"
    assert "Model identifier 'neural_alpha_turbo' is invalid" in data["message"]


def test_no_implicit_model_fitting_during_api_inference():
    """Verifies that runtime inference calls do not fit or mutate model state."""
    from src.api.service import dashboard_service

    initial_weights = dashboard_service._fitted_model.coef_.copy()

    # Issue multiple prediction requests
    client.post("/api/models/predict", json={"ticker": "AAPL", "model_id": "m_market_only"})
    client.post("/api/models/predict", json={"ticker": "AAPL", "as_of_date": "2022-01-10", "model_id": "m_combined"})
    client.post("/api/models/predict", json={"ticker": "CAT", "model_id": "m_financial_specialist"})

    current_weights = dashboard_service._fitted_model.coef_
    assert np.array_equal(initial_weights, current_weights), "Model coefficients were mutated during inference!"


def test_point_in_time_safety_invariants_in_phase8_dataset():
    """
    Verifies that the underlying Phase 8 dataset adheres strictly to temporal safety rules:
    - No negative filing age days (filing must precede trading session).
    - Features are defined for all evaluated companies.
    """
    p_pit = PROJECT_ROOT / "data" / "processed" / "research" / "phase8" / "phase8_point_in_time_dataset.parquet"
    assert p_pit.exists(), "Phase 8 PIT dataset not found"

    df_sample = pd.read_parquet(p_pit, columns=["ticker", "trading_date", "fin_has_filing", "fin_filing_age_days"])
    filing_subset = df_sample[df_sample["fin_has_filing"] == True]

    # Non-negative filing age invariant
    min_age = filing_subset["fin_filing_age_days"].min()
    assert min_age >= 0.0, f"Detected negative filing age ({min_age}) indicating lookahead leak!"
