"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, type Application, type Profile, type Recommendation } from "@/lib/api";
import { RecommendationCard } from "@/components/recommendation-card";
import { SetupChecklist } from "@/components/setup-checklist";
import { Empty, ErrorNote, Input, PageHeader, Skeleton } from "@/components/ui";

export default function RecommendationsPage() {
  const [recs, setRecs] = useState<Recommendation[] | null>(null);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [tracked, setTracked] = useState<Set<string>>(new Set());
  const [country, setCountry] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback((c: string) => {
    const q = /^[A-Za-z]{2}$/.test(c) ? `&country=${c}` : "";
    return Promise.all([
      api<Recommendation[]>(`/recommendations?limit=50${q}`),
      api<Application[]>("/applications"),
      api<Profile>("/profile"),
    ]).then(
      ([r, apps, p]) => {
        setRecs(r);
        setProfile(p);
        setTracked(new Set(apps.map((a) => a.job_id ?? "")));
        setError(null);
      },
      (e: unknown) => {
        setError(e instanceof Error ? e.message : "Could not load recommendations");
        setRecs([]);
      },
    );
  }, []);

  useEffect(() => {
    void load("");
  }, [load]);

  async function feedback(jobId: string, label: "like" | "dislike" | "hide" | null) {
    try {
      if (label) {
        await api(`/jobs/${jobId}/feedback`, { method: "PUT", json: { label } });
      } else {
        await api(`/jobs/${jobId}/feedback`, { method: "DELETE" });
      }
      setRecs((prev) =>
        (prev ?? [])
          .filter((r) => !(label === "hide" && r.job.id === jobId))
          .map((r) => (r.job.id === jobId ? { ...r, feedback: label } : r)),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save feedback");
    }
  }

  async function track(jobId: string) {
    try {
      await api("/applications", { method: "POST", json: { job_id: jobId, status: "saved" } });
      setTracked((prev) => new Set(prev).add(jobId));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not track this posting");
    }
  }

  return (
    <>
      <PageHeader
        title="Recommendations"
        description="Active internships ranked against your profile. Feedback refines the next ranking."
        actions={
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void load(country);
            }}
            className="flex gap-2"
          >
            <label htmlFor="country" className="sr-only">Country code</label>
            <Input
              id="country"
              placeholder="Country (e.g. FR)"
              value={country}
              maxLength={2}
              onChange={(e) => setCountry(e.target.value.toUpperCase())}
              className="w-36"
            />
          </form>
        }
      />
      <ErrorNote message={error} />
      {profile && <SetupChecklist profile={profile} />}
      {recs === null ? (
        <div className="space-y-3">
          {[0, 1, 2].map((i) => <Skeleton key={i} className="h-28" />)}
        </div>
      ) : recs.length === 0 ? (
        <Empty title="No recommendations yet">
          Either no active postings have been ingested yet (see{" "}
          <Link href="/app/sources" className="text-accent hover:underline">Sources</Link>), or
          your filters exclude them. Filling in your{" "}
          <Link href="/app/profile" className="text-accent hover:underline">profile</Link> improves
          the ranking.
        </Empty>
      ) : (
        <div className="space-y-3">
          {recs.map((r) => (
            <RecommendationCard
              key={r.job.id}
              rec={r}
              tracked={tracked.has(r.job.id)}
              onFeedback={(label) => void feedback(r.job.id, label)}
              onTrack={() => void track(r.job.id)}
            />
          ))}
        </div>
      )}
    </>
  );
}
