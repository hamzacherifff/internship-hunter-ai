"use client";

import { useState, type InputHTMLAttributes } from "react";
import { Input } from "@/components/ui";

/** Password field with a show/hide button (fewer typos, fewer failed sign-ins). */
export function PasswordInput(props: InputHTMLAttributes<HTMLInputElement>) {
  const [shown, setShown] = useState(false);
  return (
    <div className="relative">
      <Input {...props} type={shown ? "text" : "password"} className="pr-16" />
      <button
        type="button"
        onClick={() => setShown(!shown)}
        aria-pressed={shown}
        aria-controls={props.id}
        className="absolute inset-y-0 right-0 px-3 text-xs font-medium text-muted hover:text-fg"
      >
        {shown ? "Hide" : "Show"}
      </button>
    </div>
  );
}

/** Length-based strength hint: the only rule the server enforces is 10 characters. */
export function PasswordStrength({ value }: { value: string }) {
  const n = value.length;
  const level = n === 0 ? 0 : n < 10 ? 1 : n < 14 ? 2 : 3;
  const label = ["", "Too short: at least 10 characters", "Good", "Strong"][level];
  const color = ["bg-border", "bg-bad", "bg-warn", "bg-ok"][level];
  return (
    <div aria-live="polite" className="space-y-1.5">
      <div className="flex gap-1" aria-hidden>
        {[1, 2, 3].map((i) => (
          <span
            key={i}
            className={`h-1 flex-1 rounded-full transition-colors ${i <= level ? color : "bg-border"}`}
          />
        ))}
      </div>
      <p className="text-xs text-muted">{label || "At least 10 characters. A short sentence works well."}</p>
    </div>
  );
}
