export function ago(iso: string | number | null | undefined): string {
  if (!iso) return "";
  const t = typeof iso === "number" ? iso * 1000 : Date.parse(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`);
  if (Number.isNaN(t)) return "";
  const s = Math.max(0, (Date.now() - t) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  if (s < 86400 * 30) return `${Math.floor(s / 86400)}d ago`;
  return new Date(t).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

export function when(iso: string | null | undefined): string {
  if (!iso) return "";
  const t = Date.parse(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`);
  return Number.isNaN(t) ? iso : new Date(t).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export const label = (s: string | null | undefined) => (s ?? "").replace(/_/g, " ");

export type Tone = "neutral" | "brand" | "ok" | "warn" | "bad" | "info";

export function statusTone(s: string | null | undefined): Tone {
  switch (s) {
    case "submitted":
      return "ok";
    case "ready":
    case "ranked":
    case "queued":
      return "brand";
    case "needs_input":
    case "unconfirmed":
      return "warn";
    case "blocked":
    case "failed":
      return "bad";
    case "new":
      return "info";
    default:
      return "neutral";
  }
}

export function scoreTone(n: number | null | undefined): Tone {
  if (n == null) return "neutral";
  if (n >= 75) return "ok";
  if (n >= 55) return "brand";
  if (n >= 40) return "warn";
  return "bad";
}

export const MODE_LABEL: Record<string, string> = {
  dry_run: "Dry run",
  review: "Review",
  auto: "Auto",
};

export const MODE_HELP: Record<string, string> = {
  dry_run: "Fills every form, sends nothing. Safe to try anything.",
  review: "Fills the form, then waits for your Send or Skip.",
  auto: "Sends on its own, up to your daily cap.",
};
