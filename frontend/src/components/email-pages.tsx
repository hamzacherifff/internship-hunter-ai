"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { api, setCsrf, type User } from "@/lib/api";
import { useSlow } from "@/lib/wake";
import { AuthLayout } from "@/components/auth-layout";
import { friendlyError } from "@/components/auth-form";
import { PasswordInput, PasswordStrength } from "@/components/password-input";
import { Button, ButtonLink, ErrorNote, Field, Input, Notice, Spinner } from "@/components/ui";

const backToSignIn = (
  <Link href="/login" className="font-medium text-accent hover:underline">
    Back to sign in
  </Link>
);

export function ForgotPassword() {
  const [sent, setSent] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const slow = useSlow(busy);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const email = String(new FormData(e.currentTarget).get("email") ?? "").trim();
    setBusy(true);
    setError(null);
    try {
      await api("/auth/password/forgot", { method: "POST", json: { email } });
      setSent(email);
    } catch (err) {
      setError(friendlyError(err));
    } finally {
      setBusy(false);
    }
  }

  if (sent)
    return (
      <AuthLayout
        title="Check your inbox"
        subtitle={
          <>
            If an account uses <strong className="text-fg">{sent}</strong>, a link to choose a
            new password is on its way. It works once, for one hour.
          </>
        }
        footer={backToSignIn}
      >
        <Notice>Nothing after a few minutes? Look in your spam folder, then try again.</Notice>
      </AuthLayout>
    );

  return (
    <AuthLayout
      title="Reset your password"
      subtitle="Enter the e-mail of your account. We will send you a link to choose a new password."
      footer={backToSignIn}
    >
      <form onSubmit={submit} className="space-y-5">
        <Field label="E-mail" htmlFor="email">
          <Input id="email" name="email" type="email" required autoComplete="email" autoFocus />
        </Field>
        <ErrorNote message={error} />
        {slow && <Notice>Starting the server, this can take up to a minute…</Notice>}
        <Button type="submit" variant="primary" className="h-10 w-full" loading={busy}>
          Send the link
        </Button>
      </form>
    </AuthLayout>
  );
}

export function ResetPassword() {
  const router = useRouter();
  const token = useSearchParams().get("token") ?? "";
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const slow = useSlow(busy);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const out = await api<{ user: User; csrf_token: string }>("/auth/password/reset", {
        method: "POST",
        json: { token, password },
      });
      setCsrf(out.csrf_token);
      setPassword("");
      router.push("/app");
    } catch (err) {
      setError(
        err instanceof Error && /invalid or has expired/.test(err.message)
          ? "This link is invalid or has expired. Ask for a new one."
          : friendlyError(err),
      );
      setBusy(false);
    }
  }

  return (
    <AuthLayout
      title="Choose a new password"
      subtitle="Every device signed in to your account will be signed out."
      footer={
        <Link href="/forgot-password" className="font-medium text-accent hover:underline">
          Ask for a new link
        </Link>
      }
    >
      {!token ? (
        <ErrorNote message="This link is incomplete. Open it again from the e-mail." />
      ) : (
        <form onSubmit={submit} className="space-y-5">
          <Field label="New password" htmlFor="password">
            <PasswordInput
              id="password"
              name="password"
              required
              minLength={10}
              maxLength={256}
              autoComplete="new-password"
              autoFocus
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>
          <PasswordStrength value={password} />
          <ErrorNote message={error} />
          {slow && <Notice>Starting the server, this can take up to a minute…</Notice>}
          <Button type="submit" variant="primary" className="h-10 w-full" loading={busy}>
            Save and sign in
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}

export function VerifyEmail() {
  const token = useSearchParams().get("token") ?? "";
  const [state, setState] = useState<"working" | "done" | "failed">(token ? "working" : "failed");
  const once = useRef(false);

  useEffect(() => {
    // Strict mode runs effects twice in development; a token works only once.
    if (!token || once.current) return;
    once.current = true;
    api("/auth/verify", { method: "POST", json: { token } })
      .then(() => setState("done"))
      .catch(() => setState("failed"));
  }, [token]);

  if (state === "working")
    return (
      <AuthLayout title="Confirming your e-mail…">
        <p className="flex items-center gap-2 text-sm text-muted">
          <Spinner /> One moment. If the server was asleep, this can take up to a minute.
        </p>
      </AuthLayout>
    );
  if (state === "done")
    return (
      <AuthLayout title="E-mail confirmed" subtitle="Thank you. Your address is confirmed.">
        <ButtonLink href="/app" variant="primary" className="h-10 w-full">
          Go to my recommendations
        </ButtonLink>
      </AuthLayout>
    );
  return (
    <AuthLayout
      title="This link does not work"
      subtitle="It may have expired (48 hours) or been used already. Sign in to send a new one."
    >
      <ButtonLink href="/login" variant="primary" className="h-10 w-full">
        Sign in
      </ButtonLink>
    </AuthLayout>
  );
}
