# ADR 0021 — One-host deployment: API, worker, database and sign-in on one server

- **Status:** Accepted (2026-11-03) with the recommended answers to the questions in section 6. OH0 (this note), OH1 (the compose files and tools), OH2 (backups, restore test, update) and OH3 (the local rehearsal and the hardening guide) are done, and OH4 (docs). **First real server 2026-11-06** (D2 staging on Google Cloud; see `docs/deployment.md`, "First real server"): CRM-112 is complete. Not "go live".
- **Date:** 2026-11-03
- **Deciders:** Project owner
- **Amends:** ADR 0007 (online deployment). It takes the alternative that ADR 0007 listed - "everything
  on one rented server with docker compose" - for the API side only. The Netlify web app, the
  production Keycloak realm, the hardening checklist and rule 6 of CLAUDE.md stay as ADR 0007 says.
- **Ticket:** CRM-112 ("API + PostgreSQL with pgvector on one host; the owner only provides the
  hosting account"). The ticket names migration 0044; the schema is at 0048 now, so every check below
  asks for "the latest migration", never a number.

## 1. Context

ADR 0007 spread the CRM over seven providers (Netlify, an API host, a worker host, a managed
database, a Keycloak host, a bucket and an SMTP service). That is flexible but expensive and a lot to
set up for one person. The owner asked for the smaller shape: **one rented server** that runs the API,
the worker and PostgreSQL (with pgvector), so that the only thing the owner has to supply is the
hosting account (and a domain name).

Today the pieces exist but only for a developer's PC: `backend/Dockerfile` (API and worker, built and
tested), `infrastructure/postgres/Dockerfile` (PostgreSQL 16 + pgvector 0.8.7), the role/database init
scripts (they create `crm_test` and use development passwords), and a production Keycloak image with a
realm that has no users. What is missing is the **assembly**: one compose file for a real server, HTTPS,
secrets that are not development values, backups that were really restored, and a way to update.

## 2. Decision (proposed)

One Linux server (any provider; Ubuntu LTS, Docker) runs this, defined in a new folder
`deploy/one-host/`:

```
 Browser ──HTTPS──► Netlify (web app, unchanged)           Browser ──HTTPS──► login.example.com
                     │ server-side calls                                          │
                     ▼                                                            ▼
              api.example.com ───────────────► [ Caddy: ports 80/443, automatic HTTPS ]
                                                    │                 │
                                                  api ◄── worker    keycloak
                                                    │                 │
                                                    └──► postgres (pgvector) ◄────┘   (no published port)
   backup job ── nightly dump of both databases ──► private S3 bucket (off the server)
```

| Piece | What | Notes |
|---|---|---|
| `caddy` | Reverse proxy, the **only** service with published ports (80, 443) | Gets and renews the HTTPS certificates itself; adds security headers |
| `postgres` | Our PostgreSQL 16 + pgvector image | Reachable only inside the compose network; two databases (`crm`, `keycloak`); no `crm_test`; the app role can never bypass row-level security |
| `migrate` | One-shot job: `alembic upgrade head` as the schema owner | Runs before `api` and `worker` start, on every update; stops the update if it fails |
| `api`, `worker` | `backend/Dockerfile`, two commands | The restricted app role only; `CRM_ENVIRONMENT=production`; resource limits |
| `keycloak` | `Dockerfile.production` + the realm without users | Own database in the same PostgreSQL; production mode behind Caddy |
| `backup` | Nightly `pg_dump` of both databases, kept 14 days on disk and copied to the bucket | Encrypted before it leaves the server (key held by the owner) |

**Deliberately unchanged from ADR 0007:** the web app stays on Netlify; files stay in an S3-compatible
bucket and mail stays with an SMTP provider (so a full disk or a lost server does not lose uploaded
documents, and mail keeps good sender reputation); nothing goes online before the hardening checklist
is ticked and the owner says "go live".

### Security rules of this layout

- Only ports 22 (SSH, keys only), 80 and 443 are open. PostgreSQL, Keycloak, the API and the worker
  are never published to the server's network.
- **No development value anywhere.** `deploy/one-host/make-env` writes a new `.env` on the server
  with random secrets; `check-env` refuses a file that has a placeholder, a short secret, a
  development password from this repository, or `CRM_ENVIRONMENT` other than `production`. Secrets are
  never in the repository, never in compose files, never in a chat.
- Containers run as non-root, with memory limits, `restart: unless-stopped`, health checks and log
  rotation (so logs cannot fill the disk).
