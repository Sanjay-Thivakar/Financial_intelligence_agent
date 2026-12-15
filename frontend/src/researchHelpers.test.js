import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  resolveValidDecisionDate,
  computeEffectiveDecisionDate,
  describeDecisionFunnelAlignment,
  normalizePhase5kCandidates,
  buildMultiPhaseCandidateRegistry,
  extractRuntimeTraceSummary,
  shouldSkipPhase8Fetch,
} from './researchHelpers.js';

test('resolveValidDecisionDate derives latest valid Phase 8 date instead of market 2023-12-28', () => {
  const res = resolveValidDecisionDate({
    requestedDate: '',
    availableDates: ['2020-01-08', '2023-12-19', '2023-12-20'],
    latestDate: '2023-12-20',
    marketLatestDate: '2023-12-28',
  });
  assert.equal(res.date, '2023-12-20');
  assert.equal(res.isValidInPhase8, true);
  assert.equal(res.isEmptyDataset, false);
});

test('resolveValidDecisionDate preserves valid user date and adjusts out-of-range dates', () => {
  const validUser = resolveValidDecisionDate({
    requestedDate: '2023-12-19',
    availableDates: ['2020-01-08', '2023-12-19', '2023-12-20'],
    latestDate: '2023-12-20',
  });
  assert.equal(validUser.date, '2023-12-19');
  assert.equal(validUser.source, 'requested_valid');

  const invalidMarketEnd = resolveValidDecisionDate({
    requestedDate: '2023-12-28',
    availableDates: ['2020-01-08', '2023-12-19', '2023-12-20'],
    latestDate: '2023-12-20',
  });
  assert.equal(invalidMarketEnd.date, '2023-12-20');
  assert.equal(invalidMarketEnd.source, 'adjusted_to_latest_available');
});

test('resolveValidDecisionDate handles completely empty datasets gracefully', () => {
  const res = resolveValidDecisionDate({
    requestedDate: '',
    availableDates: [],
    latestDate: '',
    marketLatestDate: '',
  });
  assert.equal(res.date, '');
  assert.equal(res.isEmptyDataset, true);
  assert.equal(res.source, 'empty_dataset');
});

test('normalizePhase5kCandidates exposes all candidates and marks none production-approved', () => {
  const mockPayload = {
    metadata: { date_range: '2019-01-02 to 2020-06-10' },
    aggregate_model_metrics: {
      ridge_regression: { rmse: 0.0652, mae: 0.0399, directional_hit_rate: 0.549, is_production_approved: false },
      elastic_net: { rmse: 0.0648, mae: 0.0394, directional_hit_rate: 0.557, is_production_approved: false },
      ridge_cs_scaled: { rmse: 0.0682, mae: 0.0440, directional_hit_rate: 0.480, is_production_approved: false },
    },
    portfolio_simulation: {},
  };
  const candidates = normalizePhase5kCandidates(mockPayload);
  assert.equal(candidates.length, 3);
  assert.ok(candidates.some((c) => c.modelId === 'elastic_net'));
  assert.ok(candidates.some((c) => c.modelId === 'ridge_cs_scaled'));
  assert.ok(candidates.every((c) => c.isProductionApproved === false));
});

test('buildMultiPhaseCandidateRegistry marks GRU as Evaluated Not Selected and never promotes unapproved models', () => {
  const mockPhase8 = {
    status: 'available',
    market_features: new Array(15).fill('m'),
    financial_features: new Array(17).fill('f'),
    holdout_results: {
      m_market_only: { ic_pooled_holdout: { mean_daily_ic: 0.01356, hac_pvalue: 0.1138 }, regression: { mae: 0.0217 } },
    },
    research_extensions: {
      phases: {
        phase8r3a2: {
          horizon_sessions: 21,
          selection_outcome: 'NOT_SELECTED',
          models: {
            gru_market_only: { benchmark_mean_ic: 0.00929, benchmark_hac_pvalue: 0.5606, status: 'Evaluated — Not Selected', is_production_approved: false },
          },
        },
      },
    },
  };
  const registry = buildMultiPhaseCandidateRegistry(mockPhase8);
  const gru = registry.find((r) => r.modelId === 'gru_market_only');
  assert.ok(gru);
  assert.equal(gru.selectionStatus, 'Evaluated — Not Selected');
  assert.equal(gru.isProductionApproved, false);
});

