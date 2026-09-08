/* Run Status / Result — stable view of one run, polled live. Spec §10 / issue #52.
 *
 * Opened after a run is approved (status `running`). Polls `GET /runs/:id`
 * every 5s while the run is non-terminal (pending / running / preflight_ready)
 * and stops once `done` or `failed`. Three render states:
 *   - running  → per-source progress shell (prototype pages-running.jsx)
 *   - done     → editorial report: coverage, then ranked gaps as scannable
 *                claim cards (title, spread, citations, surfaced-in) with the
 *                verbatim quotes behind a per-gap disclosure
 *                (prototype pages-result.jsx, "editorial" variant)
 *   - failed   → failure_reason surfaced (never a silent blank)
 *
 * Page-level component owns all state and is the only thing that talks to the
 * backend (frontend/CONTEXT.md). Quotes arrive as a { quote_id: Quote } map and
 * are looked up per gap via evidence_quote_ids.
 *
 * The run id comes from the /runs/:id route (ADR 2026-06-01 / issue #58), so a
 * pasted URL loads the run directly in a fresh tab (US-4, US-5).
 *
 * Dropped from the prototype, deliberately: the thumbs-up ("new to me")
 * control, the direction prompt and the "Report this run" dialog all belonged
 * to the feedback + report surface removed in the scope-down (issue #89) — the
 * Result page is read-only. `target_gap` and its match card went the same way
 * (issue #76). The per-gap `summary` paragraph has no field in `GapItem`.
 */
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  PrimaryButton,
  SecondaryButton,
  Pill,
  Spinner,
  ErrorBanner,
  ErrorStateCard,
  PartialSourcesBanner,
  SourceIcon,
  QuoteBlock,
  MetricCell,
  StepBadge,
} from "./components/atoms";
import { absoluteTime, categoryLabel, sourceColor, sourceColorFromToken, sourceLabel } from "./format";

const API_BASE = import.meta.env.VITE_API_BASE;
const POLL_MS = 5000; // spec open question #1 — confirmed 5s.

// Human-readable copy per `failure_reason` enum (slice 2 §5.3 / §9.2). Never
// surface the raw enum string — each terminal cause gets a clear explanation.
const FAILURE_COPY = {
  server_restart: {
    title: "This run was interrupted.",
    message:
      "The engine restarted while this run was still in progress, so it couldn’t finish. Nothing was lost on your end — start a fresh run to try again.",
  },
  sources_below_threshold: {
    title: "Too many sources failed to load.",
    message:
      "Fewer than 70% of the competitor sources came back, so we couldn’t synthesise gaps you could trust. Source errors are often transient — try the run again in a few minutes.",
  },
  internal_error: {
    title: "Something went wrong on our end.",
    message:
      "An unexpected error stopped this run before it finished. This one’s on us — start a new run to try again.",
  },
};

// The platforms the colour key names, in the order the legend lists them.
const LEGEND_SOURCES = ["appstore", "youtube"];

// Non-terminal lifecycle states keep the poll alive; `done`/`failed` stop it.
const POLLING_STATES = new Set(["pending", "preflight_ready", "running"]);

async function readError(res) {
  let detail = "";
  try {
    const body = await res.json();
    detail = typeof body?.detail === "string" ? body.detail : JSON.stringify(body?.detail ?? body);
  } catch {
    detail = res.statusText;
  }
  return detail || `Request failed (${res.status}).`;
}

export default function RunResult() {
  const { id: runId } = useParams();
  const navigate = useNavigate();
  const onNewRun = () => navigate("/runs/new");

  const [run, setRun] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!runId) return undefined;
    let active = true;
    let timer;

    async function poll() {
      try {
        const res = await fetch(`${API_BASE}/runs/${runId}`);
        if (!res.ok) {
          if (active) {
            setError(await readError(res));
            setLoading(false);
          }
          return;
        }
        const data = await res.json();
        if (!active) return;
        setRun(data);
        setError("");
        setLoading(false);
        if (POLLING_STATES.has(data.status)) {
          timer = setTimeout(poll, POLL_MS);
        }
      } catch (err) {
        if (!active) return;
        // Transient fetch failure — surface it but keep trying so a brief
        // backend blip doesn't strand a running page.
        setError(err?.message || "Lost contact with the engine. Retrying…");
        setLoading(false);
        timer = setTimeout(poll, POLL_MS);
      }
    }

    poll();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [runId]);

  if (loading && !run) {
    return (
      <Shell eyebrow="Run" title="Loading run…">
        <div style={{ display: "flex", alignItems: "center", gap: ".75rem", color: "var(--tie-fg-3)" }}>
          <Spinner size={20} /> Fetching the latest state.
        </div>
      </Shell>
    );
  }

  if (!run) {
    return (
      <Shell eyebrow="Run" title="Couldn’t load this run.">
        <ErrorBanner title="Run unavailable">{error || "No run data was returned."}</ErrorBanner>
        <div style={{ marginTop: "1.5rem" }}>
          <PrimaryButton onClick={onNewRun}>Start a new run →</PrimaryButton>
        </div>
      </Shell>
    );
  }

  if (run.status === "failed") return <FailedState run={run} onNewRun={onNewRun} />;
  if (run.status === "done") return <DoneState run={run} onNewRun={onNewRun} />;
  return <RunningState run={run} error={error} />;
}