- Images are pinned to versions; the update script builds from a tagged commit.
- Updates: `update` pulls the tagged code, builds, runs `migrate`, then restarts `api` and `worker`.
  There is no automatic database downgrade: **rollback = previous image + restore from backup** (a
  migration is never edited once applied - CLAUDE.md).
- Backups are only counted when **restored**: `restore-test` loads the latest dump into a scratch
  database, checks that the migration is at the latest revision, that row-level security is on for
  every tenant table (the existing `rls_audit`), and that pgvector works - then drops the scratch
  database. This is a line of the hardening checklist.

## 3. What this does NOT do

- It does not create the server, buy the domain, set DNS, or put anything online. **You** do that (the
  "V only" part of the ticket) and run the commands I give you over SSH. I never log in to your
  server or see its secrets.
- It does not move files or mail onto the server, and it does not host the web app.
- No Prometheus/Grafana on the server by default (they need memory a small server lacks); the API's
  token-guarded `/metrics` and the dashboards stay available for later. A free external uptime check on
  `https://api.example.com/api/v1/health` is advised.
- No high availability: one server is one failure domain. The backups are the safety net.

## 4. Sizing and cost (honest)

Minimum **2 vCPU, 4 GB RAM, 40 GB disk**: Keycloak alone wants about 1 GB, PostgreSQL and the API each a
few hundred, and the knowledge search downloads and runs two local models (embedder and reranker). 8 GB
is more comfortable if the knowledge base is used a lot. A server of that size usually costs a few to
about twenty dollars a month depending on the provider; check the provider's price page. Add the
domain, the bucket and the SMTP provider (all small), and Netlify.

## 5. Consequences

- New folder `deploy/one-host/` (compose file, Caddyfile, production database init, scripts, `.env`
  template, README), tests that read these files (no published database port, no development password,
  pinned images, every service has a health check), and a **local rehearsal** on the owner's PC with
  Docker Desktop (same files, a throwaway local certificate, no internet) that is the smoke test.
- `docs/deployment.md` gets a second path ("one server") next to the managed-services path, and its
  checklist gains the backup-restore and firewall lines. CLAUDE.md gets a command row.
- Commands for the **server** are Linux (bash) because the server is Linux. This is the one place where
  the "Windows CMD" rule cannot apply; the README says so and the commands for your PC stay CMD.

## 6. Questions for the owner - answered 2026-11-03: all as recommended

1. **Keycloak on the same server** (own database)? *Recommended: yes* - otherwise you need a second host
   just for sign-in. The alternative is a managed identity provider, which means changing the login code.
2. **Files and mail stay outside** the server (S3-compatible bucket, SMTP provider), as in ADR 0007?
   *Recommended: yes.*
3. **Caddy** as the reverse proxy (HTTPS certificates are automatic) rather than nginx + certbot?
   *Recommended: yes - fewer moving parts for a beginner.*
4. **Backups:** nightly dump, 14 days on the server and a copy in a private bucket, encrypted with a key
   only you hold? *Recommended: yes.*
5. **The web app stays on Netlify**? *Recommended: yes* (it is working and tested there). Running it on the
   same server too is possible later but is a separate decision.

## 7. Steps (each stops for review, tests first)

| Step | Content |
|---|---|
| OH0 | This ADR (documents only) |
| OH1 (done) | `deploy/one-host/`: compose file, Caddyfile, production database init (roles, `crm` + `keycloak`, pgvector), `.env` template, `make-env` and `check-env`; tests on the files; the stack starts locally and `/api/v1/health` answers |
| OH2 (done) | Backup, `restore-test` and `update` scripts; a restore really performed on this PC and checked |
| OH3 (done) | The local rehearsal as a smoke test (HTTPS through Caddy, sign-in page, a protected endpoint answers 401, the worker beats, the latest migration is applied, row-level security audit clean) and the server hardening guide (firewall, SSH keys, updates) |
| OH4 | Docs: `docs/deployment.md` second path, checklist, README of the folder, CLAUDE.md; full runs |

## 8. What OH1 built and checked (2026-11-03)

- `deploy/one-host/`: `docker-compose.yml` (project `crm-lead-onehost`, never the development stack's
  `crm-lead`), `Caddyfile`, `postgres/init/` (roles, the `crm` and `keycloak` databases, pgvector; no
  test database), `.env.example`, `bin/make_env.py`, `bin/check_env.py`, `README.md`.
