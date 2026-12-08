# Security model

What the application protects, against whom, how, and what is known not to be covered.
Report vulnerabilities as described in [SECURITY.md](../SECURITY.md).

## Assets

| Asset | Where | Why it matters |
|---|---|---|
| Accounts (e-mail, password hash) | `users` | account takeover |
| Sessions | `sessions` (SHA-256 of the token, CSRF token, expiry) | impersonation |
| Profile, résumé text, feedback, applications | personal tables, owned by one user | privacy: career plans, CV content |
| Postings, companies, sources | shared tables | integrity of what every user sees |
| Server resources | API process, database | availability |

## Adversaries considered

1. **Another user** of the same deployment trying to read or change someone else's data.
2. **A malicious website** visited by a signed-in user (CSRF, clickjacking).
3. **An anonymous attacker** on the internet: password guessing, account enumeration,
   injection, hostile uploads, resource exhaustion.
4. **Hostile content** from job boards (a posting with HTML or script).

Not considered: a compromised host or database administrator, a compromised dependency
(mitigated only by pinned lockfiles, audits in CI and Dependabot), targeted attacks on
the hosting provider.

## Controls

### Authentication

- Passwords: Argon2id with OWASP's recommended parameters (19 MiB, 2 passes, 1 lane),
  10 to 256 characters. The library default (64 MiB, 3 passes) cost about a second per
  sign-up on a free hosting CPU. Hashes are upgraded transparently on sign-in when the
  parameters change (`needs_rehash`).
- E-mail links (when SMTP is configured): confirmation (valid 48 h) and password reset
  (valid 1 h). Each token is 32 random bytes, stored only as its SHA-256, works once, and
  replaces any earlier token of the same kind. A reset signs out every device. "Forgot
  password" answers the same whether or not the address has an account; it is limited to
  3 e-mails per hour per address and per client address, and confirmation resends to 3 per
  hour per account, so the feature cannot be used to flood a mailbox. Links point to
  `HUNTER_PUBLIC_URL`, never to a host taken from the request. Pages that carry a token
  send no `Referer` to other sites (`Referrer-Policy: same-origin`). E-mails contain no
  tracking pixel or tracked link.
- Sign-in answers identically, and in the same time, for an unknown e-mail and a wrong
  password: an unknown e-mail is checked against a fixed dummy hash.
- Sessions: 32 random bytes (`secrets.token_urlsafe`), sent in a cookie that is
  `HttpOnly` (unreadable by scripts), `SameSite=Lax`, `Secure` in production, valid 14
  days (`HUNTER_SESSION_DAYS`). The database stores only the token's SHA-256: a database
  leak does not yield usable sessions. Sign-out and account deletion remove the session
  rows.
- Rate limits (in memory, per API process): 10 sign-in attempts per 15 min per
  (client address, e-mail); `HUNTER_SIGNUPS_PER_HOUR` (default 30) sign-ups per client
  address.

### Client addresses behind the proxy

The browser talks to the Next.js server, which proxies `/api/*` to the API. Measured on
2026-12-03: this proxy forwards the client's `X-Forwarded-For` header unchanged and does
not add the client address. The API therefore trusts `X-Forwarded-For` only from
`HUNTER_FORWARDED_ALLOW_IPS` (default: loopback). Consequences:

- with the bundled setup, the API sees the web server's address for everyone: sign-in
  limits still work per account (the e-mail is part of the key), but the sign-up limit
  is site-wide, so an attacker can exhaust it and block sign-ups for an hour;
- behind a hosting proxy that *appends* the real client address (most PaaS load
  balancers do), set `HUNTER_FORWARDED_ALLOW_IPS` to the web server's address: uvicorn
  then takes the rightmost address not added by a trusted proxy, which a client cannot
  forge. Trusting every address would let any client pick its own address.

### Authorisation and isolation

- Every personal resource is read and written through a query filtered on the
  authenticated user's id; no endpoint takes a user id. Accessing another user's
  application or résumé by id returns 404, the same as a missing one (no existence oracle).
- Tested: `tests/test_api.py` (isolation between two users) and `scripts/smoke_e2e.py`
  (the same against a running deployment).
