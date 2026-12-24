import * as React from "react";
import { cn } from "@/lib/utils";
import { Button } from "./button";

export function EmptyState({
  title,
  description,
  action,
  onAction,
  icon,
  className,
}: {
  title: string;
  description?: string;
  action?: string;
  onAction?: () => void;
  icon?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center rounded-lg border border-dashed border-ink-600 px-6 py-12 text-center",
        className
      )}
    >
      {icon ? <div className="mb-3 text-ink-500">{icon}</div> : null}
      <h3 className="font-serif text-base text-paper-100">{title}</h3>
      {description ? (
        <p className="mt-1.5 max-w-md text-sm text-paper-500">{description}</p>
      ) : null}
      {action && onAction ? (
        <Button className="mt-4" onClick={onAction}>
          {action}
        </Button>
      ) : null}
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
  className,
}: {
  message: string;
  onRetry?: () => void;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-col items-start gap-3 rounded-lg border border-rust-400/40 bg-rust-400/10 px-5 py-4",
        className
      )}
      role="alert"
    >
      <div>
        <p className="text-sm font-medium text-rust-400">Something went wrong</p>
        <p className="mt-1 text-sm text-paper-300">{message}</p>
      </div>
      {onRetry ? (
        <Button variant="outline" size="sm" onClick={onRetry}>
          Try again
        </Button>
      ) : null}
    </div>
  );
}

export function Note({
  tone = "neutral",
  title,
  children,
  className,
}: {
  tone?: "neutral" | "warn" | "good";
  title?: string;
  children: React.ReactNode;
  className?: string;
}) {
  const tones = {
    neutral: "border-ink-600 bg-ink-800/60 text-paper-300",
    warn: "border-manuscript-400/40 bg-manuscript-600/15 text-paper-200",
    good: "border-sage-400/40 bg-sage-600/15 text-paper-200",
  };
  return (
    <div className={cn("rounded-md border px-4 py-3 text-sm", tones[tone], className)}>
      {title ? <p className="mb-1 font-medium text-paper-100">{title}</p> : null}
      <div className="leading-relaxed">{children}</div>
    </div>
  );
}
