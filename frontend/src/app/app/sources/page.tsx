"use client";

import { useEffect, useState } from "react";
import { api, type SourceHealth } from "@/lib/api";
import { Badge, Card, Empty, ErrorNote, PageHeader, Skeleton } from "@/components/ui";

const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "never");

export default function SourcesPage() {
  const [rows, setRows] = useState<SourceHealth[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<SourceHealth[]>("/sources").then(setRows).catch((e) => setError(e instanceof Error ? e.message : "Could not load"));
  }, []);

  return (
    <>
      <PageHeader title="Sources" description="Job boards read by the ingestion job, with the result of their last run." />
      <ErrorNote message={error} />
      {rows === null ? (
        <Skeleton className="h-64" />
      ) : rows.length === 0 ? (
        <Empty title="No sources configured">
          An administrator adds job boards with <code className="font-mono">hunter-ai import-sources</code>.
        </Empty>
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full text-sm">
            <caption className="sr-only">Source health</caption>
            <thead className="border-b border-border text-left text-xs text-muted">
              <tr>
                <th scope="col" className="px-4 py-2.5 font-medium">Board</th>
                <th scope="col" className="px-4 py-2.5 font-medium">Status</th>
                <th scope="col" className="px-4 py-2.5 font-medium">Internships</th>
                <th scope="col" className="px-4 py-2.5 font-medium">Last run</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {rows.map((s) => (
                <tr key={`${s.kind}:${s.slug}`}>
                  <td className="px-4 py-3">
                    <p className="font-medium">{s.slug}</p>
                    <p className="text-xs text-muted">{s.kind}</p>
                  </td>
                  <td className="px-4 py-3">
                    <Badge tone={s.last_status === "ok" ? (s.last_error ? "warn" : "ok") : s.last_status === "error" ? "bad" : "neutral"}>
                      {s.last_status}
                      {s.consecutive_failures > 1 && ` ×${s.consecutive_failures}`}
                    </Badge>
                    {s.last_error && <p className="mt-1 max-w-xs text-xs text-muted">{s.last_error}</p>}
                  </td>
                  <td className="px-4 py-3 font-mono">{s.last_count}</td>
                  <td className="px-4 py-3 text-xs text-muted">
                    {when(s.last_run_at)}
                    {s.last_run_at && ` · ${s.last_duration_s.toFixed(1)} s`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </>
  );
}
