# Frontend Context — frontend/

> Authority: [docs/PRD.md](../docs/PRD.md) (v2.2) §6 (US-4, US-5), §7.1, §7.6,
> §7.8 — read those sections, not the whole file. v2 = **idea-in →
> gaps-out**. The old 4-page weekly-trending / single-URL SPA (Home, Insights,
> YouTube, App Store) is **replaced**, and its pages and CSS are gone from
> `src/`.

## App Structure (v2)
React 19 + Vite SPA, organised around the run lifecycle:
- **Home** → public feed of recent completed runs (idea text, completed-at, link)
  + "Start a new run" CTA. Replaces old weekly-trending Home.
- **New Run** → submit form (idea — the only field) → pre-flight loading →
  **pre-flight review** (competitor list editor + low-signal gate).
- **Run Status / Result** → in-session live progress while `running`, full
  result when `done`. Reached by approving a run or opening one from the feed,
  and addressable at `/runs/:id` — paste the URL into a fresh tab and the
  result loads directly (US-4 leave/return, US-5 share; see Patterns below).
- **All Runs** → the full `GET /runs` feed, cursor-paged (no auth/accounts in
  v1, so every completed run is public and there is nothing to scope to).

Pages live **flat in `src/`** (`HomeV2.jsx`, `NewRun.jsx`, `RunResult.jsx`,
`AllRuns.jsx`) — there is no `src/pages/` directory.

## Chrome & Design System
The shell is a sticky top header + site footer (`components/SiteHeader.jsx`,
`components/SiteFooter.jsx`), not a sidebar — v2 is document-shaped (submit →
review → read a report). `App.jsx` is the shell: header, `<Routes>`, footer,
plus scroll-to-top on navigation.

The look comes from the **v2.2 design prototype** (`~/Downloads/Trend v2.2/`,
Claude Design project `507bf203`). Its `--tie-*` tokens and `.tie-*` layout
helpers live in `src/tokens.css`; the global reset lives in `src/index.css`;
chrome rules needing `:hover` / media queries live in `src/App.css`. Everything
else is inline `style` objects, as in the prototype.

Where the prototype and the API disagree, **the API wins** — the prototype was
drawn against mock data. Notably: `GET /runs` carries no signal / top-gap,
`GapItem` has no `summary`, and the pipeline's per-source stage is not
exposed, so the running page is deliberately indeterminate rather than faking
progress. The prototype's `target_gap` field, thumbs-up, direction prompt and
report dialog are **not ported** — those surfaces were cut (#76, #89).

Shared atoms live in `components/atoms.jsx`; display helpers (`relativeTime`,
`absoluteTime`) in `src/format.js`. Reuse them instead of ad-hoc hex values or
a fourth copy of the time formatter.

## Run Lifecycle (what the UI polls)
`pending → preflight_ready → running → done | failed`. New Run drives
`pending → preflight_ready` (synchronous, ≤10s wait) then `approve` →
`running`; Result page polls `GET /runs/:id` every 5s while the status is
non-terminal (`pending` / `preflight_ready` / `running`) and stops on
`done` / `failed`.

## Patterns (Follow These)
- State via React hooks (useState, useEffect) — no Redux/Zustand.
- **Navigation uses `react-router-dom`** (routes: `/` Home feed, `/runs/new`,
  `/runs/:id`). Pages own their own navigation via `useNavigate()`; the Result
  page reads its run id from the route via `useParams()` — no `onOpenRun` /
  `runId` props, no `currentPage` state switch. This is the one sanctioned
  routing library; it supersedes the old "no router" rule to deliver US-4 / US-5
  ([docs/PRD.md](../docs/PRD.md) §6). A formal routing ADR is still to be
  recorded.
- All API calls use Fetch against the `/runs` endpoints; base URL from a config
  constant (`import.meta.env.VITE_API_BASE`), never hardcoded.
- Components are PascalCase.jsx. Each page is a top-level component; shared UI in
  `components/`.
- Lift backend calls to page level — child components don't fetch.

## Patterns to Avoid
- Do NOT add a state management library.
- Do NOT add a *second* routing library or replace `react-router-dom`; the
  single-router rule is settled. (The prior "no router at all" rule is lifted.)
- Do NOT create a `src/pages/` directory; pages are flat in `src/`.
- Do NOT call the backend from child components — lift to page level.
- Do NOT hardcode the backend URL.
- Do NOT index run pages — backend sets `X-Robots-Tag: noindex, nofollow` on
  `/runs`; don't build SEO around run content.

## Pre-flight Review Rules (PRD §7.6)
- **Low-signal gate:** when the backend's `low_signal` flag is true (1..3
  candidates found — see `LOW_SIGNAL_CANDIDATE_THRESHOLD`), show the
  acknowledgement: *"I understand the signal will be thin."* It gates `approve`
  (sends `acknowledged_low_signal: true`). Read the flag; never re-implement the
  threshold in the frontend. Zero candidates is the separate `no_sources` state.
