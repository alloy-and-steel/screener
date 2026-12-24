# Screener3000 — Project Guide

## What this is

A four-system stock screener over seven pools — the S&P 500, Dow 30, Nasdaq-100,
and (from azqato) Growth 100 / Value 100 / Dividend 100, the top-100 holdings by
weight of VUG / VTV / VIG, and Total US, every US-listed VTI holding of $1B+
market cap — merged into ONE deduplicated universe (~2,000 names),
plus a 4th **informational** composite score. A Python job fetches fundamentals and
scores every name through **four independent screens** (the pass/fail gate);
a static React SPA renders the results in English or Traditional Chinese
(zh-TW). Deployed to GitHub Pages on a weekday
schedule — a public, shareable URL, no account required.

This repo is a fork of `VoxMachina1/graham-screener` (`git remote -v` /
`GET /repos/alloy-and-steel/screener` shows `parent`). Upstream diverged into
its own "v2.0 Methodology Expansion" (a 4-pillar `OverallScore` engine, sector
+ cheap-factor data, Piotroski/Altman distress signals, a screen-grade
FCFF/WACC DCF, `stats.json`, monthly snapshots) with a different frontend
(vanilla `docs/` dashboard + a GSD `.planning/` tree) and CI/branch model. That
scoring/data logic was hand-ported into this fork (not a `git merge` — the two
trees only share 6 file paths and the frontends are incompatible by design;
this fork kept its own Vite/React `web/`, `azqato.py`, and decoupled
`data`-branch CI). Upstream's `OverallScore` was wired in as an **additional,
non-gating** layer to preserve this fork's "independent systems,
disagreement is the signal" design — see the `Overall` bullet below.

Synced with upstream through `e71db99` (2026-08-10); re-checked through
`7eee1f6` (2026-09-30). Everything upstream has
published since `a8cf842` (2026-07-16) is `chore: update screener results` data
commits (upstream commits its dataset to `master`; this fork keeps it on `data`
by design). `a8cf842` itself and `d36a503` are vanilla-`docs/`-dashboard changes
with no React analogue. To re-check for drift (there is no `upstream` remote):
`git fetch https://github.com/VoxMachina1/graham-screener master && git log FETCH_HEAD --oneline -- . ':(exclude)docs/data'`.

A full function-by-function comparison against `upstream/master:stock_screener.py`
(2026-08-10) found the fork at parity or ahead everywhere. Deliberately NOT
ported, and why:

- `_compute_discounted_earnings_*` — upstream itself marks it "not an FCFF/FCFE
  DCF, does not feed the DCF value sub-score"; this fork carries the real
  FCFF/WACC DCF and keeps a leaner output.
- `growth_pct = round(growth_pct * 100, 4)` in `get_combined_data` — upstream
  still rescales Finnhub's already-whole-number `epsGrowth5Y` by 100.
- `combined_score` averaging a missing framework as a real 0% discount — this
  fork averages over the present legs only.
- `datetime.utcnow()` (deprecated) in `write_json` / `_compute_stats`.
- `row["Error"] = "No EPS"` early-return — this fork keeps unvaluable names
  visible with valuation N/A (financial-integrity rules below).
- `graham_metrics`' `min(VA, VB)` and the D/E defensive criterion — this fork
  uses the canonical 1974 formula and Graham's own long-term-debt-vs-working-
  capital / 3-year-average-EPS-growth checks.
- `overall_score(coverage_fraction=...)` — vestigial upstream, unused there.

