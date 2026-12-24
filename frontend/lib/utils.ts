import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

/** Merge conditional class names with Tailwind conflict resolution. */
export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

export function formatNumber(n: number | null | undefined, digits = 0): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  if (Number.isInteger(n) && digits === 0) return n.toLocaleString("en-US");
  return n.toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: digits });
}

export function formatPercent(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return `${(v * 100).toFixed(digits)}%`;
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric" });
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-US", { year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function truncate(text: string | null | undefined, max = 240): string {
  if (!text) return "";
  const clean = text.replace(/\s+/g, " ").trim();
  return clean.length <= max ? clean : `${clean.slice(0, max - 1)}…`;
}

/** Human label for the nine analysis fields and other snake_case keys. */
export function fieldLabel(key: string): string {
  const known: Record<string, string> = {
    problem_statement: "Problem statement",
    hypothesis: "Hypothesis",
    contribution: "Contribution",
    methodology: "Methodology",
    datasets: "Datasets",
    metrics: "Metrics",
    findings: "Findings",
    limitations: "Limitations",
    future_work: "Future work",
    problem: "Problem statement",
  };
  if (known[key]) return known[key];
  return key
    .split("_")
    .map((w) => (w.length <= 2 ? w.toUpperCase() : w[0].toUpperCase() + w.slice(1)))
    .join(" ");
}

export function relationLabel(relation: string, labels?: Record<string, string>): string {
  if (labels && labels[relation]) return labels[relation];
  const known: Record<string, string> = {
    AUTHORED_BY: "authored by",
    STUDIES: "studies",
    HAS_TOPIC: "has topic",
    USES_METHOD: "uses method",
    USES_DATASET: "uses dataset",
    HAS_LIMITATION: "has limitation",
    CITES: "cites",
    EXTENDS: "extends",
    IMPROVES: "improves",
    CONTRADICTS: "contradicts",
  };
  return known[relation] ?? relation.toLowerCase().replace(/_/g, " ");
}

export function verdictLabel(verdict: string): string {
  const known: Record<string, string> = {
    comparable: "Comparable",
    partially_comparable: "Partially comparable",
    not_comparable: "Not comparable",
  };
  return known[verdict] ?? verdict.replace(/_/g, " ");
}

/** Short paper display: "Karpukhin et al. (2020)". */
export function citeShort(authors: string[] | undefined, year: number | null | undefined): string {
  if (!authors || authors.length === 0) return year ? `(${year})` : "";
  const first = authors[0].split(/\s+/).slice(-1)[0];
  const etal = authors.length > 1 ? " et al." : "";
  return `${first}${etal}${year ? ` (${year})` : ""}`;
}
