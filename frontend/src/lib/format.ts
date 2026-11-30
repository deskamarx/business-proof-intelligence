export function money(minor: number | null | undefined, currency = "BDT"): string {
  if (minor === null || minor === undefined) return "—";
  const places = ["JPY", "KRW"].includes(currency) ? 0 : 2;
  const value = minor / Math.pow(10, places);
  return `${value.toLocaleString("en-US", {
    minimumFractionDigits: places,
    maximumFractionDigits: places,
  })} ${currency}`;
}

export function compactMoney(minor: number | null | undefined, currency = "BDT"): string {
  if (minor === null || minor === undefined) return "—";
  const value = minor / 100;
  if (Math.abs(value) >= 10000000) return `${(value / 10000000).toFixed(2)} Cr`;
  if (Math.abs(value) >= 100000) return `${(value / 100000).toFixed(2)} L`;
  if (Math.abs(value) >= 1000) return `${(value / 1000).toFixed(1)}k`;
  return value.toFixed(0);
}

export function date(value?: string | null): string {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleDateString("en-GB", { year: "numeric", month: "short", day: "2-digit" });
}

export function dateTime(value?: string | null): string {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleString("en-GB", {
    year: "numeric", month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit",
  });
}

export function timeAgo(value?: string | null): string {
  if (!value) return "—";
  const then = new Date(value).getTime();
  if (Number.isNaN(then)) return "—";
  const seconds = Math.floor((Date.now() - then) / 1000);
  if (seconds < 60) return "just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  if (seconds < 604800) return `${Math.floor(seconds / 86400)}d ago`;
  return date(value);
}

export function percent(value?: number | null, digits = 0): string {
  if (value === null || value === undefined) return "—";
  return `${(value * 100).toFixed(digits)}%`;
}

export function bytes(value?: number | null): string {
  if (!value) return "—";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let size = value;
  let index = 0;
  while (size >= 1024 && index < units.length - 1) {
    size /= 1024;
    index += 1;
  }
  return `${size.toFixed(index > 1 ? 1 : 0)} ${units[index]}`;
}

export function titleCase(value?: string | null): string {
  if (!value) return "—";
  return value.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function statusClass(status?: string | null): string {
  switch ((status || "").toLowerCase()) {
    case "verified":
    case "completed":
    case "processed":
    case "resolved":
    case "approved":
    case "ok":
    case "done":
      return "badge badge-green";
    case "unverified":
    case "pending":
    case "proposed":
    case "queued":
    case "importing":
    case "processing":
    case "uploaded":
      return "badge badge-amber";
    case "disputed":
    case "open":
    case "warning":
      return "badge badge-orange";
    case "rejected":
    case "failed":
    case "corrupted":
    case "unsupported":
      return "badge badge-red";
    default:
      return "badge badge-grey";
  }
}

export function truncate(value?: string | null, limit = 80): string {
  if (!value) return "—";
  return value.length > limit ? `${value.slice(0, limit)}…` : value;
}
