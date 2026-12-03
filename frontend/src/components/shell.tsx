"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { ApiError, api, setCsrf, type User } from "@/lib/api";
import { ThemeToggle } from "@/components/theme-toggle";
import { cx, Skeleton } from "@/components/ui";

const FEEDBACK_URL =
  "https://github.com/hamzacherifff/internship-hunter-ai/issues/new?template=feedback.yml";

const NAV = [
  ["/app", "Recommendations"],
  ["/app/applications", "Applications"],
  ["/app/analytics", "Analytics"],
  ["/app/companies", "Companies"],
  ["/app/profile", "Profile"],
  ["/app/sources", "Sources"],
  ["/app/settings", "Settings"],
] as const;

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
              "rounded-md px-3 py-2 text-sm",
              active ? "bg-subtle font-medium text-fg" : "text-muted hover:bg-subtle hover:text-fg",
            )}
          >
            {label}
          </Link>
        );
      })}
      {/* Opens the project's public issue form; the app itself collects nothing. */}
      <a
        href={FEEDBACK_URL}
        target="_blank"
        rel="noopener noreferrer"
        className="rounded-md px-3 py-2 text-sm text-muted hover:bg-subtle hover:text-fg"
      >
        Feedback ↗
      </a>
    </nav>
  );

  return (
    <div className="flex min-h-screen">
      <a href="#content" className="sr-only focus:not-sr-only focus:absolute focus:p-2">
        Skip to content
      </a>
      <aside className="sticky top-0 hidden h-screen w-56 shrink-0 flex-col border-r border-border bg-panel p-3 md:flex">
        <Link href="/app" className="mb-6 flex items-center gap-2 px-3 pt-2 text-sm font-semibold">
          <span aria-hidden className="inline-block h-4 w-4 rounded bg-accent" />
          Internship Hunter
        </Link>
        {nav}
        <div className="mt-auto space-y-2 border-t border-border pt-3">
          <p className="truncate px-3 text-xs text-muted">{user?.email ?? " "}</p>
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
          <span className="text-sm font-semibold">Internship Hunter</span>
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
            <UserContext.Provider value={user}>{children}</UserContext.Provider>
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