// ── Page shell (loading / error / failed) ──────────────────────
function Shell({ eyebrow, title, sub, children }) {
  return (
    <div className="tie-page tie-page--narrow">
      <div style={{ marginTop: "1.5rem", marginBottom: "2rem" }}>
        <div className="tie-hero-eyebrow">{eyebrow}</div>
        <h1 className="tie-hero-title" style={{ fontSize: "2rem", marginBottom: sub ? ".5rem" : 0 }}>
          {title}
        </h1>
        {sub && <p className="tie-hero-sub">{sub}</p>}
      </div>
      {children}
    </div>
  );
}

// ── Running ────────────────────────────────────────────────────
/* The prototype animated each source through queued → ingesting → … → done.
 * The real pipeline tracks no per-stage progress — its in-memory job registry
 * holds only running/done/failed (app/services/run_pipeline_service.py) — so
 * there is no honest per-source percentage to render. The layout is kept — the
 * source list, the synthesis card, the failure-policy note — but the motion is
 * indeterminate: a travelling bar and a live badge per source, no fake numbers.
 * Wiring real progress means tracking a stage and exposing it on
 * `RunStateResponse`.
 */
function RunningState({ run, error }) {
  const competitors = useMemo(() => run.competitors ?? [], [run.competitors]);
  const total = competitors.length;

  return (
    <div className="tie-page tie-page--wide">
      <div style={{ marginTop: "1.5rem", marginBottom: "2rem" }}>
        <div className="tie-hero-eyebrow">Step 3 of 3 · Running</div>
        <h1 className="tie-hero-title" style={{ fontSize: "2rem", marginBottom: ".5rem" }}>
          {total > 0
            ? `Reading complaints from ${total} source${total === 1 ? "" : "s"}.`
            : "Starting your run."}
        </h1>
        <p style={{ color: "var(--tie-fg-3)", margin: 0, fontSize: ".95rem" }}>
          You can leave this tab — this URL holds the result.
        </p>
      </div>

      <IndeterminateBar
        label={
          run.status === "running"
            ? "Extracting pain per source, then synthesising grounded gaps"
            : "Waiting for the pipeline to pick this run up"
        }
      />

      <div
        style={{
          marginTop: "2rem",
          display: "grid",
          gridTemplateColumns: "minmax(0, 1fr) minmax(260px, 320px)",
          gap: "2rem",
          alignItems: "start",
        }}
      >
        <div
          style={{
            background: "var(--tie-surface)",
            border: "1px solid var(--tie-border)",
            borderRadius: "var(--tie-radius-md)",
            overflow: "hidden",
          }}
        >
          <div
            style={{
              padding: "1rem 1.4rem",
              borderBottom: "1px solid var(--tie-border)",
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              gap: ".75rem",
            }}
          >
            <h2 style={{ margin: 0, fontSize: "1rem", fontWeight: 700, color: "var(--tie-fg-1)" }}>
              Sources being read
            </h2>
            <span style={{ fontSize: ".82rem", color: "var(--tie-fg-3)", fontVariantNumeric: "tabular-nums" }}>
              {total} in this run
            </span>
          </div>
          {total === 0 ? (
            <div style={{ padding: "1.4rem", fontSize: ".9rem", color: "var(--tie-fg-3)" }}>
              The source list appears once the run is approved.
            </div>
          ) : (
            competitors.map((c, i) => (
              <SourceRow key={`${c.identifier}-${i}`} c={c} divider={i < total - 1} />
            ))
          )}
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: "1rem", position: "sticky", top: "5rem" }}>
          <SidePanel title="Synthesis" badge={<StepBadge tone="default">Pending</StepBadge>}>
            Once every source finishes, we pool their quotes and synthesise ranked gaps. Every gap
            must cite at least two of those quotes — or it’s rejected.
          </SidePanel>
          <SidePanel title="Source failure policy" muted>
            Each source retries once with backoff. If fewer than 70% succeed the run fails;
            otherwise the result names the sources that dropped out.
          </SidePanel>
          <p style={{ margin: 0, fontSize: ".82rem", color: "var(--tie-fg-3)", lineHeight: 1.5 }}>
            Idea: <span style={{ color: "var(--tie-fg-2)" }}>“{run.idea}”</span>
          </p>
        </div>
      </div>

      {error && (
        <div style={{ marginTop: "1.5rem" }}>
          <ErrorBanner title="Reconnecting…" icon="↻">{error}</ErrorBanner>
        </div>
      )}
    </div>
  );
}

