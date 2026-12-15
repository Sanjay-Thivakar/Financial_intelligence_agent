# Phase 8R.3A.2 — Controlled GRU Temporal Model Evaluation Handover Report

**Generated For:** Independent Engineering Review & Project Continuity (ChatGPT / Senior Research Review)  
**Repository:** `project/` (Branch: `master`, HEAD: `34afff46a9b2fd743117ed598b5b0087c6c67af2`)  
**Zero-Budget Mandate:** \$0.00 / ₹0.00 spent (open-source CPU PyTorch + existing local historical archives only)

---

## A. Phase Identification

- **Phase / Sub-Phase Identifier:** `Phase 8R.3A.2` *(Controlled GRU Temporal Model Evaluation)*
- **Title:** Controlled GRU Temporal Evaluation (`Market-Only`, `Financial-Event`, `Dual-Branch`, and Ablations) on 21-Trading-Day Sector-Neutral Excess Returns
- **Completion Date:** `2026-12-11`
- **Status:** `ACCEPTED WITH LIMITATIONS` *(Experiment cleanly executed and verified; provisional empirical verdict: **DO NOT SELECT GRU** over `HistGradientBoostingRegressor` Market-Only baseline)*
- **Relationship to Larger Project:** Sequential neural follow-up to **Phase 8R.3A.1** ([PHASE_8R3A1_HANDOFF.md](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/docs/phase_reports/PHASE_8R3A1_HANDOFF.md)) under **Component 2 (Financial Reports Intelligence)** before considering `TCN`/`LSTM` extensions, Form 8-K recovery, UI fixes, or **Component 3 / Phase 9 (Financial News Intelligence)**.

---

## B. Objective, Scope, and Repository Integrity

### Objective & Exclusions
Evaluate whether compact CPU-trained GRU sequence encoders over (a) `60`-session historical market windows and (b) `8–12` chronological SEC EDGAR XBRL filing events outperform Phase 8R.3A.1 conventional 21-day baselines (`Ridge`, `HistGradientBoostingRegressor`, `RandomForestRegressor`) plus a `train_mean` baseline on `target_sec_excess_21d`.

**Strictly Excluded (Untouched):** Phase 9 / Financial News, live ingestion or `BUY`/`HOLD`/`SELL` production inference, frontend/API integration, Transformers, full `TCN` or full `LSTM` benchmarks (only a bounded 2-epoch CPU runtime/parameter LSTM diagnostic was executed per Section 10), `63d` confirmatory modeling (`EXPLORATORY_UNDERPOWERED`), prior `phase8_*` / `phase8r2_*` / `phase8r3a1_*` artifacts, and Git commits/pushes.

### Repository & Archive Integrity
- **Git Branch & HEAD:** `master` at `34afff46a9b2fd743117ed598b5b0087c6c67af2` (unchanged; pre-existing uncommitted frontend/API work preserved).
- **Protected Archive (`project/data.zip`):** Byte-for-byte intact pre- and post-experiment (`SHA-256: 099AE000F5DE877C70958F2DFEA7011374C25FA86AC3BBC585B84634B4FA44C2`).
- **Secret Hygiene:** `.env` ignored by `.gitignore:2` (`.venv*/` also ignored by `.gitignore:57`).

---

## C. Environment & Compatibility Details

- **Pre-Existing System Python (Left Untouched):** `C:\Python314\python.exe` (`Python 3.14.6`), `12` logical CPU cores, `15.27 GB` RAM, Windows 11 (`no GPU / CUDA False`), lacked `torch` and `tensorflow`.
- **Isolated Execution Virtual Environment Created (`project/.venv_gru`, gitignored via `.venv*/`):**
  - Created cleanly from existing local interpreter `Python 3.11.9` (`$env:LOCALAPPDATA\Programs\Python\Python311\python.exe`) without altering `C:\Python314`.
  - Installed CPU-only open-source packages (`0` paid services): `torch 2.15.0+cpu` (`torch_threads = 6`, `cuda_available = False`), `pandas 3.1.2`, `numpy 2.4.6`, `pyarrow 26.0.1`, `scipy 1.17.1`, `scikit-learn 1.9.1`, `psutil 7.2.2`, `pytest 9.2.0`, `requests 2.34.2`.