test('extractRuntimeTraceSummary preserves 3-component statuses without fabricating News contribution', () => {
  const trace = extractRuntimeTraceSummary({
    model_id: 'Ridge-Market-Only-v1-Prototype',
    model_version: 'Ridge-Market-Only-v1-Prototype',
    prediction_timestamp: '2026-12-15T12:00:00Z',
    as_of_timestamp: '2023-07-10T20:00:00Z',
    modalities_used: ['market_price_volume'],
  });
  assert.equal(trace.components.market_intelligence.utilized, true);
  assert.equal(trace.components.financial_reports_intelligence.utilized, false);
  assert.equal(trace.components.financial_news_intelligence.utilized, false);
  assert.equal(trace.components.financial_news_intelligence.status, 'unavailable');
});

test('computeEffectiveDecisionDate resolves empty-Phase-8 ticker date once marketData arrives without race bug', () => {
  // Direct navigation to BLK before marketData finishes loading
  const awaitingMarket = computeEffectiveDecisionDate({
    userDateState: { ticker: '', date: '', hasEdited: false },
    dateState: { ticker: 'BLK', availableDates: [], defaultDate: '', ready: true },
    selectedTicker: 'BLK',
    marketLatestDate: '',
  });
  assert.equal(awaitingMarket.date, '');
  assert.equal(awaitingMarket.source, 'awaiting_market_series');

  // marketData arrives asynchronously with 2020-04-29
  const afterMarketArrives = computeEffectiveDecisionDate({
    userDateState: { ticker: '', date: '', hasEdited: false },
    dateState: { ticker: 'BLK', availableDates: [], defaultDate: '', ready: true },
    selectedTicker: 'BLK',
    marketLatestDate: '2020-04-29',
  });
  assert.equal(afterMarketArrives.date, '2020-04-29');
  assert.equal(afterMarketArrives.source, 'market_fallback_after_async');

  // User manually edits date -> strictly preserved even after market updates
  const userEdited = computeEffectiveDecisionDate({
    userDateState: { ticker: 'BLK', date: '2020-03-15', hasEdited: true },
    dateState: { ticker: 'BLK', availableDates: [], defaultDate: '', ready: true },
    selectedTicker: 'BLK',
    marketLatestDate: '2020-04-29',
  });
  assert.equal(userEdited.date, '2020-03-15');
  assert.equal(userEdited.source, 'user_edited');
});

test('describeDecisionFunnelAlignment labels Market-Only Policy explicitly when non-market model is selected', () => {
  const mkt = describeDecisionFunnelAlignment('m_market_only');
  assert.equal(mkt.isMarketOnlySelected, true);
  assert.equal(mkt.mismatchNotice, '');

  const fin = describeDecisionFunnelAlignment('m_financial_specialist');
  assert.equal(fin.isMarketOnlySelected, false);
  assert.match(fin.title, /Market-Only Prototype Policy/i);
  assert.match(fin.mismatchNotice, /archived Phase 8R\.2 historical forecasts/i);
});

test('shouldSkipPhase8Fetch skips initial duplicate but never serves stale OOB diagnostics on latestDate recovery', () => {
  const loadedLatest = { ticker: 'AAPL', _loadedAsOfDate: '2023-12-20', point_in_time_features: { fin_filing_age_days: 47.8 } };
  assert.equal(
    shouldSkipPhase8Fetch({ phase8Data: loadedLatest, selectedTicker: 'AAPL', asOfDate: '2023-12-20' }),
    true
  );
  assert.equal(
    shouldSkipPhase8Fetch({ phase8Data: loadedLatest, selectedTicker: 'AAPL', asOfDate: '2023-12-28' }),
    false
  );

  // Stale 2023-12-28 payload (predictions: [], point_in_time_features populated) MUST NOT skip fetch when recovering to 2023-12-20
  const staleOobPayload = { ticker: 'AAPL', _loadedAsOfDate: '2023-12-28', predictions: [], point_in_time_features: { fin_filing_age_days: 55.8 } };
  assert.equal(
    shouldSkipPhase8Fetch({ phase8Data: staleOobPayload, selectedTicker: 'AAPL', asOfDate: '2023-12-20' }),
    false
  );
  assert.equal(
    shouldSkipPhase8Fetch({ phase8Data: loadedLatest, selectedTicker: 'MSFT', asOfDate: '2023-12-20' }),
    false
  );
});