function IndeterminateBar({ label }) {
  return (
    <div>
      <div style={{ marginBottom: ".5rem", fontSize: ".88rem", color: "var(--tie-fg-2)", fontWeight: 500 }}>
        {label}
      </div>
      <div
        role="progressbar"
        aria-label={label}
        style={{
          height: 6,
          background: "var(--tie-surface-muted)",
          borderRadius: "var(--tie-radius-pill)",
          overflow: "hidden",
          position: "relative",
        }}
      >
        <div
          style={{
            position: "absolute",
            inset: 0,
            width: "40%",
            background: "var(--tie-accent-gradient)",
            borderRadius: "var(--tie-radius-pill)",
            animation: "tie-bar 1.6s ease-in-out infinite",
          }}
        />
      </div>
    </div>
  );
}

function SourceRow({ c, divider }) {
  const hue = sourceColor(c.source);
  return (
    <div
      style={{
        display: "grid",
        gridTemplateColumns: "auto minmax(0,1fr) auto",
        gap: "1rem",
        alignItems: "center",
        padding: "0.95rem 1.4rem",
        borderBottom: divider ? "1px solid var(--tie-divider)" : "none",
      }}
    >
      <SourceIcon source={c.source} size={16} />
      <div style={{ minWidth: 0 }}>
        <div
          style={{
            fontSize: ".95rem",
            color: hue.ink,
            fontWeight: 600,
            whiteSpace: "nowrap",
            overflow: "hidden",
            textOverflow: "ellipsis",
          }}
        >
          {c.name}
        </div>
      </div>
      <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
        <span style={{ animation: "tie-pulse 1.6s ease-in-out infinite", display: "inline-flex" }}>
          <StepBadge tone="active">In progress</StepBadge>
        </span>
      </span>
    </div>
  );
}

function SidePanel({ title, badge, muted, children }) {
  return (
    <div
      style={{
        background: muted ? "var(--tie-surface-soft)" : "var(--tie-surface)",
        border: `1px solid ${muted ? "var(--tie-border-soft)" : "var(--tie-border)"}`,
        borderRadius: "var(--tie-radius-md)",
        padding: "1.1rem 1.25rem",
        display: "flex",
        flexDirection: "column",
        gap: ".6rem",
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: ".5rem" }}>
        <h3 style={{ margin: 0, fontSize: ".95rem", fontWeight: 700, color: "var(--tie-fg-1)" }}>{title}</h3>
        {badge}
      </div>
      <p style={{ margin: 0, fontSize: ".85rem", color: "var(--tie-fg-3)", lineHeight: 1.55 }}>{children}</p>
    </div>
  );
}

// ── Failed ─────────────────────────────────────────────────────
function FailedState({ run, onNewRun }) {
  // Map the structured failure_reason to humane copy; fall back gracefully for
  // any reason the frontend doesn't yet know about (never show the raw enum).
  const copy = FAILURE_COPY[run.failure_reason] ?? {
    title: "This run didn’t finish.",
    message: "The run failed before it could produce results. Start a new run to try again.",
  };
  return (
    <Shell eyebrow="Run · failed" title={copy.title}>
      <ErrorStateCard
        icon="⚠️"
        tone="error"
        title="The run failed."
        body={copy.message}
        cta={[
          <PrimaryButton key="new" size="sm" onClick={onNewRun}>
            Start a new run →
          </PrimaryButton>,
        ]}
      />
      <p style={{ margin: "1.25rem 0 0", fontSize: ".82rem", color: "var(--tie-fg-3)" }}>
        Idea: <span style={{ color: "var(--tie-fg-2)" }}>“{run.idea}”</span>
      </p>
    </Shell>
  );
}

