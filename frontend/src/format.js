/* Display formatting shared across the v2 pages.
 *
 * `relativeTime` was copy-pasted into Home and My Runs; the v2.2 port adds a
 * third caller (the result header), so it lives here once. `categoryLabel` comes
 * from the prototype's components.jsx — the pre-flight classifier emits the
 * slug, the UI shows the label, and an unknown slug passes through unchanged.
 */

// Compact relative time ("3h ago"); falls back to a date for older runs.
export function relativeTime(iso) {
  if (!iso) return "";
  const then = new Date(iso);
  if (Number.isNaN(then.getTime())) return "";
  const secs = Math.round((Date.now() - then.getTime()) / 1000);
  if (secs < 60) return "just now";
  const mins = Math.round(secs / 60);
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.round(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.round(hrs / 24);
  if (days < 7) return `${days}d ago`;
  return then.toLocaleDateString();
}

// Absolute timestamp for the result header ("27 May 2026, 2:30 PM").
export function absoluteTime(iso) {
  if (!iso) return "";
  const then = new Date(iso);
  if (Number.isNaN(then.getTime())) return "";
  return then.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

const CATEGORY_LABELS = {
  "consumer-app": "Consumer app",
  "mobile-game": "Mobile game",
  "creator-tool": "Creator tool",
  productivity: "Productivity",
  "b2b-saas": "B2B SaaS",
  devtools: "Devtools",
  enterprise: "Enterprise",
  other: "Other",
};

// Category slugs come from the pre-flight classifier and are free-form, so an
// unmapped value renders as-is rather than disappearing.
export function categoryLabel(category) {
  if (!category) return "";
  return CATEGORY_LABELS[category] || category;
}

/* ── Source colour coding ──────────────────────────────────────
 * Each competitor in a run gets a hue, so a reader scanning the result can tell
 * at a glance which app or video a quote came from and see which quotes share a
 * source, without re-reading the name every time.
 *
 * Colour is always *redundant* here — the source name is spelled out beside
 * every swatch. That matters, because the hues cannot carry identity alone:
 * validated against the data-viz palette checks (OKLab ΔE, all-pairs, light
 * surface), only the first FOUR slots clear both the CVD floor (ΔE 11.1) and
 * the normal-vision floor (ΔE 15.5). The order below is chosen so that those
 * four come first and each further slot degrades as gently as possible; past
 * `SOURCE_COLORS.length` a source gets the neutral slot rather than a
 * made-up hue.
 *
 * Three steps per hue, by job:
 *   ink  — the source name as text; re-stepped to clear WCAG AA 4.5:1 on white
 *          (the palette's own chart steps sit as low as 2.1:1 and are not
 *          legible as small text).
 *   mark — dots, rules and quote borders, where 3:1 is the bar.
 *   tint — pill/wash backgrounds only, never text.
 */
const SOURCE_COLORS = [
  { ink: "#2775d3", mark: "#2a78d6", tint: "#f4f9ff" }, // blue
  { ink: "#9f6b05", mark: "#eda100", tint: "#fff7ed" }, // yellow
  { ink: "#ba527b", mark: "#e87ba4", tint: "#fff6f9" }, // magenta
  { ink: "#4a3aa7", mark: "#4a3aa7", tint: "#f7f8ff" }, // violet
  { ink: "#0d865c", mark: "#1baf7a", tint: "#e3fff0" }, // aqua
  { ink: "#d63c3d", mark: "#e34948", tint: "#fff6f4" }, // red
  { ink: "#008300", mark: "#008300", tint: "#e6ffe4" }, // green
  { ink: "#cb4b0c", mark: "#eb6834", tint: "#fff6f3" }, // orange
];

// Sources past the ramp, and anything unrecognised, read as plain text.
export const NEUTRAL_SOURCE_COLOR = {
  ink: "var(--tie-fg-2)",
  mark: "var(--tie-border-strong)",
  tint: "var(--tie-surface-muted)",
};

/* Map a run's competitors to their colours, keyed by `identifier` — the same id
 * a Quote carries in `source_id`.
 *
 * Keyed by entity, assigned by position in the approved competitor list: a
 * source keeps its colour for the life of the run no matter how the gaps are
 * ordered or which quotes cite it.
 */
export function sourceColorMap(competitors = []) {
  const map = {};
  competitors.forEach((c, i) => {
    if (!c?.identifier) return;
    map[c.identifier] = SOURCE_COLORS[i] ?? NEUTRAL_SOURCE_COLOR;
  });
  return map;
}
