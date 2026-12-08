"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ApiError, api, setCsrf, type User } from "@/lib/api";
import { useInstanceConfig, useSlow } from "@/lib/wake";
import { AuthLayout } from "@/components/auth-layout";
import { PasswordInput, PasswordStrength } from "@/components/password-input";
import { Button, ErrorNote, Field, Input, Notice } from "@/components/ui";

/** Plain-language messages for the errors a visitor can actually hit. */
export function friendlyError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 409) return "An account already uses this e-mail. Sign in instead?";
    if (err.status === 401) return "Wrong e-mail or password.";
    if (err.status === 429) return "Too many attempts. Wait a few minutes and try again.";
    if (err.status === 422) return "Check the e-mail address and the password (10 characters at least).";
    if (err.status >= 500) return "The server had a problem. Try again in a moment.";
    return err.message;
  }
  return "Could not reach the server. Check your connection and try again.";
}

export function AuthForm({ mode }: { mode: "login" | "signup" }) {
  const router = useRouter();
  const config = useInstanceConfig();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [password, setPassword] = useState("");
  const slow = useSlow(busy);
  const signup = mode === "signup";

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const formEl = e.currentTarget;
    const form = new FormData(formEl);
    setBusy(true);
    setError(null);
    try {
      const out = await api<{ user: User; csrf_token: string }>(
        signup ? "/auth/signup" : "/auth/login",
        {
          method: "POST",
          json: {
            email: String(form.get("email") ?? "").trim(),
            password: form.get("password"),
            ...(signup ? { display_name: String(form.get("name") ?? "").trim() } : {}),
          },
        },
      );
      setCsrf(out.csrf_token);
      // The previous page may stay mounted (hidden) after navigation: clear the password.
      formEl.reset();
      setPassword("");
      router.push(signup ? "/app/profile?welcome=1" : "/app");
    } catch (err) {
      setError(friendlyError(err));
      setBusy(false);
    }
  }

  return (
    <AuthLayout
      title={signup ? "Create your account" : "Welcome back"}
      subtitle={
        signup
          ? "Free and open source. It takes less than a minute."
          : "Sign in to see your recommendations and applications."
      }
      footer={
        <>
          {signup ? "Already have an account? " : "New here? "}
          <Link
            href={signup ? "/login" : "/signup"}
            className="font-medium text-accent hover:underline"
          >
            {signup ? "Sign in" : "Create an account"}
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-5">
        {signup && (
          <Field label="Name" htmlFor="name">
            <Input
              id="name"
              name="name"
              autoComplete="name"
              maxLength={100}
              placeholder="Optional"
            />
          </Field>
        )}
        <Field label="E-mail" htmlFor="email">
          <Input
            id="email"
            name="email"
            type="email"
            required
            autoComplete="email"
            placeholder="you@example.com"
            autoFocus={!signup}
          />
        </Field>
        <div className="space-y-1.5">
          <div className="flex items-baseline justify-between">
            <label htmlFor="password" className="text-sm font-medium">
              Password
            </label>
            {!signup && config?.email && (
              <Link href="/forgot-password" className="text-xs font-medium text-accent hover:underline">
                Forgot password?
              </Link>
            )}
          </div>
          <PasswordInput
            id="password"
            name="password"
            required
            minLength={signup ? 10 : 1}
            maxLength={256}
            autoComplete={signup ? "new-password" : "current-password"}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          {signup && <PasswordStrength value={password} />}
        </div>
        <ErrorNote message={error} />
        {slow && (
          <Notice>
            Starting the server: the free hosting sleeps when nobody uses it. This can take up
            to a minute, once.
          </Notice>
        )}
        <Button type="submit" variant="primary" className="h-10 w-full" loading={busy}>
          {busy
            ? signup
              ? "Creating your account…"
              : "Signing in…"
            : signup
              ? "Create account"
              : "Sign in"}
        </Button>
        {signup && (
          <p className="text-center text-xs text-muted">
            {config?.email
              ? "We will send you one e-mail to confirm your address. Nothing else."
              : "No e-mail is sent: this instance has no mail server configured."}
          </p>
        )}
      </form>
    </AuthLayout>
  );
}
