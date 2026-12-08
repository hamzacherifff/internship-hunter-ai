# Deployment

Two ways to run Internship Hunter AI: locally with Docker Compose, or on free hosting
tiers. Costs: **$0** for both, within the limits listed below.

## Local (Docker Compose)

```bash
docker compose up -d --build
docker compose exec api hunter-ai import-sources /app/sources/registry.yaml
docker compose exec api hunter-ai ingest
```

Open http://localhost:3000. The stack is PostgreSQL 16 + pgvector, the API (FastAPI) and
the web app (Next.js), all bound to 127.0.0.1. Never run `docker compose down -v` unless
you mean to delete the database volume.

End-to-end check against any running deployment (creates two random throwaway accounts,
exercises every feature, deletes them):

```bash
cd backend && uv run python scripts/smoke_e2e.py http://127.0.0.1:3000
```

## Free hosting

| Part | Provider | Free tier (read on the providers' pages on 2026-12-04) |
|---|---|---|
| Database | [Neon](https://neon.com/pricing) | 1 GB storage per project, 100 CU-hours per project per month (up to 2 CU), 5 GB egress, scales to zero after 5 min idle, pgvector available |
| API | [Render](https://render.com/docs/free) | web service, 512 MB RAM, less than 1 CPU, sleeps after 15 min without traffic (about 1 min to wake), 750 instance-hours per workspace per month |
| Web app | [Vercel](https://vercel.com/docs/plans/hobby) | Hobby plan (personal projects): 100 GB data transfer, 1M function invocations, 4 active CPU-hours per month; a feature that exceeds its limit pauses for 30 days |
| Ingestion | GitHub Actions | free for public repositories; scheduled workflows are paused after 60 days without repository activity |

Why this split: Render's own free PostgreSQL expires after 30 days, Neon's does not;
Vercel serves the web app without a cold start, so only the API sleeps.

### Staying at $0

- **Do not add a payment method** on any of the three. Render's free tier suspends the
  free services for the rest of the month when included bandwidth or build minutes run
  out, *unless* a payment method is on file, in which case it bills the excess. Neon and
  Vercel Hobby stop or pause instead of billing.
- Decline Vercel's Pro trial and Neon's or Render's paid plans; none is needed.
- Render's free PostgreSQL is not used (it expires after 30 days).

### What has been verified, and what has not

Verified locally on 2026-12-03 with the production image: the API starts in production
mode on a port chosen through `PORT` (as Render does), accepts a plain `postgres://` URL
(as Neon gives), applies the migrations, reports healthy, and hides `/api/docs`. Memory in
use after start: 86 MiB for the API, 38 MiB for the web app (database with 48 active
postings).

**Verified on 2026-12-04** with a real deployment (https://internship-hunter-ai-one.vercel.app):
the Blueprint built and started the API in Frankfurt, the web app proxies `/api/*` to it,
the `ingest` workflow stored 447 internships from 122 sources with 0 failures, and the
end-to-end script passed 14 of 14 steps against the live site. Not measured: latency
under load on the free CPU.

Notes from that deployment: Render was given the public repository URL (no GitHub access
granted), so it does not redeploy on push: use Manual Deploy. Vercel needs its GitHub
app, installed on this repository only. `<project>.vercel.app` may already be taken by
someone else: read the real domain on the Vercel project page.

### Steps

1. **Database (Neon).** Create a project with PostgreSQL 16 in the region closest to the
   API (Render's Frankfurt for Europe). Copy the connection string
   (`postgresql://…?sslmode=require`). The first migration runs
   `CREATE EXTENSION IF NOT EXISTS vector`, which Neon allows.
2. **API (Render).** New → Blueprint → select the repository: `render.yaml` describes
   the service. Paste the Neon connection string when asked for `HUNTER_DATABASE_URL`.
   The container runs `hunter-ai migrate` and then serves on Render's `PORT`. Check
   `https://<service>.onrender.com/api/healthz`.
3. **Web app (Vercel).** New project → import the repository → Root Directory
   `frontend` → environment variable `API_URL=https://<service>.onrender.com` (used at
   build time: change it means redeploy). The browser only talks to the Vercel domain,
   which proxies `/api/*`, so the session cookie stays first-party.
4. **Ingestion (GitHub Actions).** Repository → Settings → Secrets and variables →
   Actions → new secret `HUNTER_DATABASE_URL` = the Neon string. The `ingest` workflow
   then runs every 6 hours (or by hand: Actions → ingest → Run workflow): migrations,
   `import-sources sources/registry.yaml`, incremental `ingest`. Without the secret it
   does nothing and succeeds.
5. **Check** with `uv run python scripts/smoke_e2e.py https://<project>.vercel.app`.

### Configuration

All settings are environment variables with the `HUNTER_` prefix
(`backend/src/hunter_ai/core/settings.py`). The ones that matter in production:

| Variable | Value | Why |
|---|---|---|
| `HUNTER_ENV` | `production` | refuses SQLite and insecure cookies; disables `/api/docs` |
| `HUNTER_DATABASE_URL` | Neon string | `postgres://` and `postgresql://` get the psycopg driver added |
| `HUNTER_COOKIE_SECURE` | `true` | cookie sent over HTTPS only |
| `HUNTER_ALLOW_SIGNUP` | `true` / `false` | close sign-ups on a demo instance |
| `HUNTER_SIGNUPS_PER_HOUR` | default 30 | see below |
| `HUNTER_FORWARDED_ALLOW_IPS` | default loopback | see below |
| `HUNTER_PUBLIC_URL` | the web app's address | links in e-mails |
| `HUNTER_SMTP_HOST`, `_PORT`, `_SECURITY`, `_USERNAME`, `_PASSWORD`, `HUNTER_MAIL_FROM` | your SMTP provider | e-mail confirmation and password reset; unset = no e-mail |

**E-mail.** Any SMTP provider works. A free option: [Resend](https://resend.com/pricing)
(3,000 e-mails a month, 100 a day at the time of writing) with a domain you own, verified
by adding the DNS records it gives (SPF, DKIM); a sub-domain such as `mail.example.org`
keeps it separate from your personal mail. Then set, in Render's environment:
`HUNTER_SMTP_HOST=smtp.resend.com`, `HUNTER_SMTP_PORT=587`, `HUNTER_SMTP_USERNAME=resend`,
`HUNTER_SMTP_PASSWORD=<API key>`, `HUNTER_MAIL_FROM=Internship Hunter <no-reply@mail.example.org>`,
`HUNTER_PUBLIC_URL=https://<project>.vercel.app`. Without a verified domain, providers
either refuse to send to other people or land in spam. Locally, Docker Compose sends
everything to Mailpit (http://localhost:8025): nothing leaves the machine.

**Keeping the API awake.** The `keep-warm` workflow pings `/api/ping` every 10 minutes
from 06:00 to 21:59 UTC once the repository variable `HUNTER_PING_URL` is set
(`https://<service>.onrender.com/api/ping`): about 500 of Render's 750 free hours a month.
`/api/ping` does not touch the database, which keeps sleeping when unused. Pages seen
before sign-in also call it on load, so the API wakes while the visitor types.

**Client addresses.** Rate limits key on the client address. Behind Vercel and Render's
load balancer, the API sees a proxy address, so the sign-up limit acts site-wide (an
attacker can block sign-ups for an hour; sign-in limits still work per account). Setting
`HUNTER_FORWARDED_ALLOW_IPS` would fix this only for a proxy that *appends* the real
client address and whose own addresses are known; this has not been established for the
Vercel → Render path, so the default stays safe. Details in
[SECURITY_MODEL.md](SECURITY_MODEL.md#client-addresses-behind-the-proxy).

### Limits to know

- The first request after 15 min of inactivity waits for the API to wake (38 s measured
  on 2026-12-08). Vercel's proxy waits up to 120 s, so it succeeds, slowly; the
  interface says why it waits. The keep-warm workflow avoids it during the day.
- Rate limits are in memory: a restart (or the free tier going to sleep) resets them.
- Ingestion stores only postings whose title looks like an internship: the bundled
  registry gave 448 of them on 2026-12-03 (out of about 13,000 open jobs), far below
  Neon's 1 GB. Optional embeddings add 384 floats (1.5 KB) per posting.
- The optional semantic layer (`--extra semantic`) loads an ONNX sentence model (measured
  with multilingual MiniLM: 576 MB resident memory): too much for a 512 MB instance. Keep
  `HUNTER_EMBEDDING_BACKEND=none` on the free tier.

## Paid alternatives (not used)

Google Cloud Run (needs a billing account), Fly.io, Railway and Koyeb paid tiers would
remove the cold start. None is needed to run the project.
