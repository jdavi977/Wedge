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
 * Quotes are coloured by the platform they came from — App Store blue,
 * YouTube red — so a reader scanning a gap can see the mix of evidence behind
 * it without reading every caption. Two colours, matching each platform's own
 * brand association, and the source name is always spelled out beside the
 * colour, so the hue is a scanning aid rather than the identity itself.
 *
 * Validated against the data-viz palette checks on the light surface (OKLab
 * ΔE): CVD separation 22.9, normal-vision 32.1, both far clear of the ≥8 / ≥15
 * floors. Three steps per platform, by job:
 *   ink  — the source name as text; re-stepped to clear WCAG AA 4.5:1 on white
 *          (the palette's own chart steps sit as low as 2.1:1 and are not
 *          legible as small text).
 *   mark — dots, rules and quote borders, where 3:1 is the bar.
 *   tint — pill/wash backgrounds only, never text.
 */
const SOURCE_COLORS = {
  appstore: { ink: "#2775d3", mark: "#2a78d6", tint: "#f4f9ff" },
  youtube: { ink: "#d63c3d", mark: "#e34948", tint: "#fff6f4" },
};

// Anything that isn't a known platform reads as plain text rather than
// borrowing a colour that would claim the wrong source.
export const NEUTRAL_SOURCE_COLOR = {
  ink: "var(--tie-fg-2)",
  mark: "var(--tie-border-strong)",
  tint: "var(--tie-surface-muted)",
};

// The colour for one platform (`Quote.source` / `Competitor.source`).
export function sourceColor(source) {
  return SOURCE_COLORS[source] ?? NEUTRAL_SOURCE_COLOR;
}

const SOURCE_LABELS = { appstore: "App Store", youtube: "YouTube" };

// The platform's display name. Unknown sources render their own slug rather
// than being folded into one of the two we know.
export function sourceLabel(source) {
  return SOURCE_LABELS[source] ?? source ?? "";
}

/* `competitors_present` arrives as "<source>:<identifier>" tokens
 * (e.g. "youtube:qjeCeznj77s"), so a chip can be coloured straight from the
 * prefix — no competitor lookup needed. A token with no recognised prefix
 * falls through to neutral.
 */
export function sourceColorFromToken(token) {
  if (typeof token !== "string") return NEUTRAL_SOURCE_COLOR;
  const prefix = token.slice(0, token.indexOf(":"));
  return sourceColor(prefix);
}
