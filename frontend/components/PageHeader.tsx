import * as React from "react";
import { cn } from "@/lib/utils";

/**
 * Standard page header: serif title, quiet subtitle, optional actions.
 * Used by every page so the app reads as one designed system.
 */
export function PageHeader({
  title,
  subtitle,
  actions,
  eyebrow,
  className,
}: {
  title: string;
  subtitle?: React.ReactNode;
  actions?: React.ReactNode;
  eyebrow?: string;
  className?: string;
}) {
  return (
    <header
      className={cn(
        "mb-6 flex flex-col gap-3 border-b border-ink-700 pb-5 sm:flex-row sm:items-end sm:justify-between",
        className
      )}
    >
      <div className="min-w-0">
        {eyebrow ? (
          <p className="mb-1 text-2xs font-semibold uppercase tracking-[0.18em] text-manuscript-300">{eyebrow}</p>
        ) : null}
        <h1 className="page-title">{title}</h1>
        {subtitle ? <div className="page-subtitle mt-1.5 max-w-2xl leading-relaxed">{subtitle}</div> : null}
      </div>
      {actions ? <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div> : null}
    </header>
  );
}

/** Small stat block used across dashboard-style pages. */
export function Stat({
  label,
  value,
  hint,
  tone = "default",
}: {
  label: string;
  value: React.ReactNode;
  hint?: string;
  tone?: "default" | "accent";
}) {
  return (
    <div className="surface px-4 py-3.5">
      <p className="text-2xs font-medium uppercase tracking-wide text-ink-500">{label}</p>
      <p
        className={cn(
          "mt-1 font-serif text-2xl font-semibold tabular-nums",
          tone === "accent" ? "text-manuscript-600" : "text-ink-900"
        )}
      >
        {value}
      </p>
      {hint ? <p className="mt-0.5 text-2xs text-ink-500">{hint}</p> : null}
    </div>
  );
}