- **Cross-Version Findings Documented:**
  1. Unrelated `src/data/sec/fetcher.py:125` raises `NameError: name 'List' is not defined` under Python 3.11 eager type annotation evaluation when importing `src.data.sec.__init__`. Rather than modifying `fetcher.py` cleanly outside scope, `phase8r3a2_gru.py` loads `src/data/sec/point_in_time.py` directly via `importlib.util.spec_from_file_location`.
  2. In `pandas 3.1.2`, `pd.to_datetime(..., utc=True)` defaults to microsecond/non-ns resolution unless explicitly cast via `.astype("datetime64[ns, UTC]")`; fixed explicitly before `.astype("int64")` nanosecond comparisons.

---

## D. Data, Sequence Construction & Point-in-Time Safeguards

- **Exact Matched Cohort (100% Parity with Phase 8R.3A.1 `21d`):**
  - Source PIT table: `phase8_point_in_time_dataset.parquet` (`327,103 × 106`, `SHA-256: 414d21cb458a6c1c46a7da2f847379fd5da50a58a5a0c5337ae0441c3c48ca9f`).
  - `eval_eligible_21d = (target_forward_return_21d_valid == True) & (fin_core_valid == True)` -> **`301,236` total rows** (`99,803` dev OOS rows across `421` dates in 4 semi-annual folds; `105,201` reused `2022–2023` benchmark rows across `458` dates). Zero observations were dropped by sequence length constraints.
- **Experiment A Market Sequence (`L = 60` consecutive trading sessions ending at $T$):**
  - Recomputed the exact `15` Phase 8R.3A.1 cleaned stationary market features (`MarketFeatureEngine`, `DecisionTimingMode.MARKET_CLOSE`) from `phase6_9a1_market_eligible.parquet` (`>= 2017-06-01`, keeping `2018-01-01..2023-12-28`).
  - Gives ALL `305` companies `>= 251` prior sessions by `2019-01-02` (`< 1e-13` exact numerical parity on `2019–2023`, `0` NaNs in `2018`) and slices `[pos - 59 : pos + 1]` on the fly via contiguous flat NumPy indexing (`build_flat_market_array`, `big_mkt`), avoiding copying a multi-gigabyte tensor.
- **Experiment B Financial Filing-Event Sequence (`K = 10` prior SEC filings, NO daily repetition):**
  - Built incremental `O(N_facts)` per-filing scanner `FinancialEventStore` across all **`12,020` unique SEC filings** (`phase8_financial_facts.parquet`, `2014–2023`), taking `10.3s` and achieving **`0.0` exact ratio parity** against Phase 8R.2 on `GOOG`, `CAT`, and `JPM`.
  - **Per-Event Vector (`35` dims × up to `K = 10` chronological filings):**
    - `15` pure XBRL accounting ratios (`EVENT_ACCOUNTING_RATIOS`: margins, ROA/ROE, debt vs liabilities leverage, liquidity, OCF/FCF/accruals — excluding stock price `close`-dependent `fin_earnings_yield`).
    - `15` binary missingness masks (`1.0` where missing before train-only median imputation, zeroing imputed standardized slots).
    - `fin_is_amended` (`10-K/A`, `10-Q/A`), `fin_is_annual` (`10-K`, `10-K/A`), `log1p(delta_days_since_prev_filing)` (train-standardized), dynamic query-time `log1p(age_at_decision_days)` at `16:00 ET` close $T$, and `event_present_mask` (`1.0` real vs `0.0` left-pad when `< 10` historical filings exist).
  - **PIT Gates:** `acceptance_timestamp <= cutoff_utc(T, "16:00:00")`, DST-aware EST/EDT cutoffs, and conservative `filed_date < trading_date` quarantine for ambiguous midnight-UTC rows.
