"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api, type JobDetail } from "@/lib/api";
import { Badge, Card, ErrorNote, Skeleton } from "@/components/ui";

export default function JobPage() {
  const { id } = useParams<{ id: string }>();
  const [job, setJob] = useState<JobDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<JobDetail>(`/jobs/${encodeURIComponent(id)}`)
      .then(setJob)
      .catch((e) => setError(e instanceof Error ? e.message : "Not found"));
  }, [id]);

  if (error) return <ErrorNote message={error} />;
  if (!job) return <Skeleton className="h-96" />;
  return (
    <article>
      <Link href="/app" className="text-sm text-muted hover:text-fg">← Recommendations</Link>
      <div className="mt-4 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">{job.title}</h1>
          <p className="mt-1 text-sm text-muted">
            {job.company_name}
            {job.location && ` · ${job.location}`}
            {job.posted_at && ` · posted ${job.posted_at}`}
          </p>
          <div className="mt-2 flex gap-1.5">
            {job.sources.map((s) => <Badge key={s}>{s}</Badge>)}
            {job.expired_at && <Badge tone="bad">closed</Badge>}
          </div>
        </div>
        {job.url && (
          <a
            href={job.url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex h-9 items-center rounded-md bg-accent px-3 text-sm font-medium text-accent-fg hover:opacity-90"
          >
            Apply at the source ↗
          </a>
        )}
      </div>
      <Card className="mt-6 p-6">
        {/* Plain text, never HTML: a posting is external content. */}
        <div className="whitespace-pre-line text-sm leading-relaxed">{job.description}</div>
      </Card>
    </article>
  );
}
