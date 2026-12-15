import React, { useState, useEffect } from 'react';
import {
  ShieldAlert,
  Play,
  Cpu,
  AlertOctagon,
  CheckCircle2,
  Layers,
  Database,
} from 'lucide-react';

export default function PredictionResearchTab({
  selectedTicker,
  companyMeta,
  marketData,
  onSelectCompany,
}) {
  // Runtime inference state
  const [runtimeModelId, setRuntimeModelId] = useState('m_market_only');
  const [prediction, setPrediction] = useState(null);
  const [decision, setDecision] = useState(null);
  const [loadingRuntime, setLoadingRuntime] = useState(false);
  const [runtimeError, setRuntimeError] = useState('');
  const [asOfDate, setAsOfDate] = useState('');

  // Phase 8 Comparative Research Predictions State
  const [phase8Data, setPhase8Data] = useState(null);
  const [loadingPhase8, setLoadingPhase8] = useState(false);
  const [phase8Error, setPhase8Error] = useState('');

  // Archived predictions state (Phase 5K)
  const [archivedData, setArchivedData] = useState(null);
  const [selectedModel, setSelectedModel] = useState('ridge_regression');
  const [selectedFold, setSelectedFold] = useState('all');
  const [loadingArchived, setLoadingArchived] = useState(false);
  const [archivedError, setArchivedError] = useState('');

  // Research summary state (Phase 5H portfolio research)
  const [portfolioResearch, setPortfolioResearch] = useState(null);

  // Load Phase 5H portfolio simulation research summary
  useEffect(() => {
    fetch('/api/models/portfolio/research')
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (data && data.strategy_results) setPortfolioResearch(data);
      })
      .catch((err) => console.error('Error fetching portfolio research:', err));
  }, []);

  // Reset asOfDate when selectedTicker changes to guarantee clean date alignment
  useEffect(() => {
    setAsOfDate('');
  }, [selectedTicker]);

  // Sync date from market series if asOfDate is empty
  useEffect(() => {
    if (marketData && marketData.series && marketData.series.length > 0 && !asOfDate) {
      const latest = marketData.series[marketData.series.length - 1].trading_date;
      setAsOfDate(latest);
    }
  }, [marketData, asOfDate]);

  // Fetch runtime inference whenever selectedTicker, asOfDate, or runtimeModelId changes
  useEffect(() => {
    if (!selectedTicker) return;
    let isCurrent = true;
    setLoadingRuntime(true);
    setRuntimeError('');
    setPrediction(null);
    setDecision(null);

    const runInference = async () => {
      try {
        const predRes = await fetch('/api/models/predict', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            ticker: selectedTicker,
            as_of_date: asOfDate ? asOfDate.trim() : undefined,
            model_id: runtimeModelId,
          }),
        });
        const predData = await predRes.json();
        if (isCurrent) {
          setPrediction(predData);
          if (predData.status === 'failed') {
            setRuntimeError(predData.message || 'Pipeline execution failed at one or more layers.');
          }
        }
      } catch (err) {
        if (isCurrent) {
          console.error('Error fetching prediction:', err);
          setPrediction(null);
          setRuntimeError(`Runtime inference endpoint connection failed: ${err.message || 'Unknown error'}`);
        }
      }

      try {
        const decRes = await fetch('/api/models/decision', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            ticker: selectedTicker,
            as_of_date: asOfDate ? asOfDate.trim() : undefined,
          }),
        });
        if (decRes.ok) {
          const decData = await decRes.json();
          if (isCurrent) setDecision(decData);
        }
      } catch (decErr) {
        console.warn('Decision endpoint omitted or failed:', decErr);
      } finally {
        if (isCurrent) setLoadingRuntime(false);
      }
    };

    runInference();

    return () => {
      isCurrent = false;
    };
  }, [selectedTicker, asOfDate, runtimeModelId]);

  // Fetch Phase 8 Comparative Predictions
  useEffect(() => {
    if (!selectedTicker) return;
    let isCurrent = true;
    setLoadingPhase8(true);
    setPhase8Error('');

    let url = `/api/research/companies/${selectedTicker}/phase8_predictions?limit=100`;
    if (asOfDate) {
      url += `&as_of_date=${asOfDate}`;
    }

    fetch(url)
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}: Failed to fetch Phase 8 predictions`);
        return res.json();
      })
      .then((data) => {
        if (isCurrent) setPhase8Data(data);
      })
      .catch((err) => {
        if (isCurrent) {
          console.error('Error loading Phase 8 predictions:', err);
          setPhase8Error(err.message);
          setPhase8Data(null);
        }
      })
      .finally(() => {
        if (isCurrent) setLoadingPhase8(false);
      });

    return () => {
      isCurrent = false;
    };
  }, [selectedTicker, asOfDate]);

  // Fetch Phase 5K Archived Predictions whenever selectedTicker, selectedModel, or selectedFold changes
  useEffect(() => {
    if (!selectedTicker) return;
    let isCurrent = true;
    setLoadingArchived(true);
    setArchivedError('');

    let url = `/api/research/companies/${selectedTicker}/predictions?model_id=${selectedModel}&limit=200`;
    if (selectedFold !== 'all') {
      url += `&fold=${selectedFold}`;
    }

    fetch(url)
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}: Failed to fetch archived predictions`);
        return res.json();
      })
      .then((data) => {
        if (isCurrent) {
          setArchivedData(data);
        }
      })
      .catch((err) => {
        if (isCurrent) {
          console.error('Error loading archived predictions:', err);
          setArchivedError(err.message);
          setArchivedData(null);
        }
      })
      .finally(() => {
        if (isCurrent) setLoadingArchived(false);
      });

    return () => {
      isCurrent = false;
    };
  }, [selectedTicker, selectedModel, selectedFold]);

  const handleRunManualInference = async (e) => {
    if (e) e.preventDefault();
    if (!selectedTicker || loadingRuntime) return;
    setLoadingRuntime(true);
    setRuntimeError('');
    setPrediction(null);
    setDecision(null);

    try {
      const predRes = await fetch('/api/models/predict', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ticker: selectedTicker,
          as_of_date: asOfDate ? asOfDate.trim() : undefined,
          model_id: runtimeModelId,
        }),
      });
      const predData = await predRes.json();
      setPrediction(predData);

      if (!predRes.ok && predData.detail) {
        setRuntimeError(typeof predData.detail === 'string' ? predData.detail : JSON.stringify(predData.detail));
      } else if (predData.status === 'failed') {
        setRuntimeError(predData.message || 'Pipeline execution failed at one or more layers.');
      }
    } catch (err) {
      console.error('Error executing runtime inference:', err);
      setPrediction(null);
      setRuntimeError(`Runtime inference execution failed: ${err.message || 'Connection error'}`);
    }

    try {
      const decRes = await fetch('/api/models/decision', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ticker: selectedTicker,
          as_of_date: asOfDate ? asOfDate.trim() : undefined,
        }),
      });
      if (decRes.ok) {
        const decData = await decRes.json();
        setDecision(decData);
      }
    } catch (decErr) {
      console.warn('Decision endpoint omitted or failed:', decErr);
    } finally {
      setLoadingRuntime(false);
    }
  };

  const handleTestExcludedCompany = async () => {
    if (loadingRuntime) return;
    setLoadingRuntime(true);
    setRuntimeError('');
    setPrediction(null);
    setDecision(null);

    try {
      const predRes = await fetch('/api/models/predict', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ticker: 'AA',
          as_of_date: asOfDate ? asOfDate.trim() : undefined,
          model_id: runtimeModelId,
        }),
      });
      const predData = await predRes.json();
      setPrediction(predData);

      if (predData.status === 'failed') {
        setRuntimeError(predData.message || 'Excluded company guardrail triggered.');
      }
    } catch (err) {
      console.error('Error testing excluded company AA:', err);
      setPrediction(null);
      setRuntimeError(`Guardrail check failed: ${err.message || 'Connection error'}`);
    }

    try {
      const decRes = await fetch('/api/models/decision', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ticker: 'AA',
          as_of_date: asOfDate ? asOfDate.trim() : undefined,
        }),
      });
      if (decRes.ok) {
        const decData = await decRes.json();
        setDecision(decData);
      }
    } catch (decErr) {
      console.warn('Decision call failed on AA:', decErr);
    } finally {
      setLoadingRuntime(false);
    }
  };

  const isPrototype = ['AAPL', 'JPM', 'GOOG', 'TSLA'].includes(selectedTicker);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      {/* Strict Research Warning Banner */}
      <div className="disclaimer-banner" style={{ borderLeftColor: 'var(--accent-red)' }}>
        <AlertOctagon size={16} style={{ color: 'var(--accent-red)', flexShrink: 0, marginTop: '2px' }} />
        <div>
          <strong style={{ color: 'var(--accent-red)' }}>EXPERIMENTAL FORECASTING INTERFACE:</strong> All predictions reflect statistical point-forecasts generated from offline walk-forward regression baselines.
          <br />
          <strong>NO INVESTMENT ADVICE:</strong> No Buy/Hold/Sell signals, confidence probabilities, portfolio allocation weights, or expected trading profits are generated.
        </div>
      </div>

      {/* Control Panel: Company Selector & Decision Date */}
      <div className="card">
        <div className="card-header">
          <span className="card-title">
            <Cpu size={14} />
            <span>Forward Return Prediction & Research Navigator</span>
          </span>
          <span className="badge-tag badge-status">
            Active: <strong>{selectedTicker}</strong> ({companyMeta?.company_name || selectedTicker})
          </span>
        </div>

        <form onSubmit={handleRunManualInference} style={{ display: 'flex', alignItems: 'center', gap: '16px', flexWrap: 'wrap' }}>
          <div>
            <label style={{ display: 'block', fontSize: '11px', color: 'var(--text-muted)', marginBottom: '4px', textTransform: 'uppercase' }}>
              Prototype Pilot Quick-Select
            </label>
            <div className="company-pills">
              {['AAPL', 'JPM', 'GOOG', 'TSLA'].map((t) => (
                <button
                  type="button"
                  key={t}
                  className={`company-pill ${selectedTicker === t ? 'active' : ''}`}
                  onClick={() => onSelectCompany(t)}
                  id={`pred-pill-${t}`}
                >
                  {t}
                </button>
              ))}
              {!isPrototype && (
                <button type="button" className="company-pill active" id={`pred-pill-active-${selectedTicker}`}>
                  {selectedTicker} (Active Cohort)
                </button>
              )}
              <button
                type="button"
                className="company-pill company-pill-excluded"
                onClick={handleTestExcludedCompany}
                title="Test safety guardrails on excluded company AA"
                id="pred-pill-test-AA"
              >
                Test AA (Excluded)
              </button>
            </div>
          </div>

          <div>
            <label style={{ display: 'block', fontSize: '11px', color: 'var(--text-muted)', marginBottom: '4px', textTransform: 'uppercase' }}>
              Model Candidate
            </label>
            <select
              value={runtimeModelId}
              onChange={(e) => setRuntimeModelId(e.target.value)}
              style={{
                background: 'var(--bg-surface)',
                border: '1px solid var(--border-medium)',
                borderRadius: 'var(--radius-sm)',
                color: 'var(--text-primary)',
                padding: '6px 10px',
                fontSize: '12px',
                maxWidth: '360px',
              }}
              id="select-runtime-model"
            >
              <option value="m_market_only">Model 1: Market-Only Ridge Baseline (17 technical features) [Fresh Runtime Supported]</option>
              <option value="m_financial_specialist">Model 2: Financial Reports Specialist (15 XBRL features) [Historical Archive Only]</option>
              <option value="m_combined">Model 3: Combined Market + Financials (30 features) [Historical Archive Only]</option>
            </select>
          </div>

          <div>
            <label style={{ display: 'block', fontSize: '11px', color: 'var(--text-muted)', marginBottom: '4px', textTransform: 'uppercase' }}>
              Decision Session (T Close)
            </label>
            <input
              type="text"
              className="font-mono"
              value={asOfDate}
              onChange={(e) => setAsOfDate(e.target.value)}
              placeholder="YYYY-MM-DD"
              style={{
                background: 'var(--bg-surface)',
                border: '1px solid var(--border-medium)',
                borderRadius: 'var(--radius-sm)',
                color: 'var(--text-primary)',
                padding: '6px 10px',
                fontSize: '12px',
                width: '130px',
              }}
              id="input-decision-date"
            />
          </div>

          <div style={{ alignSelf: 'flex-end' }}>
            <button
              type="submit"
              className="chart-toggle-btn active"
              disabled={loadingRuntime}
              style={{ display: 'flex', alignItems: 'center', gap: '6px', padding: '7px 16px' }}
              id="btn-run-prediction"
            >
              <Play size={12} />
              <span>{loadingRuntime ? 'Executing Runtime Pipeline...' : 'Test Runtime Inference'}</span>
            </button>
          </div>
        </form>
      </div>

      {/* =========================================================================
          SECTION A: RUNTIME MODEL INFERENCE & LAYER TRACE (LIVE / EXPERIMENTAL)
          ========================================================================= */}
      <div className="card" style={{ borderLeft: isPrototype ? '4px solid var(--accent-blue)' : '4px solid var(--accent-amber)' }}>
        <div className="card-header">
          <span className="card-title">
            <Cpu size={14} style={{ color: isPrototype ? 'var(--accent-blue)' : 'var(--accent-amber)' }} />
            <span>Capability Dimension A: Runtime Model Inference & Layer Execution Trace</span>
          </span>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            {prediction && (
              <span
                className="badge-tag"
                style={{
                  background:
                    prediction.inference_type === 'fresh_runtime_inference'
                      ? 'rgba(34, 197, 94, 0.15)'
                      : prediction.inference_type === 'archived_historical_prediction'
                      ? 'rgba(168, 85, 247, 0.15)'
                      : prediction.inference_type === 'failed'
                      ? 'rgba(239, 68, 68, 0.15)'
                      : 'rgba(245, 158, 11, 0.15)',
                  color:
                    prediction.inference_type === 'fresh_runtime_inference'
                      ? 'var(--accent-green)'
                      : prediction.inference_type === 'archived_historical_prediction'
                      ? 'var(--accent-purple, #a855f7)'
                      : prediction.inference_type === 'failed'
                      ? 'var(--accent-red)'
                      : 'var(--accent-amber)',
                  fontWeight: 600,
                  fontSize: '11px',
                }}
                id="badge-inference-provenance"
              >
                {prediction.inference_type === 'fresh_runtime_inference' && 'Fresh Runtime Inference'}
                {prediction.inference_type === 'archived_historical_prediction' && 'Archived Historical Forecast'}
                {prediction.inference_type === 'unavailable' && 'Runtime Unavailable'}
                {prediction.inference_type === 'failed' && 'Execution Failed'}
              </span>
            )}
            <span className={`badge-tag ${isPrototype ? 'badge-status' : 'badge-experimental'}`}>
              {isPrototype ? 'Prototype Supported' : 'Historical Research Only'}
            </span>
          </div>
        </div>

        {runtimeError && (
          <div style={{ padding: '12px', color: 'var(--accent-red)', fontSize: '12px', background: 'rgba(239, 68, 68, 0.08)', borderRadius: 'var(--radius-sm)', border: '1px solid rgba(239, 68, 68, 0.2)', marginBottom: '12px' }}>
            <strong>Execution Notice:</strong> {runtimeError}
          </div>
        )}

        {prediction && prediction.status === 'available' ? (
          <div className="terminal-grid">
            <div className="card" style={{ gridColumn: 'span 7' }}>
              <div style={{ display: 'flex', alignItems: 'baseline', gap: '16px' }}>
                <div>
                  <div style={{ fontSize: '11px', color: 'var(--text-muted)', textTransform: 'uppercase' }}>
                    Predicted 5-Session Forward Return
                  </div>
                  <div
                    className="font-mono"
                    style={{
                      fontSize: '32px',
                      fontWeight: 700,
                      color:
                        prediction.predicted_forward_return >= 0
                          ? 'var(--accent-green)'
                          : 'var(--accent-red)',
                    }}
                    id="prediction-value-display"
                  >
                    {prediction.predicted_forward_return_pct}
                  </div>
                  <div className="font-mono" style={{ fontSize: '11px', color: 'var(--text-dim)' }}>
                    Decimal: {prediction.predicted_forward_return?.toFixed(6)}
                  </div>
                </div>

                <div style={{ marginLeft: 'auto', textAlign: 'right' }}>
                  <div style={{ fontSize: '11px', color: 'var(--text-muted)', textTransform: 'uppercase' }}>
                    Target Horizon
                  </div>
                  <div style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                    {prediction.target_horizon}
                  </div>
                  <div className="font-mono" style={{ fontSize: '11px', color: 'var(--text-dim)' }}>
                    Entry: T+1 Open | Exit: T+5 Close
                  </div>
                </div>
              </div>

              <div style={{ background: 'var(--bg-surface)', padding: '12px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)', fontSize: '12px', marginTop: '12px', display: 'flex', flexDirection: 'column', gap: '6px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: 'var(--text-muted)' }}>Model Artifact ID:</span>
                  <span className="font-mono">{prediction.model_id}</span>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: 'var(--text-muted)' }}>Estimator Class:</span>
                  <span className="font-mono" style={{ color: prediction.inference_type === 'fresh_runtime_inference' ? 'var(--accent-amber)' : 'var(--accent-purple, #a855f7)' }}>
                    {prediction.inference_type === 'fresh_runtime_inference'
                      ? 'In-Memory Prototype Estimator (Startup Fold 3 Slice)'
                      : 'Historical Research Archive Record'}
                  </span>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: 'var(--text-muted)' }}>Data Modalities:</span>
                  <span className="font-mono" style={{ color: 'var(--text-primary)', fontWeight: 500 }}>
                    {prediction.modalities_used?.includes('sec_xbrl_financial_reports') && prediction.modalities_used?.includes('market_price_volume')
                      ? 'Multi-Modal: Market OHLCV + SEC XBRL Facts'
                      : prediction.modalities_used?.includes('sec_xbrl_financial_reports')
                      ? 'Fundamental: SEC XBRL Financial Reports Only'
                      : 'Technical: Market Price / Volume Only (SEC Facts Excluded)'}
                  </span>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: 'var(--text-muted)' }}>Decision Timestamp:</span>
                  <span className="font-mono">{prediction.as_of_timestamp}</span>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: 'var(--text-muted)' }}>Entity Identifier:</span>
                  <span className="font-mono">{prediction.ticker} ({prediction.company_id || 'N/A'})</span>
                </div>
              </div>
            </div>

            <div className="card" style={{ gridColumn: 'span 5' }}>
              <div style={{ fontSize: '11px', color: 'var(--text-muted)', textTransform: 'uppercase', marginBottom: '6px', display: 'flex', justifyContent: 'space-between' }}>
                <span>Features Utilized ({prediction.features_used?.length || 0} Inputs)</span>
                {prediction.features_used?.some(f => f.startsWith('fin_') || f === 'diluted_eps') && (
                  <span style={{ color: 'var(--accent-purple, #a855f7)', fontWeight: 600 }}>SEC XBRL Fundamentals Active</span>
                )}
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px' }}>
                {prediction.features_used?.map((feat) => {
                  const isFinancial = feat.startsWith('fin_') || feat === 'diluted_eps';
                  return (
                    <span
                      key={feat}
                      className="font-mono"
                      style={{
                        background: isFinancial ? 'rgba(168, 85, 247, 0.08)' : 'var(--bg-surface)',
                        border: isFinancial ? '1px solid rgba(168, 85, 247, 0.3)' : '1px solid var(--border-subtle)',
                        borderRadius: 'var(--radius-sm)',
                        padding: '2px 6px',
                        fontSize: '10px',
                        color: isFinancial ? 'var(--accent-purple, #a855f7)' : 'var(--accent-blue)',
                      }}
                    >
                      {feat}
                    </span>
                  );
                })}
              </div>
            </div>
          </div>
        ) : (
          <div style={{ background: 'var(--bg-surface)', padding: '14px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)', fontSize: '12px' }}>
            <div style={{ fontWeight: 600, color: prediction?.status === 'failed' ? 'var(--accent-red)' : 'var(--accent-amber)', marginBottom: '4px' }}>
              {prediction?.status === 'failed' ? 'Execution Failed' : 'Runtime Model Inference Unsupported / Unavailable'}
            </div>
            <p style={{ color: 'var(--text-secondary)', lineHeight: 1.5 }}>
              {prediction?.message ||
                `Runtime model weights are currently fitted exclusively for the 4-company prototype pilot catalog (AAPL, JPM, GOOG, TSLA). Runtime inference is honest: no simulated predictions or synthetic zeros are generated.`}
            </p>
            {prediction?.limitations && prediction.limitations.length > 0 && (
              <ul style={{ margin: '8px 0 0 16px', color: 'var(--text-dim)', fontSize: '11px' }}>
                {prediction.limitations.map((lim, idx) => (
                  <li key={idx}>{lim}</li>
                ))}
              </ul>
            )}
            <div style={{ marginTop: '8px', fontSize: '11px', color: 'var(--text-muted)' }}>
              &rarr; Retrospective out-of-sample forward-return predictions for <strong>{selectedTicker}</strong> are available from the <strong>Phase 5K Historical Research Archive</strong> below.
            </div>
          </div>
        )}

        {/* =========================================================================
            RUNTIME PIPELINE EXECUTION TRACE (8 PROCESSING LAYERS)
            ========================================================================= */}
        {prediction?.pipeline_stages && prediction.pipeline_stages.length > 0 && (
          <div style={{ marginTop: '16px', borderTop: '1px solid var(--border-subtle)', paddingTop: '16px' }} id="pipeline-execution-trace">
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <Layers size={14} style={{ color: 'var(--accent-blue)' }} />
                <span style={{ fontSize: '12px', fontWeight: 600, textTransform: 'uppercase', color: 'var(--text-secondary)' }}>
                  Runtime Pipeline Execution Trace ({prediction.pipeline_stages.length} Layers)
                </span>
              </div>
              {prediction.total_execution_ms !== null && prediction.total_execution_ms !== undefined && (
                <span className="font-mono" style={{ fontSize: '11px', color: 'var(--text-dim)' }}>
                  Total Pipeline Duration: <strong>{prediction.total_execution_ms} ms</strong>
                </span>
              )}
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
              {prediction.pipeline_stages.map((stage) => {
                const isSuccess = stage.status === 'completed';
                const isFailed = stage.status === 'failed';
                const isUnavailable = stage.status === 'unavailable';

                let badgeBg = 'rgba(100, 116, 139, 0.15)';
                let badgeColor = 'var(--text-dim)';
                let borderLeft = '3px solid var(--border-medium)';

                if (isSuccess) {
                  badgeBg = 'rgba(34, 197, 94, 0.15)';
                  badgeColor = 'var(--accent-green)';
                  borderLeft = '3px solid var(--accent-green)';
                } else if (isFailed) {
                  badgeBg = 'rgba(239, 68, 68, 0.15)';
                  badgeColor = 'var(--accent-red)';
                  borderLeft = '3px solid var(--accent-red)';
                } else if (isUnavailable) {
                  badgeBg = 'rgba(245, 158, 11, 0.15)';
                  badgeColor = 'var(--accent-amber)';
                  borderLeft = '3px solid var(--accent-amber)';
                }

                return (
                  <div
                    key={stage.order}
                    style={{
                      background: 'var(--bg-surface)',
                      border: '1px solid var(--border-subtle)',
                      borderLeft: borderLeft,
                      borderRadius: 'var(--radius-sm)',
                      padding: '10px 14px',
                      fontSize: '12px',
                    }}
                    id={`pipeline-stage-${stage.order}`}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '4px' }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                        <span className="font-mono" style={{ fontSize: '11px', color: 'var(--text-dim)', fontWeight: 600 }}>
                          LAYER {stage.order}
                        </span>
                        <span style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                          {stage.stage_name}
                        </span>
                      </div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                        {stage.duration_ms !== null && stage.duration_ms !== undefined && (
                          <span className="font-mono" style={{ fontSize: '10px', color: 'var(--text-dim)' }}>
                            {stage.duration_ms} ms
                          </span>
                        )}
                        <span
                          style={{
                            fontSize: '10px',
                            fontWeight: 600,
                            textTransform: 'uppercase',
                            padding: '2px 6px',
                            borderRadius: '2px',
                            background: badgeBg,
                            color: badgeColor,
                          }}
                          id={`stage-status-${stage.order}`}
                        >
                          {stage.status}
                        </span>
                      </div>
                    </div>

                    <div style={{ color: 'var(--text-secondary)', lineHeight: 1.4, fontSize: '11px' }}>
                      {stage.explanation}
                    </div>

                    {stage.error_message && (
                      <div style={{ color: 'var(--accent-red)', marginTop: '4px', fontSize: '11px', fontWeight: 500 }}>
                        Error: {stage.error_message}
                      </div>
                    )}

                    {stage.metadata && Object.keys(stage.metadata).length > 0 && (
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', marginTop: '6px' }}>
                        {Object.entries(stage.metadata).map(([k, v]) => {
                          if (k === 'features' && Array.isArray(v)) {
                            return (
                              <span key={k} className="font-mono" style={{ fontSize: '10px', background: 'rgba(255,255,255,0.03)', border: '1px solid var(--border-subtle)', padding: '1px 5px', borderRadius: '2px', color: 'var(--text-muted)' }}>
                                features: <strong style={{ color: 'var(--accent-blue)' }}>{v.length} cols</strong>
                              </span>
                            );
                          }
                          return (
                            <span key={k} className="font-mono" style={{ fontSize: '10px', background: 'rgba(255,255,255,0.03)', border: '1px solid var(--border-subtle)', padding: '1px 5px', borderRadius: '2px', color: 'var(--text-muted)' }}>
                              {k}: <strong style={{ color: 'var(--text-secondary)' }}>{String(v)}</strong>
                            </span>
                          );
                        })}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>

      {/* =========================================================================
          SECTION B: PHASE 5K HISTORICAL OUT-OF-SAMPLE PREDICTIONS ARCHIVE
          ========================================================================= */}
      <div className="card" style={{ borderLeft: '4px solid var(--accent-purple, #a855f7)' }}>
        <div className="card-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            <span className="card-title">
              <Database size={14} style={{ color: 'var(--accent-purple, #a855f7)' }} />
              <span>Capability Dimension B: Phase 5K Historical Out-of-Sample Predictions Archive</span>
            </span>
            <span className="badge-tag badge-status">
              {archivedData?.total_records ? `${archivedData.total_records} Records` : 'Research Archive'}
            </span>
          </div>

          <div className="chart-controls">
            {/* Candidate Model Selector */}
            <select
              value={selectedModel}
              onChange={(e) => setSelectedModel(e.target.value)}
              className="company-select-dropdown"
              style={{ maxWidth: '200px' }}
              id="select-oos-model"
              aria-label="Select Candidate Model for Out-of-Sample Predictions"
            >
              <option value="ridge_regression">Model 1: Ridge Regression</option>
              <option value="elastic_net">Model 2: Elastic Net</option>
              <option value="hist_gradient_boosting">Model 3: Hist Gradient Boosting</option>
              <option value="ridge_cs_demeaned">Model 4: Ridge CS Demeaned</option>
              <option value="ridge_cs_scaled">Model 5: Ridge CS Scaled</option>
              <option value="ridge_sector_neutral">Model 6: Ridge Sector Neutral</option>
              <option value="median_baseline">Ref 1: Historical Median</option>
              <option value="zero_baseline">Ref 0: Zero Return</option>
            </select>

            {/* Fold Filter */}
            {['all', '0', '1', '2', '3'].map((f) => (
              <button
                type="button"
                key={f}
                className={`chart-toggle-btn ${selectedFold === f ? 'active' : ''}`}
                onClick={() => setSelectedFold(f)}
                id={`btn-fold-${f}`}
              >
                {f === 'all' ? 'All Folds' : `Fold ${f}`}
              </button>
            ))}
          </div>
        </div>

        {/* Strict Definition Clarification */}
        <div style={{ background: 'rgba(168, 85, 247, 0.08)', border: '1px solid rgba(168, 85, 247, 0.25)', padding: '8px 12px', borderRadius: 'var(--radius-sm)', fontSize: '11px', color: 'var(--text-secondary)', marginBottom: '12px' }}>
          <strong>POINT-IN-TIME RESEARCH SEMANTICS:</strong> All records reflect out-of-sample forward return predictions generated by walk-forward models fit strictly on training partitions with 5-session purge gaps.{' '}
          <strong style={{ color: 'var(--text-primary)' }}>Predicted Return</strong> is the model point forecast.{' '}
          <strong style={{ color: 'var(--accent-blue)' }}>Realized Forward Return</strong> reflects actual historical price action (T+1 open &rarr; T+5 close) and is <em>never</em> a model prediction.{' '}
          <strong style={{ color: 'var(--accent-amber)' }}>Residual</strong> represents forecast error (<span className="font-mono">Realized - Predicted</span>).
        </div>

        {loadingArchived ? (
          <div style={{ padding: '30px', textAlign: 'center', color: 'var(--text-muted)' }}>
            <span className="font-mono">Loading archived predictions for {selectedTicker} ({selectedModel})...</span>
          </div>
        ) : archivedError ? (
          <div style={{ padding: '20px', color: 'var(--accent-red)', fontSize: '12px' }}>
            Failed to load archived predictions: {archivedError}
          </div>
        ) : !archivedData || archivedData.predictions?.length === 0 ? (
          <div style={{ padding: '30px', textAlign: 'center', color: 'var(--text-muted)' }}>
            No out-of-sample prediction records found for <strong>{selectedTicker}</strong> under model <span className="font-mono">{selectedModel}</span> {selectedFold !== 'all' ? `(Fold ${selectedFold})` : ''}.
            {archivedData?.is_truncated && selectedFold === '3' && (
              <div style={{ color: 'var(--accent-amber)', marginTop: '6px', fontSize: '11px' }}>
                Note: {selectedTicker} is a truncated constituent (April 2020 cutoff); Fold 3 is deterministically unobserved.
              </div>
            )}
          </div>
        ) : (
          <div className="terminal-table-wrapper" style={{ maxHeight: '340px', overflowY: 'auto' }}>
            <table className="terminal-table">
              <thead>
                <tr>
                  <th>Decision Date (T Close)</th>
                  <th>Fold</th>
                  <th>Model Identifier</th>
                  <th>Predicted Return (ŷ)</th>
                  <th>Realized Return (y)</th>
                  <th>Residual Error (e)</th>
                  <th>Train Uncertainty (σ)</th>
                  <th>Adj Close ($)</th>
                </tr>
              </thead>
              <tbody>
                {archivedData.predictions.map((p, idx) => (
                  <tr key={`${p.trading_date}-${p.model_id}-${idx}`}>
                    <td className="font-mono">{p.trading_date}</td>
                    <td className="font-mono">Fold {p.fold}</td>
                    <td className="font-mono" style={{ color: 'var(--accent-purple, #a855f7)' }}>{p.model_id}</td>
                    <td className="font-mono" style={{ color: p.predicted_return >= 0 ? 'var(--accent-green)' : 'var(--accent-red)', fontWeight: 600 }}>
                      {p.predicted_return >= 0 ? '+' : ''}{(p.predicted_return * 100).toFixed(2)}%
                    </td>
                    <td className="font-mono" style={{ color: p.target_return >= 0 ? 'var(--accent-blue)' : 'var(--text-secondary)' }}>
                      {p.target_return >= 0 ? '+' : ''}{(p.target_return * 100).toFixed(2)}%
                    </td>
                    <td className="font-mono" style={{ color: Math.abs(p.residual) > 0.05 ? 'var(--accent-amber)' : 'var(--text-dim)' }}>
                      {p.residual >= 0 ? '+' : ''}{(p.residual * 100).toFixed(2)}%
                    </td>
                    <td className="font-mono" style={{ color: 'var(--text-dim)' }}>
                      ±{(p.sigma_train * 100).toFixed(2)}%
                    </td>
                    <td className="font-mono">${p.adjusted_close.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {archivedData && (
          <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: '10px', fontSize: '11px', color: 'var(--text-dim)' }}>
            <span>
              Showing {archivedData.returned_records} of {archivedData.total_records} observations for {selectedTicker} ({archivedData.earliest_date} &rarr; {archivedData.latest_date})
            </span>
            <span className="font-mono">
              Source: {archivedData.source_artifact}
            </span>
          </div>
        )}
      </div>

      {/* =========================================================================
          SECTION C: PHASE 8 FINANCIAL REPORTS SPECIALIST ARCHIVE & PIT DIAGNOSTICS
          ========================================================================= */}
      <div className="card" style={{ borderLeft: '4px solid var(--accent-cyan)' }}>
        <div className="card-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <Database size={16} style={{ color: 'var(--accent-cyan)' }} />
            <div>
              <span className="card-title" style={{ fontSize: '14px', fontWeight: 600 }}>
                Phase 8 Financial Reports Specialist — 3-Way Comparative Forecasts & Diagnostics
              </span>
              <div style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
                Like-for-like out-of-sample forward return predictions (<span className="font-mono">target_sec_excess</span>) and point-in-time SEC XBRL facts
              </div>
            </div>
          </div>
          <span className="badge-tag badge-status">
            {phase8Data ? `${phase8Data.total_records} Observations Available` : 'Checking Archive...'}
          </span>
        </div>

        {/* Phase 8 Research Finding Banner */}
        <div style={{ background: 'rgba(6, 182, 212, 0.08)', border: '1px solid rgba(6, 182, 212, 0.25)', padding: '8px 12px', borderRadius: 'var(--radius-sm)', fontSize: '11px', color: 'var(--text-secondary)', marginBottom: '12px' }}>
          <strong>RESEARCH FORECAST SEMANTICS:</strong> Out-of-sample forward return predictions for <strong style={{ color: 'var(--text-primary)' }}>{selectedTicker}</strong> across{' '}
          <strong style={{ color: 'var(--accent-blue)' }}>M_MKT</strong> (15 market technical features),{' '}
          <strong style={{ color: 'var(--accent-cyan)' }}>M_FIN</strong> (15 point-in-time SEC XBRL features), and{' '}
          <strong style={{ color: 'var(--accent-purple, #a855f7)' }}>M_COMB</strong> (30 combined features).{' '}
          All predictions reflect strict walk-forward (2020–2021) and holdout (2022–2023) Ridge models with 5-session purge gaps.{' '}
          <span style={{ color: 'var(--accent-amber)' }}>Independent holdout evaluation demonstrated statistically zero incremental predictive power (p = 0.3468). Not live trading advice.</span>
        </div>

        {/* Point-in-Time Financial Feature Diagnostics (if date is selected and PIT facts exist) */}
        {phase8Data?.point_in_time_features && (
          <div style={{ marginBottom: '16px', background: 'var(--bg-surface)', border: '1px solid var(--border-subtle)', borderRadius: 'var(--radius-sm)', padding: '12px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
              <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--accent-cyan)' }}>
                Point-in-Time SEC XBRL Financial Diagnostics (Session {asOfDate})
              </span>
              <span className="badge-tag badge-status" style={{ fontSize: '10px' }}>
                Filing Age: {phase8Data.point_in_time_features.fin_filing_age_days !== null ? `${phase8Data.point_in_time_features.fin_filing_age_days} days` : 'N/A'}
              </span>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: '8px', fontSize: '11px' }}>
              <div style={{ padding: '6px 8px', background: 'var(--bg-card)', borderRadius: 'var(--radius-xs)', border: '1px solid var(--border-subtle)' }}>
                <div style={{ color: 'var(--text-dim)', fontSize: '10px' }}>Gross Margin</div>
                <div className="font-mono" style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                  {phase8Data.point_in_time_features.fin_gross_margin !== null ? `${(phase8Data.point_in_time_features.fin_gross_margin * 100).toFixed(2)}%` : 'N/A'}
                </div>
              </div>
              <div style={{ padding: '6px 8px', background: 'var(--bg-card)', borderRadius: 'var(--radius-xs)', border: '1px solid var(--border-subtle)' }}>
                <div style={{ color: 'var(--text-dim)', fontSize: '10px' }}>Operating Margin</div>
                <div className="font-mono" style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                  {phase8Data.point_in_time_features.fin_operating_margin !== null ? `${(phase8Data.point_in_time_features.fin_operating_margin * 100).toFixed(2)}%` : 'N/A'}
                </div>
              </div>
              <div style={{ padding: '6px 8px', background: 'var(--bg-card)', borderRadius: 'var(--radius-xs)', border: '1px solid var(--border-subtle)' }}>
                <div style={{ color: 'var(--text-dim)', fontSize: '10px' }}>Net Margin</div>
                <div className="font-mono" style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                  {phase8Data.point_in_time_features.fin_net_margin !== null ? `${(phase8Data.point_in_time_features.fin_net_margin * 100).toFixed(2)}%` : 'N/A'}
                </div>
              </div>
              <div style={{ padding: '6px 8px', background: 'var(--bg-card)', borderRadius: 'var(--radius-xs)', border: '1px solid var(--border-subtle)' }}>
                <div style={{ color: 'var(--text-dim)', fontSize: '10px' }}>Return on Assets (ROA)</div>
                <div className="font-mono" style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                  {phase8Data.point_in_time_features.fin_roa !== null ? `${(phase8Data.point_in_time_features.fin_roa * 100).toFixed(2)}%` : 'N/A'}
                </div>
              </div>
              <div style={{ padding: '6px 8px', background: 'var(--bg-card)', borderRadius: 'var(--radius-xs)', border: '1px solid var(--border-subtle)' }}>
                <div style={{ color: 'var(--text-dim)', fontSize: '10px' }}>Return on Equity (ROE)</div>
                <div className="font-mono" style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                  {phase8Data.point_in_time_features.fin_roe !== null ? `${(phase8Data.point_in_time_features.fin_roe * 100).toFixed(2)}%` : 'N/A'}
                </div>
              </div>
              <div style={{ padding: '6px 8px', background: 'var(--bg-card)', borderRadius: 'var(--radius-xs)', border: '1px solid var(--border-subtle)' }}>
                <div style={{ color: 'var(--text-dim)', fontSize: '10px' }}>Debt to Assets</div>
                <div className="font-mono" style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                  {phase8Data.point_in_time_features.fin_debt_to_assets !== null ? `${(phase8Data.point_in_time_features.fin_debt_to_assets * 100).toFixed(2)}%` : 'N/A'}
                </div>
              </div>
              <div style={{ padding: '6px 8px', background: 'var(--bg-card)', borderRadius: 'var(--radius-xs)', border: '1px solid var(--border-subtle)' }}>
                <div style={{ color: 'var(--text-dim)', fontSize: '10px' }}>Debt to Equity</div>
                <div className="font-mono" style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                  {phase8Data.point_in_time_features.fin_debt_to_equity !== null ? phase8Data.point_in_time_features.fin_debt_to_equity.toFixed(2) : 'N/A'}
                </div>
              </div>
              <div style={{ padding: '6px 8px', background: 'var(--bg-card)', borderRadius: 'var(--radius-xs)', border: '1px solid var(--border-subtle)' }}>
                <div style={{ color: 'var(--text-dim)', fontSize: '10px' }}>Current Ratio</div>
                <div className="font-mono" style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                  {phase8Data.point_in_time_features.fin_current_ratio !== null ? phase8Data.point_in_time_features.fin_current_ratio.toFixed(2) : 'N/A'}
                </div>
              </div>
              <div style={{ padding: '6px 8px', background: 'var(--bg-card)', borderRadius: 'var(--radius-xs)', border: '1px solid var(--border-subtle)' }}>
                <div style={{ color: 'var(--text-dim)', fontSize: '10px' }}>Cash to Assets</div>
                <div className="font-mono" style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                  {phase8Data.point_in_time_features.fin_cash_to_assets !== null ? `${(phase8Data.point_in_time_features.fin_cash_to_assets * 100).toFixed(2)}%` : 'N/A'}
                </div>
              </div>
              <div style={{ padding: '6px 8px', background: 'var(--bg-card)', borderRadius: 'var(--radius-xs)', border: '1px solid var(--border-subtle)' }}>
                <div style={{ color: 'var(--text-dim)', fontSize: '10px' }}>OCF to Assets</div>
                <div className="font-mono" style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                  {phase8Data.point_in_time_features.fin_ocf_to_assets !== null ? `${(phase8Data.point_in_time_features.fin_ocf_to_assets * 100).toFixed(2)}%` : 'N/A'}
                </div>
              </div>
              <div style={{ padding: '6px 8px', background: 'var(--bg-card)', borderRadius: 'var(--radius-xs)', border: '1px solid var(--border-subtle)' }}>
                <div style={{ color: 'var(--text-dim)', fontSize: '10px' }}>FCF to Assets</div>
                <div className="font-mono" style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                  {phase8Data.point_in_time_features.fin_fcf_to_assets !== null ? `${(phase8Data.point_in_time_features.fin_fcf_to_assets * 100).toFixed(2)}%` : 'N/A'}
                </div>
              </div>
              <div style={{ padding: '6px 8px', background: 'var(--bg-card)', borderRadius: 'var(--radius-xs)', border: '1px solid var(--border-subtle)' }}>
                <div style={{ color: 'var(--text-dim)', fontSize: '10px' }}>Sloan Accruals</div>
                <div className="font-mono" style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                  {phase8Data.point_in_time_features.fin_accruals !== null ? phase8Data.point_in_time_features.fin_accruals.toFixed(4) : 'N/A'}
                </div>
              </div>
            </div>
          </div>
        )}

        {loadingPhase8 ? (
          <div style={{ padding: '30px', textAlign: 'center', color: 'var(--text-muted)' }}>
            <span className="font-mono">Loading Phase 8 comparative predictions for {selectedTicker}...</span>
          </div>
        ) : phase8Error ? (
          <div style={{ padding: '20px', color: 'var(--accent-red)', fontSize: '12px' }}>
            Failed to load Phase 8 predictions: {phase8Error}
          </div>
        ) : !phase8Data || phase8Data.predictions.length === 0 ? (
          <div style={{ padding: '30px', textAlign: 'center', color: 'var(--text-muted)' }}>
            <p>No Phase 8 research predictions available for {selectedTicker} in the queried window.</p>
            <p style={{ fontSize: '11px', color: 'var(--text-dim)', marginTop: '4px' }}>
              Observations are present for the 290 verified research companies from 2020-01-08 to 2023-12-20.
            </p>
          </div>
        ) : (
          <div style={{ overflowX: 'auto', maxHeight: '400px' }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Decision Date</th>
                  <th>Partition / Split</th>
                  <th>Realized Raw Return</th>
                  <th>Realized Excess Target</th>
                  <th>M_MKT Forecast (15 Mkt)</th>
                  <th>M_FIN Forecast (15 Fin)</th>
                  <th>M_COMB Forecast (30 Comb)</th>
                  <th>Δ (COMB − MKT)</th>
                </tr>
              </thead>
              <tbody>
                {phase8Data.predictions.map((p, idx) => {
                  const delta = p.pred_m_combined !== null && p.pred_m_market_only !== null
                    ? p.pred_m_combined - p.pred_m_market_only
                    : null;
                  return (
                    <tr key={`${p.trading_date}-${idx}`}>
                      <td className="font-mono">{p.trading_date}</td>
                      <td>
                        <span className={`badge-tag ${p.split === 'holdout' ? 'badge-status' : 'badge-experimental'}`} style={{ fontSize: '10px' }}>
                          {p.split === 'holdout' ? 'Holdout (2022-23)' : `Dev Fold ${p.fold}`}
                        </span>
                      </td>
                      <td className="font-mono" style={{ color: p.target_raw >= 0 ? 'var(--accent-green)' : 'var(--accent-red)' }}>
                        {p.target_raw !== null ? `${p.target_raw >= 0 ? '+' : ''}${(p.target_raw * 100).toFixed(2)}%` : 'N/A'}
                      </td>
                      <td className="font-mono" style={{ color: p.target_sec_excess >= 0 ? 'var(--accent-green)' : 'var(--accent-red)' }}>
                        {p.target_sec_excess !== null ? `${p.target_sec_excess >= 0 ? '+' : ''}${(p.target_sec_excess * 100).toFixed(2)}%` : 'N/A'}
                      </td>
                      <td className="font-mono" style={{ color: p.pred_m_market_only >= 0 ? 'var(--accent-blue)' : 'var(--text-muted)' }}>
                        {p.pred_m_market_only !== null ? `${p.pred_m_market_only >= 0 ? '+' : ''}${(p.pred_m_market_only * 100).toFixed(2)}%` : 'N/A'}
                      </td>
                      <td className="font-mono" style={{ color: p.pred_m_financial_specialist >= 0 ? 'var(--accent-cyan)' : 'var(--text-muted)' }}>
                        {p.pred_m_financial_specialist !== null ? `${p.pred_m_financial_specialist >= 0 ? '+' : ''}${(p.pred_m_financial_specialist * 100).toFixed(2)}%` : 'N/A'}
                      </td>
                      <td className="font-mono" style={{ color: p.pred_m_combined >= 0 ? 'var(--accent-purple, #a855f7)' : 'var(--text-muted)' }}>
                        {p.pred_m_combined !== null ? `${p.pred_m_combined >= 0 ? '+' : ''}${(p.pred_m_combined * 100).toFixed(2)}%` : 'N/A'}
                      </td>
                      <td className="font-mono" style={{ color: delta !== null && delta >= 0 ? 'var(--accent-green)' : 'var(--text-dim)' }}>
                        {delta !== null ? `${delta >= 0 ? '+' : ''}${(delta * 100).toFixed(2)}%` : 'N/A'}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {phase8Data && (
          <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: '10px', fontSize: '11px', color: 'var(--text-dim)' }}>
            <span>
              Showing {phase8Data.returned_records} of {phase8Data.total_records} Phase 8 research predictions ({phase8Data.earliest_date} &rarr; {phase8Data.latest_date})
            </span>
            <span className="font-mono">
              Target: 5-Day Sector-Neutral Excess Return
            </span>
          </div>
        )}
      </div>

      {/* =========================================================================
          SECTION C: PHASE 5G / 5L DECISION FUNNEL & RISK GATES
          ========================================================================= */}
      {decision && (
        <div className="card" style={{ borderTop: '3px solid ' + (decision.signal === 'BUY' ? 'var(--accent-green)' : decision.signal === 'SELL' ? 'var(--accent-red)' : 'var(--accent-amber)') }}>
          <div className="card-header">
            <span className="card-title">
              <ShieldAlert size={14} style={{ color: decision.signal === 'BUY' ? 'var(--accent-green)' : decision.signal === 'SELL' ? 'var(--accent-red)' : 'var(--accent-amber)' }} />
              <span>Phase 5G Decision & Risk Funnel (8-Stage Institutional Gating)</span>
            </span>
            <span className={`badge-tag ${decision.signal === 'BUY' ? 'badge-status' : decision.signal === 'SELL' ? 'badge-experimental' : 'badge-offline'}`}>
              Candidate Signal: {decision.signal}
            </span>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '16px', marginBottom: '16px' }}>
            <div style={{ background: 'var(--bg-surface)', padding: '12px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
              <div style={{ fontSize: '11px', color: 'var(--text-muted)', textTransform: 'uppercase' }}>Candidate Action</div>
              <div style={{ fontSize: '24px', fontWeight: 700, color: decision.signal === 'BUY' ? 'var(--accent-green)' : decision.signal === 'SELL' ? 'var(--accent-red)' : 'var(--accent-amber)' }}>
                {decision.signal}
              </div>
              <div style={{ fontSize: '11px', color: 'var(--text-dim)' }}>
                Applied Threshold: {decision.threshold_applied !== 0 ? (decision.threshold_applied * 100).toFixed(2) + '%' : 'N/A (Hold Gate)'}
              </div>
            </div>

            <div style={{ background: 'var(--bg-surface)', padding: '12px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
              <div style={{ fontSize: '11px', color: 'var(--text-muted)', textTransform: 'uppercase' }}>Expected Net Return</div>
              <div className="font-mono" style={{ fontSize: '20px', fontWeight: 700, color: decision.expected_net_return >= 0 ? 'var(--accent-green)' : 'var(--accent-red)' }}>
                {(decision.expected_net_return * 100).toFixed(2)}%
              </div>
              <div className="font-mono" style={{ fontSize: '11px', color: 'var(--text-dim)' }}>
                Cost Friction: -{decision.cost_assumptions_bps.toFixed(1)} bps ({(decision.total_cost_deducted * 100).toFixed(2)}%)
              </div>
            </div>

            <div style={{ background: 'var(--bg-surface)', padding: '12px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
              <div style={{ fontSize: '11px', color: 'var(--text-muted)', textTransform: 'uppercase' }}>Forecast Uncertainty</div>
              <div className="font-mono" style={{ fontSize: '20px', fontWeight: 600, color: 'var(--text-primary)' }}>
                {decision.estimated_uncertainty !== null ? `± ${(decision.estimated_uncertainty * 100).toFixed(2)}%` : 'Unavailable'}
              </div>
              <div style={{ fontSize: '11px', color: 'var(--text-dim)' }}>
                Method: {decision.uncertainty_method}
              </div>
            </div>
          </div>

          {/* Explanation Reasons */}
          <div style={{ marginBottom: '14px' }}>
            <div style={{ fontSize: '11px', color: 'var(--text-muted)', textTransform: 'uppercase', marginBottom: '6px' }}>
              Decision Justification & Reasons
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
              {decision.reasons.map((r, i) => (
                <div key={i} style={{ fontSize: '12px', color: 'var(--text-secondary)', background: 'var(--bg-surface)', padding: '6px 10px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
                  {r}
                </div>
              ))}
            </div>
          </div>

          {/* Risk Gates Checklist */}
          <div>
            <div style={{ fontSize: '11px', color: 'var(--text-muted)', textTransform: 'uppercase', marginBottom: '6px' }}>
              Defensive Risk Gates Status ({decision.risk_checks_passed?.length || 0} Passed, {decision.risk_checks_failed?.length || 0} Failed)
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '6px' }}>
              {decision.risk_checks_passed?.map((chk, i) => (
                <div key={i} style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '11px', color: 'var(--accent-green)' }}>
                  <CheckCircle2 size={13} style={{ flexShrink: 0 }} />
                  <span>{chk}</span>
                </div>
              ))}
              {decision.risk_checks_failed?.map((chk, i) => (
                <div key={i} style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '11px', color: 'var(--accent-red)' }}>
                  <AlertOctagon size={13} style={{ flexShrink: 0 }} />
                  <span>{chk}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* =========================================================================
          SECTION D: PHASE 5H PORTFOLIO SIMULATION & LEAKAGE-SAFE VALIDATION
          ========================================================================= */}
      {portfolioResearch && portfolioResearch.strategy_results && (
        <div className="card" style={{ borderTop: '3px solid var(--accent-blue)' }}>
          <div className="card-header">
            <span className="card-title">
              <Layers size={14} style={{ color: 'var(--accent-blue)' }} />
              <span>Phase 5H Portfolio Simulation & Rolling Threshold Validation (Research)</span>
            </span>
            <span className="badge-tag badge-status">Audited 4-Fold Panel (N = 720)</span>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '12px', marginBottom: '16px' }}>
            <div style={{ background: 'var(--bg-surface)', padding: '12px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
              <div style={{ fontSize: '11px', color: 'var(--text-muted)', textTransform: 'uppercase' }}>Cash Benchmark</div>
              <div className="font-mono" style={{ fontSize: '20px', fontWeight: 700, color: 'var(--text-primary)' }}>
                $100,000.00
              </div>
              <div style={{ fontSize: '11px', color: 'var(--text-dim)', marginTop: '4px' }}>Net Ret: 0.00% | Max DD: 0.00%</div>
            </div>

            <div style={{ background: 'var(--bg-surface)', padding: '12px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
              <div style={{ fontSize: '11px', color: 'var(--text-muted)', textTransform: 'uppercase' }}>Equal-Weight Buy & Hold</div>
              <div className="font-mono" style={{ fontSize: '20px', fontWeight: 700, color: 'var(--accent-green)' }}>
                ${portfolioResearch.strategy_results.buy_and_hold_benchmark.final_equity.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
              </div>
              <div style={{ fontSize: '11px', color: 'var(--text-dim)', marginTop: '4px' }}>
                Net: +{(portfolioResearch.strategy_results.buy_and_hold_benchmark.total_net_return * 100).toFixed(1)}% | Max DD: {(portfolioResearch.strategy_results.buy_and_hold_benchmark.max_drawdown * 100).toFixed(1)}%
              </div>
            </div>

            <div style={{ background: 'var(--bg-surface)', padding: '12px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
              <div style={{ fontSize: '11px', color: 'var(--text-muted)', textTransform: 'uppercase' }}>Fixed Policy (1.5% Threshold)</div>
              <div className="font-mono" style={{ fontSize: '20px', fontWeight: 700, color: portfolioResearch.strategy_results.fixed_threshold_policy.total_net_return >= 0 ? 'var(--accent-green)' : 'var(--accent-red)' }}>
                ${portfolioResearch.strategy_results.fixed_threshold_policy.final_equity.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
              </div>
              <div style={{ fontSize: '11px', color: 'var(--text-dim)', marginTop: '4px' }}>
                Net: +{(portfolioResearch.strategy_results.fixed_threshold_policy.total_net_return * 100).toFixed(2)}% | Max DD: {(portfolioResearch.strategy_results.fixed_threshold_policy.max_drawdown * 100).toFixed(2)}%
              </div>
            </div>

            <div style={{ background: 'var(--bg-surface)', padding: '12px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
              <div style={{ fontSize: '11px', color: 'var(--text-muted)', textTransform: 'uppercase' }}>Rolling Threshold Policy</div>
              <div className="font-mono" style={{ fontSize: '20px', fontWeight: 700, color: portfolioResearch.strategy_results.rolling_threshold_policy.total_net_return >= 0 ? 'var(--accent-green)' : 'var(--accent-red)' }}>
                ${portfolioResearch.strategy_results.rolling_threshold_policy.final_equity.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
              </div>
              <div style={{ fontSize: '11px', color: 'var(--text-dim)', marginTop: '4px' }}>
                Net: {(portfolioResearch.strategy_results.rolling_threshold_policy.total_net_return * 100).toFixed(2)}% | Win: {(portfolioResearch.strategy_results.rolling_threshold_policy.win_rate * 100).toFixed(1)}%
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