- **Backup design refined:** the server holds only the PUBLIC half of an `age` key
  (`BACKUP_AGE_PUBLIC_KEY`), so a stolen server cannot read the off-server copies; the private half stays
  on the owner's computer. The backup job itself is OH2.
- **Tests** (`backend/tests/test_one_host_files.py`, 131 checks): only Caddy publishes ports (80/443);
  no privileged service, no host network, no Docker socket; memory limits, log rotation, restart
  policies and health checks everywhere; the API and the worker get the restricted app role and never
  the schema owner's password; no secret value in the compose file; every variable the files need is in
  the template; the admin console closed by default; metrics hidden; uploads limited; the database
  scripts create no test database and never give the app role `BYPASSRLS`; `make_env` makes long,
  random, different, URL-safe secrets and writes a private file without printing them; `check_env`
  refuses missing, short, repeated, word-like, reused and development values, fake or demo settings,
  open admin addresses, a secret backup key and a backup bucket shared with the documents; and the real
  `docker compose config` accepts the file with a generated `.env` and refuses it without one. 14
  deliberate breaks were all caught (one needed a stronger test first).
- **Really started** on this PC (a throwaway project `crm-oh1check`, fictitious values, no ports
  published): the database came up from empty with the production scripts; the `migrate` job reached the
  latest migration (0048) and exited 0; the API is healthy, `ready` reports database and vector OK,
  protected endpoints answer 401, the API docs answer 404; `crm_app` is neither superuser nor
  `BYPASSRLS` and is refused when it tries to create a table; all 60 tenant tables have forced row-level
  security; pgvector 0.8.7 is on; Keycloak became healthy, imported the realm without users and reports
  the public HTTPS name as its issuer; the worker became healthy through its heartbeat. `caddy validate`
  accepts the Caddyfile. Found and fixed on the way: the compose project name collided with the
  development stack's; the worker inherited a health check for a port it does not serve.
- **Not done yet:** the proxy was not started with a certificate (OH3's rehearsal), nothing was tried on
  a real server, no backups yet (OH2).

## 9. What OH2 built and checked (2026-11-03)

- **Backup service** (`deploy/one-host/backup/`, image on the database's own PostgreSQL 16 / Alpine plus
  `age` and the AWS command line): a nightly loop (02:30 UTC; a server without a good backup in the last
  day makes one at once; a failed run is repeated every hour) and `backup.sh`. Per database (`crm` and
  `keycloak`): `pg_dump -Fc`, `pg_restore --list` to prove the dump is readable, encryption to the owner's
  PUBLIC `age` key, upload to a second bucket, a size check against the bucket, local copies kept 14 days
  (private files, mode 0600), and only then `last_success`. The service is `unhealthy` after 26 hours
  without a good backup. Nothing ever deletes from the bucket.
- **A database role for it:** `crm_backup` - `BYPASSRLS` (it has to see every row; row-level security is
  forced) and `pg_read_all_data`, nothing else. Checked live: it reads all rows and is refused every
  insert, update, table, database and role creation. The superuser password is never given to the job.
- **`bin/restore-test.sh`:** restores the newest dump of both databases into scratch databases, compares
  them with the live ones (migration level, tables, policies, forced RLS on every tenant table, pgvector,
  the realm), prints PASSED or FAILED and always removes the scratch databases.
- **`bin/update.sh`:** checks `.env`, backs up, builds, migrates, restarts, waits until healthy; a failure
  in the first three steps restarts nothing. No automatic way back for the database (README: "Going back").
- **Tests:** `backend/tests/test_one_host_backup.py` (21 checks; 162 together with the 141 of OH1) and
  18 deliberate breaks of the scripts, the role and the settings, all caught (seven needed a sharper test
  or a better break first - mostly checks that a word in a comment satisfied).
- **Really run on this PC** (a throwaway project `crm-oh2check`, a throwaway S3 store, fictitious data, its
  own key pair with the private half kept apart): a backup of 2 organisations and 50 leads; both databases
  uploaded encrypted with matching sizes; the stored object is unreadable without the key; a stranger's key
  fails; the private key decrypts it and a restore into an empty database gives the same 2 and 50 rows;
  `restore-test.sh` PASSED (migration 0048, 64 tables, 60 policies, 0 tenant tables without forced RLS,
  pgvector, 2 realms) and FAILED with a corrupted dump; a wrong bucket key makes the backup fail with a
  clear message and leaves the last good backup marker untouched; `update.sh` refuses development settings
  before doing anything.
- **Bugs that only the real run could find, now fixed and covered by tests:** `--only-show-errors` is not
  valid for `aws s3api` (the size check failed); `docker compose run --rm backup /scripts/backup.sh` started
  a second nightly loop and hung because the image's entrypoint swallowed the command (it would have hung
  `update.sh` at step 1); Git Bash on Windows rewrote `/backups/...` paths before Docker saw them; a failed
  run left an encrypted leftover file that nothing removed.
