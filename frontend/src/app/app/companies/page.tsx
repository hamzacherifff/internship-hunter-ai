"use client";

import { useEffect, useState } from "react";
import { api, type Company } from "@/lib/api";
import { Badge, Card, Empty, ErrorNote, Input, PageHeader, Skeleton } from "@/components/ui";

export default function CompaniesPage() {
  const [rows, setRows] = useState<Company[] | null>(null);
  const [startups, setStartups] = useState(false);
  const [q, setQ] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const t = setTimeout(() => {
      const params = new URLSearchParams({ startups_only: String(startups), q });
      api<Company[]>(`/companies?${params}`)
        .then(setRows)
        .catch((e) => setError(e instanceof Error ? e.message : "Could not load"));
    }, 200);
    return () => clearTimeout(t);
  }, [startups, q]);

  return (
    <>
      <PageHeader
        title="Companies"
        description="Companies whose job boards are followed, with their open internships."
        actions={
          <div className="flex items-center gap-3">
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={startups} onChange={(e) => setStartups(e.target.checked)} />
              Startups only
            </label>
            <label htmlFor="q" className="sr-only">Search companies</label>
            <Input id="q" placeholder="Search" value={q} onChange={(e) => setQ(e.target.value)} className="w-44" />
          </div>
        }
      />
      <ErrorNote message={error} />
      {rows === null ? (
        <Skeleton className="h-64" />
      ) : rows.length === 0 ? (
        <Empty title="No companies">Companies appear once their job board is added as a source.</Empty>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {rows.map((c) => (
            <Card key={c.id} className="p-4">
              <div className="flex items-start justify-between gap-2">
                <p className="font-medium">
                  {c.website ? <a href={c.website} target="_blank" rel="noopener noreferrer" className="hover:underline">{c.name}</a> : c.name}
                </p>
                <span className="font-mono text-sm" title="Open internships">{c.open_internships}</span>
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {c.is_startup && <Badge tone="accent">startup</Badge>}
                {c.batch && <Badge>{c.batch}</Badge>}
                {c.country && <Badge>{c.country}</Badge>}
                {c.industries.map((i) => <Badge key={i}>{i}</Badge>)}
              </div>
              {c.description && <p className="mt-2 line-clamp-2 text-sm text-muted">{c.description}</p>}
            </Card>
          ))}
        </div>
      )}
    </>
  );
}
