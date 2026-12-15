/**
 * Pure state, date-resolution, model-catalog, and runtime-trace helpers
 * for PredictionResearchTab and ModelLabTab (Phase 8R.4).
 */

/**
 * Resolves a valid decision date from actual dataset/API observation bounds.
 * Never hardcodes fallback dates like '2023-12-20' or '2023-12-28'.
 */
export function resolveValidDecisionDate({
  requestedDate = '',
  availableDates = [],
  latestDate = '',
  marketLatestDate = '',
} = {}) {
  const dates = Array.isArray(availableDates) ? availableDates.filter(Boolean) : [];
  const trimmed = typeof requestedDate === 'string' ? requestedDate.trim() : '';

  if (dates.length > 0) {
    if (trimmed && dates.includes(trimmed)) {
      return {
        date: trimmed,
        source: 'requested_valid',
        isValidInPhase8: true,
        isEmptyDataset: false,
      };
    }
    const derivedLatest =
      latestDate && dates.includes(latestDate) ? latestDate : dates[dates.length - 1];
    return {
      date: derivedLatest,
      source: trimmed ? 'adjusted_to_latest_available' : 'dataset_latest',
      isValidInPhase8: true,
      isEmptyDataset: false,
    };
  }

  if (latestDate) {
    return {
      date: latestDate,
      source: 'dataset_latest',
      isValidInPhase8: true,
      isEmptyDataset: false,
    };
  }

  if (trimmed) {
    return {
      date: trimmed,
      source: 'manual_without_phase8_dates',
      isValidInPhase8: false,
      isEmptyDataset: true,
    };
  }

  if (marketLatestDate) {
    return {
      date: marketLatestDate,
      source: 'market_fallback_empty_phase8',
      isValidInPhase8: false,
      isEmptyDataset: true,
    };
  }

  return {
    date: '',
    source: 'empty_dataset',
    isValidInPhase8: false,
    isEmptyDataset: true,
  };
}

/**
 * Computes the effective decision date during render without synchronous effect setState,
 * eliminating the async race when an empty-Phase-8 ticker loads before marketData arrives.
 */
export function computeEffectiveDecisionDate({
  userDateState = null,
  dateState = null,
  selectedTicker = '',
  marketLatestDate = '',
} = {}) {
  if (
    userDateState &&
    userDateState.ticker === selectedTicker &&
    userDateState.hasEdited
  ) {
    return {
      date: typeof userDateState.date === 'string' ? userDateState.date : '',
      isReady: Boolean(dateState?.ready && dateState?.ticker === selectedTicker),
      source: 'user_edited',
    };
  }

  if (dateState && dateState.ready && dateState.ticker === selectedTicker) {
    if (Array.isArray(dateState.availableDates) && dateState.availableDates.length > 0) {
      return {
        date: dateState.defaultDate || dateState.latestDate || dateState.availableDates[dateState.availableDates.length - 1],
        isReady: true,
        source: 'phase8_default',
      };
    }
    return {
      date: marketLatestDate || '',
      isReady: true,
      source: marketLatestDate ? 'market_fallback_after_async' : 'awaiting_market_series',
    };
  }

  return {
    date: '',
    isReady: false,
    source: 'initializing',
  };
}

/**
 * Returns explicit provenance framing for the Phase 5G Decision & Risk Funnel
 * relative to the currently selected runtime model.
 */
export function describeDecisionFunnelAlignment(runtimeModelId = 'm_market_only') {
  const isMarketOnly = !runtimeModelId || runtimeModelId === 'm_market_only';
  if (isMarketOnly) {
    return {
      isMarketOnlySelected: true,
      title: 'Phase 5G Decision & Risk Funnel (8-Stage Institutional Gating)',
      mismatchNotice: '',
    };
  }
  return {
    isMarketOnlySelected: false,
    title: 'Phase 5G Market-Only Prototype Policy (Independent of Selected Model)',
    mismatchNotice: `Selected model '${runtimeModelId}' strictly serves archived Phase 8R.2 historical forecasts and has no live estimator or decision funnel. This risk funnel evaluates only the Market-Only Ridge (17-feature) prototype policy.`,
  };
}

/**
 * Builds the ordered list of evaluated Phase 5K candidates directly from API data.
 */
