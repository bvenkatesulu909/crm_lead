# Request limits at the front door (2026-12-04)

Status: **approved and built on 2026-12-04, rehearsed on a PC; not yet on the server.** It covers the go-live checklist line "Rate limiting and security
headers at the edge" in [deployment.md](deployment.md) (one-server path, ADR 0021).

## 1. The problem (as found)

A *rate limit* says how many requests one visitor may send in a period; beyond that the answer is
`429 Too Many Requests`. Our reverse proxy (Caddy, the only service the internet reaches) had none.

What already protects us:

| Protection | Where |
|---|---|
| Ten wrong passwords lock that user for a while (brute-force protection) | Keycloak |
| Website chat and voice: limits per visitor and per day | API |
| Many staff features: limits per person, record or organisation | API |
| Razorpay webhook: signature checked first, 64 KB cap | API |
| An unknown token key can make the API refetch Keycloak's keys at most once in 30 s | PyJWT 2.15.1 |
| Security headers, HTTPS, closed admin console | Caddy |

What is missing: nothing stops one address from trying one password on many users, asking for many
password-reset e-mails (each one is a real e-mail from our provider), or sending thousands of
unauthenticated requests to a small server.

## 2. A fact that shapes the numbers

The web app runs on Netlify and calls the API, and Keycloak's token address, **from Netlify's
servers**. So all staff share a few source addresses there. A strict "per address" limit on those
paths would lock out the whole company at once. Only the sign-in pages are opened by the person's own
browser.

## 3. Proposed limits (per source address)

| Name | Applies to | Limit |
|---|---|---|
| `reset` | login host, `POST /realms/crm/login-actions/reset-credentials` | 5 in 10 minutes |
| `signin` | login host, `POST /realms/crm/login-actions/*` | 30 a minute |
| `anonymous` | API host, no `Authorization` header and not health, `/api/v1/public/*` or the Razorpay webhook | 60 a minute |
| `webhook` | API host, `/api/v1/integrations/razorpay/*` | 120 a minute |
| `ceiling_api` | everything on the API host except health | 500 in 10 seconds |
| `ceiling_login` | everything on the login host | 500 in 10 seconds |

- Staff requests always carry `Authorization`, so `anonymous` never touches them. Someone sending a
  fake header skips it and still meets the ceiling.
- The token address (`/protocol/openid-connect/token`) gets only the ceiling (section 2).
- People in one office share an address; 30 sign-in posts a minute leaves room for them.
- The ceilings were approved as 3000 a minute and built as 500 in 10 seconds: the same average, but
  the module keeps one timestamp per allowed request and address, so a short window needs six times
  less memory on a small server.
- These are **starting numbers, not measured ones**. The proxy keeps no access log, and the API log
  of the last day held only 37 requests that were not health checks.

## 4. How to build it

| Option | Verdict |
|---|---|
| **Caddy with the `mholt/caddy-ratelimit` module** | **Recommended.** Covers both hosts, answers 429 with `Retry-After`, no extra service or cost |
| Limits inside the API | Does not protect Keycloak, where most of the risk is |
| Server firewall rules | Counts connections, not requests; Docker-published ports bypass `ufw` |
| Google Cloud Armor | Needs a load balancer in front: more parts and a monthly cost |
| Cloudflare in front | Moves DNS and lets a third party see all traffic |

Cost of the recommended option (this changes ADR 0021, which uses the stock Caddy image):

- We build our own Caddy image with `xcaddy`, so one more thing to keep updated and scanned.
- The module is **not an official Caddy project** and has a single version tag (`v0.1.0`). It is
  pinned to one commit (`5625512`, 2026-06-12), with Caddy pinned to 2.11.6. Licence: Apache-2.0.
- Its metrics would label counters with visitor addresses, so they are switched off. A refusal is
  logged with the zone and the visitor's address.
- It documents no "log only" mode, so the first numbers are deliberately generous.
- Counters live in memory and start again when the proxy restarts. Fine for one server.

## 5. Steps (RL1 and RL2 done)

1. **RL1:** `deploy/one-host/caddy/Dockerfile` (pinned), limits in the `Caddyfile`, tests on the
   files (written first), `caddy validate`.
2. **RL2:** rehearsal on the PC; the smoke test must show a 429 on each limited path, and that
   sign-in, the token address, health and a signed webhook still work.
3. **RL3:** pull request, then update the server when asked; try it from outside; note how long the
   build takes on the 4 GB server. Going back: the previous commit and `bin/update.sh` (no database
   change).

## 6. What this does not do

- It does not stop a large flood from many addresses (DDoS).
- It does not cover the Netlify site itself.
- IPv6 visitors should be grouped by `/64` so one machine cannot rotate addresses.

## 7. What the rehearsal showed (2026-12-04, this PC)

- `rehearsal/smoke.sh`: **35 checks passed** on the real stack, including: health never limited; a 429
  with `Retry-After` for requests without a token, for the webhook, for the 6th forgot-password post,
  for sign-in posts and at the ceiling; meanwhile a request with a token, the website chat, the sign-in
  page and the token address stayed open.
- Keycloak's real forms post to `/realms/crm/login-actions/authenticate` and `.../reset-credentials`.
- Found and fixed: a refusal was sent without HSTS and with the `Server` header (`handle_errors`).
- Proxy memory after the bursts: about 16 MB of its 128 MB.
- Trivy: the new image has the same findings as the stock `caddy:2.11.6-alpine` (1 critical, 20 high),
  so the module adds none. Moving to a newer Caddy is a separate step.
- Not shown: a full signed-in session under the limits, real visitor numbers, the build on the server.