// ── Done — the editorial report ────────────────────────────────
function DoneState({ run, onNewRun }) {
  // Memoised because the `?? []` / `?? {}` defaults would otherwise be a fresh
  // value each render and re-run every memo downstream of them.
  const gaps = useMemo(() => run.gaps ?? [], [run.gaps]);
  const quotes = useMemo(() => run.quotes ?? {}, [run.quotes]);

  // Quotes carry `source_id`, which the pipeline sets to the competitor's
  // `identifier` (run_pipeline_service.py). Resolving it here gives every quote
  // the competitor name in its caption instead of an opaque id.
  const competitors = useMemo(() => run.competitors ?? [], [run.competitors]);
  const sourceNames = useMemo(() => {
    const map = {};
    competitors.forEach((c) => {
      map[c.identifier] = c.name;
    });
    return map;
  }, [competitors]);

  // `competitors_present` arrives as "<source>:<identifier>" tokens
  // (e.g. "youtube:qjeCeznj77s"). Show the competitor's name instead, falling
  // back to the raw token if the id isn't in this run's competitor list.
  const namedCompetitor = (token) => {
    const id = typeof token === "string" ? token.slice(token.indexOf(":") + 1) : token;
    return sourceNames[id] ?? sourceNames[token] ?? token;
  };

  return (
    <div className="tie-page">
      <ResultHeader run={run} />

      <div style={{ display: "flex", flexDirection: "column", gap: "1.5rem" }}>
        {run.partial_sources && <PartialSourcesBanner partial={run.partial_sources} />}
        <CoverageStrip run={run} />
        {run.coverage && <CoverageLine coverage={run.coverage} />}

        <div style={{ marginTop: ".5rem" }}>
          <SectionHeading title="Findings" subtitle={<SourceLegend />} />
        </div>

        {gaps.length === 0 ? (
          <ErrorStateCard
            icon="∅"
            tone="neutral"
            title="No gap cleared the grounding bar."
            body="Nothing reached the two-citation minimum for this idea, so there is nothing we'd stand behind. Signal may be thin — consider interviews or community digging."
          />
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
            {gaps.map((gap, i) => (
              <GapArticle
                key={gap.gap_id}
                gap={gap}
                index={i + 1}
                quotes={quotes}
                sourceNames={sourceNames}
                competitorCount={competitors.length}
                nameFor={namedCompetitor}
              />
            ))}
          </div>
        )}
      </div>

      <ResultFooter onNewRun={onNewRun} />
    </div>
  );
}

function ResultHeader({ run }) {
  return (
    <header style={{ marginTop: "1rem", marginBottom: "2rem" }}>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          marginBottom: "1rem",
          gap: "1rem",
          flexWrap: "wrap",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 10, fontSize: ".8rem", color: "var(--tie-fg-3)", flexWrap: "wrap" }}>
          <span style={{ fontWeight: 600, letterSpacing: ".05em", textTransform: "uppercase" }}>Run result</span>
          <span aria-hidden="true">·</span>
          {/* `RunStateResponse` has no completed_at; on a terminal run updated_at
              is the moment it finished. */}
          <span>{absoluteTime(run.updated_at)}</span>
        </div>
        <div style={{ display: "flex", gap: ".5rem", alignItems: "center" }}>
          {run.category && <Pill muted>{categoryLabel(run.category)}</Pill>}
        </div>
      </div>
      <h1 className="tie-hero-title" style={{ fontSize: "2.4rem", marginBottom: 0, textWrap: "balance" }}>
        “{run.idea}”
      </h1>
    </header>
  );
}