export function normalizePhase5kCandidates(phase5kData) {
  if (!phase5kData || !phase5kData.aggregate_model_metrics) {
    return [];
  }
  const agg = phase5kData.aggregate_model_metrics;
  const simMap = phase5kData.portfolio_simulation || {};

  return Object.entries(agg).map(([modelId, mData]) => {
    const sim = simMap[modelId] || null;
    const icObj = mData.daily_cross_sectional_ic || {};
    return {
      modelId,
      hypothesisName: mData.hypothesis_name || modelId,
      category: mData.category || 'Research Candidate',
      modelRole: mData.model_role || (mData.is_learned_model === false ? 'Benchmark' : 'Evaluated Research Candidate'),
      approvalStatus: mData.approval_status || 'Evaluated Only (Not Production Approved)',
      isProductionApproved: Boolean(mData.is_production_approved),
      modality: mData.modality || 'Market Price / Volume',
      horizon: mData.horizon || '5 trading sessions',
      evaluationWindow: mData.evaluation_window || phase5kData.metadata?.date_range || '2019-01-02 to 2020-06-10',
      limitations: mData.limitations || '',
      rmse: typeof mData.rmse === 'number' ? mData.rmse : null,
      mae: typeof mData.mae === 'number' ? mData.mae : null,
      hitRate: typeof mData.directional_hit_rate === 'number' ? mData.directional_hit_rate : null,
      meanDailyIc: typeof icObj.mean_daily_ic === 'number' ? icObj.mean_daily_ic : null,
      hacPvalue: typeof icObj.newey_west_hac_pvalue === 'number' ? icObj.newey_west_hac_pvalue : null,
      simNetReturn: sim && typeof sim.total_net_return === 'number' ? sim.total_net_return : null,
      simMaxDrawdown: sim && typeof sim.max_drawdown === 'number' ? sim.max_drawdown : null,
      simTrades: sim ? sim.total_closed_trades : 0,
      simWinRate: sim && typeof sim.win_rate === 'number' ? sim.win_rate : null,
    };
  });
}

/**
 * Extracts multi-phase research candidates (Phase 8R.2, 8R.3A.1, 8R.3A.2 GRU, 8R.3A.3)
 * dynamically from /api/models/research/phase8 response without hardcoding rankings or metrics.
 */
export function buildMultiPhaseCandidateRegistry(phase8Data) {
  const rows = [];
  if (!phase8Data || phase8Data.status !== 'available') {
    return rows;
  }

  const ho = phase8Data.holdout_results || {};
  const econ = phase8Data.economic_friction_results || {};
  const mktCount = phase8Data.market_features?.length ?? 15;
  const finCount = phase8Data.financial_features?.length ?? 17;

  // Phase 8R.2 Remediated 5-day models
  const p8Models = [
    { id: 'm_market_only', label: 'Phase 8R.2 M_MKT (Ridge)', modality: `Market OHLCV (${mktCount} feats)`, role: 'Benchmark / Baseline' },
    { id: 'm_financial_specialist', label: 'Phase 8R.2 M_FIN (Ridge)', modality: `SEC XBRL (${finCount} feats)`, role: 'Evaluated Research Candidate' },
    { id: 'm_combined', label: 'Phase 8R.2 M_COMB (Ridge)', modality: `Market + SEC (${mktCount + finCount} feats)`, role: 'Evaluated Research Candidate' },
  ];
  for (const spec of p8Models) {
    const entry = ho[spec.id];
    if (!entry) continue;
    const ic = entry.ic_pooled_holdout || {};
    const reg = entry.regression || {};
    const ec = entry.economic_sim || econ[spec.id] || {};
    rows.push({
      phase: 'Phase 8R.2',
      modelId: spec.id,
      displayName: spec.label,
      horizon: '5d (target_sec_excess)',
      modality: spec.modality,
      evaluationPeriod: '2022–2023 Reused Benchmark',
      role: spec.role,
      selectionStatus: 'Research Evaluation Only (Not Production Approved)',
      isProductionApproved: false,
      meanIc: typeof ic.mean_daily_ic === 'number' ? ic.mean_daily_ic : null,
      hacPvalue: typeof ic.hac_pvalue === 'number' ? ic.hac_pvalue : null,
      mae: typeof reg.mae === 'number' ? reg.mae : null,
      grossSharpe: typeof ec.gross_sharpe === 'number' ? ec.gross_sharpe : null,
      netSharpe10bps: typeof ec.cost_scenarios?.['10bps']?.net_sharpe === 'number' ? ec.cost_scenarios['10bps'].net_sharpe : null,
      limitations: 'Negative net Sharpe after friction; reused 2022–2023 benchmark.',
    });
  }

  // Phase 8R.3A extensions if available
  const ext = phase8Data.research_extensions?.phases || {};

  // 8R.3A.1 Multi-horizon conventional candidates
  const a1 = ext.phase8r3a1;
  if (a1 && a1.horizons) {
    for (const [hk, hv] of Object.entries(a1.horizons)) {
      const models = hv.models || {};
      for (const [mk, mv] of Object.entries(models)) {
        rows.push({
          phase: 'Phase 8R.3A.1',
          modelId: `${hk}:${mk}`,
          displayName: `${mk} (${hk})`,
          horizon: `${hv.horizon_sessions || hk} trading sessions`,
          modality: mv.modality || 'Unknown',
          evaluationPeriod: '2022–2023 Reused Benchmark',
          role: mv.role || 'Evaluated Research Candidate',
          selectionStatus: hk === '63d' ? 'Exploratory (Underpowered Benchmark)' : 'Evaluated Research Candidate',
          isProductionApproved: false,
          meanIc: typeof mv.benchmark_mean_ic === 'number' ? mv.benchmark_mean_ic : null,
          hacPvalue: typeof mv.benchmark_hac_pvalue === 'number' ? mv.benchmark_hac_pvalue : null,
          mae: typeof mv.benchmark_mae === 'number' ? mv.benchmark_mae : null,
          grossSharpe: null,
          netSharpe10bps: null,
          limitations: hv.underpowered_warning || a1.benchmark_caveat || '',
        });
      }
    }
  }

  // 8R.3A.2 Controlled GRU evaluation (explicitly Not Selected)
  const a2 = ext.phase8r3a2;
  if (a2 && a2.models) {
    for (const [mk, mv] of Object.entries(a2.models)) {
      rows.push({
        phase: 'Phase 8R.3A.2',
        modelId: mk,
        displayName: `Temporal ${mk}`,
        horizon: `${a2.horizon_sessions || 21}d (target_sec_excess_21d)`,
        modality: mk.includes('dual') ? 'Market Sequence + SEC Filing Sequence' : mk.includes('financial') ? 'SEC Filing Event Sequence' : '60-Day Market Sequence',
        evaluationPeriod: '2022–2023 Reused Benchmark',
        role: mk === 'train_mean' ? 'Reference Baseline' : 'Experimental Temporal Model',
        selectionStatus: mv.status || 'Evaluated — Not Selected',
        isProductionApproved: false,
        meanIc: typeof mv.benchmark_mean_ic === 'number' ? mv.benchmark_mean_ic : null,
        hacPvalue: typeof mv.benchmark_hac_pvalue === 'number' ? mv.benchmark_hac_pvalue : null,
        mae: null,
        grossSharpe: null,
        netSharpe10bps: null,
        limitations: a2.selection_outcome || 'Did not outperform conventional tree baselines.',
      });
    }
  }

  return rows;
}