- Do **not** reintroduce a signal-strength panel. `signal_strength` /
  `signal_reasoning` were an LLM grade of the *idea string*, produced before any
  source was fetched and never revised once the pipeline had read them — so a
  green "High signal" badge could sit directly above the low-signal
  acknowledgement. Both fields are gone from the API; candidate count is the
  only signal axis.
- **Competitor list editor:** add / remove / paste URL. Each candidate shows its
  search-API source ("found via App Store search for X").

## Result / Gap Display Rules (PRD §7.6, §7.8)
- **`partial_sources` banner** if any sources failed, naming them.
- **Ranked gap list** of scannable claim cards: gap title, `spread`, citation
  count and "Surfaced in" are always visible; the **verbatim quotes sit behind a
  per-gap disclosure** ("Show N quotes"), collapsed by default. The earlier rule
  put every quote inline — with ten gaps citing a dozen quotes each the page
  became unscannable, so the claim list reads first and the grounding is one
  click away. Quotes stay **verbatim** when opened — never paraphrased, never
  summarised away — and the citation count on the closed card keeps the weight
  of the evidence visible without expanding.
- Per gap, show: `spread` (distinct competitors) and **citation count**
  (`len(evidence_quote_ids)`) — 2 citations is visibly weaker than 12 (§7.8).
  No per-gap or per-run count *by platform*: the colour key below carries the
  platform, and the counts were a second tally of the same evidence.
- **Don't render internal ids.** `quote_id`, `run_id` and a competitor's
  `identifier` are join keys a reader can't act on, and the run's id is already
  in the address bar. Show the name, the count or the link instead.
- Do **not** reintroduce a severity or frequency readout. Both were removed from
  `GapItem`: severity was unanchored LLM output, and frequency was the citation
  count under a second label (shown beside it as if independent).
- **Coverage line:** render `coverage` as e.g. *"12 of 184 retrieved quotes were
  cited (6%)"*.
- **Quotes are colour-coded by platform:** App Store blue, YouTube red, from
  `sourceColor(source)` in `src/format.js` (`sourceColorFromToken` handles the
  `"<source>:<identifier>"` tokens in `competitors_present`). It paints the left
  rule and source name on every `QuoteBlock`, the "Surfaced in" chips, and the
  Running page's source list. A small **colour key** (`SourceLegend`) sits on
  the Findings rule and names the two hues once — not repeated per gap. Use the three steps by job: `ink` for text (AA
  4.5:1 on white), `mark` for rules/dots, `tint` for chip backgrounds only. An
  unrecognised source takes `NEUTRAL_SOURCE_COLOR` — never a borrowed hue.
  Colour stays **redundant**: the source name is spelled out beside it. Colour
  by *platform*, not per competitor — an eight-hue per-competitor ramp was
  tried and cut, since only four hues clear the colourblind separation floors
  and a run carries up to ten sources.
- There is **no methodology strip** on the result page (the "Sources /
  Quote-then-claim / Idea-blinded extraction" cells were removed). The report
  runs coverage → findings; don't reintroduce a static explainer block.
- The page ends at the gap list + a "Start another run" CTA. The thumbs-up
  control, direction prompt, and "Report this run" link were **removed** with
  the feedback + report surface in the scope-down (#89) — the Result page is
  read-only, and no component posts to `/runs/:id/feedback` or `/report`.

## Not in v2
- No NPS / sentiment ratios (structured pain only).
- No *color-coded-by-type* grouping (that was the v1 insight view) — v2 ranks
  gaps, grounded in quotes, not typed insights.
- No accounts, no real-time/streaming, no multi-idea comparison UI.
