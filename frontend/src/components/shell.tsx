"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { ApiError, api, setCsrf, type User } from "@/lib/api";
import { ThemeToggle } from "@/components/theme-toggle";
import { LogoMark } from "@/components/brand";
import { cx, Skeleton } from "@/components/ui";
import { useInstanceConfig } from "@/lib/wake";

const FEEDBACK_URL =
  "https://github.com/hamzacherifff/internship-hunter-ai/issues/new?template=feedback.yml";

// 20x20 outline icons (paths drawn for this project).
const ICONS: Record<string, string> = {
  "/app": "M4 5h12M4 10h12M4 15h7",
  "/app/applications": "M5 3h7l3 3v11H5zM12 3v3h3M8 10h4M8 13h4",
  "/app/analytics": "M4 16V9M9 16V4M14 16v-5M3 17h14",
  "/app/companies": "M4 17V5l6-2v14M10 7l6 2v8M3 17h14M7 8v.01M7 11v.01M13 11v.01M13 14v.01",
  "/app/profile": "M10 10a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM4 17c.8-3 3.2-4.5 6-4.5s5.2 1.5 6 4.5",
  "/app/sources": "M4 4h12v4H4zM4 12h12v4H4zM7 6h.01M7 14h.01",
  "/app/settings": "M10 12.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM10 2v2M10 16v2M2 10h2M16 10h2M4.3 4.3l1.4 1.4M14.3 14.3l1.4 1.4M4.3 15.7l1.4-1.4M14.3 5.7l1.4-1.4",
};

function NavIcon({ href }: { href: string }) {
  return (
    <svg viewBox="0 0 20 20" aria-hidden className="h-4 w-4 shrink-0">
      <path d={ICONS[href]} fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

const NAV = [
  ["/app", "Recommendations"],
  ["/app/applications", "Applications"],
  ["/app/analytics", "Analytics"],
  ["/app/companies", "Companies"],
  ["/app/profile", "Profile"],
  ["/app/sources", "Sources"],
  ["/app/settings", "Settings"],
] as const;

function initials(user: User | null) {
  const base = (user?.display_name || user?.email || "?").trim();
  const parts = base.split(/[\s@._-]+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "?") + (parts[1]?.[0] ?? "")).toUpperCase();
}

/** Asks to confirm the e-mail address, with a resend button (only if e-mail is set up). */
function VerifyBanner({ user }: { user: User }) {
  const config = useInstanceConfig();
  const [state, setState] = useState<"idle" | "sending" | "sent" | "error">("idle");
  if (!config?.email || user.email_verified_at) return null;
  async function resend() {
    setState("sending");
    try {
      await api("/auth/verify/resend", { method: "POST" });
      setState("sent");
    } catch {
      setState("error");
    }
  }
  return (
    <div className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-accent/30 bg-accent/5 px-4 py-3 text-sm">
      <p>
        Confirm your e-mail: we sent a link to <strong>{user.email}</strong>.
      </p>
      {state === "sent" ? (
        <span className="text-muted">New link sent.</span>
      ) : (
        <button
          onClick={resend}
          disabled={state === "sending"}
          className="font-medium text-accent hover:underline disabled:opacity-60"
        >
          {state === "error" ? "Could not send, try again" : state === "sending" ? "Sending…" : "Send it again"}
        </button>
      )}
    </div>
  );
}

const UserContext = createContext<User | null>(null);
export const useUser = () => useContext(UserContext);

export function AppShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const [user, setUser] = useState<User | null>(null);
  const [menu, setMenu] = useState(false);

  useEffect(() => {
    api<{ user: User; csrf_token: string }>("/auth/me")
      .then((me) => {
        setCsrf(me.csrf_token);
        setUser(me.user);
      })
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) router.replace("/login");
      });
  }, [router]);

  async function logout() {
    await api("/auth/logout", { method: "POST" }).catch(() => undefined);
    router.replace("/login");
  }

  const nav = (
    <nav aria-label="Main" className="flex flex-col gap-0.5">
      {NAV.map(([href, label]) => {
        const active = href === "/app" ? path === "/app" : path.startsWith(href);
        return (
          <Link
            key={href}
            href={href}
            onClick={() => setMenu(false)}
            aria-current={active ? "page" : undefined}
            className={cx(
              "flex items-center gap-2.5 rounded-md px-3 py-2 text-sm transition-colors",
              active ? "bg-subtle font-medium text-fg" : "text-muted hover:bg-subtle hover:text-fg",
            )}
          >
            <NavIcon href={href} />
            {label}
          </Link>
        );
      })}
      {/* Opens the project's public issue form; the app itself collects nothing. */}
      <a
        href={FEEDBACK_URL}
        target="_blank"
        rel="noopener noreferrer"
        className="mt-2 rounded-md px-3 py-2 text-sm text-muted hover:bg-subtle hover:text-fg"
      >
        Send feedback ↗
      </a>
    </nav>
  );

  return (
    <div className="flex min-h-screen">
      <a href="#content" className="sr-only focus:not-sr-only focus:absolute focus:p-2">
        Skip to content
      </a>
      <aside className="sticky top-0 hidden h-screen w-56 shrink-0 flex-col border-r border-border bg-panel p-3 md:flex">
        <Link href="/app" className="mb-6 flex items-center gap-2.5 px-3 pt-2 text-sm font-semibold tracking-tight">
          <LogoMark className="h-5 w-5" />
          Internship Hunter
        </Link>
        {nav}
        <div className="mt-auto space-y-2 border-t border-border pt-3">
          <div className="flex items-center gap-2.5 px-2">
            <span aria-hidden className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent/15 text-xs font-semibold text-accent">
              {initials(user)}
            </span>
            <div className="min-w-0">
              <p className="truncate text-sm font-medium">{user?.display_name || "Your account"}</p>
              <p className="truncate text-xs text-muted">{user?.email ?? " "}</p>
            </div>
          </div>
          <div className="flex items-center justify-between px-1">
            <button onClick={logout} className="rounded-md px-2 py-1.5 text-sm text-muted hover:bg-subtle hover:text-fg">
              Sign out
            </button>
            <ThemeToggle />
          </div>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 items-center justify-between border-b border-border bg-panel px-4 md:hidden">
          <button
            onClick={() => setMenu(!menu)}
            aria-expanded={menu}
            aria-controls="mobile-nav"
            className="rounded-md px-2 py-1.5 text-sm hover:bg-subtle"
          >
            Menu
          </button>
          <span className="flex items-center gap-2 text-sm font-semibold">
            <LogoMark className="h-5 w-5" />
            Internship Hunter
          </span>
          <ThemeToggle />
        </header>
        {menu && (
          <div id="mobile-nav" className="border-b border-border bg-panel p-3 md:hidden">
            {nav}
            <button onClick={logout} className="mt-2 px-3 py-2 text-sm text-muted">Sign out</button>
          </div>
        )}
        <main id="content" className="mx-auto w-full max-w-5xl flex-1 px-4 py-8 sm:px-8">
          {user ? (
            <UserContext.Provider value={user}>
              <VerifyBanner user={user} />
              {children}
            </UserContext.Provider>
          ) : (
            <div className="space-y-3" aria-busy="true" aria-label="Loading">
              <Skeleton className="h-8 w-48" />
              <Skeleton className="h-24" />
              <Skeleton className="h-24" />
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
