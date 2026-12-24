import type { Metadata } from "next";
import "./globals.css";
import { AppShell } from "@/components/AppShell";

export const metadata: Metadata = {
  title: {
    default: "DAFTAR — Research Intelligence",
    template: "%s · DAFTAR",
  },
  description:
    "DAFTAR (دفتر) — an AI-powered research intelligence platform: ingest papers, search semantically, analyse, compare, map citations and discover gaps.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-ink-900">
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