- **Leakage & Split Safeguards:**
  - `21`-session purged expanding splits matching Phase 8R.3A.1 (`assert_zero_fold_leakage`), plus chronological `21`-session purged inner splits (`make_purged_inner_split`) for early stopping and config selection (`h32_l1` vs `h64_l1`).
  - **Train-Only Preprocessing:** `SimpleImputer(strategy="median", keep_empty_features=True)` + `StandardScaler()` fitted strictly inside `df_tr_in` during tuning, then refitted strictly inside full `df_tr` (`<= train_end`) before outer prediction (`df_va` or `2022–2023` benchmark).

---

## E. Model Architectures & Controlled Training Configuration

1. **Train-Mean Baseline (`train_mean`):** Constant fold training target mean (`np.mean(y_tr)`).
2. **Experiment A — `gru_market_only` (`MarketGRU`):** `nn.GRU(15 -> H) -> Dropout(0.2) -> Linear(H, 1)` (`4,737` params @ `H=32`; `15,617` @ `H=64`).
3. **Experiment B — `gru_financial_only` (`FinancialEventGRU`):** `nn.GRU(35 -> H) -> Dropout(0.2) -> Linear(H, 1)` (`6,657` params @ `H=32`; `20,033` @ `H=64`).
4. **Experiment C — `gru_dual_branch` (`DualBranchGRU`):** Independent `MarketGRU` (`15 -> H`) + `FinancialEventGRU` (`35 -> H`) -> concat `[h_mkt, h_fin]` -> `Dropout(0.2) -> Linear(2H, 32) -> ReLU -> Dropout(0.2) -> Linear(32, 1)` (`13,441` params @ `H=32`).
5. **Ablation 4 — `gru_market_plus_static_fin` (`MarketStaticFinGRU`):** `MarketGRU` (`15 -> H`) concatenated with static Phase 8R.2 `17` financial features -> same fusion MLP (`18,209` params @ `H=64`).
6. **Ablations 5 & 6 (`gru_dual_ablate_fin` / `gru_dual_ablate_mkt`):** Zero-masking financial or market branch latent vectors (`z_f = 0` or `z_m = 0`) on the trained `DualBranchGRU` during evaluation.
- **Predeclared Tuning & Training (`seed = 42`):** Grid `{h32_l1 (H=32, 1L, drop=0.2), h64_l1 (H=64, 1L, drop=0.2)}` selected by inner purged RMSE; `Adam(lr=1e-3, weight_decay=1e-4)`, `MSELoss`, `grad_clip=1.0`, `batch_size=1024`, `max_epochs=6`, `patience=2`; selected `(best_cfg, best_epoch)` refit cleanly for `best_epoch` epochs on full `df_tr`. Note: `2`-layer (`h64_l2`) was benchmarked (`53.8s` per `2` epochs vs `19.7s` for `h64_l1`) and excluded from the search grid to keep `4`-fold CPU training tractable (`1h 20m` total run vs `> 3h`).

---

## F. Experiments and Results *(21-Day Primary Horizon, `target_sec_excess_21d`)*

### 1. Development Walk-Forward Summary (`2020–2021`, `99,803` rows, `421` dates, `NW L = 20`)

