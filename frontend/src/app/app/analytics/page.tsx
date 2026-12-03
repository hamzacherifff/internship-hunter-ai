"use client";

import { useEffect, useState } from "react";
import { api, STATUSES, type Analytics } from "@/lib/api";
import { Card, Empty, ErrorNote, PageHeader, percent, Skeleton } from "@/components/ui";

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <Card className="p-4">
      <p className="text-xs text-muted">{label}</p>
      <p className="mt-1 font-mono text-2xl font-semibold">{value}</p>
      {hint && <p className="mt-1 text-xs text-muted">{hint}</p>}
    </Card>
  );
}

export default function AnalyticsPage() {
  const [a, setA] = useState<Analytics | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<Analytics>("/analytics").then(setA).catch((e) => setError(e instanceof Error ? e.message : "Could not load"));
  }, []);

  if (error) return <ErrorNote message={error} />;
  if (!a) return <Skeleton className="h-64" />;
  const weeks = Object.entries(a.applications_per_week);
  const maxWeek = Math.max(1, ...weeks.map(([, n]) => n));
  const maxStatus = Math.max(1, ...Object.values(a.by_status));

  return (
    <>
      <PageHeader title="Analytics" description="Computed from your own application history. Empty values mean there is not enough data yet." />
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Applications sent" value={String(a.sent)} hint={`${a.total} tracked in total`} />
        <Stat label="Response rate" value={percent(a.response_rate)} hint={`Any answer, out of ${a.sent} sent`} />
        <Stat label="Positive answers" value={percent(a.positive_rate)} hint={`Screening, interview or offer, out of ${a.sent}`} />
        <Stat
          label="Median time to answer"
          value={a.median_days_to_response === null ? "—" : `${a.median_days_to_response} d`}
        />
      </div>
      {a.sent > 0 && a.sent < 10 && (
        <p className="mt-3 text-xs text-muted">
          Fewer than 10 applications sent: these rates change a lot with each answer.
        </p>
      )}
      {a.total === 0 ? (
        <div className="mt-6"><Empty title="Nothing to analyse yet">Track applications to see your funnel here.</Empty></div>
      ) : (
        <div className="mt-6 grid gap-4 lg:grid-cols-2">
          <Card className="p-5">
            <h2 className="text-sm font-medium">Current status</h2>
            <ul className="mt-4 space-y-2">
              {STATUSES.filter((s) => a.by_status[s]).map((s) => (
                <li key={s} className="grid grid-cols-[6rem_1fr_2rem] items-center gap-3 text-sm">
                  <span className="text-muted">{s}</span>
                  <span className="h-2 rounded-full bg-accent" style={{ width: `${(a.by_status[s] / maxStatus) * 100}%` }} />
                  <span className="text-right font-mono text-xs">{a.by_status[s]}</span>
                </li>
              ))}
            </ul>
          </Card>
          <Card className="p-5">
            <h2 className="text-sm font-medium">Applications sent per week</h2>
            {weeks.length === 0 ? (
              <p className="mt-4 text-sm text-muted">No application marked as sent yet.</p>
            ) : (
              <ul className="mt-4 space-y-2">
                {weeks.map(([w, n]) => (
                  <li key={w} className="grid grid-cols-[6rem_1fr_2rem] items-center gap-3 text-sm">
                    <span className="font-mono text-xs text-muted">{w}</span>
                    <span className="h-2 rounded-full bg-accent" style={{ width: `${(n / maxWeek) * 100}%` }} />
                    <span className="text-right font-mono text-xs">{n}</span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card className="p-5 lg:col-span-2">
            <h2 className="text-sm font-medium">Your feedback on recommendations</h2>
            <p className="mt-2 text-sm text-muted">
              {a.feedback.like} relevant · {a.feedback.dislike} not relevant · {a.feedback.hide} hidden
            </p>
          </Card>
        </div>
      )}
    </>
  );
}
