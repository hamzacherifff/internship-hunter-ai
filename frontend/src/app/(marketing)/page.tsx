import { Logo } from "@/components/brand";
import { ButtonLink, Card } from "@/components/ui";
import { WakeOnLoad } from "@/components/wake-on-load";
import { ThemeToggle } from "@/components/theme-toggle";

const REPO = "https://github.com/hamzacherifff/internship-hunter-ai";

const FEATURES = [
  {
    title: "Postings from the source",
    body: "Internships are read from the official public job-board APIs of Greenhouse, Lever, Ashby, Workable and SmartRecruiters. No scraping, no logins, no CAPTCHA tricks. Duplicates across sources are merged; closed postings expire.",
  },
  {
    title: "Matching you can audit",
    body: "Every score comes with its breakdown: relevance, skills you have, skills you are learning, skills you lack, domain fit and eligibility. No black box: the engine is lexical and deterministic, and its code is open.",
  },
  {
    title: "Eligibility checks with quotes",
    body: "Duration, start date, degree level, required languages, visa sponsorship, country. When a posting conflicts with your constraints, you see the exact sentence that says so. When it says nothing, you are told what to verify.",
  },
  {
    title: "Learns from your feedback",
    body: "Like, dislike or hide postings. Terms shared by the postings you like are added to your query (Rocchio feedback); hidden postings never come back.",
  },
  {
    title: "Application tracker",
    body: "Save a posting, move it through applied, interview, offer. The analytics page computes your response rate and time to answer from that history, and shows nothing rather than a made-up number when there is no data.",
  },
  {
    title: "Your data stays yours",
    body: "Resumes are parsed for text only; the file is never stored. Export everything as JSON or delete your account at any time. Self-host it on free tiers with Docker.",
  },
];

// Facts about the project itself, each checkable in the repository.
const FACTS = [
  ["122", "company job boards"],
  ["10", "countries"],
  ["6 h", "between refreshes"],
  ["0", "trackers or ads"],
] as const;

const STEPS = [
  ["Describe what you want", "Skills, domains, dates, duration, countries, degree level. Upload a resume to pre-fill your skills."],
  ["Get a ranked, explained list", "Each posting shows its score, matched and missing skills, and any eligibility conflict with its quote."],
  ["Apply and track", "Open the posting at its source, track your applications, see what works."],
];