| Model | Selected Cfgs (`F1..F4`) | Pooled Dev IC (`p`, `IR`) | Fold Mean ± Std (`Pos Folds`) | RMSE | Pred Std | MTM GSh (`N20 Sh`, `Emp 1-Way TO`) | Block Sh (`n=21`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`hist_gbr__m_market_only`** *(8R.3A.1 Base)* | `N/A` | **`+0.04132` (`0.0017`, `+0.381`)** | *(from 8R.3A.1)* | `0.1068` | `0.01579` | **`+0.95` (`+0.79`)** | `+0.55` |
| **`random_forest__m_market_only`** *(8R.3A.1)* | `N/A` | **`+0.04487` (`0.0004`, `+0.422`)** | *(from 8R.3A.1)* | `0.1061` | `0.00788` | `+0.84` (`+0.68`) | `+0.67` |
| **`ridge__m_market_only`** *(8R.3A.1 Base)* | `N/A` | `+0.00961` (`0.5649`, `+0.068`) | *(from 8R.3A.1)* | `0.1060` | `0.00841` | `+0.25` (`+0.13`) | `+0.63` |
| `train_mean` | Constant | `0.00000` (`1.0000`, `0.000`) | `0.0000 ± 0.0000` (`0/4`) | `0.1060` | `0.00013` | `DEGENERATE` | `N/A` |
| `gru_market_only` **(Exp A)** | `h64, h64, h64, h32` | `+0.01065` (`0.4346`, `+0.085`) | `+0.01082 ± 0.02254` (`3/4`) | `0.1065` | `0.01351` | `+0.31` (`+0.18`, `6.01%`) | `+0.26` |
| `gru_financial_only` **(Exp B)** | `h64, h32, h32, h32` | `-0.00905` (`0.6176`, `-0.086`) | `-0.00891 ± 0.05970` (`1/4`) | `0.1064` | `0.01131` | `+0.78` (`+0.65`, `2.43%`) | `+0.54` |
| `gru_dual_branch` **(Exp C)** | `h32, h32, h32, h32` | `-0.00337` (`0.8339`, `-0.030`) | `-0.00312 ± 0.04681` (`2/4`) | `0.1063` | `0.01231` | `+0.32` (`+0.21`, `4.04%`) | `-0.25` |
| `gru_market_plus_static_fin` **(Abl 4)** | `h64, h32, h64, h64` | `+0.00793` (`0.6297`, `+0.081`) | `+0.00859 ± 0.05132` (`2/4`) | `0.1064` | `0.01184` | `+0.11` (`-0.02`, `4.26%`) | `+0.43` |
| `gru_dual_ablate_fin` **(Abl 5: Fin=0)** | `Dual (F=0)` | `+0.02643` (`0.1971`, `+0.185`) | **`+0.02635 ± 0.01721` (`4/4`)** | `0.1102` | `0.03007` | `+0.67` (`+0.55`, `5.27%`) | `+0.96` |
| `gru_dual_ablate_mkt` **(Abl 6: Mkt=0)** | `Dual (M=0)` | `-0.01663` (`0.3500`, `-0.157`) | `-0.01622 ± 0.07079` (`1/4`) | `0.1063` | `0.00558` | `-0.43` (`-0.50`, `2.71%`) | `-0.48` |

- **Per-Fold Development Breakdown:**
  - **Fold 1 (`2020-02..06` COVID crash/rebound):** `gru_financial_only` (`+0.0780, p=0.0000`) & `gru_dual_branch` (`+0.0602, p=0.0177`) > `gru_market_only` (`+0.0428, p=0.2376`).
  - **Folds 2–4 (`2020-07..2021-12`):** `gru_financial_only` flipped **negative in all 3 folds** (`-0.0264`, `-0.0583`, `-0.0289`), and `gru_dual_branch` dropped to `-0.0491`, `-0.0239`, `+0.0004`, while zeroing financial branch (`gru_dual_ablate_fin`) stayed positive in all 4 folds (`+0.0124`, `+0.0498`, `+0.0287`, `+0.0145`).
- **Paired Dev $\Delta\text{IC}$ (`NW L=20`):** Every primary GRU experiment significantly **underperformed** nonlinear market trees:
  - `gru_market_only - hist_gbr__m_market_only`: `-0.03067` (`t = -2.05, p = 0.0407`)
  - `gru_dual_branch - hist_gbr__m_market_only`: `-0.04469` (`t = -3.65, p = 0.0003`)
  - `gru_dual_branch - random_forest__m_market_only`: `-0.04825` (`t = -3.07, p = 0.0023`)
  - `gru_dual_branch - gru_market_only`: `-0.01402` (`t = -0.88, p = 0.3795`)

### 2. Reused Historical Benchmark (`2022–2023`, `105,201` rows, `458` dates, `NW L = 20`)
*(Reported separately; NOT used for model selection or tuning.)*

| Model | Selected Cfg (`Ep`) | Bench IC (`p`, `IR`) | RMSE | Pred Std | MTM GSh | Emp 1-Way TO | MTM N10 / N20 / N30 Sh | Max DD | Block Sh (`n=22`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`hist_gbr__m_market_only`** *(8R.3A.1)* | Tree Base | **`+0.03286` (`0.1579`, `+0.229`)** | `0.0645` | `0.00439` | **`+0.82`** | `5.63%` | **`+0.73 / +0.64 / +0.54`** | `-11.30%` | **`+0.90`** |
| **`random_forest__m_market_only`** *(8R.3A.1)* | RF Base | `+0.02526` (`0.2438`, `+0.183`) | `0.0645` | `0.00392` | `+0.67` | `5.95%` | `+0.57 / +0.46 / +0.36` | `-10.21%` | `+0.80` |
| **`ridge__m_market_only`** *(8R.3A.1)* | Linear Base | `+0.01074` (`0.5241`, `+0.082`) | `0.0645` | `0.00294` | `+0.43` | `6.68%` | `+0.29 / +0.15 / +0.02` | `-9.06%` | `-0.35` |
| `train_mean` | Constant | `0.00000` (`1.0000`, `0.000`) | `0.0645` | `0.00000` | `DEGEN` | `N/A` | `N/A` | `N/A` | `N/A` |
| `gru_market_only` **(Exp A)** | `h64_l1` (`3`) | `+0.00929` (`0.5606`, `+0.077`) | `0.0645` | `0.00346` | `+0.64` | `6.53%` | `+0.51 / +0.38 / +0.25` | `-8.69%` | `+0.06` |
| `gru_financial_only` **(Exp B)** | `h32_l1` (`5`) | `-0.00741` (`0.6889`, `-0.071`) | `0.0649` | `0.00693` | `+0.22` | `1.07%` | `+0.18 / +0.15 / +0.11` | `-8.99%` | `+0.38` |
| `gru_dual_branch` **(Exp C)** | `h32_l1` (`4`) | `+0.00904` (`0.4518`, `+0.114`) | `0.0647` | `0.00438` | `+0.48` | `4.18%` | `+0.34 / +0.20 / +0.06` | `-7.36%` | `+0.52` |
| `gru_market_plus_static_fin` **(Abl 4)** | `h64_l1` (`5`) | `-0.00191` (`0.8859`, `-0.023`) | `0.0649` | `0.00759` | `-0.25` | `4.10%` | `-0.40 / -0.55 / -0.70` | `-7.03%` | `+0.27` |
| `gru_dual_ablate_fin` **(Abl 5: Fin=0)** | Dual (`F=0`) | `+0.02308` (`0.4690`, `+0.124`) | `0.0648` | `0.00804` | `+0.71` | `5.11%` | `+0.64 / +0.57 / +0.50` | `-16.67%` | `+0.65` |
| `gru_dual_ablate_mkt` **(Abl 6: Mkt=0)** | Dual (`M=0`) | `-0.01022` (`0.4230`, `-0.136`) | `0.0647` | `0.00326` | `-0.16` | `2.53%` | `-0.28 / -0.40 / -0.52` | `-7.06%` | `-0.22` |

- **Benchmark Prediction Correlations:** `gru_market_only` strongly tracks `ridge__m_market_only` (`r = 0.8341` bench; `0.7572` dev), confirming GRU primarily learned linear/near-linear momentum-reversion representations rather than richer tree-style interaction splits (`r = 0.4996` vs `hist_gbr`). Meanwhile `gru_financial_only` was uncorrelated (`r = 0.0644..0.0823`), and adding either sequential or static financials attenuated market signal (`r = 0.1679` / `0.1673` with `ridge`).
- **Paired Benchmark $\Delta\text{IC}$ (`NW L=20`):** Zero GRU model beat `ridge__m_market_only` (`-0.00145` to `-0.01815`, `p >= 0.30`), `hist_gbr__m_market_only` (`-0.02357` to `-0.04027`), or `random_forest__m_market_only` (`-0.01597` to `-0.03267`); `gru_dual_branch - gru_market_only = -0.00025` (`p = 0.9889`); `gru_dual_branch - gru_dual_ablate_fin = -0.01404` (`p = 0.6408`).

---

## G. Runtime, Parameter Count & CPU Diagnostic Comparison

Total end-to-end execution runtime: **`4823.0s` (`1h 20m 23s`)** across 4 dev folds + benchmark + diagnostic (`6` CPU PyTorch threads, peak RSS `1.51–1.73 GB`).

| Model (Benchmark `2019–2021`, `N = 191,289`) | Selected / Tested Config | Params | Ckpt / Model Size (KB) | Total Train+Tune Sec | Inf Latency (ms / 1k) | Peak RSS (MB) | CPU Util (%) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `gru_market_only` | `h64_l1` (`3` ep refit) | `15,617` | `63.65` (`66.0` file) | `383.1s` | `58.52` | `1,650.9` | `575.2%` |
| `gru_financial_only` | `h32_l1` (`5` ep refit) | `6,657` | `28.65` (`30.2` file) | `72.8s` | `8.01` | `1,589.2` | `574.6%` |
| `gru_dual_branch` | `h32_l1` (`4` ep refit) | `13,441` | `56.56` (`59.1` file) | `477.0s` | `51.13` | `1,660.7` | `577.3%` |
| `gru_market_plus_static_fin` | `h64_l1` (`5` ep refit) | `18,209` | `74.26` (`77.2` file) | `472.0s` | `60.63` | `1,592.8` | `583.8%` |

### Controlled GRU vs. LSTM CPU Diagnostic (2 Epochs, Same Benchmark Inner Split, `129,482` train rows)
- `h32_l1`: `gru_market_only` (`4,737` params, `38.33s`, `45.38 ms/1k`, `1510.7 MB`) vs `lstm_market_diag` (`6,305` params, **`16.57s`**, **`12.15 ms/1k`**, `1587.8 MB`).
- `h64_l2`: `gru_market_only` (`40,577` params, `155.47s`, `118.09 ms/1k`, `1560.8 MB`) vs `lstm_market_diag` (`54,081` params, **`91.24s`**, **`52.90 ms/1k`**, `1729.6 MB`).
- **Empirical Finding (Contradicting Phase 8R.3A.1 Speed Hypothesis):** Although GRU has ~25% fewer parameters than LSTM, on Windows PyTorch `2.15.0+cpu` **LSTM is `1.7×–2.3×` faster in training and `2.2×–3.7×` faster in CPU inference** due to `oneDNN`/MKL fused 4-gate matrix kernels versus GRU's reset-gate split.

---

## H. Findings, Limitations & Ablation Interpretation

1. **Market GRU underperforms tree ensembles:** `gru_market_only` (`Dev IC +0.01065`, `Bench +0.00929`, correlated `r = 0.834` with `Ridge`) behaves mostly like a regularized linear filter and loses decisively to `hist_gbr__m_market_only` (`Dev +0.04132, p = 0.0017`, `Bench +0.03286`, MTM GSh `+0.82`).
2. **Sequential SEC filing trajectories fail to rescue fundamental alpha:** `gru_financial_only` succeeded only during the volatile 2020 H1 crash (`+0.0780`) and failed on Folds 2–4 (`-0.0264..-0.0583`) and Benchmark (`-0.00741`).
3. **Ablations confirm the financial branch diluted joint predictions:** Zeroing the financial branch (`gru_dual_ablate_fin`) outperformed full `gru_dual_branch` across Folds 2–4 AND Benchmark (`+0.02643` vs `-0.00337` dev; `+0.02308` vs `+0.00904` bench), whereas zeroing market (`gru_dual_ablate_mkt`) collapsed (`-0.01663` dev, `-0.01022` bench). Sequential filings outperformed `gru_market_plus_static_fin` (`-0.00191` bench), yet neither beat market-only trees.
4. **Statistical & Horizon Limitations:** Dev spans `~20` overlapping monthly blocks and Benchmark spans `22` blocks on a previously inspected `2022–2023` window; `63d` remains unsuited to `2019–2023` (`EXPLORATORY_UNDERPOWERED`), Form 8-K events remain missing after `2020-06-15`, and UI/API defects (`PredictionResearchTab.jsx`, `ModelLabTab.jsx`, `service.py`) remain open.

---

## I. Validation, Tests & Artifact Inventory

- **Tests Written & Executed (`project/.venv_gru`, `Python 3.11.9` + `torch 2.15.0+cpu`):**
  `.\.venv_gru\Scripts\python.exe -m pytest tests/test_phase8r3a2_gru.py tests/test_phase8r3a1_methodology.py -v` -> **`13 passed, 0 failed, 0 skipped`** (`14.82s`).
- **Full Backend Regression Suite Executed (`C:\Python314\python.exe`, `Python 3.14.6`):**
  `python -m pytest tests/test_phase8r3a1_methodology.py tests/test_phase8r2_remediation.py tests/test_phase8_experiments.py tests/test_phase8r_acceptance.py tests/test_phase8r1_final_verification.py tests/test_phase8i_integration.py tests/test_runtime_inference_trace.py tests/test_api.py tests/test_phase5l_screener_api.py tests/test_phase6_capability_contract.py tests/test_phase6_market_layer.py tests/test_phase6_prediction_research.py -v` -> **`150 passed, 0 failed, 0 skipped`** (`55.12s`, `1` `StarletteDeprecationWarning` on `httpx`).
- **Files Created:**
  - [phase8r3a2_gru.py](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/src/models/phase8r3a2_gru.py)
  - [evaluate_phase8r3a2_gru.py](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/scripts/evaluate_phase8r3a2_gru.py)
  - [test_phase8r3a2_gru.py](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/tests/test_phase8r3a2_gru.py)
  - [phase8r3a2_experiment_manifest.json](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/data/processed/research/phase8/phase8r3a2_experiment_manifest.json) (`1,936` B) & [phase8r3a2_experiment_results.json](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/data/processed/research/phase8/phase8r3a2_experiment_results.json) (`132,936` B)
  - `phase8r3a2_predictions_21d_development.parquet` (`6,716,001` B) & `phase8r3a2_predictions_21d_benchmark_2022_2023.parquet` (`7,061,091` B)
  - `phase8r3a2_checkpoints/bench21d_*.pt` (`4` checkpoints: `30.2 KB` – `77.2 KB`)
  - `project/.venv_gru/` (isolated Python `3.11.9` CPU environment, gitignored)
  - [PHASE_8R3A2_HANDOFF.md](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/docs/phase_reports/PHASE_8R3A2_HANDOFF.md)

---

## J. Decisions, Next Recommended Phase & Final Verdict

- **Explicit Recommendation:** **DO NOT SELECT GRU MODELS (`REJECT GRU FOR DEPLOYMENT` / `ACCEPT EXPERIMENT WITH LIMITATIONS`)**.
  Under strict PIT rules, purged chronological folds, and identical matched observations, compact GRUs do **not** improve over Phase 8R.3A.1 `HistGradientBoostingRegressor` (`m_market_only`: `21d` Dev IC `+0.04132` vs GRU `+0.01065`, $p = 0.0407$ inferior) or `RandomForestRegressor` (`+0.04487`), and neither sequential nor static financial reports improved market-only 21-day forecasting.
- **Recommended Next Step (Await ChatGPT Review & Approval First):**
  Before expanding deep temporal architectures (or skipping straight to heavyweight `TCN`/`LSTM` loops without evidence), follow the Phase 8R.3 sequence in [PROJECT_ROADMAP_AND_FINDINGS.md](file:///c:/Users/sanja/OneDrive/Documents/Sanjay/Colllege_Projects/Stock_prediction_pinnacle_project/project/docs/PROJECT_ROADMAP_AND_FINDINGS.md): (1) decide whether structured XBRL reports justify any further nonlinear/event-driven feature engineering (`2020–2023` Form 8-K recovery, QoQ/YoY surprises rather than raw sequence levels) OR formally accept Component 2's honest empirical null/negative fundamental finding; and (2) complete the Component 2 UI/API integration & defect fixes (`PredictionResearchTab.jsx`, `ModelLabTab.jsx`, `src/api/service.py`) prior to unlocking **Phase 9 (Financial News Intelligence)**.
