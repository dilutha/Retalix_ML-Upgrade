const integer = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 0 });
const compact = new Intl.NumberFormat("en-GB", { notation: "compact", maximumFractionDigits: 1 });
const currency = new Intl.NumberFormat("en-GB", { style: "currency", currency: "GBP" });

export const fmtInt = (v: number | null | undefined) => (v == null ? "—" : integer.format(v));
export const fmtCompact = (v: number | null | undefined) => (v == null ? "—" : compact.format(v));
export const fmtPct = (v: number | null | undefined, digits = 0) =>
  v == null ? "—" : `${(v * 100).toFixed(digits)}%`;
export const fmtNum = (v: number | null | undefined, digits = 3) => (v == null ? "—" : v.toFixed(digits));
export const fmtMoney = (v: number | null | undefined) => (v == null || v <= 0 ? "Not recorded" : currency.format(v));
export const fmtUnits = (v: number | null | undefined) => (v == null ? "—" : `${integer.format(v)} units`);

export function fmtDate(value: string | null | undefined, withTime = false): string {
  if (!value) return "—";
  const date = new Date(value);
  return date.toLocaleString("en-GB", {
    day: "numeric", month: "short", year: "numeric", ...(withTime ? { hour: "2-digit", minute: "2-digit" } : {}),
  });
}

export function fmtRelative(value: string | null | undefined): string {
  if (!value) return "—";
  const seconds = Math.round((Date.now() - new Date(value).getTime()) / 1000);
  if (seconds < 60) return "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  return fmtDate(value);
}

export const seasonLabel = (s: string) => (s === "spring_summer" ? "Spring/Summer" : "Autumn/Winter");
export const titleCase = (s: string) => s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
