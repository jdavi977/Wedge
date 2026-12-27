/* All Runs: every completed run, newest first.
 *
 * Each page asks for one extra row, which only tells us whether "Next" is
 * available. Fetched pages are kept, so "Previous" needs no refetch.
 */
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { PrimaryButton, SecondaryButton, Spinner, ErrorBanner } from "./components/atoms";
import { relativeTime } from "./format";

const API_BASE = import.meta.env.VITE_API_BASE;
const PAGE_SIZE = 10;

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

// One feed page. `before` is the oldest `completed_at` of the previous page.
async function fetchPage(before) {
  const params = new URLSearchParams({ limit: String(PAGE_SIZE + 1) });
  if (before) params.set("before", before);
  const res = await fetch(`${API_BASE}/runs?${params}`);
  if (!res.ok) throw new Error(await readError(res));
  const data = await res.json();
  const rows = Array.isArray(data) ? data : [];
  return { rows: rows.slice(0, PAGE_SIZE), hasMore: rows.length > PAGE_SIZE };
}

export default function AllRuns() {
  const navigate = useNavigate();
  const onNewRun = () => navigate("/runs/new");
  const onOpenRun = (runId) => navigate(`/runs/${runId}`);

  // Pages fetched so far; `page` indexes into it.
  const [pages, setPages] = useState([]);
  const [page, setPage] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const { rows, hasMore: more } = await fetchPage(null);
        if (!active) return;
        setPages([rows]);
        setHasMore(more);
      } catch (err) {
        if (active) setError(err?.message || "Could not reach the engine. Is the backend running?");
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const pageRuns = pages[page] ?? [];

  async function onNext() {
    if (page + 1 < pages.length) {
      setPage(page + 1);
      return;
    }
    const oldest = pageRuns[pageRuns.length - 1];
    if (!oldest) return;
    setLoading(true);
    setError("");
    try {
      const { rows, hasMore: more } = await fetchPage(oldest.completed_at);
      // The older rows are gone; stay here and drop "Next".
      if (rows.length === 0) {
        setHasMore(false);
        return;
      }
      setPages([...pages, rows]);
      setPage(page + 1);
      setHasMore(more);
    } catch (err) {
      setError(err?.message || "Could not reach the engine. Is the backend running?");
    } finally {
      setLoading(false);
    }
  }

  function onPrev() {
    if (page === 0) return;
    setPage(page - 1);
    setHasMore(true);
  }

  const first = page * PAGE_SIZE + 1;
  const last = page * PAGE_SIZE + pageRuns.length;
  const showPager = pageRuns.length > 0 && (page > 0 || hasMore || page + 1 < pages.length);

  return (
    <div className="tie-page">
      <div style={{ marginTop: "1.5rem" }}>
        <div className="tie-hero-eyebrow">All runs</div>
        <h1 className="tie-hero-title" style={{ fontSize: "2rem" }}>
          Everything that finished.
        </h1>
        <p className="tie-hero-sub">
          Every completed run in the database, newest first — no accounts, so every run is public.
        </p>
      </div>

      <div style={{ marginTop: "2.5rem" }}>
        {loading && pages.length === 0 ? (
          <div style={{ display: "flex", alignItems: "center", gap: ".75rem", color: "var(--tie-fg-3)" }}>
            <Spinner size={20} /> Loading runs…
          </div>
        ) : error ? (
          <ErrorBanner title="Couldn’t load runs">{error}</ErrorBanner>
        ) : pageRuns.length === 0 ? (
          <EmptyRuns onNewRun={onNewRun} />
        ) : (
          <div
            style={{
              border: "1px solid var(--tie-border)",
              borderRadius: "var(--tie-radius-md)",
              overflow: "hidden",
              background: "var(--tie-surface)",
              opacity: loading ? 0.6 : 1,
              transition: "opacity .15s ease",
            }}
          >
            {pageRuns.map((run, i) => (
              <RunRow
                key={run.run_id}
                run={run}
                onOpen={() => onOpenRun(run.run_id)}
                divider={i < pageRuns.length - 1}
              />
            ))}
          </div>
        )}

        {!error && showPager && (
          <Pager
            page={page}
            first={first}
            last={last}
            busy={loading}
            hasPrev={page > 0}
            hasNext={hasMore || page + 1 < pages.length}
            onPrev={onPrev}
            onNext={onNext}
          />
        )}
      </div>
    </div>
  );
}

// The API gives no total, so this shows a range rather than "of N".
function Pager({ page, first, last, busy, hasPrev, hasNext, onPrev, onNext }) {
  return (
    <div
      style={{
        marginTop: "1rem",
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        gap: "1rem",
        flexWrap: "wrap",
      }}
    >
      <div style={{ color: "var(--tie-fg-3)", fontSize: ".85rem" }}>
        Showing {first}–{last} · page {page + 1}
      </div>
      <div style={{ display: "flex", gap: ".5rem" }}>
        <SecondaryButton size="sm" onClick={onPrev} disabled={busy || !hasPrev}>
          ← Previous
        </SecondaryButton>
        <SecondaryButton size="sm" onClick={onNext} disabled={busy || !hasNext}>
          Next →
        </SecondaryButton>
      </div>
    </div>
  );
}

function RunRow({ run, onOpen, divider }) {
  const [hover, setHover] = useState(false);
  return (
    <button
      type="button"
      onClick={onOpen}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      style={{
        width: "100%",
        textAlign: "left",
        padding: "1.1rem 1.4rem",
        background: hover ? "var(--tie-surface-hover)" : "var(--tie-surface)",
        border: "none",
        borderBottom: divider ? "1px solid var(--tie-divider)" : "none",
        cursor: "pointer",
        font: "inherit",
        color: "inherit",
        display: "grid",
        gridTemplateColumns: "minmax(0,1fr) auto",
        gap: "1.5rem",
        alignItems: "center",
        transition: "background .15s ease",
      }}
    >
      <div style={{ minWidth: 0 }}>
        <div style={{ fontSize: ".78rem", color: "var(--tie-fg-3)", marginBottom: 4 }}>
          {relativeTime(run.completed_at)}
        </div>
        <div style={{ fontSize: "1rem", color: "var(--tie-fg-1)", fontWeight: 500, lineHeight: 1.4, textWrap: "pretty" }}>
          {run.idea}
        </div>
      </div>
      <span
        aria-hidden="true"
        style={{ color: "var(--tie-fg-1)", opacity: hover ? 1 : 0.5, transition: "opacity .15s ease", fontSize: 18 }}
      >
        →
      </span>
    </button>
  );
}

function EmptyRuns({ onNewRun }) {
  return (
    <div
      style={{
        border: "1px dashed var(--tie-border-strong)",
        borderRadius: "var(--tie-radius-md)",
        padding: "3rem 2rem",
        textAlign: "center",
        background: "var(--tie-surface-soft)",
      }}
    >
      <div style={{ fontSize: "1rem", color: "var(--tie-fg-1)", fontWeight: 600, marginBottom: 6 }}>
        No completed runs yet.
      </div>
      <div style={{ color: "var(--tie-fg-3)", fontSize: ".92rem", marginBottom: "1.25rem", lineHeight: 1.5 }}>
        Runs appear here once they reach done.
      </div>
      <PrimaryButton size="sm" onClick={onNewRun}>
        Start a run
      </PrimaryButton>
    </div>
  );
}
