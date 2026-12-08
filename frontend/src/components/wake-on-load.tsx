"use client";

import { useWakeApi } from "@/lib/wake";

/** Rendered by static pages: starts waking the hosted API as soon as someone arrives. */
export function WakeOnLoad() {
  useWakeApi();
  return null;
}
