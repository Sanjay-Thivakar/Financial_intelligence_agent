import React, { useState, useEffect } from 'react';
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  BarElement,
  Title,
  Tooltip,
  Legend,
} from 'chart.js';
import { Bar } from 'react-chartjs-2';
import {
  Award,
  FileSpreadsheet,
  AlertTriangle,
  Layers,
  Database,
  ShieldAlert,
  TrendingDown,
} from 'lucide-react';
import {
  normalizePhase5kCandidates,
  buildMultiPhaseCandidateRegistry,
} from '../researchHelpers';

const PHASE8R2_FEATURE_DESCRIPTIONS = {
  fin_gross_margin: { category: 'Profitability', formula: 'Gross Profit / Revenue (Duration-Safe)', policy: 'Strict PIT acceptance timestamp <= exchange close.' },
  fin_operating_margin: { category: 'Profitability', formula: 'Operating Income / Revenue (Duration-Safe)', policy: 'Strict PIT acceptance timestamp <= exchange close.' },
  fin_net_margin: { category: 'Profitability', formula: 'Net Income / Revenue (Duration-Safe)', policy: 'Strict PIT acceptance timestamp <= exchange close.' },
  fin_roa: { category: 'Return Quality', formula: 'Net Income (Period) / Total Assets', policy: 'Discrete quarterly vs cumulative YTD separated.' },
  fin_roe: { category: 'Return Quality', formula: 'Net Income (Period) / Stockholders Equity', policy: 'Restatements strictly isolated by accession.' },
  fin_debt_to_assets: { category: 'Debt Leverage', formula: 'Long-Term Debt / Total Assets', policy: 'Separated from total liabilities (Phase 8R.2).' },
  fin_debt_to_equity: { category: 'Debt Leverage', formula: 'Long-Term Debt / Stockholders Equity', policy: 'Separated from total liabilities (Phase 8R.2).' },
  fin_liabilities_to_assets: { category: 'Total Liabilities', formula: 'Total Liabilities / Total Assets', policy: 'Explicitly separated from debt ratios (Phase 8R.2).' },
  fin_liabilities_to_equity: { category: 'Total Liabilities', formula: 'Total Liabilities / Stockholders Equity', policy: 'Explicitly separated from debt ratios (Phase 8R.2).' },
  fin_current_ratio: { category: 'Liquidity', formula: 'Current Assets / Current Liabilities', policy: 'Instant balance sheet context from 10-Q/10-K.' },
  fin_cash_to_assets: { category: 'Liquidity', formula: 'Cash & Equivalents / Total Assets', policy: 'Instant balance sheet context from 10-Q/10-K.' },
  fin_ocf_to_assets: { category: 'Cash Flow', formula: 'Operating Cash Flow / Total Assets', policy: 'Duration-matched cash flow statement fact.' },
  fin_fcf_to_assets: { category: 'Cash Flow', formula: '(OCF − Capex) / Total Assets', policy: 'Duration-matched FCF construction.' },
  fin_ocf_to_net_income: { category: 'Earnings Quality', formula: 'Operating Cash Flow / Net Income', policy: 'Cash conversion diagnostic.' },
  fin_accruals: { category: 'Earnings Quality', formula: '(Net Income − OCF) / Total Assets', policy: 'Non-cash accrual intensity.' },
  fin_earnings_yield: { category: 'Valuation', formula: 'Annualized Diluted EPS (365.25 / duration) / Close Price, clipped [-0.5, 0.5]', policy: 'Duration-normalized annual EPS vs session close (Phase 8R.2).' },
  fin_filing_age_days: { category: 'Staleness Diagnostic', formula: '(Decision Cutoff UTC − Latest Acceptance Timestamp) in days', policy: 'Dynamically computed per session T from SEC acceptance timestamp (Phase 8R.2).' },
};

ChartJS.register(CategoryScale, LinearScale, BarElement, Title, Tooltip, Legend);

