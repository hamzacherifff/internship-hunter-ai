import Link from "next/link";
import { cx } from "@/components/ui";

/** Product mark: a target (what you are looking for) inside a rounded square. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden className={cx("h-6 w-6 shrink-0", className)}>
      <rect width="32" height="32" rx="8" className="fill-accent" />
      <circle cx="16" cy="16" r="9" fill="none" strokeWidth="2.5" className="stroke-accent-fg" />
      <circle cx="16" cy="16" r="3.5" className="fill-accent-fg" />
    </svg>
  );
}

export function Logo({ href = "/", className }: { href?: string; className?: string }) {
  return (
    <Link
      href={href}
      className={cx("flex items-center gap-2.5 font-semibold tracking-tight", className)}
    >
      <LogoMark />
      <span className="whitespace-nowrap">Internship Hunter</span>
    </Link>
  );
}
