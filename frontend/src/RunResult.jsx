/* One run: polls while it is in progress, then shows the result or the failure. */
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
import { absoluteTime, sourceColor, sourceColorFromToken, sourceLabel } from "./format";

const API_BASE = import.meta.env.VITE_API_BASE;
const POLL_MS = 5000;

// What to show for each failure_reason.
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

const LEGEND_SOURCES = ["appstore", "youtube"];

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
        // Keep polling, so a brief outage does not strand the page.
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
// The API reports no per-source progress, so this shows activity, not percentages.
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
            Once every source finishes, we pool their quotes and synthesise ranked gaps. 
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
  // Memoised so the empty defaults are not new values on every render.
  const gaps = useMemo(() => run.gaps ?? [], [run.gaps]);
  const quotes = useMemo(() => run.quotes ?? {}, [run.quotes]);

  // A quote's `source_id` is its competitor's `identifier`.
  const competitors = useMemo(() => run.competitors ?? [], [run.competitors]);
  const sourceNames = useMemo(() => {
    const map = {};
    competitors.forEach((c) => {
      map[c.identifier] = c.name;
    });
    return map;
  }, [competitors]);

  // Tokens look like "youtube:qjeCeznj77s". Unknown ones are shown as they are.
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
          {/* For a finished run, updated_at is when it finished. */}
          <span>{absoluteTime(run.updated_at)}</span>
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

      {cited.length > 0 && <QuoteDisclosure quotes={cited} sourceNames={sourceNames} gapId={gap.gap_id} />}
    </article>
  );
}

// Quotes are collapsed so the list of gaps stays easy to scan.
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

