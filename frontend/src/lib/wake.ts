"use client";

// The hosted API runs on a free instance that sleeps after 15 minutes without traffic and
// takes up to a minute to wake. Pages a visitor sees before signing in call wakeApi() on
// load, so the API is usually awake by the time the form is sent; slowRequest() tells the
// interface when to explain the wait instead of looking frozen.

import { useEffect, useState } from "react";

let pinged = false;

export function wakeApi() {
  if (pinged) return;
  pinged = true;
  fetch("/api/ping", { cache: "no-store" }).catch(() => undefined);
}

export function useWakeApi() {
  useEffect(wakeApi, []);
}

/** True once `busy` has lasted longer than `afterMs`. */
export function useSlow(busy: boolean, afterMs = 3500) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    if (!busy) return;
    const t = setTimeout(() => setSlow(true), afterMs);
    return () => {
      clearTimeout(t);
      setSlow(false);
    };
  }, [busy, afterMs]);
  return slow;
}

export type InstanceConfig = { email: boolean; signup: boolean };
let configPromise: Promise<InstanceConfig> | null = null;

/** What this instance offers (e-mail, sign-up), fetched once per page load. */
export function useInstanceConfig() {
  const [config, setConfig] = useState<InstanceConfig | null>(null);
  useEffect(() => {
    configPromise ??= fetch("/api/config", { cache: "no-store" })
      .then((r) => (r.ok ? (r.json() as Promise<InstanceConfig>) : { email: false, signup: true }))
      .catch(() => ({ email: false, signup: true }));
    let live = true;
    configPromise.then((c) => live && setConfig(c));
    return () => {
      live = false;
    };
  }, []);
  return config;
}
