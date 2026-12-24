"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  FlaskConical,
  GitBranch,
  LayoutDashboard,
  Library,
  Lightbulb,
  MessagesSquare,
  Network,
  Search,
  Settings,
  SlidersHorizontal,
  FileSearch,
  Columns3,
} from "lucide-react";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

interface NavItem {
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string; strokeWidth?: number }>;
  match?: (pathname: string) => boolean;
}

interface NavGroup {
  title: string;
  items: NavItem[];
}

const NAV: NavGroup[] = [
  {
    title: "Overview",
    items: [{ href: "/", label: "Dashboard", icon: LayoutDashboard, match: (p) => p === "/" }],
  },
  {
    title: "Library",
    items: [
      { href: "/library", label: "Research Library", icon: Library },
      { href: "/explorer", label: "Paper Explorer", icon: FileSearch },
      { href: "/search", label: "Semantic Search", icon: Search },
    ],
  },
  {
    title: "Analysis",
    items: [
      { href: "/analysis", label: "Paper Analysis", icon: SlidersHorizontal },
      { href: "/compare", label: "Comparative Analysis", icon: Columns3 },
      { href: "/graph", label: "Knowledge Graph", icon: Network },
      { href: "/gaps", label: "Research Gaps", icon: Lightbulb },
      { href: "/citations", label: "Citation Explorer", icon: GitBranch },
    ],
  },
  {
    title: "Assistance",
    items: [{ href: "/assistant", label: "Research Assistant", icon: MessagesSquare }],
  },
  {
    title: "System",
    items: [
      { href: "/experiments", label: "Experiments", icon: FlaskConical },
      { href: "/settings", label: "Settings", icon: Settings },
    ],
  },
];

function isActive(pathname: string, item: NavItem): boolean {
  if (item.match) return item.match(pathname);
  if (item.href === "/") return pathname === "/";
  return pathname === item.href || pathname.startsWith(`${item.href}/`);
}

function NavLinks({ pathname, onNavigate }: { pathname: string; onNavigate?: () => void }) {
  return (
    <nav className="flex flex-col gap-5 px-3 py-4">
      {NAV.map((group) => (
        <div key={group.title}>
          <p className="px-3 pb-1.5 text-2xs font-semibold uppercase tracking-[0.14em] text-ink-500">
            {group.title}
          </p>
          <ul className="space-y-0.5">
            {group.items.map((item) => {
              const active = isActive(pathname, item);
              const Icon = item.icon;
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    onClick={onNavigate}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "flex items-center gap-2.5 rounded-md px-3 py-2 text-sm transition-colors",
                      active
                        ? "bg-manuscript-600/30 text-paper-50 font-medium"
                        : "text-paper-400 hover:bg-ink-800 hover:text-paper-100"
                    )}
                  >
                    <Icon className={cn("h-4 w-4 shrink-0", active ? "text-manuscript-300" : "text-ink-500")} strokeWidth={1.75} />
                    {item.label}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );
}

function HealthDot() {
  const [state, setState] = React.useState<{ ok: boolean; version: string } | null>(null);

  React.useEffect(() => {
    let alive = true;
    const check = () => {
      api
        .health()
        .then((h) => alive && setState({ ok: h.status === "ok", version: h.version }))
        .catch(() => alive && setState({ ok: false, version: "" }));
    };
    check();
    const t = setInterval(check, 30_000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, []);

  if (!state) {
    return <span className="flex items-center gap-1.5 text-2xs text-ink-500">connecting…</span>;
  }
  return (
    <span
      className={cn(
        "flex items-center gap-1.5 text-2xs",
        state.ok ? "text-sage-400" : "text-rust-400"
      )}
      title={state.ok ? `Backend online · v${state.version}` : "Backend unreachable"}
    >
      <span className={cn("h-1.5 w-1.5 rounded-full", state.ok ? "bg-sage-400" : "bg-rust-400")} />
      {state.ok ? `v${state.version}` : "offline"}
    </span>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const flat = NAV.flatMap((g) => g.items);

  return (
    <div className="flex min-h-screen">
      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 flex-col border-r border-ink-700 bg-ink-950 lg:flex">
        <div className="border-b border-ink-700 px-5 py-4">
          <Link href="/" className="block">
            <span className="font-serif text-xl font-semibold tracking-wide text-paper-50">DAFTAR</span>
            <span className="mr-1.5 font-serif text-lg text-manuscript-300" dir="rtl">
              دفتر
            </span>
            <p className="mt-0.5 text-2xs uppercase tracking-[0.18em] text-ink-500">Research Intelligence</p>
          </Link>
        </div>
        <div className="flex-1 overflow-y-auto">
          <NavLinks pathname={pathname} />
        </div>
        <div className="border-t border-ink-700 px-5 py-3">
          <HealthDot />
        </div>
      </aside>

      {/* Mobile top bar */}
      <div className="sticky top-0 z-30 flex w-full items-center gap-3 border-b border-ink-700 bg-ink-950/95 px-4 py-3 backdrop-blur lg:hidden">
        <Link href="/" className="font-serif text-lg font-semibold text-paper-50">
          DAFTAR <span className="text-manuscript-300" dir="rtl">دفتر</span>
        </Link>
        <select
          className="ml-auto h-8 rounded-md border border-ink-600 bg-ink-800 px-2 text-sm text-paper-200"
          value={pathname}
          onChange={(e) => {
            window.location.assign(e.target.value);
          }}
          aria-label="Navigate"
        >
          {flat.map((item) => (
            <option key={item.href} value={item.href}>
              {item.label}
            </option>
          ))}
        </select>
      </div>

      {/* Main */}
      <main className="min-w-0 flex-1 lg:ml-60">
        <div className="mx-auto max-w-[1400px] px-4 py-6 sm:px-6 lg:px-8">{children}</div>
      </main>
    </div>
  );
}
