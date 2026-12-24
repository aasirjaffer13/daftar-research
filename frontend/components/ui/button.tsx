import * as React from "react";
import { cn } from "@/lib/utils";

type Variant = "primary" | "secondary" | "ghost" | "danger" | "outline";
type Size = "sm" | "md" | "lg";

const variants: Record<Variant, string> = {
  primary:
    "bg-manuscript-600 text-paper-50 hover:bg-manuscript-500 focus-visible:ring-manuscript-400 border border-manuscript-700",
  secondary:
    "bg-paper-100 text-ink-900 hover:bg-paper-200 focus-visible:ring-paper-400 border border-paper-300",
  outline:
    "border border-ink-600 text-paper-200 hover:bg-ink-800 hover:border-ink-500 focus-visible:ring-ink-500",
  ghost: "text-paper-300 hover:bg-ink-800 hover:text-paper-100 focus-visible:ring-ink-600",
  danger: "bg-rust-600 text-paper-50 hover:bg-rust-500 focus-visible:ring-rust-400 border border-rust-600",
};

const sizes: Record<Size, string> = {
  sm: "h-8 px-3 text-xs gap-1.5",
  md: "h-9 px-4 text-sm gap-2",
  lg: "h-11 px-6 text-sm gap-2",
};

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = "primary", size = "md", type = "button", ...props }, ref) => (
    <button
      ref={ref}
      type={type}
      className={cn(
        "inline-flex items-center justify-center whitespace-nowrap rounded-md font-medium transition-colors",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:ring-offset-ink-900",
        "disabled:pointer-events-none disabled:opacity-50",
        variants[variant],
        sizes[size],
        className
      )}
      {...props}
    />
  )
);
Button.displayName = "Button";