- **Disaster-recovery caveat found while writing the guide:** a restored sign-in database still holds the
  OLD client secrets, so keep a copy of `.env` in a password manager (or reset the two client secrets in
  Keycloak after restoring).
- **Not done:** `update.sh` was not run through to the end (its settings check, correctly, refuses the
  plain-HTTP rehearsal store; each step was run on its own); nothing on a real server; the proxy with a
  certificate and the server hardening guide are OH3.

## 10. What OH3 built and checked (2026-11-03)

- **`deploy/one-host/rehearsal/`**: the REAL compose file plus one override
  (`docker-compose.rehearsal.yml`) that starts the whole stack on a PC: the proxy publishes on
  127.0.0.1:8080/8443 only, takes its certificates from a throwaway authority (`tls internal`) and the API
  and worker trust that authority's public certificate. Production gets its certificate settings from one
  empty file, `tls.caddy`; the rehearsal mounts its own copy at the same place, so nothing else differs.
  Every rehearsal file says NEVER / real server in its first lines.
- **`rehearsal/smoke.sh`**: 22 checks through the proxy over HTTPS, passed on the real stack: http redirects
  (308); health, database and pgvector ready; a protected page needs a token (401); the API docs and the
  metrics are not reachable (404); HSTS and `nosniff` sent, no `Server` header; a 27 MB upload refused at the
  edge (413); the sign-in realm answers with the public https issuer; the Keycloak administration console
  and the master realm closed (403); **the API reaches the sign-in keys over HTTPS** - a token nobody signed
  is refused as invalid (401, never 503) - and the script proves the check can tell, by taking the API's
  trust away on purpose (503) and restoring it (401); the console opens for an allowed address and closes
  again.
- **`bin/server-check.sh`** and **`docs/one-host-hardening.md`**: firewall (ufw, and why Docker bypasses it),
  SSH keys only and no root login, automatic security updates, swap, disk, time, the private `.env`, DNS
  (CAA), and a script that only LOOKS at the machine and prints PASS / WARN / FAIL (changes nothing, prints
  no secret). Tried in a bare Ubuntu container: it ran, named every missing item plainly and exited 1; the
  passing path is unproven until a real server exists.
- **Tests** (`backend/tests/test_one_host_rehearsal.py`, 30; 193 across the three one-host files):
  production stays free of anything rehearsal-only; the override marked NEVER, bound to this PC and to other
  ports, touching only the proxy and the API/worker trust, weakening nothing; the merged compose file checked
  with the real `docker compose config`; the smoke script's real assertions, their order, and the
  closed/open/closed sequence of the console; the server check and the guide. 22 deliberate breaks, all
  caught (three needed a sharper test first).
- **Found only by running it, now fixed:** the API (an unprivileged user) could not read the proxy's private
  data volume and crashed in a loop, which showed as 502 - cured by a one-shot helper that copies only the
  PUBLIC root certificate to a readable volume, not by running the API as root; a missing certificate file
  crashes the API at start instead of making it answer 503, so the trust is broken by pointing it at the
  ordinary system certificate list; Windows curl insists on a revocation check a throwaway authority cannot
  give (`--ssl-no-revoke`; the chain and host name are still verified); Git Bash rewrote container paths.
- **Not done:** nothing on a real server; `server-check.sh` and the guide's commands were never run on one;
  OH4 (the second path in `docs/deployment.md`, the checklist, full runs) is still to do.
- **Later (2026-11-06):** both were run on the first real server (D2 staging): `server-check.sh` 0 FAIL /
  0 WARN and `restore-test.sh` PASSED with real rows; three faults only a real server showed were fixed
  (PRs #94 and #95).

## Amendment (2026-12-04, approved by the owner): the proxy is built, with request limits

The proxy is no longer the stock Caddy image: `deploy/one-host/caddy/Dockerfile` builds Caddy 2.11.6
with the third-party module `mholt/caddy-ratelimit`, pinned to one commit. Reasons, limits and the
options not taken are in [edge-rate-limits.md](../edge-rate-limits.md).