export default function Landing() {
  return (
    <div className="relative">
      <WakeOnLoad />
      <div
        aria-hidden
        className="pointer-events-none absolute inset-x-0 top-0 -z-10 h-[38rem] bg-[radial-gradient(50rem_28rem_at_50%_-8rem,color-mix(in_oklab,var(--accent)_22%,transparent),transparent_70%)]"
      />
    <div className="mx-auto max-w-6xl px-6">
      <header className="flex h-16 items-center justify-between">
        <Logo />
        <nav className="flex items-center gap-1 text-sm">
          <a href={REPO} className="hidden rounded-md px-3 py-2 text-muted hover:text-fg sm:block">
            GitHub
          </a>
          <span className="hidden sm:block">
            <ThemeToggle />
          </span>
          <ButtonLink href="/login" variant="ghost" className="hidden sm:inline-flex">
            Sign in
          </ButtonLink>
          <ButtonLink href="/signup" variant="primary">Get started</ButtonLink>
        </nav>
      </header>

      <main>
        <section className="py-20 text-center sm:py-28">
          <p className="mb-4 inline-block rounded-full border border-border px-3 py-1 text-xs text-muted">
            Open source · Apache-2.0 · Self-hostable
          </p>
          <h1 className="mx-auto max-w-3xl text-4xl font-semibold tracking-tight sm:text-5xl">
            Find internships that actually fit, and know why.
          </h1>
          <p className="mx-auto mt-5 max-w-2xl text-lg text-muted">
            Internship Hunter collects postings from company job boards, ranks them against your
            profile, and explains every score, including the sentence that rules a posting out.
          </p>
          <div className="mt-8 flex flex-wrap justify-center gap-3">
            <ButtonLink href="/signup" variant="primary" className="h-11 px-6 shadow-sm">
              Create a free account
            </ButtonLink>
            <ButtonLink href={REPO} className="h-11 px-6">
              Read the code
            </ButtonLink>
          </div>
          <dl className="mx-auto mt-14 grid max-w-3xl grid-cols-2 gap-6 text-left sm:grid-cols-4">
            {FACTS.map(([value, label]) => (
              <div key={label} className="border-l border-border pl-4">
                <dt className="text-xs text-muted">{label}</dt>
                <dd className="mt-1 text-xl font-semibold tracking-tight">{value}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section aria-labelledby="example" className="mx-auto max-w-3xl">
          <h2 id="example" className="sr-only">Example recommendation</h2>
          <Card className="p-5 shadow-xl shadow-black/5 ring-1 ring-black/5 dark:shadow-black/40">
            <p className="mb-3 text-xs font-medium uppercase tracking-wide text-muted">
              Illustration · not a real posting
            </p>
            <div className="flex items-start justify-between gap-4">
              <div>
                <p className="font-medium">Machine Learning Intern</p>
                <p className="text-sm text-muted">Example Corp · Paris, FR</p>
              </div>
              <span className="rounded-md bg-subtle px-2.5 py-1 font-mono text-lg font-semibold">36</span>
            </div>
            <ul className="mt-4 space-y-1.5 text-sm">
              <li><span className="text-ok">✓</span> Matches your skills: Python, SQL, scikit-learn.</li>
              <li><span className="text-warn">◐</span> Uses skills you are learning: PyTorch.</li>
              <li>
                <span className="text-bad">✕</span> Possible eligibility issue (duration): 10 weeks, you want 4 to 6 months.
                Quote: <q className="text-muted">Our 10-week summer internship program…</q>
              </li>
              <li><span className="text-muted">?</span> Not stated in the posting, to verify: languages.</li>
            </ul>
          </Card>
        </section>

        <section className="py-20" aria-labelledby="features">
          <h2 id="features" className="text-center text-2xl font-semibold tracking-tight">
            Built to be checked, not just trusted
          </h2>
          <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map((f) => (
              <Card key={f.title} className="p-5">
                <h3 className="font-medium">{f.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-muted">{f.body}</p>
              </Card>
            ))}
          </div>
        </section>

        <section className="pb-20" aria-labelledby="how">
          <h2 id="how" className="text-center text-2xl font-semibold tracking-tight">How it works</h2>
          <ol className="mt-10 grid gap-4 sm:grid-cols-3">
            {STEPS.map(([title, body], i) => (
              <li key={title} className="rounded-lg border border-border p-5">
                <span className="font-mono text-sm text-accent">0{i + 1}</span>
                <p className="mt-2 font-medium">{title}</p>
                <p className="mt-1 text-sm text-muted">{body}</p>
              </li>
            ))}
          </ol>
        </section>

        <section className="pb-24" aria-labelledby="method">
          <Card className="p-8">
            <h2 id="method" className="text-xl font-semibold tracking-tight">Measured, not claimed</h2>
            <p className="mt-3 max-w-3xl text-sm leading-relaxed text-muted">
              The ranking methods (TF-IDF, BM25, hybrids, sentence embeddings, a cross-encoder)
              were benchmarked with bootstrap confidence intervals, paired tests and ablations.
              The default engine is the one the measurements supported; embeddings stay optional
              because they did not beat it significantly. The methodology and its limits are
              documented in the repository.
            </p>
            <a href={`${REPO}/tree/main/docs`} className="mt-4 inline-block text-sm font-medium text-accent hover:underline">
              Read the methodology →
            </a>
          </Card>
        </section>
      </main>

      <footer className="flex flex-wrap items-center justify-between gap-4 border-t border-border py-8 text-sm text-muted">
        <p>Internship Hunter AI · Apache-2.0</p>
        <p>Nothing is ever sent or applied to on your behalf.</p>
      </footer>
    </div>
    </div>
  );
}