Ported in the 2026-08-10 sync: `Valuation_Input_Warning` (every reason a row's
Lynch/Graham valuation is N/A, surfaced in the Scorecard) and the separate
`SCORE_DCF_DISCOUNT_*` band constants (same numbers as `SCORE_DISC_BANDS`, kept
apart so a Lynch/Graham recalibration can't silently move the DCF sub-score).

**azqato upstream** (`Azqato/stocks`, `screener.js` + `scripts/fetch_screener_
data.py`): `azqato.py` is a faithful port of the live STOCK model, now at
**scoring v3, "four even pillars"** — the metric weights were rebalanced
upstream (see the Azqato bullet below) and re-ported 2026-08-21. `CLAMP_Q`, tie
handling, tier cuts, the sentinel ranks, and the feed-generator field
definitions are all still verified against the live file. Everything else
published since is inapplicable by design: the MAG 10 toggle (v3.36.0), the ETF
reweighting (v3.37.0), and the v4.0.0 vanilla-HTML redesign. His **ETFs**
(v3.33.0) and **International** (v3.34.x) universes are deliberately NOT
screened here: ETFs are scored by a wholly different technicals-only model with
no EPS for Lynch/Graham to value, and International is local-exchange listings
(`005930.KS`, `7203.T`) that the Finnhub free tier doesn't cover — two of this
fork's systems would have nothing to score them with, so they could never
clear the gate. His **Growth/Value/Dividend 100** pools ARE screened (see
`INDEX_FETCHERS`), and so is his **Domestic** universe (all ~3,465 US
holdings of VTI) as `TotalUS`, floored at $1B market cap (~1,950 names). Azqato
ranks over the whole merged market, Total US included (owner's call). Still
unported: the `grossMargin`/`netMargin` feed fields and the v4.3.6
trailing ratios (`peTTM`, `fcfYield`, `roe`, ...) — research-page extras no
azqato metric reads. Re-checked through `3c6d71c` (2026-09-28, v4.9.6): scoring
unchanged. Adopted from it: the v3.37.2 stale-data
lesson — `freshness.ts`'s `STALE_AFTER_MS` is a week, not 3 days, since a
weekday cron leaves Friday's data legitimately ~3 days old on Monday morning.
To re-check: `git clone --filter=blob:none https://github.com/Azqato/stocks`
then `git log --oneline -- screener.js scripts/fetch_screener_data.py`.

The four screens (decoupled on purpose — disagreement is the signal):

- **Azqato** — pure, no-AI RELATIVE percentile model (`azqato.py`), a port of
  the live azqato screener's scoring v3 (azqato.github.io/stocks/screener.js).
  Six metrics in FOUR evenly weighted 25-point pillars (TTM 25: rev TTM 10 /
  EPS TTM 15; FWD 25: rev FWD 10 / EPS FWD 15; Valuation 25: PEG FWD; Balance
  sheet 25: cash vs debt) — trailing growth counts the same as forward
  estimates, EPS outweighs revenue inside both growth pillars; points
  ramp with percentile rank vs the loaded universe (top/bottom 22% clamp);
  missing data = hard zero. Score 0-100 -> rank tiers (S = top 10%, A = next
  10%, B = 20-50%, C = 50-75%, F = rest; perfect 100 = S+). Tiers are computed
  in ONE cross-sectional pass in `run_screener` after all tickers fetch — they
  are relative, so per-ticker code can't produce them. Pass (for the gate) =
  tier A or better. RSI(14) + 52-week position are scorecard display
  only, not scored. **Because the model is relative, the peer set IS part of
  the score**: azqato's own site loads one pool at a time, so the same name can
  sit two tiers apart there. `run_screener` therefore also re-scores each curated pool (not Total US)
  as its own cross-section into `azqato.byIndex` (score + tier only) — for the
  Scorecard's "tier within each list" section and nothing else. The list, the
  tier, and the gate all read the merged cross-section; measured on the
  2026-08-20 dataset, Nasdaq-100 names move a mean 12.8 points (65% change
  tier) between the two, so never conflate them.
- **Lynch** — growth at a reasonable price (PEG / fair-value bands).
- **Graham** — rate-adjusted intrinsic value + 8 defensive balance-sheet checks.
- **Wealthmatica** — `wealthmatica.py` (pure, absolute, per ticker): seven trend
  checks on the last 2-3 ANNUAL statements already fetched (revenue growth,
  re-acceleration, FCF > 0, FCF − SBC, gross/operating margin, EPS),
  distilled from the wealthmatica.substack.com reports — he publishes no
  thresholds, so ours are `[ASSUMED]` constants there. Share count and cash vs
  debt are deliberately NOT checks (his own picks contradict them; audit in
  the research doc). A check whose inputs are absent is N/A, not a fail
  (banks: no gross profit / operating income; WMT/VZ: no SBC row). Pass = >= 5
  checks apply AND passed >= ceil(3/4 x applicable), i.e. 6 of 7; fewer than
  5 -> verdict `None`. The frontend reads the boolean only. Research + test
  run: `docs/research/wealthmatica.md`.

The UI is a grid of stock cards. By default it shows names that clear **all
4** (`DEFAULT_PREFS`); the pass counts at the top are the headline and the
filter (all 4 / 3+ / 2+ / 1+ / any). A card opens the stock's own page in a panel
addressed by the URL hash (`#AAPL`), where tapping a tile opens that score's working.

**Look (owner's call, 2026-12-24)** — dark cards, always dark. The owner rejected
both the earlier cards (pills, rings and six labelled stats on each) and a plain
white list ("so ugly": too plain, too much text, stock page too long). So:
- **Figures and colour carry the result, not words.** Each screen is one tile
  with one figure: bright green = best grade, deep green = pass, grey = not a
  pass (`strength` in `score.ts`). Grades in words live on the stock page.
- **A card holds four things**: name and price, move since picked (or the figure
  sorted by), the tiles, the fair-price strip. A new figure goes on the stock page.
- **The stock page stays short**: working sits behind its tile, closed at first, one
  open per strip. Warnings (`Trap_Reasons`) stay in view, never behind a tile.
- Green and red otherwise mean above or below today's price or, in a tile's
  working, a good or bad mark. Tokens are in
  `index.css`. Type is Archivo, self-hosted for its width axis: tickers wide, tiles narrow.
- UI copy is short plain sentences without em dashes or `·` separators.

**Overall (informational, not gated)** — a 4th, absolute 0-100 composite
(`overall_score()` in `stock_screener.py`), ported from upstream's v2.0
methodology expansion. Does NOT feed `combinedVerdict`/`passesAll` — shown as a
sort and on the stock page only. Four renormalized-over-present pillars:
**Value 35%** (Lynch/Graham discount + FCF/earnings/shareholder yield +
distance from 52w/5y low + DCF discount), **Quality 30%** (Graham
DefensiveScore, debt/equity, current ratio, ROIC), **Growth 20%** (growth
level + stability), **Safety 15%** (Piotroski F-Score, Altman Z'', reused
Quality leverage/liquidity signals). Discount bands are rate-relativized by
the live AAA yield. A present-but-terrible input (the `WORST_DISCOUNT`
sentinel, negative D/E, non-positive growth, negative DCF discount) scores 0;
a genuinely-absent input is skipped (averaged over what's present); Piotroski/
Altman absent -> neutral 50.0 each (not skipped) so sector-excluded names
don't inherit an inflated Safety from the rest. Sector-gated: Financial
Services/Real Estate skip DCF, Financial Services also skips Altman/EV-EBIT/
earnings-yield (`_sector_allows`). All `SCORE_*`/`PILLAR_WEIGHTS`/`DCF_*`
band constants are `[ASSUMED]` first-pass estimates — monitor `stats.json`'s
`score_distribution`/`pillar_averages` before tuning them.

**Analyst score (informational, not gated)** — `analysts.py`: 0-100 from the
consensus in yfinance `.info` (already fetched): average rating 40, median
target vs price 40, high-low target spread 20; under 3 firms or any input
missing -> `None`. The mean target (`mean`) is display only: the median is
scored because one far-out target drags a mean. Weights and bands are `[ASSUMED]`. Owner asked for a custom
score, not a fifth gate (2026-12-22). It is consensus-only because no free
source carries current ratings firm by firm: Yahoo's `upgrades_downgrades`
froze on 2026-11-12, and StockAnalysis's terms ban scripted collection, so the
Scorecard links there (`links.ts`).

**SA-style quant + Alpha Picks emulator (informational, not gated)** — a forward
test of Seeking Alpha's published method (research and reconstruction spec:
`docs/research/seeking-alpha-quant.md`). `saquant.py` grades five factors
(Value, Growth, Profitability, Momentum, EPS Revisions) A+..F against the
stock's own SECTOR, rates only analyst-covered names, caps a name with one
very weak grade at Hold, and fills the five ratings at SA's observed spread
(9.5/10.4/64/8/8 %). `alphapicks.py` applies SA's Alpha Picks rules to that
rating run by run: 75 business days at Strong Buy, two slots a month (1st,
15th), sell on Sell or >180 days at Hold, SPY same-dollar benchmark. Weights,
grade bands and every rule SA doesn't publish are `[ASSUMED]` constants
there. It has no history before its launch run — never backfill it.

## Stack

- **Backend:** Python 3.14. `stock_screener.py` (pipeline + OverallScore
  engine), `azqato.py` (pure scoring, unit-testable), `monitor.py` (falsifier
  checks). Deps in `requirements.txt` (requests, pandas, fredapi,
  python-dotenv, lxml, yfinance, scipy — scipy is only for
  `_compute_fcff_reverse_dcf`'s `brentq` root-finder).
- **Frontend:** Vite 6 + React 19 + TypeScript 5.7 + Tailwind v4
  (`@tailwindcss/vite`, `@theme` tokens) + `vite-plugin-pwa` (service worker +
  manifest) + Vitest, under `web/`. Package manager **pnpm 11**.
- **Data sources:** yfinance (price, EPS history, dividends, ALL azqato model
  inputs — matching azqato's own feed generator field for field: `info`
  revenueGrowth/earningsGrowth/totalCash/totalDebt/priceEpsCurrentYear/pegRatio,
  current-fiscal-year "0y" analyst estimates — plus, for the Overall engine:
  sector/beta/currency from `.info`, 5y weekly history for price-distance
  signals, and raw cashflow/income/balance-sheet statements for the Phase 6
  factors + Piotroski/Altman/DCF), Finnhub (`/stock/metric`: EPS, 5Y growth
  — a WHOLE-NUMBER percent, e.g. 11.79 == 11.79%, verified against the live
  API; do NOT rescale by 100, that was upstream's bug — balance-sheet ratios,
  market cap), FRED (Moody's AAA yield for Graham's rate adjustment + 10-year
  Treasury `DGS10` for the DCF's cost of equity), Wikipedia (universe).
- **Hosting:** GitHub Pages via GitHub Actions. Screen and deploy are SEPARATE:
  `screen.yml` (cron -> fresh data on the `data` branch) and `deploy.yml`
  (fetch that data -> build -> publish). CI gates: `ci-python.yml` (compile +
  import smoke + `tests/test_*.py`), `ci-frontend.yml`.

## Data flow (and the one decision that matters)

Screen and publish are SEPARATE workflows, decoupled through a dedicated
`data` branch:

- **`screen.yml`** (cron + manual): offline `tests/test_*.py` pre-flight ->
  shallow-clone `origin/data` and seed the previous `results.json` (so
  `get_universe`'s constituent fallback has a last-known roster; the file is
  gitignored on `master`, so without the seed the fallback is a no-op) and the
  selection ledger `picks.json` and the Alpha Picks emulator ledger
  `alphapicks.json` (each fails the run if missing once published) ->
  run the screener -> `web/public/data/results.json` + `picks.json` + `alphapicks.json` +
  `stats.json` (universe
  aggregate stats: score distribution, sector breakdown, coverage — for future
  monitoring, no dedicated UI page yet) -> force-push those files to the
  orphan **`data` branch** (single flat commit, latest-only). On the first
  weekday of the month, also copies `results.json` into
  `web/public/data/snapshots/{date}.json` and updates its `index.json`
  manifest -- BEFORE force-pushing, prior snapshot files are pulled forward
  from that same `origin/data` clone (GitHub doesn't support
  `git archive --remote`) so they survive each run's flat-commit reset. The
  publish step also refuses to push if `generated_at` still matches the seeded
  copy -- proof the run produced fresh data rather than republishing the seed.
  On success it triggers `deploy.yml` via `workflow_run`.
- **`deploy.yml`** (a `web/**` push, a successful Screen, or manual): fetch
  `results.json` from `origin/data` -> `pnpm build` -> upload `web/dist` as a Pages
  artifact -> `deploy-pages`.

**The dataset is NEVER committed to `master`.** It lives only on the isolated
`data` branch, which the `pie` superproject's gitlink never points at -- so a data
refresh never churns the submodule pointer (the original reason data was kept off
`master`; the old design committed `docs/data/results.json` to the tracked branch
and churned it daily). A frontend-only change redeploys immediately by REUSING the
last screened data; it does not re-run the ~80-minute screener. Fresh data comes
from the cron screen (or a manual Screen run).

Bootstrap: the `data` branch must exist before the first deploy. Run **Screen**
once; `deploy.yml` fails loud with instructions if `origin/data` is missing.

Why `workflow_run` (not `push: [data]`): a `GITHUB_TOKEN` push emits no push
event (GitHub's loop guard), so the data-branch push cannot trigger deploy
directly -- Screen completion is the link.

`results.json` shape: a flat row per ticker. Lynch/Graham keys are
**double-prefixed** (`Graham_Graham_Status`, `Lynch_Lynch_Status`) because
`process_ticker` does `row.update({f"Graham_{k}": v ...})` over an
already-prefixed dict. The frontend reads those exact keys (`web/src/score.ts`,
`format.ts`, `filters.ts`, `StockCard.tsx`, `Scorecard.tsx`). Don't "fix" the prefix without updating the frontend in the same diff.
Each row also carries `Name` (Yahoo's company name; null when it has none), `picks4` (`{"1"|"2"|"3"|"4": {at, price}}`, levels never
reached absent, null if never picked) merged in by `write_json` from the ledger,
and `wealthmatica` (`{checks: {key: {value, pass}}, passed, applicable, pass}`),
`analysts` (`{score, parts, rating, count, target, mean, low, high, upsidePct}`),
`saQuant` (`{rating, score, capped, grades, pctiles}`) and `alphaPicks`
(`{streak, position}` or null).

## Layout

- `stock_screener.py` — universe -> fetch -> score -> `write_json`. Entry
  point. `get_universe` walks `INDEX_FETCHERS` (the seven pools, in membership
  order) and wraps each fetch in `_fetch_index_with_fallback`, which on failure
  falls back to that pool's membership in the last published `results.json`
  (`_cached_index_members`) and logs a warning; with no cached members it
  re-raises rather than screening a partial universe. S&P/Dow/Nasdaq come from
  Wikipedia component-list pages (the parent index articles no longer carry a
  symbols table — both fetches are pinned by regression tests); Growth/Value/
  Dividend/Total US come from Vanguard's holdings endpoint
  (`_fetch_vanguard_holdings`): G/V/D the top 100 by weight with dual share classes
  collapsed, Total US every listed symbol, each with a count band so a
  truncated response aborts instead of quietly shrinking a pool. The Total US
  $1B floor is applied in `run_screener`, not the fetcher: a name only that
  pool brought in gets its Finnhub bundle first (reused by `process_ticker`)
  and is skipped under `TOTAL_MARKET_MIN_CAP_M`; unknown cap is screened, and
  Total US is not re-scored into `byIndex` (it would repeat the tier). Also holds the `overall_score()` engine + its `SCORE_*`/`PILLAR_
  WEIGHTS`/`DCF_*` constants, the Phase 6 factor helpers (`_compute_fcf_
  yield`, `_compute_ev_ebit`, `_compute_roic`, `_compute_shareholder_yield`,
  `_compute_price_signals`), the Phase 7 distress/DCF helpers (`_compute_
  piotroski`, `_compute_altman_z`, the `_compute_fcff_*`/`_estimate_screen_
  wacc` FCFF/WACC stack), and `_validate_output_dataframe`/`_compute_stats`.
- `azqato.py` — `wilder_rsi`, `pct_of_52w_range`, `azqato_profile` (pure).
- `wealthmatica.py` — `wealthmatica_profile` (pure); `stock_screener.
  _wealthmatica_from_statements` extracts its inputs from the yfinance frames.
- `analysts.py` — `analyst_profile` (pure); `_analysts_from_info` feeds it.
- `saquant.py` — SA-style quant rating (pure, sector-relative, one pass in
  `run_screener`); inputs from `_saquant_inputs` in `stock_screener.py`.
- `alphapicks.py` — Alpha Picks emulator ledger (pure); carried in
  `alphapicks.json` on the `data` branch exactly like `picks.json`, merged
  into rows as `alphaPicks` and summarised in results.json's top-level
  `alphaPicks`. `write_json` skips advancing it when fewer than
  `MIN_SAQUANT_ROWS` names are rated (an estimates outage would end every
  streak).
- `selections.py` — the selection ledger (pure, v3): a stock is **picked at
  level N** the first run it passes EXACTLY N screens (N = 1..4); each level
  keeps that first run + price only, never overwritten. Pass gates mirror
  `web/src/score.ts` (a test diffs them).
- `monitor.py` — falsifier / drift checks.
- `tests/test_*.py` — offline regression suite (vanilla `assert`, no pytest,
  no network) covering the OverallScore engine, Phase 6 factors, Piotroski/
  Altman, the FCFF DCF stack, the output-validation guard, the selection
  ledger, the Wealthmatica checklist, the analyst score, the SA-style rating and Alpha Picks
  emulator, and the KO
  Lynch/Graham formula fixture. Run individually (`python tests/test_X.py`)
  or via the CI/pre-flight loop (`for f in tests/test_*.py; do python "$f"; done`).
- `web/src/` — SPA. `score.ts` (verdicts — the four-system gate,
  Overall is deliberately NOT here), `filters.ts` (filter + sort — missing
  values sort last in both directions), `freshness.ts` (data age, stale rule,
  next cron run — mirrors `screen.yml`'s cron), `useDataset.ts` (load + half-
  hourly background check for newer `results.json`), `prefs.ts` (last pass floor / pool / sort, kept in
  `localStorage`; the query is not saved), `selection.ts` (picks per level /
  move since; the list shows the pick at the number of screens a stock clears
  now, the scorecard all four), `StockCard.tsx` (a card in the list), `Tiles.tsx` (the strip of score
  tiles, plain or opening), `screenTiles.ts` (verdicts to tiles), `FairPrice.tsx` (strip and chart),
  `Panel.tsx` (the page over the list: scorecard and help), `FilterBar.tsx`, `Header.tsx` (title bar, freshness line), `Toasts.tsx` (new-version /
  new-data prompts), `Scorecard.tsx`, `fairPrice.ts` (Lynch/Graham/DCF/analyst
  fair prices on one scale with today's, plus their median once 3+ have a value; the four stay visible — owner's call 2026-12-24), `analysts.ts` / `links.ts` (analyst score display, StockAnalysis link), `format.ts`,
  `MethodologyDialog.tsx`, `App.tsx`, `i18n.tsx` (language: saved choice, else
  the browser's), `messages.tsx` (every UI string, `en` + `zh-TW`),
  `dataText.ts` (translates the English the backend writes into rows). Pure
  logic has `*.test.ts` beside it.
  PWA icons in `web/public/` are generated by `web/scripts/make-icons.py`.
- `.github/workflows/screen.yml` — cron + manual: run screener -> push results.json
  to the `data` branch -> trigger deploy.
- `.github/workflows/deploy.yml` — `web/**` push / Screen done / manual: fetch data
  from the `data` branch -> build -> deploy to Pages.
- `.github/workflows/ci-python.yml` — on `**.py` change: compile + import smoke.
- `.github/workflows/ci-frontend.yml` — on `web/**` change: typecheck + unit tests + build.
- `diagnose_finnhub.py`, `diagnose_yfinance.py` — ad-hoc data-source probes.

## Local development

- **Screener:** create `.env` with `FRED_API_KEY` and `FINNHUB_API_KEY`, then
  `pip install -r requirements.txt && python stock_screener.py`. (Inside the `pie`
  superproject you can also run it with an ephemeral `uv run --no-project --with
  requests --with pandas --with fredapi --with python-dotenv --with lxml --with
  yfinance --with scipy python stock_screener.py`.) It writes
  `web/public/data/results.json` and `web/public/data/stats.json`.
- **Tests:** `for f in tests/test_*.py; do python "$f"; done` (or the ephemeral
  `uv run` form above, per file) — offline, no API keys needed beyond the
  dummy values each test file sets itself.
- **Frontend:** `pnpm -C web install` then `pnpm -C web dev` ->
  `http://localhost:7273/screener/`. Port 7273 is fixed (`strictPort`); the
  `/screener/` base path matches the GitHub Pages repo name.
- **Typecheck:** `pnpm -C web run typecheck`. **Tests:** `pnpm -C web test`.
  **Build:** `pnpm -C web build`.

## Deploy (GitHub Actions -> Pages)

One-time repo setup (operator, in repo Settings):

1. Add Actions secrets `FRED_API_KEY` and `FINNHUB_API_KEY`.
2. Pages -> Source = **"GitHub Actions"** (not "Deploy from a branch").
3. Actions -> General -> Workflow permissions = **read and write** (so `screen.yml`
   can push the `data` branch). The workflow's explicit `permissions: contents:
   write` already requests it; this clears any org-level read-only default.
4. Seed the data: **Run workflow** on **Screen** once -- the `data` branch must
   exist before the first deploy.

After that: the weekday cron (`0 11 * * 1-5`) refreshes data and auto-deploys (via
`workflow_run`); a `web/**` push redeploys with the last data; **Run workflow** on
**Deploy** republishes on demand. Site: `https://<owner>.github.io/screener/`.

## Financial-integrity rules (non-negotiable — this is financial data)

- **None, never 0**, for missing data. Zero is a valid financial value (flat
  position, zero growth); a missing input is `None` and surfaces as a dash in the
  UI, never zero.
- **Never fabricate** a value to keep the pipeline moving. The screen previously
  floored non-positive growth to +1% — that invented positive fair values and
  false Buys. Don't. A name we can't value stays visible with valuation **N/A**.
- **Fail loud.** Catch only at system boundaries (data fetch / API), surface the
  failure, don't silently swallow it.
- **Publish guard.** `write_json` aborts (exit 1) unless there are >= 100
  non-error rows **and** >= 100 rows carrying a real valuation — so a fetch outage
  or a growth-feed outage can't silently publish a degraded `results.json`.
  `_validate_output_dataframe` (also called from `write_json`, also aborting)
  adds richer checks on top: required columns present, no blank/duplicate
  tickers, >= 60% of rows valid-and-scored, >= 60% with live Finnhub data,
  >= 100 rows with a complete FCFF DCF whose value range/WACC/terminal-value
  share are internally consistent.

## Gotchas

- **UI text goes in `messages.tsx`, in both languages.** `zhTW` is typed as
  `Messages`, so a key missing from it fails `typecheck`; the methodology text
  is two components in `MethodologyDialog.tsx`. Backend phrases (sectors,
  `Valuation_Input_Warning`, `Trap_Reasons`, `DCF_Data_Warning`, `DCF_Method`,
  `Error`) are translated in `dataText.ts`: a new phrase in `stock_screener.py`
  fails `dataText.test.ts` (which reads that file) until it has an entry.
  Grade strings (`Strong Buy`, `Pass`) stay English in the data — the pass
  gates read them — and only their display goes through `statusLabel`.

- **Service worker caching.** The app shell is precached; `results.json` is
  deliberately NOT (runtime `NetworkFirst`, see `vite.config.ts`): a data-only
  deploy leaves `sw.js` byte-identical, so it reaches users through the "Fresh
  data" toast, not the app "Update" prompt. Fetch it at its one stable URL with
  `cache: 'no-cache'` — a `?v=` cache-buster defeats the offline copy. A new
  deploy waits for the user's "Update" tap (`registerType: 'prompt'`).

- **The selection ledger exists only on the `data` branch** as `picks.json`
  (v3, four screens). `screen.yml` fails if the branch has neither `picks.json`
  nor the archived three-screen `selections.json` (v2, 2026-08-20 to launch,
  carried forward untouched, never read; its presence alone lets the first v3
  run start fresh). `write_json` aborts on a ledger it can't read -- either
  way, rather than re-stamping every current pick with today's price. Entry
  prices are nominal (not split-adjusted): a split after the pick shows as a
  false drop in the "since picked" move. Changing the ledger's shape means:
  bump `LEDGER_VERSION`, rename the file AND the row field (`selections.
  ROW_FIELD`; an old cached app shell reads the new `results.json`), and teach
  `screen.yml`'s seed step the old file name. Past runs can't be re-scored
  (statements aren't saved), so a new shape starts its history at launch.

- **`.gitignore` ignores `*.json`.** Any JSON that must be tracked needs an
  explicit `!path` exception (see `web/package.json`, `web/tsconfig.json`).
  `web/public/data/results.json` is intentionally NOT excepted — it stays ignored.
- **pnpm must be 10+** (the workspace `allowBuilds` allowlist that lets
  esbuild / `@tailwindcss/oxide` run their native build scripts is a pnpm 10+
  feature). CI pins pnpm 11; build locally with the same.
- **52-week range + RSI use `auto_adjust=False`** (nominal prices) so they share
  a basis with the raw `fast_info` last price and the Finviz/azqato convention.
- **Finnhub free tier is 60 req/min** (~3,500 calls/run: every Total US name is
  size-checked). `get_finnhub_metrics` spaces calls `FINNHUB_MIN_INTERVAL`
  apart, so a run is ~80 min (estimated); the publish guard covers a rate-limit-induced
  degraded run.
- Names with no usable (positive) EPS or non-positive/uncomputable growth are
  kept **visible** with valuation N/A (Graham-defensive + Azqato still
  computed — the azqato model ranks loss-makers worst on valuation instead of
  dropping them, matching the upstream screener). Error rows are only no-price
  names and per-ticker crashes (`run_screener` catches a `process_ticker`
  exception into a visible `Processing failed:` row; the publish guards catch
  it going wide).
- **Every network fetch retries with exponential backoff** —
  `_http_get_with_retries` (Wikipedia/Vanguard/Finnhub; retries 5xx/429
  honoring Retry-After) and `_call_with_retries` (FRED, and each yfinance
  field via `_yf_fetch`, one retry each). Offline tests fake HTTP by patching
  the seams `screener._HTTP_GET` and `screener._RETRY_SLEEP` (plus
  `_FINNHUB_SLEEP`/`_CLOCK` for Finnhub call spacing) — patching
  `requests.get` no longer intercepts anything and hits the real network.
