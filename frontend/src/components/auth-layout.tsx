"use client";

import type { ReactNode } from "react";
import { Logo, LogoMark } from "@/components/brand";
import { useWakeApi } from "@/lib/wake";

const POINTS = [
  ["Postings from official sources", "Read from companies' own job boards, refreshed every 6 hours."],
  ["Every score explained", "Skills you have and lack, and the exact sentence behind any eligibility issue."],
  ["Your data stays yours", "No tracking. Export or delete your account at any time."],
] as const;

/** Two-column page for sign-in, sign-up and the e-mail link pages. */
export function AuthLayout({
  title,
  subtitle,
  children,
  footer,
}: {
  title: string;
  subtitle?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
}) {
  useWakeApi(); // start waking the API while the visitor reads and types
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <aside className="relative hidden overflow-hidden bg-zinc-950 p-12 text-zinc-100 lg:flex lg:flex-col">
        <div
          aria-hidden
          className="absolute inset-0 bg-[radial-gradient(60rem_40rem_at_-10%_-10%,rgba(99,102,241,0.35),transparent_60%),radial-gradient(40rem_30rem_at_110%_110%,rgba(16,185,129,0.18),transparent_60%)]"
        />
        <div className="relative flex items-center gap-2.5 font-semibold tracking-tight">
          <LogoMark />
          Internship Hunter
        </div>
        <div className="relative mt-auto max-w-md">
          <h2 className="text-3xl font-semibold leading-tight tracking-tight">
            Find internships that fit, and know why.
          </h2>
          <ul className="mt-8 space-y-5">
            {POINTS.map(([head, body]) => (
              <li key={head} className="flex gap-3">
                <span aria-hidden className="mt-1 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-indigo-500/20 text-xs text-indigo-300">
                  ✓
                </span>
                <span>
                  <span className="block font-medium">{head}</span>
                  <span className="block text-sm text-zinc-400">{body}</span>
                </span>
              </li>
            ))}
          </ul>
        </div>
        <p className="relative mt-12 text-xs text-zinc-500">
          Open source · Nothing is ever sent or applied to on your behalf.
        </p>
      </aside>
      <main className="flex items-center justify-center px-4 py-12 sm:px-8">
        <div className="w-full max-w-sm">
          <Logo className="mb-10 lg:hidden" />
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          {subtitle && <p className="mt-2 text-sm text-muted">{subtitle}</p>}
          <div className="mt-8">{children}</div>
          {footer && <div className="mt-8 text-center text-sm text-muted">{footer}</div>}
        </div>
      </main>
    </div>
  );
}