function CoverageStrip({ run }) {
  const { quotes_retrieved = 0, quotes_cited = 0, citation_ratio = 0 } = run.coverage ?? {};
  const competitors = run.competitors ?? [];
  const apps = competitors.filter((c) => c.source === "appstore").length;
  const vids = competitors.filter((c) => c.source === "youtube").length;
  return (
    <section
      style={{
        padding: "1rem 1.4rem",
        background: "var(--tie-surface)",
        border: "1px solid var(--tie-border)",
        borderRadius: "var(--tie-radius-md)",
        display: "grid",
        gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))",
        gap: "1.5rem",
        alignItems: "center",
      }}
    >
      <MetricCell label="Gaps surfaced" value={(run.gaps ?? []).length.toString()} />
      <MetricCell
        label="Quotes retrieved"
        value={quotes_retrieved.toLocaleString()}
      />
      <MetricCell
        label="Quotes cited"
        value={quotes_cited.toLocaleString()}
        hint={`${Math.round((citation_ratio ?? 0) * 100)}% citation ratio`}
      />
      <MetricCell
        label="Competitors read"
        value={competitors.length.toString()}
        hint={`${apps} app${apps === 1 ? "" : "s"} · ${vids} video${vids === 1 ? "" : "s"}`}
      />
    </section>
  );
}

// The coverage sentence PRD §7.8 asks for in words, not just as tiles: a low
// citation ratio is the reader's cue that most of the pool went unused.
function CoverageLine({ coverage }) {
  const { quotes_retrieved = 0, quotes_cited = 0, citation_ratio = 0 } = coverage;
  const pct = Math.round((citation_ratio ?? 0) * 100);
  return (
    <p style={{ margin: 0, fontSize: ".88rem", color: "var(--tie-fg-3)" }}>
      <strong style={{ color: "var(--tie-fg-2)", fontWeight: 600 }}>{quotes_cited}</strong> of{" "}
      <strong style={{ color: "var(--tie-fg-2)", fontWeight: 600 }}>{quotes_retrieved}</strong>{" "}
      retrieved quotes were cited ({pct}%).
    </p>
  );
}

function SectionHeading({ title, subtitle }) {
  return (
    <div
      style={{
        borderBottom: "1px solid var(--tie-fg-1)",
        paddingBottom: ".75rem",
        display: "flex",
        alignItems: "baseline",
        justifyContent: "space-between",
        gap: 8,
        flexWrap: "wrap",
      }}
    >
      <h2 style={{ margin: 0, fontSize: "var(--tie-fs-h3)", fontWeight: 700, color: "var(--tie-fg-1)", letterSpacing: "-0.01em" }}>
        {title}
      </h2>
      {subtitle && <span style={{ fontSize: ".85rem", color: "var(--tie-fg-3)" }}>{subtitle}</span>}
    </div>
  );
}

function GapArticle({ gap, index, quotes, sourceNames, competitorCount, nameFor }) {
  const cited = (gap.evidence_quote_ids ?? []).map((id) => quotes[id]).filter(Boolean);
  const citationCount = gap.evidence_quote_ids?.length ?? 0;
  const present = gap.competitors_present ?? [];

  return (
    <article
      id={`g-${gap.gap_id}`}
      style={{
        background: "var(--tie-surface)",
        border: "1px solid var(--tie-border)",
        borderRadius: "var(--tie-radius-md)",
        padding: "1.75rem 1.75rem 1.5rem",
        display: "flex",
        flexDirection: "column",
        gap: "1.25rem",
      }}
    >
      <header>
        <span
          style={{
            display: "inline-block",
            marginBottom: ".4rem",
            fontSize: ".72rem",
            letterSpacing: ".08em",
            textTransform: "uppercase",
            color: "var(--tie-fg-3)",
            fontWeight: 600,
          }}
        >
          Gap {String(index).padStart(2, "0")}
        </span>
        <h3
          style={{
            margin: 0,
            fontSize: "1.3rem",
            fontWeight: 700,
            color: "var(--tie-fg-1)",
            lineHeight: 1.3,
            letterSpacing: "-0.01em",
            textWrap: "balance",
          }}
        >
          {gap.gap}
        </h3>
      </header>

      <GapMetadata
        gap={gap}
        citationCount={citationCount}
        competitorCount={competitorCount}
        present={present}
        nameFor={nameFor}
      />

      {/* Quotes sit behind a per-gap disclosure so the list scans as claims
          first — spread, citations and the platforms are visible without
          expanding, and the grounding is one click away. Collapsed by default;
          each gap opens independently. */}
      {cited.length > 0 && <QuoteDisclosure quotes={cited} sourceNames={sourceNames} gapId={gap.gap_id} />}
    </article>
  );
}

