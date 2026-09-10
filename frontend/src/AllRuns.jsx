/* All Runs — every completed run in the database. Spec §9.4 / issue #64.
 *
 * There are no accounts (PRD §5), so there is nothing to scope this list to:
 * the page renders the public `GET /runs` feed as-is. It replaces the earlier
 * "My Runs" page, which filtered the same feed against run ids collected in
 * localStorage at submit time — a filter that hid runs started in any other
 * browser, and one the database was never behind.
 *
 * Rebuilt on the v2.2 design (prototype pages-myruns.jsx): a bordered list of
 * rows, newest first.
 *
 * Paging is server-side, over the feed's `before` cursor: each page asks for
 * PAGE_SIZE + 1 rows older than the last row of the previous page, keeps
 * PAGE_SIZE of them, and uses the extra row only to decide whether "Next" is
 * live. Pages already fetched are kept in state so "Previous" is a step back
 * through them rather than a refetch. (The old client-side paging existed
 * because the localStorage filter made a backend page an unknown number of
 * visible rows; with no filter the cursor is exact, and the list is no longer
 * capped at a single fetch window.)
 *
 * Page-level component owns all state and is the only thing that talks to the
 * backend (frontend/CONTEXT.md).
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

// One feed page. `before` is the previous page's oldest `completed_at`, or null
// for the first page. Returns the rows plus whether an older page exists.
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

  // Every page fetched so far, in order; `page` indexes into it.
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
    // Already fetched — stepping forward through history costs nothing.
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
      // An empty page means the tail moved under us; stay put and drop "Next".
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
    // Anywhere newer than the newest page fetched, so an older page always exists.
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

// Prev/next over the cursor-paged feed. The total is unknown — the backend
// hands out a window at a time — so the counter reports the range, not "of N".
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

// The feed only carries completed runs, so an empty list means nothing anywhere
// has reached `done` yet — an in-flight run is invisible here.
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
