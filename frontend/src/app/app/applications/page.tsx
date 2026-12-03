"use client";

import { useEffect, useState } from "react";
import { api, STATUSES, type Application, type Status } from "@/lib/api";
import { Button, Card, Empty, ErrorNote, Field, Input, PageHeader, Skeleton } from "@/components/ui";

const fmt = (iso: string) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });

export default function ApplicationsPage() {
  const [apps, setApps] = useState<Application[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);

  useEffect(() => {
    api<Application[]>("/applications")
      .then(setApps)
      .catch((e) => setError(e instanceof Error ? e.message : "Could not load"));
  }, []);

  async function setStatus(a: Application, status: Status) {
    try {
      const updated = await api<Application>(`/applications/${a.id}`, { method: "PATCH", json: { status } });
      setApps((prev) => (prev ?? []).map((x) => (x.id === a.id ? updated : x)));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not update");
    }
  }

  async function remove(a: Application) {
    if (!confirm(`Delete the application to ${a.company}? Its history is deleted too.`)) return;
    await api(`/applications/${a.id}`, { method: "DELETE" });
    setApps((prev) => (prev ?? []).filter((x) => x.id !== a.id));
  }

  async function add(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    try {
      const created = await api<Application>("/applications", {
        method: "POST",
        json: {
          company: f.get("company"),
          title: f.get("title"),
          url: f.get("url") || null,
          status: f.get("status"),
        },
      });
      setApps((prev) => [created, ...(prev ?? [])]);
      setAdding(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add");
    }
  }

  return (
    <>
      <PageHeader
        title="Applications"
        description="Every status change is dated: analytics are computed from this history."
        actions={<Button variant="primary" onClick={() => setAdding(!adding)}>{adding ? "Cancel" : "Add manually"}</Button>}
      />
      <ErrorNote message={error} />
      {adding && (
        <Card className="mb-4 p-5">
          <form onSubmit={add} className="grid gap-4 sm:grid-cols-2">
            <Field label="Company" htmlFor="company"><Input id="company" name="company" required maxLength={200} /></Field>
            <Field label="Role" htmlFor="title"><Input id="title" name="title" required maxLength={300} /></Field>
            <Field label="Link (optional)" htmlFor="url"><Input id="url" name="url" type="url" placeholder="https://" /></Field>
            <Field label="Status" htmlFor="status">
              <select id="status" name="status" defaultValue="applied" className="h-9 w-full rounded-md border border-border bg-panel px-3 text-sm">
                {STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </Field>
            <div className="sm:col-span-2"><Button type="submit" variant="primary">Add</Button></div>
          </form>
        </Card>
      )}
      {apps === null ? (
        <Skeleton className="h-64" />
      ) : apps.length === 0 ? (
        <Empty title="No applications tracked">Use “Track” on a recommendation, or add one manually.</Empty>
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full text-sm">
            <caption className="sr-only">Tracked applications</caption>
            <thead className="border-b border-border text-left text-xs text-muted">
              <tr>
                <th scope="col" className="px-4 py-2.5 font-medium">Role</th>
                <th scope="col" className="px-4 py-2.5 font-medium">Status</th>
                <th scope="col" className="px-4 py-2.5 font-medium">History</th>
                <th scope="col" className="px-4 py-2.5"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {apps.map((a) => (
                <tr key={a.id}>
                  <td className="px-4 py-3">
                    <p className="font-medium">
                      {a.url ? <a href={a.url} target="_blank" rel="noopener noreferrer" className="hover:underline">{a.title}</a> : a.title}
                    </p>
                    <p className="text-muted">{a.company}</p>
                  </td>
                  <td className="px-4 py-3">
                    <label htmlFor={`st-${a.id}`} className="sr-only">Status for {a.company}</label>
                    <select
                      id={`st-${a.id}`}
                      value={a.status}
                      onChange={(e) => void setStatus(a, e.target.value as Status)}
                      className="h-8 rounded-md border border-border bg-panel px-2 text-sm"
                    >
                      {STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
                    </select>
                  </td>
                  <td className="px-4 py-3 text-xs text-muted">
                    {a.events.map((e) => `${e.status} ${fmt(e.at)}`).join(" → ")}
                  </td>
                  <td className="px-4 py-3 text-right">
                    <Button variant="ghost" className="h-8 px-2 text-bad" onClick={() => void remove(a)}>Delete</Button>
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