/**
 * Normalizes runtime inference response into consistent display metadata
 * without fabricating unavailable component contributions.
 */
export function extractRuntimeTraceSummary(prediction) {
  if (!prediction) return null;
  const cal = prediction.calendar_context || null;
  const fresh = prediction.data_freshness || null;
  const comps = prediction.component_statuses || {
    market_intelligence: {
      status: prediction.modalities_used?.includes('market_price_volume') ? prediction.inference_type : 'not_used',
      utilized: Boolean(prediction.modalities_used?.includes('market_price_volume')),
      note: 'Derived from model modalities.',
    },
    financial_reports_intelligence: {
      status: prediction.modalities_used?.includes('sec_xbrl_financial_reports') ? prediction.inference_type : 'not_used',
      utilized: Boolean(prediction.modalities_used?.includes('sec_xbrl_financial_reports')),
      note: prediction.modalities_used?.includes('sec_xbrl_financial_reports')
        ? 'SEC XBRL historical archive record.'
        : 'Not utilized by selected model.',
    },
    financial_news_intelligence: {
      status: 'unavailable',
      utilized: false,
      note: 'Phase 9 planned — Financial News specialist not yet implemented.',
    },
  };

  return {
    modelId: prediction.model_id || 'Unknown',
    modelVersion: prediction.model_version || prediction.model_id || 'Unspecified',
    predictionTimestamp: prediction.prediction_timestamp || null,
    asOfTimestamp: prediction.as_of_timestamp || null,
    calendarLabel: cal
      ? `${cal.exchange_session_date} (${cal.session_close_et}${cal.is_early_close ? ' Early Close' : ''})`
      : prediction.as_of_timestamp || 'Unspecified',
    freshness: fresh,
    warnings: Array.isArray(prediction.warnings) ? prediction.warnings : [],
    components: comps,
  };
}

/**
 * Determines whether the Phase 8R.2 detail fetch can be skipped safely.
 * Only skips when cached phase8Data already matches both ticker AND exact asOfDate.
 */
export function shouldSkipPhase8Fetch({
  phase8Data = null,
  selectedTicker = '',
  asOfDate = '',
} = {}) {
  if (!phase8Data || !selectedTicker) return false;
  if (phase8Data.ticker !== selectedTicker) return false;
  return phase8Data._loadedAsOfDate === (asOfDate || '');
}