- Shared tables are written only by the ingestion command, never by an API route.

### CSRF and clickjacking

- Every non-GET request must carry the session's CSRF token in `X-CSRF-Token`, compared in
  constant time. Another site can make the browser send the cookie but cannot read the
  token (same-origin policy). `SameSite=Lax` is a second layer.
- `frame-ancestors 'none'` in both CSPs, and `X-Frame-Options: DENY` on API responses.

### Injection and XSS

- SQL: only SQLAlchemy expressions with bound parameters; no string-built SQL.
- Posting descriptions are converted from HTML to plain text at ingestion
  (`ingestion/normalize.py: html_to_text`) and rendered by React as text (escaped). The
  only `dangerouslySetInnerHTML` is a constant theme script in `layout.tsx` with no
  user input.
- Content-Security-Policy on the web app: `default-src 'self'`, no third-party origins.
  `script-src` includes `'unsafe-inline'` because Next.js injects inline bootstrap
  scripts; a nonce-based policy would remove it (not done yet).
- API responses carry `default-src 'none'`, `nosniff`, `Referrer-Policy: same-origin`, and
  HSTS in production.
- Posting links from vendors (`normalize.safe_url`, at ingestion) and user-entered
  application URLs (request validation) must be `http(s)://`: a `javascript:` or `data:`
  URL is never stored, whatever the browser would do with it.

### SSRF

The server fetches URLs only during ingestion, built from fixed vendor templates
(`ingestion/sources.py: LIST_URLS`) and a slug validated against `^[A-Za-z0-9._-]+$`.
Users cannot add sources or make the server fetch anything: application URLs are stored
and shown, never fetched.

### Uploads (résumés)

- Size capped at `HUNTER_MAX_UPLOAD_BYTES` (5 MB) before parsing; PDF signature checked;
  encrypted PDFs refused; at most 10 pages and 50,000 characters read.
- Decompression and parsing budgets far below pypdf's defaults (`resume/parse.py:
  PDF_LIMITS`). Measured: with the defaults, a 50 KB file inflating to 50 MB took 55 s
  and 640 MiB; it is now refused in 0.1 s with 5 MiB (`tests/test_resume_safety.py`).
- Parsing runs in a worker thread, not on the event loop.
- The file is never stored: only the extracted text, deletable by the user.

### Privacy

- Data stored about a user: e-mail, display name, password hash, sessions, profile,
  résumé text, feedback, applications and their history. No tracking cookies, no
  third-party scripts, no analytics in the application.
- Operator figures come from `hunter-ai stats`: aggregate counts computed from the
  database, counts below 5 shown as "<5", no addresses or identifiers, nothing sent.
- Feedback goes through public GitHub issue forms, which warn not to paste personal data.
- `GET /api/account/export` returns all of it as JSON; `DELETE /api/account` deletes the
  user and, by `ON DELETE CASCADE`, every personal row (tested on SQLite and PostgreSQL).
- Logs: uvicorn access logs (address, path, status); no request bodies.

### Secrets and configuration

- No secret in the repository; configuration through `HUNTER_*` environment variables
  (`backend/.env.example`). The only credential in `docker-compose.yml` is a local
  development database password, marked as such.
- In production the API refuses to start with SQLite or without `HUNTER_COOKIE_SECURE`,
  and disables the interactive API docs.

## Known limitations

- Sign-up answers 409 when an e-mail is already registered, so it reveals whether an
  address has an account (a deliberate trade-off for a clear sign-up form; slowed by the
  sign-up rate limit). Sign-in does not reveal it.
- Rate limits are per process and in memory: several API replicas would each count
  separately (a shared store such as Redis would be needed).
- Without SMTP configuration there is no e-mail at all: no confirmation and no password
  reset (the interface then hides those features).
- An unconfirmed e-mail does not block anything: the account works at once. Confirmation
  only proves the address for password reset.
- "Forgot password" does slightly more work (one token write) for an existing address:
  a timing difference is possible, limited by the rate limit above.
- No multi-factor authentication.
- CSP allows inline scripts (see above).
- Sign-up limit is site-wide behind the bundled proxy (see above).