export default function ModelLabTab({ evalData, loading, selectedTicker, companyMeta }) {
  const [activeResearchPhase, setActiveResearchPhase] = useState('phase5d'); // 'phase5d', 'phase5j', 'phase5k', 'phase8'
  const [activeCohort, setActiveCohort] = useState('panel'); // for Phase 5D: 'panel' or 'two_company'
  const [phase5jData, setPhase5jData] = useState(null);
  const [phase5kData, setPhase5kData] = useState(null);
  const [phase8Data, setPhase8Data] = useState(null);

  // Fetch Phase 8 financial reports research summary
  useEffect(() => {
    fetch('/api/models/research/phase8')
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (data && data.status === 'available') {
          setPhase8Data(data);
        }
      })
      .catch((err) => console.error('Failed to load Phase 8 research:', err));
  }, []);

  // Fetch Phase 5J research summary
  useEffect(() => {
    fetch('/api/models/research/phase5j')
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (data && (data.status === 'available' || data.aggregate_metrics)) {
          setPhase5jData(data);
        }
      })
      .catch((err) => console.error('Failed to load Phase 5J research:', err));
  }, []);

  // Fetch Phase 5K model improvement research summary
  useEffect(() => {
    fetch('/api/models/research/phase5k')
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (data && (data.status === 'available' || data.aggregate_model_metrics)) {
          setPhase5kData(data);
        }
      })
      .catch((err) => console.error('Failed to load Phase 5K research:', err));
  }, []);

  if (loading || !evalData) {
    return (
      <div className="card" style={{ padding: '40px', textAlign: 'center', color: 'var(--text-muted)' }}>
        <p className="font-mono">Loading model evaluation repository and fold-level metrics...</p>
      </div>
    );
  }

  const folds = activeCohort === 'panel' ? evalData.fold_results : evalData.two_company_cohort_results;
  const holdoutFold = evalData.fold_results ? evalData.fold_results.find((f) => f.fold === 3) : null;

  const barChartData = {
    labels: [
      'Ref 0: Zero Return',
      'Ref 1: Historical Median',
      'Model 1: Market-Only Ridge',
      'Model 2: Market + Fundamentals',
    ],
    datasets: [
      {
        label: 'Holdout MAE (Lower is Better)',
        data: [
          holdoutFold ? holdoutFold.zero_mae : 0.0536,
          holdoutFold ? holdoutFold.median_mae : 0.0502,
          holdoutFold ? holdoutFold.market_ridge_mae : 0.0497,
          holdoutFold ? holdoutFold.fund_ridge_mae : 0.0504,
        ],
        backgroundColor: [
          'rgba(148, 163, 184, 0.6)',
          'rgba(245, 158, 11, 0.6)',
          'rgba(59, 130, 246, 0.8)',
          'rgba(6, 182, 212, 0.6)',
        ],
        borderColor: ['#94a3b8', '#f59e0b', '#3b82f6', '#06b6d4'],
        borderWidth: 1.5,
      },
    ],
  };

  const barOptions = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { display: false },
      tooltip: {
        backgroundColor: '#0c1017',
        titleColor: '#f1f5f9',
        bodyColor: '#94a3b8',
        borderColor: '#1c2638',
        borderWidth: 1,
        callbacks: {
          label: (ctx) => `Holdout MAE: ${ctx.parsed.y.toFixed(4)}`,
        },
      },
    },
    scales: {
      x: {
        grid: { color: 'rgba(28, 38, 56, 0.4)' },
        ticks: { color: '#94a3b8', font: { family: 'Plus Jakarta Sans', size: 11 } },
      },
      y: {
        grid: { color: 'rgba(28, 38, 56, 0.4)' },
        ticks: {
          color: '#64748b',
          font: { family: 'JetBrains Mono', size: 10 },
          callback: (v) => v.toFixed(3),
        },
        min: 0.04,
        max: 0.06,
      },
    },
  };

  // Derived eligibility from active company capability
  const evalTracks = companyMeta?.capability?.evaluation_tracks;
  const evalWindow = companyMeta?.capability?.evaluation_window;
  const phase5kCandidates = normalizePhase5kCandidates(phase5kData);
  const multiPhaseRegistry = buildMultiPhaseCandidateRegistry(phase8Data);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      {/* Prominent Provenance Callout */}
      <div className="disclaimer-banner" style={{ borderLeftColor: 'var(--accent-blue)' }}>
        <FileSpreadsheet size={16} style={{ color: 'var(--accent-blue)', flexShrink: 0, marginTop: '2px' }} />
        <div>
          <strong style={{ color: 'var(--accent-blue)' }}>EVALUATION PROVENANCE:</strong>{' '}
          <span className="font-mono">
            {activeResearchPhase === 'phase5d'
              ? evalData.provenance
              : activeResearchPhase === 'phase5j'
              ? 'Phase 5J Validated 60-Company Cross-Sectional Report (docs/phase5j_cross_sectional_evaluation_report.md)'
              : activeResearchPhase === 'phase5k'
              ? (phase5kData?.source_artifact || 'data/processed/research/phase5k/phase5k_model_experiment_results.json')
              : `${phase8Data?.source_artifact || 'data/processed/research/phase8/phase8r2_experiment_results.json'} + Phase 8R.3A Extensions`}
          </span>
          . All reported scores reflect audited walk-forward validation with purge gaps and training-only preprocessing. None are approved for live capital allocation.
        </div>
      </div>

      {/* Critical Quantitative Limitation Banner */}
      <div className="disclaimer-banner">
        <AlertTriangle size={16} style={{ color: 'var(--accent-amber)', flexShrink: 0, marginTop: '2px' }} />
        <div>
          <strong>CRITICAL QUANTITATIVE LIMITATION:</strong> Lower forward return-prediction error (MAE/RMSE) does{' '}
          <strong>NOT</strong> establish trading profitability, execution feasibility, or positive portfolio Sharpe ratios.
          Transaction costs (15 bps round-trip friction), bid-ask spreads, and borrowing costs significantly impact real-world execution.
          Historical evaluation performance does not guarantee future trading profitability.
        </div>
      </div>

      {/* Active Company Research Eligibility Card */}
      {selectedTicker && (
        <div className="card" style={{ borderLeft: '3px solid var(--accent-cyan)' }}>
          <div className="card-header">
            <span className="card-title">
              <Database size={14} style={{ color: 'var(--accent-cyan)' }} />
              <span>
                Active Company Evaluation Eligibility: <strong>{selectedTicker}</strong> ({companyMeta?.company_name || selectedTicker})
              </span>
            </span>
            <span className="badge-tag badge-status font-mono">
              CIK: {companyMeta?.cik || 'Unindexed'} | Sector: {companyMeta?.sector || 'N/A'}
            </span>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '12px', fontSize: '11px' }}>
            <div style={{ background: 'var(--bg-surface)', padding: '8px 12px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
              <div style={{ color: 'var(--text-muted)', textTransform: 'uppercase', fontWeight: 600 }}>Track A (Market-Only)</div>
              <div style={{ color: 'var(--accent-green)', fontWeight: 700, marginTop: '2px' }}>
                ELIGIBLE (17 Features)
              </div>
              <div style={{ color: 'var(--text-dim)', fontSize: '10px' }}>Daily OHLCV, adjusted returns, volatility</div>
            </div>

            <div style={{ background: 'var(--bg-surface)', padding: '8px 12px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
              <div style={{ color: 'var(--text-muted)', textTransform: 'uppercase', fontWeight: 600 }}>Track B (Market + SEC Facts)</div>
              <div style={{ color: evalTracks?.track_b_market_plus_fund ? 'var(--accent-green)' : 'var(--text-muted)', fontWeight: 700, marginTop: '2px' }}>
                {evalTracks?.track_b_market_plus_fund ? 'ELIGIBLE (25 Features)' : 'INELIGIBLE (Pilot Unobserved)'}
              </div>
              <div style={{ color: 'var(--text-dim)', fontSize: '10px' }}>Point-in-time SEC 10-K/10-Q XBRL ratios</div>
            </div>

            <div style={{ background: 'var(--bg-surface)', padding: '8px 12px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
              <div style={{ color: 'var(--text-muted)', textTransform: 'uppercase', fontWeight: 600 }}>Track C (Market + Events)</div>
              <div style={{ color: evalTracks?.track_c_market_plus_events ? 'var(--accent-green)' : 'var(--text-muted)', fontWeight: 700, marginTop: '2px' }}>
                {evalTracks?.track_c_market_plus_events ? 'ELIGIBLE (20 Features)' : 'INELIGIBLE (8-K Unobserved)'}
              </div>
              <div style={{ color: 'var(--text-dim)', fontSize: '10px' }}>SEC Form 8-K material event features</div>
            </div>

            <div style={{ background: 'var(--bg-surface)', padding: '8px 12px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
              <div style={{ color: 'var(--text-muted)', textTransform: 'uppercase', fontWeight: 600 }}>Walk-Forward Folds</div>
              <div style={{ color: 'var(--text-primary)', fontWeight: 700, marginTop: '2px' }}>
                {evalTracks?.eligible_folds?.length
                  ? evalTracks.eligible_folds.map((f) => `Fold ${f}`).join(', ')
                  : evalWindow?.is_truncated
                  ? 'Folds 0, 1, 2 (Fold 3 Excluded)'
                  : 'Folds 0, 1, 2, 3 (Full Panel)'}
              </div>
              <div style={{ color: evalWindow?.is_truncated ? 'var(--accent-amber)' : 'var(--accent-blue)', fontSize: '10px' }}>
                Coverage: {evalWindow?.descriptive_category || 'COMPLETE'} ({evalWindow?.observed_window_sessions || 363} sessions)
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Main Research Phase Navigation */}
      <div className="card">
        <div className="card-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            <span className="card-title">
              <Layers size={14} />
              <span>Research Program Evaluation Suite</span>
            </span>
            <div className="chart-controls">
              <button
                className={`chart-toggle-btn ${activeResearchPhase === 'phase5d' ? 'active' : ''}`}
                onClick={() => setActiveResearchPhase('phase5d')}
                id="btn-eval-phase5d"
              >
                Phase 5D: Prototype Pilot (4 Co)
              </button>
              <button
                className={`chart-toggle-btn ${activeResearchPhase === 'phase5j' ? 'active' : ''}`}
                onClick={() => setActiveResearchPhase('phase5j')}
                id="btn-eval-phase5j"
              >
                Phase 5J: Cross-Sectional (60 Co)
              </button>
              <button
                className={`chart-toggle-btn ${activeResearchPhase === 'phase5k' ? 'active' : ''}`}
                onClick={() => setActiveResearchPhase('phase5k')}
                id="btn-eval-phase5k"
              >
                Phase 5K: Market Candidates ({phase5kCandidates.length || 8})
              </button>
              <button
                className={`chart-toggle-btn ${activeResearchPhase === 'phase8' ? 'active' : ''}`}
                onClick={() => setActiveResearchPhase('phase8')}
                id="btn-eval-phase8"
              >
                Phase 8R.2 / 8R.3: Financials &amp; Multi-Horizon ({phase8Data?.cohort_size || 305} Co)
              </button>
            </div>
          </div>
        </div>

        {/* =========================================================================
            VIEW 1: PHASE 5D — PROTOTYPE PILOT COHORT (4 COMPANIES)
            ========================================================================= */}
        {activeResearchPhase === 'phase5d' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            {/* Holdout Comparison Chart & Key Protocol Invariants */}
            <div className="terminal-grid">
              <div className="card" style={{ gridColumn: 'span 7' }}>
                <div className="card-header">
                  <span className="card-title">
                    <Award size={14} />
                    <span>Phase 5D Final Holdout Comparison (Fold 3: 2020-03-31 → 2020-06-03)</span>
                  </span>
                  <span className="badge-tag badge-status">Lower is Better</span>
                </div>

                <div style={{ height: '240px' }}>
                  <Bar data={barChartData} options={barOptions} />
                </div>
                <div style={{ marginTop: '10px', fontSize: '11px', color: 'var(--text-dim)', textAlign: 'center' }}>
                  Winner on Untouched Holdout: <strong>Model 1 (Market-Only Ridge: 0.0497 MAE)</strong> beats Median (0.0502) and Market+Fundamentals (0.0504).
                </div>
              </div>

              <div className="card" style={{ gridColumn: 'span 5' }}>
                <div className="card-header">
                  <span className="card-title">Walk-Forward Protocol Invariants</span>
                  <span className="badge-tag badge-experimental">Audited</span>
                </div>

                <div style={{ display: 'flex', flexDirection: 'column', gap: '10px', fontSize: '12px' }}>
                  <div style={{ background: 'var(--bg-surface)', padding: '10px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
                    <div style={{ fontWeight: 600, color: 'var(--text-primary)' }}>Target Definition</div>
                    <div style={{ color: 'var(--text-secondary)', fontSize: '11px' }}>{evalData.target_definition}</div>
                  </div>

                  <div style={{ background: 'var(--bg-surface)', padding: '10px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
                    <div style={{ fontWeight: 600, color: 'var(--text-primary)' }}>Purge Requirement</div>
                    <div style={{ color: 'var(--text-secondary)', fontSize: '11px' }}>
                      Strict 5-trading-day purge between train end and validation start. Zero label overlap leakage.
                    </div>
                  </div>

                  <div style={{ background: 'var(--bg-surface)', padding: '10px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
                    <div style={{ fontWeight: 600, color: 'var(--text-primary)' }}>Hyperparameter Selection</div>
                    <div style={{ color: 'var(--text-secondary)', fontSize: '11px' }}>
                      L2 regularization alpha tuned strictly on training partitions (alpha=1000.0 selected).
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {/* Cohort Selector and Fold-Level Evaluation Table */}
            <div className="card">
              <div className="card-header">
                <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                  <span className="card-title">Walk-Forward Fold-Level Metrics & Regime Breakdown</span>
                  <div className="chart-controls">
                    <button
                      className={`chart-toggle-btn ${activeCohort === 'panel' ? 'active' : ''}`}
                      onClick={() => setActiveCohort('panel')}
                      id="cohort-panel-btn"
                    >
                      Full 4-Company Panel (1,432 rows)
                    </button>
                    <button
                      className={`chart-toggle-btn ${activeCohort === 'two_company' ? 'active' : ''}`}
                      onClick={() => setActiveCohort('two_company')}
                      id="cohort-twocomp-btn"
                    >
                      Complete Fundamentals Cohort (AAPL + JPM)
                    </button>
                  </div>
                </div>
                <span className="font-mono" style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
                  4 Chronological Folds
                </span>
              </div>

              <div className="terminal-table-wrapper">
                <table className="terminal-table">
                  <thead>
                    <tr>
                      <th>Fold</th>
                      <th>Regime & Dates</th>
                      <th>Train Rows</th>
                      <th>Val Rows</th>
                      <th>Zero MAE</th>
                      <th>Median MAE</th>
                      <th>Market Ridge MAE</th>
                      <th>Mkt+Fund MAE</th>
                      <th>Market IC</th>
                      <th>Winner (MAE)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {folds.map((fold) => (
                      <tr key={fold.fold} id={`fold-row-${fold.fold}`}>
                        <td className="font-mono">
                          <strong>Fold {fold.fold}</strong> {fold.fold === 3 ? '(Holdout)' : ''}
                        </td>
                        <td>
                          <div style={{ fontWeight: 600 }}>{fold.regime_notes}</div>
                          <div className="font-mono" style={{ fontSize: '10px', color: 'var(--text-dim)' }}>
                            Val: {fold.val_start} → {fold.val_end}
                          </div>
                        </td>
                        <td className="font-mono">{fold.train_rows}</td>
                        <td className="font-mono">{fold.val_rows}</td>
                        <td className="font-mono">{fold.zero_mae.toFixed(4)}</td>
                        <td className="font-mono">{fold.median_mae.toFixed(4)}</td>
                        <td className="font-mono" style={{ color: 'var(--accent-blue)', fontWeight: 600 }}>
                          {fold.market_ridge_mae.toFixed(4)}
                        </td>
                        <td className="font-mono" style={{ color: 'var(--accent-cyan)' }}>
                          {fold.fund_ridge_mae ? fold.fund_ridge_mae.toFixed(4) : 'N/A'}
                        </td>
                        <td className={`font-mono ${fold.market_ridge_ic >= 0 ? 'text-positive' : 'text-negative'}`}>
                          {fold.market_ridge_ic >= 0 ? '+' : ''}
                          {fold.market_ridge_ic.toFixed(3)}
                        </td>
                        <td>
                          <span className="badge-tag badge-status">{fold.best_model_mae}</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Critical Findings Bullet Cards */}
            <div className="card">
              <div className="card-header">
                <span className="card-title">Audited Research Conclusions & Empirical Insights</span>
                <span className="badge-tag badge-status">Phase 5D Report Findings</span>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '12px' }}>
                {evalData.critical_findings.map((finding, idx) => (
                  <div
                    key={idx}
                    style={{
                      background: 'var(--bg-surface)',
                      border: '1px solid var(--border-subtle)',
                      borderRadius: 'var(--radius-sm)',
                      padding: '12px',
                      fontSize: '12px',
                      lineHeight: 1.6,
                      color: 'var(--text-secondary)',
                    }}
                  >
                    <div style={{ color: 'var(--accent-blue)', fontWeight: 700, marginBottom: '4px' }}>
                      Finding {idx + 1}
                    </div>
                    <p>{finding}</p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* =========================================================================
            VIEW 2: PHASE 5J — VALIDATED 60-COMPANY CROSS-SECTIONAL COHORT
            ========================================================================= */}
        {activeResearchPhase === 'phase5j' && phase5jData && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            {/* Phase 5J Aggregate Summary Grid */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '12px' }}>
              <div style={{ background: 'var(--bg-surface)', padding: '12px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
                <div style={{ fontSize: '11px', color: 'var(--text-muted)', textTransform: 'uppercase' }}>Reference 0 (Zero Return)</div>
                <div className="font-mono" style={{ fontSize: '20px', fontWeight: 700, color: 'var(--text-secondary)' }}>
                  {(phase5jData.aggregate_metrics.reference_0_zero.rmse * 100).toFixed(2)}% RMSE
                </div>
                <div style={{ fontSize: '11px', color: 'var(--text-dim)', marginTop: '4px' }}>
                  MAE: {(phase5jData.aggregate_metrics.reference_0_zero.mae * 100).toFixed(2)}% | Directional Hit: 50.0%
                </div>
              </div>

              <div style={{ background: 'var(--bg-surface)', padding: '12px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
                <div style={{ fontSize: '11px', color: 'var(--text-muted)', textTransform: 'uppercase' }}>Model 1 (Cross-Sectional Ridge)</div>
                <div className="font-mono" style={{ fontSize: '20px', fontWeight: 700, color: 'var(--accent-cyan)' }}>
                  {(phase5jData.aggregate_metrics.ridge_cross_sectional.rmse * 100).toFixed(2)}% RMSE
                </div>
                <div style={{ fontSize: '11px', color: 'var(--text-dim)', marginTop: '4px' }}>
                  MAE: {(phase5jData.aggregate_metrics.ridge_cross_sectional.mae * 100).toFixed(2)}% | Hit Rate: {(phase5jData.aggregate_metrics.ridge_cross_sectional.hit_rate * 100).toFixed(1)}%
                </div>
                <div style={{ fontSize: '10px', color: 'var(--text-secondary)', marginTop: '2px' }}>
                  Daily CS IC: +{phase5jData.aggregate_metrics.ridge_cross_sectional.daily_cross_sectional_ic?.mean_daily_ic.toFixed(3)} (HAC p = {phase5jData.aggregate_metrics.ridge_cross_sectional.daily_cross_sectional_ic?.newey_west_hac_pvalue.toFixed(2)})
                </div>
              </div>

              {phase5jData.portfolio_simulation?.buy_and_hold_benchmark && (
                <div style={{ background: 'var(--bg-surface)', padding: '12px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
                  <div style={{ fontSize: '11px', color: 'var(--text-muted)', textTransform: 'uppercase' }}>Equal-Weight Buy & Hold</div>
                  <div className="font-mono" style={{ fontSize: '20px', fontWeight: 700, color: 'var(--accent-green)' }}>
                    ${phase5jData.portfolio_simulation.buy_and_hold_benchmark.final_equity.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                  </div>
                  <div style={{ fontSize: '11px', color: 'var(--text-dim)', marginTop: '4px' }}>
                    Net: +{(phase5jData.portfolio_simulation.buy_and_hold_benchmark.total_net_return * 100).toFixed(1)}% | Max DD: {(phase5jData.portfolio_simulation.buy_and_hold_benchmark.max_drawdown * 100).toFixed(1)}%
                  </div>
                </div>
              )}

              {phase5jData.portfolio_simulation?.cross_sectional_policy && (
                <div style={{ background: 'var(--bg-surface)', padding: '12px', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-subtle)' }}>
                  <div style={{ fontSize: '11px', color: 'var(--text-muted)', textTransform: 'uppercase' }}>Cross-Sectional Ridge Portfolio</div>
                  <div className="font-mono" style={{ fontSize: '20px', fontWeight: 700, color: phase5jData.portfolio_simulation.cross_sectional_policy.total_net_return >= 0 ? 'var(--accent-green)' : 'var(--accent-red)' }}>
                    ${phase5jData.portfolio_simulation.cross_sectional_policy.final_equity.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                  </div>
                  <div style={{ fontSize: '11px', color: 'var(--text-dim)', marginTop: '4px' }}>
                    Net: +{(phase5jData.portfolio_simulation.cross_sectional_policy.total_net_return * 100).toFixed(2)}% | Win: {(phase5jData.portfolio_simulation.cross_sectional_policy.win_rate * 100).toFixed(1)}%
                  </div>
                </div>
              )}
            </div>

            {/* Multi-Track Comparison Table on Common Cohort */}
            {phase5jData.track_comparison && (
              <div className="card">
                <div className="card-header">
                  <span className="card-title">Multi-Modal Track Comparison on Common Pilot Cohort (AAPL, JPM, GOOG, TSLA - N = 720)</span>
                  <span className="badge-tag badge-status">Strict Boundary</span>
                </div>
                <div className="terminal-table-wrapper">
                  <table className="terminal-table">
                    <thead>
                      <tr>
                        <th>Track</th>
                        <th>Features</th>
                        <th>N Obs</th>
                        <th>RMSE</th>
                        <th>MAE</th>
                        <th>Hit Rate</th>
                        <th>Rank IC</th>
                        <th>P-Value</th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(phase5jData.track_comparison).map(([trackName, tData]) => (
                        <tr key={trackName}>
                          <td style={{ fontWeight: 600 }}>{trackName}</td>
                          <td style={{ color: 'var(--text-dim)' }}>
                            {trackName.includes('Combined') ? '28 feats' : trackName.includes('Events') ? '20 feats' : trackName.includes('Fundamentals') ? '25 feats' : '17 feats'}
                          </td>
                          <td className="font-mono">{tData.n_observations}</td>
                          <td className="font-mono">{(tData.rmse * 100).toFixed(2)}%</td>
                          <td className="font-mono">{(tData.mae * 100).toFixed(2)}%</td>
                          <td className="font-mono">{(tData.hit_rate * 100).toFixed(1)}%</td>
                          <td className="font-mono" style={{ color: tData.rank_ic > 0 ? 'var(--accent-green)' : 'var(--text-muted)' }}>
                            {tData.rank_ic > 0 ? '+' : ''}{tData.rank_ic.toFixed(3)}
                          </td>
                          <td className="font-mono" style={{ color: tData.rank_ic_pvalue < 0.05 ? 'var(--accent-green)' : 'var(--text-dim)' }}>
                            {tData.rank_ic_pvalue.toExponential(2)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* Fold Schedule Breakdown Table */}
            {phase5jData.fold_results && (
              <div className="card">
                <div className="card-header">
                  <span className="card-title">Chronological Walk-Forward Folds (4 Outer Folds, 5-Session Purge Gap)</span>
                  <span className="badge-tag badge-experimental">Phase 5J Panel</span>
                </div>
                <div className="terminal-table-wrapper">
                  <table className="terminal-table">
                    <thead>
                      <tr>
                        <th>Fold</th>
                        <th>Validation Window</th>
                        <th>Train Obs</th>
                        <th>Val Obs</th>
                        <th>Companies</th>
                        <th>Zero RMSE</th>
                        <th>Ridge RMSE</th>
                        <th>Hit Rate</th>
                        <th>Daily IC</th>
                      </tr>
                    </thead>
                    <tbody>
                      {phase5jData.fold_results.map((f) => (
                        <tr key={f.fold}>
                          <td className="font-mono"><strong>Fold {f.fold}</strong></td>
                          <td className="font-mono">{f.val_start_date} → {f.val_end_date} {f.fold === 2 ? '(COVID-19 Crash)' : ''}</td>
                          <td className="font-mono">{f.n_train_obs.toLocaleString()}</td>
                          <td className="font-mono">{f.n_val_obs.toLocaleString()}</td>
                          <td className="font-mono">{f.n_val_companies} co</td>
                          <td className="font-mono">{(f.metrics.zero_baseline.rmse * 100).toFixed(2)}%</td>
                          <td className="font-mono" style={{ color: 'var(--accent-cyan)', fontWeight: 600 }}>
                            {(f.metrics.ridge_cross_sectional.rmse * 100).toFixed(2)}%
                          </td>
                          <td className="font-mono">{(f.metrics.ridge_cross_sectional.hit_rate * 100).toFixed(1)}%</td>
                          <td className="font-mono" style={{ color: f.metrics.ridge_cross_sectional.ic > 0 ? 'var(--accent-green)' : 'var(--accent-amber)' }}>
                            {f.metrics.ridge_cross_sectional.ic > 0 ? '+' : ''}{f.metrics.ridge_cross_sectional.ic.toFixed(3)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        )}

        {/* =========================================================================
            VIEW 3: PHASE 5K — SYSTEMATIC MODEL IMPROVEMENT (DATA-DRIVEN CANDIDATES)
            ========================================================================= */}
        {activeResearchPhase === 'phase5k' && phase5kData && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            <div className="disclaimer-banner" style={{ borderLeftColor: 'var(--accent-amber)' }}>
              <AlertTriangle size={16} style={{ color: 'var(--accent-amber)', flexShrink: 0, marginTop: '2px' }} />
              <div>
                <strong>CANDIDATE GOVERNANCE STATUS:</strong> Evaluated across{' '}
                <span className="font-mono">{phase5kData.metadata?.date_range || '2019-01-02 to 2020-06-10'}</span>{' '}
                (5-session horizon). <strong>Verdict:</strong> {phase5kData.metadata?.verdict || 'Research Evaluation Only'}.{' '}
                No candidate in this table is approved for production deployment.
              </div>
            </div>

            <div className="card">
              <div className="card-header">
                <span className="card-title">
                  Consolidated Out-of-Sample Candidate Comparison (N = {phase5kData.metadata?.total_out_of_sample_observations?.toLocaleString() || '10,559'} Obs | {phase5kCandidates.length} Candidates)
                </span>
                <span className="badge-tag badge-status">No Production-Approved Model</span>
              </div>
              <div className="terminal-table-wrapper">
                <table className="terminal-table" id="phase5k-candidates-table">
                  <thead>
                    <tr>
                      <th>Candidate Model</th>
                      <th>Role / Governance</th>
                      <th>Modality &amp; Horizon</th>
                      <th>OOS RMSE</th>
                      <th>OOS MAE</th>
                      <th>Hit Rate</th>
                      <th>Daily CS IC</th>
                      <th>HAC P-Value</th>
                      <th>Sim Net Return</th>
                      <th>Trades (Win %)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {phase5kCandidates.map((c) => (
                      <tr key={c.modelId}>
                        <td style={{ fontWeight: 600 }}>
                          <span className="font-mono">{c.modelId}</span>
                          <div style={{ fontSize: '10px', color: 'var(--text-dim)', fontWeight: 'normal' }}>
                            {c.hypothesisName}
                          </div>
                        </td>
                        <td>
                          <span className="badge-tag badge-experimental">{c.modelRole}</span>
                          <div style={{ fontSize: '10px', color: 'var(--text-muted)', marginTop: '2px' }}>
                            {c.approvalStatus}
                          </div>
                        </td>
                        <td style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>
                          <div>{c.modality}</div>
                          <div style={{ fontSize: '10px', color: 'var(--text-dim)' }}>{c.horizon}</div>
                        </td>
                        <td className="font-mono">{c.rmse !== null ? `${(c.rmse * 100).toFixed(2)}%` : 'N/A'}</td>
                        <td className="font-mono">{c.mae !== null ? `${(c.mae * 100).toFixed(2)}%` : 'N/A'}</td>
                        <td className="font-mono">{c.hitRate !== null ? `${(c.hitRate * 100).toFixed(1)}%` : 'N/A'}</td>
                        <td className="font-mono" style={{ color: c.meanDailyIc > 0 ? 'var(--accent-green)' : 'var(--text-muted)' }}>
                          {c.meanDailyIc !== null && c.meanDailyIc !== 0 ? `${c.meanDailyIc > 0 ? '+' : ''}${c.meanDailyIc.toFixed(3)}` : 'N/A'}
                        </td>
                        <td className="font-mono" style={{ color: c.hacPvalue !== null && c.hacPvalue < 0.1 ? 'var(--accent-green)' : 'var(--text-dim)' }}>
                          {c.hacPvalue !== null ? c.hacPvalue.toFixed(3) : 'N/A'}
                        </td>
                        <td className="font-mono" style={{ color: c.simNetReturn !== null && c.simNetReturn >= 0 ? 'var(--accent-green)' : 'var(--accent-red)' }}>
                          {c.simNetReturn !== null ? `${c.simNetReturn >= 0 ? '+' : ''}${(c.simNetReturn * 100).toFixed(2)}%` : 'N/A'}
                        </td>
                        <td className="font-mono" style={{ fontSize: '11px' }}>
                          {c.simWinRate !== null ? `${c.simTrades} (${(c.simWinRate * 100).toFixed(1)}%)` : '0 trades'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}

        {/* =========================================================================
            VIEW 4: PHASE 8R.2 & 8R.3 — FINANCIAL REPORTS & MULTI-HORIZON RESEARCH
            ========================================================================= */}
        {activeResearchPhase === 'phase8' && (
          !phase8Data || phase8Data.status !== 'available' ? (
            <div className="card" style={{ padding: '24px', textAlign: 'center', color: 'var(--text-muted)' }} id="phase8-lab-unavailable">
              <strong>Phase 8R.2 Research Artifacts Unavailable</strong>
              <p style={{ fontSize: '12px', marginTop: '6px' }}>
                {phase8Data?.verdict || 'Could not load phase8r2_experiment_results.json from backend API.'}
              </p>
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
              {/* Scientific Finding & Governance Banner */}
              <div className="disclaimer-banner" style={{ borderLeftColor: 'var(--accent-red)', background: 'rgba(244, 63, 94, 0.06)' }}>
                <ShieldAlert size={20} style={{ color: 'var(--accent-red)', flexShrink: 0, marginTop: '2px' }} />
                <div>
                  <strong style={{ color: 'var(--accent-red)', fontSize: '13px', letterSpacing: '0.3px' }}>
                    {phase8Data.phase} — RESEARCH VERDICT (NO PRODUCTION APPROVAL)
                  </strong>
                  <p style={{ marginTop: '5px', fontSize: '12px', color: 'var(--text-secondary)', lineHeight: '1.6' }} id="phase8-verdict-text">
                    {phase8Data.verdict}
                  </p>
                  {phase8Data.research_extensions?.phases?.phase8r3a3 && (
                    <div style={{ marginTop: '8px', fontSize: '11px', color: 'var(--accent-amber)', lineHeight: '1.5' }}>
                      <strong>Phase 8R.3A.3 Short-Horizon Closure (Option C):</strong>{' '}
                      {phase8Data.research_extensions.phases.phase8r3a3.decision_outcome}.{' '}
                      <strong>Phase 8R.3A.2 Temporal GRU:</strong>{' '}
                      {phase8Data.research_extensions.phases.phase8r3a2?.selection_outcome || 'Evaluated — Not Selected.'}
                    </div>
                  )}
                </div>
              </div>

              {/* Model Architecture Specifications Grid */}
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '14px' }}>
                <div className="card" style={{ borderTop: '3px solid var(--accent-blue)', background: 'var(--bg-card)' }}>
                  <div className="card-header" style={{ paddingBottom: '10px' }}>
                    <span className="card-title" style={{ fontSize: '13px', display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <Layers size={15} style={{ color: 'var(--accent-blue)' }} />
                      <span style={{ color: 'var(--text-primary)' }}>M_MKT: Market Baseline</span>
                    </span>
                    <span className="badge-tag badge-status">{phase8Data.market_features?.length || 15} Features</span>
                  </div>
                  <div style={{ fontSize: '12px', color: 'var(--text-secondary)', lineHeight: '1.6' }}>
                    <div><strong style={{ color: 'var(--text-primary)' }}>Features:</strong> {phase8Data.market_features?.length || 15} cleaned market return, volatility, momentum, SMA, z-score, RSI &amp; volume indicators.</div>
                    <div style={{ marginTop: '6px' }}><strong style={{ color: 'var(--text-primary)' }}>Estimator:</strong> L2 Ridge Regression (Benchmark alpha = {phase8Data.holdout_results?.m_market_only?.meta?.best_alpha ?? 'CV'}).</div>
                  </div>
                </div>

                <div className="card" style={{ borderTop: '3px solid var(--accent-cyan)', background: 'var(--bg-card)' }}>
                  <div className="card-header" style={{ paddingBottom: '10px' }}>
                    <span className="card-title" style={{ fontSize: '13px', display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <Database size={15} style={{ color: 'var(--accent-cyan)' }} />
                      <span style={{ color: 'var(--text-primary)' }}>M_FIN: Financial Specialist</span>
                    </span>
                    <span className="badge-tag badge-experimental">{phase8Data.financial_features?.length || 17} Features</span>
                  </div>
                  <div style={{ fontSize: '12px', color: 'var(--text-secondary)', lineHeight: '1.6' }}>
                    <div><strong style={{ color: 'var(--text-primary)' }}>Features:</strong> {phase8Data.financial_features?.length || 17} remediated SEC XBRL features (duration-safe flows, LT debt vs total liabilities, dynamic filing age).</div>
                    <div style={{ marginTop: '6px' }}><strong style={{ color: 'var(--text-primary)' }}>Estimator:</strong> L2 Ridge Regression (Benchmark alpha = {phase8Data.holdout_results?.m_financial_specialist?.meta?.best_alpha ?? 'CV'}).</div>
                  </div>
                </div>

                <div className="card" style={{ borderTop: '3px solid var(--accent-purple, #a855f7)', background: 'var(--bg-card)' }}>
                  <div className="card-header" style={{ paddingBottom: '10px' }}>
                    <span className="card-title" style={{ fontSize: '13px', display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <Layers size={15} style={{ color: 'var(--accent-purple, #a855f7)' }} />
                      <span style={{ color: 'var(--text-primary)' }}>M_COMB: Combined Model</span>
                    </span>
                    <span className="badge-tag" style={{ background: 'rgba(168, 85, 247, 0.12)', color: 'var(--accent-purple)', border: '1px solid rgba(168, 85, 247, 0.3)' }}>
                      {(phase8Data.market_features?.length || 15) + (phase8Data.financial_features?.length || 17)} Features
                    </span>
                  </div>
                  <div style={{ fontSize: '12px', color: 'var(--text-secondary)', lineHeight: '1.6' }}>
                    <div><strong style={{ color: 'var(--text-primary)' }}>Features:</strong> {phase8Data.market_features?.length || 15} Market + {phase8Data.financial_features?.length || 17} Phase 8R.2 Financial features.</div>
                    <div style={{ marginTop: '6px' }}><strong style={{ color: 'var(--text-primary)' }}>Estimator:</strong> L2 Ridge Regression (Benchmark alpha = {phase8Data.holdout_results?.m_combined?.meta?.best_alpha ?? 'CV'}).</div>
                  </div>
                </div>
              </div>

              {/* Reused Benchmark Results (2022-2023) */}
              <div className="card">
                <div className="card-header" style={{ flexWrap: 'wrap', gap: '10px', alignItems: 'center' }}>
                  <span className="card-title" style={{ fontSize: '13px', display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <Award size={16} style={{ color: 'var(--accent-blue)' }} />
                    <span>Phase 8R.2 Reused Benchmark Evaluation (2022–2023)</span>
                  </span>
                  <div className="meta-chip-group">
                    <div className="meta-chip">
                      <span className="meta-chip-label">Benchmark Obs:</span>
                      <span className="meta-chip-value">{phase8Data.holdout_results?.m_market_only?.meta?.n_val?.toLocaleString() || 'N/A'}</span>
                    </div>
                    <div className="meta-chip">
                      <span className="meta-chip-label">Matched Cohort:</span>
                      <span className="meta-chip-value">{phase8Data.dataset_manifest?.unique_tickers || phase8Data.cohort_size} Tickers</span>
                    </div>
                    <span className="badge-tag badge-experimental font-mono">
                      Reused Benchmark (Not Fresh Holdout)
                    </span>
                  </div>
                </div>

                <div className="data-table-container">
                  <table className="data-table" style={{ minWidth: '980px' }} id="phase8r2-benchmark-table">
                    <thead>
                      <tr>
                        <th>Model Architecture</th>
                        <th>Feature Set</th>
                        <th className="num-col">Mean Daily IC</th>
                        <th className="num-col">Median Daily IC</th>
                        <th className="num-col">% Pos Days</th>
                        <th className="num-col">HAC SE (L=4)</th>
                        <th className="num-col">HAC t-stat</th>
                        <th className="num-col">HAC p-value</th>
                        <th className="num-col">Hit Rate</th>
                        <th className="num-col">MAE</th>
                      </tr>
                    </thead>
                    <tbody>
                      {[
                        { key: 'm_market_only', tag: 'M_MKT (Market-Only)', feats: `${phase8Data.market_features?.length || 15} Market` },
                        { key: 'm_financial_specialist', tag: 'M_FIN (Financial Specialist)', feats: `${phase8Data.financial_features?.length || 17} SEC XBRL` },
                        { key: 'm_combined', tag: 'M_COMB (Combined)', feats: `${(phase8Data.market_features?.length || 15) + (phase8Data.financial_features?.length || 17)} Combined` },
                      ].map((spec) => {
                        const m = phase8Data.holdout_results?.[spec.key];
                        if (!m) return null;
                        const ic = m.ic_pooled_holdout || {};
                        const reg = m.regression || {};
                        return (
                          <tr key={spec.key}>
                            <td>
                              <div style={{ fontWeight: 600 }}>{spec.tag}</div>
                              <div style={{ fontSize: '10px', color: 'var(--text-muted)' }}>Ridge (alpha = {m.meta?.best_alpha ?? 'N/A'})</div>
                            </td>
                            <td><span className="badge-tag badge-status">{spec.feats}</span></td>
                            <td className={`num-col ${ic.mean_daily_ic >= 0 ? 'text-positive' : 'text-negative'}`}>
                              {ic.mean_daily_ic !== undefined ? `${ic.mean_daily_ic >= 0 ? '+' : ''}${ic.mean_daily_ic.toFixed(4)}` : 'N/A'}
                            </td>
                            <td className="num-col">{ic.median_daily_ic !== undefined ? ic.median_daily_ic.toFixed(4) : 'N/A'}</td>
                            <td className="num-col">{ic.pct_positive_ic_days !== undefined ? `${ic.pct_positive_ic_days.toFixed(1)}%` : 'N/A'}</td>
                            <td className="num-col">{ic.hac_se !== undefined ? ic.hac_se.toFixed(4) : 'N/A'}</td>
                            <td className="num-col">{ic.hac_tstat !== undefined ? ic.hac_tstat.toFixed(3) : 'N/A'}</td>
                            <td className="num-col">{ic.hac_pvalue !== undefined ? ic.hac_pvalue.toFixed(4) : 'N/A'}</td>
                            <td className="num-col">{reg.hit_rate !== undefined ? `${(reg.hit_rate * 100).toFixed(1)}%` : 'N/A'}</td>
                            <td className="num-col">{reg.mae !== undefined ? `${(reg.mae * 100).toFixed(2)}%` : 'N/A'}</td>
                          </tr>
                        );
                      })}
                      {phase8Data.holdout_results?.incremental_delta && (
                        <tr className="delta-row">
                          <td>
                            <div style={{ color: 'var(--accent-amber)', fontWeight: 700 }}>Incremental Delta (M_COMB − M_MKT)</div>
                          </td>
                          <td><span className="badge-tag badge-offline">Alpha Differential</span></td>
                          <td className="num-col text-negative" style={{ fontWeight: 700 }}>
                            {phase8Data.holdout_results.incremental_delta.delta_mean_ic?.toFixed(4)}
                          </td>
                          <td className="num-col">{phase8Data.holdout_results.incremental_delta.delta_median_ic?.toFixed(4)}</td>
                          <td className="num-col">{phase8Data.holdout_results.incremental_delta.pct_improved_dates?.toFixed(1)}%</td>
                          <td className="num-col">{phase8Data.holdout_results.incremental_delta.delta_hac_se?.toFixed(4)}</td>
                          <td className="num-col text-negative">{phase8Data.holdout_results.incremental_delta.delta_hac_tstat?.toFixed(3)}</td>
                          <td className="num-col text-negative" style={{ fontWeight: 700 }}>
                            {phase8Data.holdout_results.incremental_delta.delta_hac_pvalue?.toFixed(4)} (NS)
                          </td>
                          <td className="num-col">-</td>
                          <td className="num-col">-</td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Multi-Horizon & Temporal Candidate Registry (8R.2 + 8R.3A.1 + 8R.3A.2) */}
              {multiPhaseRegistry.length > 0 && (
                <div className="card">
                  <div className="card-header">
                    <span className="card-title">Multi-Phase &amp; Multi-Horizon Model Registry (Phase 8R.2 → 8R.3A.2)</span>
                    <span className="badge-tag badge-experimental">Data-Driven Catalog ({multiPhaseRegistry.length} Entries)</span>
                  </div>
                  <div className="data-table-container" style={{ maxHeight: '380px', overflowY: 'auto' }}>
                    <table className="data-table" id="multi-phase-candidates-table">
                      <thead>
                        <tr>
                          <th>Phase</th>
                          <th>Candidate Model</th>
                          <th>Horizon</th>
                          <th>Modality</th>
                          <th>Role / Status</th>
                          <th className="num-col">Benchmark IC</th>
                          <th className="num-col">HAC p</th>
                          <th>Caveats / Limitations</th>
                        </tr>
                      </thead>
                      <tbody>
                        {multiPhaseRegistry.map((row) => (
                          <tr key={`${row.phase}-${row.modelId}`}>
                            <td className="font-mono" style={{ fontSize: '11px' }}>{row.phase}</td>
                            <td className="font-mono" style={{ fontWeight: 600 }}>{row.displayName}</td>
                            <td style={{ fontSize: '11px' }}>{row.horizon}</td>
                            <td style={{ fontSize: '11px' }}>{row.modality}</td>
                            <td>
                              <span className={`badge-tag ${row.selectionStatus.includes('Not Selected') ? 'badge-offline' : 'badge-experimental'}`} style={{ fontSize: '10px' }}>
                                {row.selectionStatus}
                              </span>
                            </td>
                            <td className="num-col font-mono">
                              {row.meanIc !== null ? `${row.meanIc >= 0 ? '+' : ''}${row.meanIc.toFixed(4)}` : 'N/A'}
                            </td>
                            <td className="num-col font-mono">
                              {row.hacPvalue !== null ? row.hacPvalue.toFixed(4) : 'N/A'}
                            </td>
                            <td style={{ fontSize: '10px', color: 'var(--text-dim)', maxWidth: '280px' }}>{row.limitations}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* Economic Friction Table (Dynamic from Phase 8R.2) */}
              {phase8Data.economic_friction_results?.m_market_only && (
                <div className="card">
                  <div className="card-header">
                    <span className="card-title">
                      <TrendingDown size={16} style={{ color: 'var(--accent-red)' }} />
                      <span>Phase 8R.2 Economic Simulation &amp; Friction Realism (2022–2023 Benchmark)</span>
                    </span>
                    <span className="badge-tag badge-status font-mono">Gross vs 10–30 bps Net Sharpe</span>
                  </div>
                  <div className="data-table-container">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Metric</th>
                          <th className="num-col">M_MKT</th>
                          <th className="num-col">M_FIN</th>
                          <th className="num-col">M_COMB</th>
                        </tr>
                      </thead>
                      <tbody>
                        {['gross_sharpe', 'cum_gross_return', 'ann_volatility'].map((metricKey) => (
                          <tr key={metricKey}>
                            <td style={{ fontWeight: 600 }}>{metricKey.replace(/_/g, ' ').toUpperCase()}</td>
                            {['m_market_only', 'm_financial_specialist', 'm_combined'].map((mk) => {
                              const val = phase8Data.economic_friction_results?.[mk]?.[metricKey];
                              return (
                                <td key={mk} className="num-col font-mono">
                                  {val !== undefined
                                    ? metricKey === 'gross_sharpe'
                                      ? val.toFixed(3)
                                      : `${(val * 100).toFixed(2)}%`
                                    : 'N/A'}
                                </td>
                              );
                            })}
                          </tr>
                        ))}
                        {['10bps', '20bps', '30bps'].map((bpsKey) => (
                          <tr key={bpsKey} style={{ background: 'rgba(244, 63, 94, 0.05)' }}>
                            <td style={{ fontWeight: 600, color: 'var(--accent-red)' }}>Net Sharpe @ {bpsKey}</td>
                            {['m_market_only', 'm_financial_specialist', 'm_combined'].map((mk) => {
                              const val = phase8Data.economic_friction_results?.[mk]?.cost_scenarios?.[bpsKey]?.net_sharpe;
                              return (
                                <td key={mk} className="num-col font-mono text-negative" style={{ fontWeight: 600 }}>
                                  {val !== undefined ? val.toFixed(2) : 'N/A'}
                                </td>
                              );
                            })}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* Phase 8R.2 Remediated Feature Catalog (17 Features) */}
              <div className="card">
                <div className="card-header" style={{ flexWrap: 'wrap', gap: '8px' }}>
                  <span className="card-title">
                    Phase 8R.2 Remediated Financial Feature Catalog ({phase8Data.financial_features?.length || 17} Model Inputs)
                  </span>
                  <span className="badge-tag badge-status font-mono">16 Ratios + Filing Age (Zero Lookahead PIT)</span>
                </div>
                {phase8Data.dataset_manifest?.financial_feature_reconciliation?.explanation && (
                  <div style={{ padding: '0 0 10px', fontSize: '11px', color: 'var(--text-muted)' }} id="manifest-reconciliation-note">
                    <strong>Manifest Reconciliation:</strong> {phase8Data.dataset_manifest.financial_feature_reconciliation.explanation}
                  </div>
                )}
                <div className="data-table-container">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Feature Identifier</th>
                        <th>Category</th>
                        <th>Definition / Remediation Policy</th>
                        <th>PIT &amp; Duration Guarantee</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(phase8Data.financial_features || []).map((fname) => {
                        const meta = PHASE8R2_FEATURE_DESCRIPTIONS[fname] || {
                          category: 'Financial',
                          formula: 'Phase 8R.2 SEC XBRL Feature',
                          policy: 'Point-in-time acceptance <= exchange close.',
                        };
                        return (
                          <tr key={fname}>
                            <td><span className="feature-tag">{fname}</span></td>
                            <td><span className="category-pill">{meta.category}</span></td>
                            <td className="font-mono" style={{ fontSize: '11px' }}>{meta.formula}</td>
                            <td style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>{meta.policy}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )
        )}
      </div>
    </div>
  );
}