// The evidence drawer. Closed, it still names how much evidence is behind the
// claim; open, it renders the same verbatim `QuoteBlock`s that used to sit
// inline. Kept local to this page — a one-off, not a shared atom.
function QuoteDisclosure({ quotes, sourceNames, gapId }) {
  const [open, setOpen] = useState(false);
  const panelId = `quotes-${gapId}`;
  const count = quotes.length;

  return (
    <div>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-controls={panelId}
        style={{
          appearance: "none",
          background: "transparent",
          border: "none",
          padding: 0,
          cursor: "pointer",
          display: "inline-flex",
          alignItems: "center",
          gap: ".45rem",
          font: "inherit",
          fontSize: ".85rem",
          fontWeight: 600,
          color: "var(--tie-fg-2)",
        }}
      >
        <span
          aria-hidden="true"
          style={{
            display: "inline-block",
            fontSize: ".7rem",
            transform: open ? "rotate(90deg)" : "none",
            transition: "transform .15s ease",
          }}
        >
          ▶
        </span>
        {open ? "Hide quotes" : `Show ${count} quote${count === 1 ? "" : "s"}`}
      </button>

      {open && (
        <div
          id={panelId}
          style={{
            display: "flex",
            flexDirection: "column",
            gap: "1.1rem",
            marginTop: "1.1rem",
            paddingTop: "1.1rem",
            borderTop: "1px solid var(--tie-divider)",
          }}
        >
          {quotes.map((q) => (
            <QuoteBlock key={q.quote_id} quote={q} sourceName={sourceNames[q.source_id]} />
          ))}
        </div>
      )}
    </div>
  );
}

function GapMetadata({ gap, citationCount, competitorCount, present, nameFor }) {
  return (
    <div
      style={{
        display: "grid",
        gridTemplateColumns: "repeat(auto-fit, minmax(140px, 1fr))",
        gap: "0.85rem 1.5rem",
        padding: ".85rem 0",
        borderTop: "1px solid var(--tie-divider)",
        borderBottom: "1px solid var(--tie-divider)",
      }}
    >
      <MetaCell
        label="Spread"
        value={competitorCount ? `${gap.spread} of ${competitorCount}` : `${gap.spread}`}
      />
      {/* Citations are the strength signal now that severity/frequency are gone:
          2 citations is visibly weaker than 12 and the reader has to see which
          they're looking at (PRD §7.8). */}
      <MetaCell label="Citations" value={`${citationCount}`} />
      {present.length > 0 && (
        <MetaCellWrap label="Surfaced in">
          <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
            {present.map((token) => (
              <Pill key={token} color={sourceColorFromToken(token)}>
                {nameFor(token)}
              </Pill>
            ))}
          </div>
        </MetaCellWrap>
      )}
    </div>
  );
}

/* The colour key for everything below it: App Store blue, YouTube red. Stated
 * once, on the Findings rule, rather than per gap — the source name is still
 * spelled out on every quote, so this only names the hues (frontend/CONTEXT.md).
 */
function SourceLegend() {
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: "1rem", flexWrap: "wrap" }}>
      {LEGEND_SOURCES.map((source) => {
        const color = sourceColor(source);
        return (
          <span
            key={source}
            style={{ display: "inline-flex", alignItems: "center", gap: 6, color: color.ink, fontWeight: 600 }}
          >
            <span
              aria-hidden="true"
              style={{ width: 8, height: 8, borderRadius: "50%", background: color.mark, display: "inline-block" }}
            />
            {sourceLabel(source)}
          </span>
        );
      })}
    </span>
  );
}

function MetaCell({ label, value }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
      <span style={{ fontSize: ".7rem", letterSpacing: ".08em", textTransform: "uppercase", color: "var(--tie-fg-3)", fontWeight: 600 }}>
        {label}
      </span>
      <span style={{ fontSize: ".95rem", color: "var(--tie-fg-1)", fontWeight: 500, fontVariantNumeric: "tabular-nums" }}>
        {value}
      </span>
    </div>
  );
}

function MetaCellWrap({ label, children }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
      <span style={{ fontSize: ".7rem", letterSpacing: ".08em", textTransform: "uppercase", color: "var(--tie-fg-3)", fontWeight: 600 }}>
        {label}
      </span>
      {children}
    </div>
  );
}

function ResultFooter({ onNewRun }) {
  return (
    <footer
      style={{
        marginTop: "3rem",
        padding: "1.5rem 0 0",
        borderTop: "1px solid var(--tie-divider)",
        display: "flex",
        justifyContent: "space-between",
        alignItems: "center",
        gap: "1rem",
        flexWrap: "wrap",
      }}
    >
      <SecondaryButton size="sm" onClick={onNewRun}>
        Run a new idea
      </SecondaryButton>
    </footer>
  );
}

