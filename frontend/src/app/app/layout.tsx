import { Suspense } from "react";
import { AppShell } from "@/components/shell";

// The shell reads the URL (active menu item) and the session in the browser: it streams in
// behind this boundary while the static part of the page is served immediately.
export default function Layout({ children }: LayoutProps<"/app">) {
  return (
    <Suspense fallback={<div className="min-h-screen" aria-busy="true" />}>
      <AppShell>{children}</AppShell>
    </Suspense>
  );
}
