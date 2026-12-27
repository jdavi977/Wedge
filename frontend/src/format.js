// "3h ago", or a date after a week.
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

// "27 May 2026, 2:30 PM"
export function absoluteTime(iso) {
  if (!iso) return "";
  const then = new Date(iso);
  if (Number.isNaN(then.getTime())) return "";
  return then.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

// ink: text (dark enough to read on white). mark: borders and dots. tint: backgrounds.
const SOURCE_COLORS = {
  appstore: { ink: "#2775d3", mark: "#2a78d6", tint: "#f4f9ff" },
  youtube: { ink: "#d63c3d", mark: "#e34948", tint: "#fff6f4" },
};

// Used when the platform is unknown.
export const NEUTRAL_SOURCE_COLOR = {
  ink: "var(--tie-fg-2)",
  mark: "var(--tie-border-strong)",
  tint: "var(--tie-surface-muted)",
};

export function sourceColor(source) {
  return SOURCE_COLORS[source] ?? NEUTRAL_SOURCE_COLOR;
}

const SOURCE_LABELS = { appstore: "App Store", youtube: "YouTube" };

export function sourceLabel(source) {
  return SOURCE_LABELS[source] ?? source ?? "";
}

// Tokens look like "youtube:qjeCeznj77s".
export function sourceColorFromToken(token) {
  if (typeof token !== "string") return NEUTRAL_SOURCE_COLOR;
  const prefix = token.slice(0, token.indexOf(":"));
  return sourceColor(prefix);
}
