"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { api, type Profile, type Resume } from "@/lib/api";
import { Badge, Button, Card, ErrorNote, Field, Input, PageHeader, Skeleton } from "@/components/ui";

const LIST_FIELDS: [keyof Profile, string, string][] = [
  ["skills", "Skills", "Comma separated, e.g. Python, SQL, scikit-learn"],
  ["learning_skills", "Skills you are learning", "Count half in the skill score"],
  ["preferred_domains", "Preferred domains", "Matched against job titles, e.g. data science, finance"],
  ["avoided_domains", "Domains to avoid", "e.g. sales"],
  ["languages", "Languages you work in", "e.g. english, french"],
  ["target_countries", "Target countries", "ISO codes, e.g. FR, GB, US. Empty means anywhere"],
  ["authorized_countries", "Countries where you need no visa", "ISO codes"],
  ["blocked_companies", "Companies to never show", "Names"],
];

const split = (v: string) => v.split(",").map((s) => s.trim()).filter(Boolean);

export default function ProfilePage() {
  const [p, setP] = useState<Profile | null>(null);
  const [resumes, setResumes] = useState<Resume[]>([]);
  const [lastUpload, setLastUpload] = useState<Resume | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const welcome = useSearchParams().get("welcome") === "1";

  useEffect(() => {
    Promise.all([api<Profile>("/profile"), api<Resume[]>("/resumes")])
      .then(([profile, rs]) => {
        setP(profile);
        setResumes(rs);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Could not load profile"));
  }, []);

  if (!p) return error ? <ErrorNote message={error} /> : <Skeleton className="h-96" />;

  const set = <K extends keyof Profile>(k: K, v: Profile[K]) => {
    setSaved(false);
    setP({ ...p, [k]: v });
  };

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!p) return;
    setBusy(true);
    setError(null);
    try {
      const body: Partial<Profile> = { ...p };
      delete body.updated_at;
      setP(await api<Profile>("/profile", { method: "PUT", json: body }));
      setSaved(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save");
    } finally {
      setBusy(false);
    }
  }

  async function upload() {
    const file = fileRef.current?.files?.[0];
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    setError(null);
    try {
      const r = await api<Resume>("/resumes", { method: "POST", form });
      setLastUpload(r);
      setResumes((prev) => [r, ...prev]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    }
    if (fileRef.current) fileRef.current.value = "";
  }

  async function removeResume(id: string) {
    await api(`/resumes/${id}`, { method: "DELETE" });
    setResumes((prev) => prev.filter((r) => r.id !== id));
  }

  const newSkills = lastUpload ? lastUpload.skills.filter((s) => !p.skills.includes(s)) : [];
  const newLangs = lastUpload ? lastUpload.languages.filter((l) => !p.languages.includes(l)) : [];

  return (
    <>
      <PageHeader title="Profile" description="Everything the ranking uses. Nothing here is shared." />
      {welcome && (
        <div className="mb-6 rounded-lg border border-ok/30 bg-ok/5 px-4 py-3 text-sm">
          <p className="font-medium text-ok">Your account is ready.</p>
          <p className="mt-1 text-muted">
            Upload a résumé or fill in a few skills, then save: your ranked internships appear
            right after.
          </p>
        </div>
      )}
      <div className="grid gap-6 lg:grid-cols-[1fr_18rem]">
        <form onSubmit={save} className="space-y-6">
          <Card className="space-y-4 p-5">
            <Field label="About you" htmlFor="summary" hint="A few sentences: studies, interests, the internship you want.">
              <textarea
                id="summary"
                value={p.summary}
                maxLength={4000}
                rows={4}
                onChange={(e) => set("summary", e.target.value)}
                className="w-full rounded-md border border-border bg-panel px-3 py-2 text-sm"
              />
            </Field>
            {LIST_FIELDS.map(([key, label, hint]) => (
              <Field key={key} label={label} hint={hint} htmlFor={key}>
                <Input
                  id={key}
                  key={(p[key] as string[]).join(",")}
                  defaultValue={(p[key] as string[]).join(", ")}
                  onBlur={(e) => set(key, split(e.target.value) as never)}
                />
              </Field>
            ))}
          </Card>
          <Card className="grid gap-4 p-5 sm:grid-cols-2">
            <Field label="Earliest start" htmlFor="earliest">
              <Input id="earliest" type="date" value={p.earliest_start ?? ""} onChange={(e) => set("earliest_start", e.target.value || null)} />
            </Field>
            <Field label="Latest start" htmlFor="latest">
              <Input id="latest" type="date" value={p.latest_start ?? ""} onChange={(e) => set("latest_start", e.target.value || null)} />
            </Field>
            <Field label="Minimum duration (months)" htmlFor="dmin">
              <Input id="dmin" type="number" min={1} max={24} value={p.duration_min} onChange={(e) => set("duration_min", Number(e.target.value))} />
            </Field>
            <Field label="Maximum duration (months)" htmlFor="dmax">
              <Input id="dmax" type="number" min={1} max={24} value={p.duration_max} onChange={(e) => set("duration_max", Number(e.target.value))} />
            </Field>
            <Field label="Degree you are pursuing" htmlFor="degree">
              <select
                id="degree"
                value={p.degree_level ?? ""}
                onChange={(e) => set("degree_level", (e.target.value || null) as Profile["degree_level"])}
                className="h-9 w-full rounded-md border border-border bg-panel px-3 text-sm"
              >
                <option value="">Not set</option>
                <option value="bachelor">Bachelor</option>
                <option value="master">Master</option>
                <option value="phd">PhD</option>
              </select>
            </Field>
            <label className="flex items-center gap-2 self-end pb-2 text-sm">
              <input type="checkbox" checked={p.final_year} onChange={(e) => set("final_year", e.target.checked)} />
              I am in my final year
            </label>
          </Card>
          <ErrorNote message={error} />
          <div className="flex items-center gap-3">
            <Button type="submit" variant="primary" disabled={busy}>{busy ? "Saving…" : "Save profile"}</Button>
            {saved && <span role="status" className="text-sm text-ok">Saved</span>}
          </div>
        </form>

        <aside className="space-y-4">
          <Card className="p-5">
            <h2 className="font-medium">Resume</h2>
            <p className="mt-1 text-xs text-muted">
              PDF or TXT, 5 MB max. Only the text is kept, never the file. Skills found are
              suggested; you choose what to add.
            </p>
            {/* The native file button shows the browser's language and truncates; it is
                visually hidden (still focusable) and the label acts as the button. */}
            <input id="resume" ref={fileRef} type="file" accept=".pdf,.txt,.md" onChange={upload} className="peer sr-only" />
            <label
              htmlFor="resume"
              className="mt-3 inline-flex h-9 cursor-pointer items-center rounded-md border border-border bg-panel px-3 text-sm hover:bg-subtle peer-focus-visible:ring-2 peer-focus-visible:ring-accent"
            >
              Upload a résumé…
            </label>
            {lastUpload && (
              <div className="mt-4 space-y-2 text-sm">
                {lastUpload.warnings.map((w) => <p key={w} className="text-warn">{w}</p>)}
                {newSkills.length > 0 ? (
                  <>
                    <p className="text-muted">Skills found that are not in your profile:</p>
                    <div className="flex flex-wrap gap-1.5">{newSkills.map((s) => <Badge key={s} tone="accent">{s}</Badge>)}</div>
                    <Button className="h-8" onClick={() => set("skills", [...p.skills, ...newSkills])}>
                      Add these skills
                    </Button>
                  </>
                ) : (
                  <p className="text-muted">No new skill found.</p>
                )}
                {newLangs.length > 0 && (
                  <Button className="h-8" onClick={() => set("languages", [...p.languages, ...newLangs])}>
                    Add languages: {newLangs.join(", ")}
                  </Button>
                )}
              </div>
            )}
          </Card>
          {resumes.length > 0 && (
            <Card className="divide-y divide-border">
              {resumes.map((r) => (
                <div key={r.id} className="flex items-center justify-between gap-2 p-3 text-sm">
                  <span className="truncate" title={r.filename}>{r.filename}</span>
                  <Button variant="ghost" className="h-7 px-2 text-bad" onClick={() => void removeResume(r.id)} aria-label={`Delete ${r.filename}`}>
                    Delete
                  </Button>
                </div>
              ))}
            </Card>
          )}
        </aside>
      </div>
    </>
  );
}
