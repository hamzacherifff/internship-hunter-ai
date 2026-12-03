"use client";

import Link from "next/link";
import { useState } from "react";
import type { Recommendation } from "@/lib/api";
import { Badge, Button, Card, cx } from "@/components/ui";

const COMPONENT_LABELS: Record<string, string> = {
  relevance: "Relevance",
  skills: "Skills",
  domain: "Domain",
  eligibility: "Eligibility",
};

function scoreTone(score: number) {
  if (score >= 70) return "text-ok";
  if (score >= 45) return "text-fg";
  return "text-muted";
}

function Bar({ label, value }: { label: string; value: number | null }) {
  return (
    <div className="grid grid-cols-[6rem_1fr_3rem] items-center gap-3 text-sm">
      <span className="text-muted">{label}</span>
      <div className="h-1.5 rounded-full bg-subtle" role="presentation">
        {value !== null && (
          <div className="h-1.5 rounded-full bg-accent" style={{ width: `${Math.round(value * 100)}%` }} />
        )}
      </div>
      <span className="text-right font-mono text-xs text-muted">
        {value === null ? "n/a" : Math.round(value * 100)}
      </span>
    </div>
  );
}

export function RecommendationCard({
  rec,
  onFeedback,
  onTrack,
  tracked,
}: {
  rec: Recommendation;
  onFeedback: (label: "like" | "dislike" | "hide" | null) => void;
  onTrack: () => void;
  tracked: boolean;
}) {
  const [open, setOpen] = useState(false);
  const issues = rec.checks.filter((c) => c.verdict === "issue");
  const { job } = rec;
  const detailId = `rec-${job.id}`;

  return (
    <Card className="p-4">
      <div className="flex items-start gap-4">
        <div
          className={cx("w-12 shrink-0 text-center font-mono text-2xl font-semibold", scoreTone(rec.score))}
          aria-label={`Score ${rec.score} out of 100`}
        >
          {rec.score}
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <Link href={`/app/jobs/${job.id}`} className="font-medium hover:underline">
              {job.title}
            </Link>
            {issues.map((c) => (
              <Badge key={c.name} tone={c.hard ? "bad" : "warn"} title={c.detail}>
                {c.name.replace("_", " ")}
              </Badge>
            ))}
            <Badge tone="neutral" title="Share of the information found in the posting">
              {rec.confidence} confidence
            </Badge>
          </div>
          <p className="mt-0.5 text-sm text-muted">
            {job.company_name}
            {job.location && ` · ${job.location}`}
            {job.remote && " · remote"}
          </p>
          {rec.matched_skills.length > 0 && (
            <p className="mt-2 text-sm">
              <span className="text-muted">Matches: </span>
              {rec.matched_skills.join(", ")}
            </p>
          )}
        </div>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2 pl-16">
        <Button
          variant="ghost"
          className="h-8 px-2"
          onClick={() => setOpen(!open)}
          aria-expanded={open}
          aria-controls={detailId}
        >
          {open ? "Hide details" : "Why this score?"}
        </Button>
        <Button
          variant={rec.feedback === "like" ? "primary" : "ghost"}
          className="h-8 px-2"
          aria-pressed={rec.feedback === "like"}
          onClick={() => onFeedback(rec.feedback === "like" ? null : "like")}
        >
          Relevant
        </Button>
        <Button
          variant={rec.feedback === "dislike" ? "primary" : "ghost"}
          className="h-8 px-2"
          aria-pressed={rec.feedback === "dislike"}
          onClick={() => onFeedback(rec.feedback === "dislike" ? null : "dislike")}
        >
          Not relevant
        </Button>
        <Button variant="ghost" className="h-8 px-2" onClick={() => onFeedback("hide")}>
          Hide
        </Button>
        <span className="flex-1" />
        <Button className="h-8" onClick={onTrack} disabled={tracked}>
          {tracked ? "Tracked" : "Track"}
        </Button>
        {job.url && (
          <a
            href={job.url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex h-8 items-center rounded-md px-3 text-sm font-medium text-accent hover:bg-subtle"
          >
            Open posting ↗
          </a>
        )}
      </div>

      {open && (
        <div id={detailId} className="mt-4 space-y-4 border-t border-border pt-4 pl-16">
          <div className="space-y-2">
            {Object.entries(rec.breakdown).map(([k, v]) => (
              <Bar key={k} label={COMPONENT_LABELS[k] ?? k} value={v} />
            ))}
            <p className="text-xs text-muted">
              Relevance is relative to the postings ranked together. A hard eligibility issue caps
              the score at 40.
            </p>
          </div>
          <ul className="space-y-1.5 text-sm">
            {rec.explanation.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          {(rec.learning_skills.length > 0 || rec.missing_skills.length > 0) && (
            <div className="flex flex-wrap gap-1.5">
              {rec.learning_skills.map((s) => (
                <Badge key={s} tone="warn">learning: {s}</Badge>
              ))}
              {rec.missing_skills.map((s) => (
                <Badge key={s}>missing: {s}</Badge>
              ))}
            </div>
          )}
        </div>
      )}
    </Card>
  );
}
