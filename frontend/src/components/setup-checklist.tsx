import Link from "next/link";
import type { Profile } from "@/lib/api";
import { Card } from "@/components/ui";

// The ranking needs a few facts about the user. Until they are given, recommendations
// are ranked against almost nothing, so the first screen says what to fill in and why.
const STEPS: { done: (p: Profile) => boolean; label: string; why: string }[] = [
  {
    done: (p) => p.summary.trim().length >= 40,
    label: "Describe what you study and look for",
    why: "relevance is computed from this text",
  },
  {
    done: (p) => p.skills.length >= 3,
    label: "List at least three skills",
    why: "postings citing your skills rank higher",
  },
  {
    done: (p) => p.earliest_start !== null || p.latest_start !== null,
    label: "Give your start window",
    why: "postings with incompatible dates are flagged",
  },
  {
    done: (p) => p.target_countries.length > 0 || p.authorized_countries.length > 0,
    label: "Say where you can work",
    why: "visa and location issues are flagged",
  },
];

export function SetupChecklist({ profile }: { profile: Profile }) {
  const remaining = STEPS.filter((s) => !s.done(profile));
  if (remaining.length === 0) return null;
  const done = STEPS.length - remaining.length;
  return (
    <Card className="mb-4 p-4">
      <h2 className="font-medium">
        Set up your profile ({done} of {STEPS.length} done)
      </h2>
      <p className="mt-1 text-sm text-muted">
        The ranking only knows what you tell it. A résumé upload on the profile page can
        suggest most of this.
      </p>
      <ul className="mt-3 space-y-1 text-sm">
        {remaining.map((s) => (
          <li key={s.label}>
            <span aria-hidden="true">○ </span>
            {s.label} <span className="text-muted">({s.why})</span>
          </li>
        ))}
      </ul>
      <Link href="/app/profile" className="mt-3 inline-block text-sm text-accent hover:underline">
        Complete the profile →
      </Link>
    </Card>
  );
}
