"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, setCsrf, type User } from "@/lib/api";
import { Button, Card, ErrorNote, Field, Input } from "@/components/ui";

export function AuthForm({ mode }: { mode: "login" | "signup" }) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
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
            email: form.get("email"),
            password: form.get("password"),
            ...(signup ? { display_name: form.get("name") ?? "" } : {}),
          },
        },
      );
      setCsrf(out.csrf_token);
      // The previous page may stay mounted (hidden) after navigation: clear the password.
      formEl.reset();
      router.push(signup ? "/app/profile" : "/app");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
      setBusy(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center px-4">
      <Card className="w-full max-w-sm p-6">
        <Link href="/" className="mb-6 flex items-center gap-2 text-sm font-semibold">
          <span aria-hidden className="inline-block h-4 w-4 rounded bg-accent" />
          Internship Hunter AI
        </Link>
        <h1 className="text-lg font-semibold">{signup ? "Create your account" : "Sign in"}</h1>
        <form onSubmit={submit} className="mt-5 space-y-4">
          {signup && (
            <Field label="Name (optional)" htmlFor="name">
              <Input id="name" name="name" autoComplete="name" maxLength={100} />
            </Field>
          )}
          <Field label="E-mail" htmlFor="email">
            <Input id="email" name="email" type="email" required autoComplete="email" />
          </Field>
          <Field
            label="Password"
            htmlFor="password"
            hint={signup ? "At least 10 characters." : undefined}
          >
            <Input
              id="password"
              name="password"
              type="password"
              required
              minLength={signup ? 10 : 1}
              autoComplete={signup ? "new-password" : "current-password"}
            />
          </Field>
          <ErrorNote message={error} />
          <Button type="submit" variant="primary" className="w-full" disabled={busy}>
            {busy ? "Please wait…" : signup ? "Create account" : "Sign in"}
          </Button>
        </form>
        <p className="mt-5 text-center text-sm text-muted">
          {signup ? "Already have an account? " : "New here? "}
          <Link href={signup ? "/login" : "/signup"} className="font-medium text-accent hover:underline">
            {signup ? "Sign in" : "Create an account"}
          </Link>
        </p>
      </Card>
    </main>
  );
}
