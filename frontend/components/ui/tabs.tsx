"use client";

import * as React from "react";
import { cn } from "@/lib/utils";

export interface TabItem {
  id: string;
  label: string;
  badge?: string | number;
}

export function Tabs({
  items,
  value,
  onChange,
  className,
}: {
  items: TabItem[];
  value: string;
  onChange: (id: string) => void;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-wrap items-center gap-1 border-b border-ink-700", className)} role="tablist">
      {items.map((item) => {
        const active = item.id === value;
        return (
          <button
            key={item.id}
            role="tab"
            aria-selected={active}
            onClick={() => onChange(item.id)}
            className={cn(
              "-mb-px border-b-2 px-3 py-2 text-sm transition-colors",
              active
                ? "border-manuscript-300 text-paper-50 font-medium"
                : "border-transparent text-paper-500 hover:text-paper-200 hover:border-ink-600"
            )}
          >
            {item.label}
            {item.badge !== undefined && item.badge !== "" ? (
              <span className="ml-1.5 rounded bg-ink-700 px-1.5 py-0.5 text-2xs text-paper-300">{item.badge}</span>
            ) : null}
          </button>
        );
      })}
    </div>
  );
}
