import * as React from "react";
import { cn } from "@/lib/utils";

type Tone = "neutral" | "brown" | "sage" | "rust" | "ink";

const tones: Record<Tone, string> = {
  neutral: "bg-paper-200 text-ink-600 border-paper-300",
  brown: "bg-manuscript-300/25 text-manuscript-700 border-manuscript-300/50",
  sage: "bg-sage-400/20 text-sage-600 border-sage-400/40",
  rust: "bg-rust-400/15 text-rust-600 border-rust-400/40",
  ink: "bg-ink-800 text-paper-200 border-ink-600",
};

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  tone?: Tone;
}

export function Badge({ className, tone = "neutral", ...props }: BadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-2xs font-medium leading-none",
        tones[tone],
        className
      )}
      {...props}
    />
  );
}
