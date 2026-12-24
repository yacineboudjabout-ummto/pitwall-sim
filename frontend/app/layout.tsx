import type { Metadata, Viewport } from "next";
import Link from "next/link";
import type { CSSProperties, ReactNode } from "react";
import { cssVariables, THEME } from "@/lib/theme";
import "./globals.css";

export const metadata: Metadata = {
  title: "Pit-Wall, race strategy simulator",
  description:
    "Simulate Formula 1 race strategies, with honest uncertainty. Unofficial project.",
};
export const viewport: Viewport = { themeColor: THEME.tarmac };

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" style={cssVariables as CSSProperties}>
      <body className="flex min-h-dvh flex-col overflow-x-clip">
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:absolute focus:z-20 focus:bg-call focus:p-3 focus:text-tarmac"
        >
          Skip to content
        </a>
        <header className="relative z-10 bg-tarmac">
          <div className="mx-auto flex max-w-[1600px] items-stretch gap-6 px-4 sm:px-8">
            <Link
              href="/"
              className="slab title -ml-6 flex items-center py-2.5 pr-5 pl-8 text-3xl [--slab:var(--race-deep)] hover:[--slab:var(--race)] sm:-ml-10 sm:pl-10"
            >
              Pit-Wall
            </Link>
            <nav
              aria-label="Site"
              className="flex items-center gap-5 font-bold"
            >
              <Link href="/" className="py-3 text-mist hover:text-chalk">
                Races
              </Link>
              <Link href="/method/" className="py-3 text-mist hover:text-chalk">
                Method and results
              </Link>
            </nav>
          </div>
          <div className="kerb" aria-hidden="true" />
        </header>
        <main
          id="main"
          className="mx-auto w-full max-w-[1600px] flex-1 px-4 pb-16 sm:px-8"
        >
          {children}
        </main>
        <footer className="border-t border-rail">
          <p className="mx-auto max-w-[1600px] px-4 py-5 text-sm text-mist sm:px-8">
            Unofficial project, not associated with Formula 1, the FIA or any
            team. Race data from OpenF1 and Jolpica-F1, for non-commercial use.{" "}
            <Link
              href="/credits/"
              className="underline underline-offset-4 hover:text-chalk"
            >
              Photo credits
            </Link>
          </p>
        </footer>
      </body>
    </html>
  );
}
