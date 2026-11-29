# Roadmap: Marketing (Phase 16) and ERP integration (Phase 19)

- **Status:** Proposed (2026-11-28). This is a plan only. Nothing here is built, and no step starts
  until the owner approves it. Each part gets its own ADR first (rule 4 in `CLAUDE.md`).
- **Order:** Part A is Marketing. Part B is the integrations foundation that every outside
  connection needs. Part C is the ERP connection, built on top of Part B.
- **Why this order:** Marketing mostly reuses parts that already exist (templates, consent, saved
  filters, the worker, the approval queue), so it can start at once. The ERP connection needs two
  things that don't exist yet: an owner's choice of which ERP to connect, and a test account for
  that ERP. Part B can be built while those decisions are made.

Each step below follows the usual rules:
- Each step is its own branch and pull request, and stops for review.
- It starts with failing tests.
- It meets the Definition of Done in `implementation-plan.md`: forced row-level security on every
  new table, and tests for tenant isolation, role denial, record-level denial and ID tampering.
- Every number and limit is a setting (`CRM_...`), documented in `.env.example`.

---

## What already exists and will be reused

| Piece | Where | Used for |
|---|---|---|
| E-mail templates with fixed placeholders, `send_email()`, consent re-checked just before sending | `communications` (ADR 0012) | Campaign content and the sending job, so there is no second template system |
| `contacts.email_consent` (unknown / granted / withdrawn, dated by the server) | `contacts` | Who may receive marketing e-mail |
| Saved filters (private or shared) | `saved_filters` (ADR 0042) | Campaign audiences ("segments") |
| Outbox, worker, retries, dead jobs | `app/core/events.py`, `app.worker` (ADR 0005/0006) | Sending in batches, syncing with the ERP |
| Approval queue: a different person approves, then the Sentinel checks the text | `approvals` (ADR 0014/0017) | A manager approves a campaign before it is sent |
| Agent registry (switch, budget, kill switch) | `agents` (ADR 0016) | An on/off switch for marketing sending and for the ERP connector |
| Verified, idempotent incoming webhook (signature over the raw bytes, events stored once) | `payment_links` (ADR 0031) | The pattern for e-mail provider and ERP webhooks |
| Safe outgoing fetch (https only, public addresses only, pinned connection) | `app/core/webfetch.py` (ADR 0019) | The rules for every outgoing webhook and ERP call |
| Reports module, CSV with audit | `reports` | Campaign results and the ERP reconciliation report |
| Brevo SMTP, domain authenticated (SPF/DKIM) | staging | The first real sending provider |

---

## Part A: Marketing (Phase 16)

**Full requirements:** [marketing-requirements.md](marketing-requirements.md) (15 modules, user stories,
functional and non-functional requirements, data model, API catalogue, workflows, acceptance
criteria). The steps below build its Release 1.

**Goal:** a manager picks an audience, picks a template and gets the campaign approved. The worker
then sends it in safe batches. Every unsubscribe is honoured at once and for good. The results show
up in Reports.

**Not in v1** (each needs its own later decision): WhatsApp and SMS campaigns, AI-written campaign
text, A/B tests, multi-step drip journeys, and tracking when an e-mail is opened.

| Step | What is built | Done when |
|---|---|---|
| **MK0: design** | ADR for marketing plus this phase in `implementation-plan.md`. Documents only. The owner answers the questions in section A1. | The ADR is accepted |
| **MK1: consent and suppression** | Leads get their own `email_consent`, like contacts (a migration). A `suppression_list` table per organisation (address hash, reason, date) holds unsubscribed, bounced and complained addresses; it is insert-only, and only an administrator may lift an entry, which is audited. An insert-only consent history. Signed unsubscribe tokens. The public page `/unsubscribe/{token}`, with one-click unsubscribe headers (`List-Unsubscribe`, `List-Unsubscribe-Post`). | An unsubscribed or suppressed address can never be chosen, queued or sent to (tested at all three points). A forged or old token changes nothing. |
| **MK2: audiences** | Saved filters also work for leads, not just accounts. Audience preview: the number who will receive it and how many are left out, with the reasons (no consent, suppressed, no address, duplicate address). The list is frozen when the campaign is approved. | The preview and the frozen list agree. A record the manager may not read is never included. Lists are filtered in SQL. |
| **MK3: campaigns** | Module `marketing` with tables `campaigns` and `campaign_recipients` (forced RLS). States: draft → waiting for approval → scheduled → sending → sent / paused / cancelled. The template comes from the Communication Center. A test send goes to the sender only. New approval kind `campaign.send`, approved by a different manager; the Sentinel checks the subject and text again. Permissions `campaign:read` / `campaign:write` / `campaign:approve`. Everything is audited. | Nobody can approve their own campaign. Changing a campaign after approval sends it back to draft. Each state change is allowed only from the right state (tested). |
| **MK4: sending engine** | The worker sends in batches: an hourly and a daily limit per organisation, quiet hours (no sending at night, India time), and consent plus suppression re-checked for each person just before sending. Sending is idempotent (each recipient once, even if a job runs twice). Pause, resume and cancel. Unsubscribe headers and a footer with the company's address from Branding. Locally it sends to Mailpit; staging uses Brevo. | A 1,000-person campaign in Mailpit arrives exactly once per person. An unsubscribe in the middle stops the rest for that person. Pause really stops sending. |
| **MK5: delivery results** | A signed, idempotent webhook from the provider (Brevo) records bounces, spam complaints and unsubscribes, built like the Razorpay webhook. A hard bounce or complaint adds the address to the suppression list automatically. Clicks are counted only through the CRM's own redirect link (no tracking pixel). | A forged webhook is refused. A repeated event is stored once. A complaint suppresses the address at once. |
| **MK6: screens** | A **Marketing** menu with the campaign list, a wizard (audience → template → check → send for approval), the campaign page (progress, pause, cancel, results) and the approval card. On contact and lead pages: consent with its history, and the campaigns that reached the person. The unsubscribe and preferences page in English, Hindi and Telugu. | Vitest and Playwright pass: a manager builds a campaign, a second manager approves it, the worker sends it to Mailpit, a recipient unsubscribes and the next campaign leaves them out. |
| **MK7: results and attribution** | A campaign report: sent, delivered, bounced, unsubscribed, clicked, leads created and deals won. Leads are linked to a campaign through its link (UTM tags read on the website chat and the lead form). A dashboard tile. | The figures match the stored events. Managers see only what they may read. |
| **MK8: evaluation and staging** | `docs/marketing.md`, full test runs, and one real campaign on staging through Brevo to the owner's own test addresses only. | The owner has seen a real e-mail with a working unsubscribe |

### A1. Questions for the owner (answered in the MK0 ADR)

1. **Channels in v1:** e-mail only (recommended). WhatsApp needs a Meta Business account, approved
   message templates and opt-in. SMS in India needs DLT registration with TRAI. Both are later steps.
2. **Who can be reached:** contacts and leads, but only with `granted` consent (recommended). Should
   website-chat leads be asked for marketing consent in the chat?
3. **Double opt-in** (the person confirms by e-mail): recommended for new sign-ups. It makes consent
   easier to prove under India's DPDP Act.
4. **Sending provider:** keep Brevo SMTP for v1 (recommended). Is its daily limit enough?
5. **Limits:** per-organisation hourly and daily caps, and quiet hours (for example 21:00–09:00 IST).
6. **Approval:** always a second manager (recommended), or may an administrator send alone?

---

## Part B: Integrations foundation (Phase 19, first half)

**Goal:** one safe way for the CRM to talk to any outside system: an ERP, accounting, or a client's
own system. This comes before the ERP connector, so that it is not one-off code.

| Step | What is built | Done when |
|---|---|---|
| **IN0: design** | ADR for the integrations framework. Documents only. | Accepted |
| **IN1: connections and secrets** | Module `integrations` with a `connections` table per organisation (provider, status, created by, last check). Credentials are encrypted at rest with a key from `CRM_INTEGRATIONS_KEY` (never in the database, the API answer, the logs or the audit). The key can be rotated. Permission `integration:manage` (tenant admins). A "test connection" button. A switch in the agent registry. | Tests read the database and the logs directly and find no plain secret. A disconnected or switched-off connection makes no outside call. |
| **IN2: outgoing webhooks** | Subscriptions to CRM events, built on the existing domain events. Signed with HMAC-SHA256 using a per-subscription secret and a timestamp. Sent by the worker with backoff and dead letters, with a delivery log. Addresses are checked by the `webfetch` rules (https only, no private or internal addresses). The automation action "call a webhook". | A delivery can be checked with the documented signature. An internal address is refused. A failing receiver never blocks the CRM. |
| **IN3: incoming webhooks** | One verified endpoint per connection: the signature is checked over the raw bytes, the body has a size cap, each event id is stored once, and the event becomes a queued job (the same pattern as Razorpay). | A forged, repeated or oversized call changes nothing |
| **IN4: sync engine** | Tables `external_links` (CRM record ↔ outside id, per connection) and `sync_runs` (cursor, counts, errors). A rate limit per connection. Pause and resume. An error queue where an administrator can retry or skip an item. A **fake ERP** that runs in the process, for all tests. | A sync run with the fake ERP can be stopped and resumed without creating duplicates |

---

## Part C: ERP integration (Phase 19, second half)

**Goal:** the CRM and the company's ERP hold the same customers, products, orders, invoices and
payments, and each piece of data has exactly **one owner system**. Nothing is ever entered twice
by hand.

### C1. Proposed owner system for each kind of data (to confirm in ERP0)

| Data | Owner system | Direction |
|---|---|---|
| Leads, contacts, deals, activities, quotes | CRM | Not sent to the ERP |
| Customer (account) once it buys | CRM creates it, ERP keeps the ledger | CRM → ERP (create or match), balance ERP → CRM |
| Products, prices, tax (GST) codes, stock / property units | ERP | ERP → CRM (read-only in the CRM while connected) |
| Sales orders | CRM creates them, ERP fulfils them | CRM → ERP, status ERP → CRM |
| Invoices (numbers, GST, totals) | ERP | ERP → CRM (the CRM shows a read-only copy) |
| Payments | ERP; UPI payments received in the CRM are sent as receipts | Both directions, matched by reference |

| Step | What is built | Done when |
|---|---|---|
| **ERP0: discovery and design** | The owner names the ERP (see C2) and gives a **sandbox / test company** and its API documents. ADR for the ERP connection: the table above, how records are matched, conflict rules, and what happens when the connection is down. Documents only. | Accepted, with a test account in hand |
| **ERP1: connector contract** | A `Connector` interface (list changes since a cursor, create, update, get by id) and its contract tests, which run against the fake ERP. | Every rule in this part has a test against the fake ERP |
| **ERP2: products and prices from the ERP** | Products, price books and GST codes are imported through `catalog/api.py`. In the CRM they are marked "managed in ERP" and can't be edited there. Removed items are deactivated, never deleted. | Importing twice creates nothing new. A price change reaches new quotes, never old ones. |
| **ERP3: customers to the ERP** | When an account first buys (a quote is accepted or an order confirmed), it is created in the ERP or matched by GSTIN, then e-mail, then name. When the match is unsure, the item waits in the error queue for a person to decide; nothing is guessed. The ERP customer code is stored in `external_links`. | A customer that already exists in the ERP is matched, not duplicated |
| **ERP4: orders to the ERP** | A confirmed order is sent as an ERP sales order with the CRM order id as its reference, so it is sent once even after retries. Its status comes back. | A retried job creates one sales order. A refusal from the ERP appears on the order. |
| **ERP5: invoices and payments** | ERP invoices (number, GST, totals, due date) and payments come back. The CRM's own invoices become a read-only copy while the connection is on (an ADR decision). UPI payments recorded in the CRM go to the ERP as receipts. The outstanding balance is shown on the account. | Totals in the CRM match the ERP to the paisa (`Decimal`). A payment is never counted twice. |
| **ERP6: screens** | An **Integrations** page for administrators: connect, test, switch, last sync, errors with retry or skip. An "In ERP: SO-1234" badge on accounts, orders and invoices. A short note where a field is managed in the ERP. | Playwright passes the whole flow against the fake ERP |
| **ERP7: reconciliation and monitoring** | A nightly comparison of counts and totals between the two systems, and a reconciliation report. Metrics (sync lag, errors), an alert and a runbook section. | A planted difference is reported the next morning |
| **ERP8: real connector and staging** | The connector for the chosen ERP, live tests against its sandbox (opt-in, like the other live tests), and a staging run with the owner's test company. | The owner has seen a real order reach the ERP sandbox, and the invoice and payment come back |
| **Go-live** | Only after the owner says "go live" (rule 6), with a backup taken first and the switch ready to turn the connection off. | |

### C2. Which ERP? (owner's decision in ERP0)

| ERP | Notes |
|---|---|
| **Tally Prime** | Very common in Indian small and mid-size businesses. It is usually installed on a PC, so it needs Tally's own server mode or a connector program on that PC. Harder to reach from a cloud server. |
| **Zoho Books / Zoho Inventory** | Cloud, with a documented REST API and OAuth, GST support and a free sandbox. The easiest first connector. |
| **Odoo / ERPNext** | Open source, with JSON or REST APIs. They can be self-hosted. |
| **SAP Business One** | Larger companies; it uses the Service Layer API. More set-up and licence cost. |

**Recommendation:** the ERP the first real client already uses. If they have none, Zoho Books,
because it is the quickest to connect safely. The connector interface (ERP1) keeps a second ERP
possible later.

### C3. What only the owner can provide

- **Marketing:**
  - Confirm that Brevo's sending limit is enough.
  - Provide the company's postal address for the e-mail footer.
  - Provide a few test addresses to receive the staging campaign.
  - Accounts for WhatsApp or SMS, if wanted later.
- **ERP:**
  - Choose the ERP.
  - Provide a sandbox or test company, and API credentials typed on the server only.
  - Say which data the ERP must own.
  - Name a person at the client who can check the first synced records.

---

## Risks and how each is handled

| Risk | Handling |
|---|---|
| E-mailing someone who unsubscribed | Checked when the audience is chosen, when the list is frozen and just before each send. Suppression only grows. Tests at all three points. |
| A campaign sent by mistake | A second manager approves, there is a test send first, and pause/cancel plus hourly caps limit the damage |
| The sending domain's reputation | One-click unsubscribe, automatic suppression of bounces and complaints, daily caps |
| Duplicate customers or orders in the ERP | Matching rules, `external_links`, the CRM id as the outside reference, idempotent jobs |
| The two systems disagree on money | One owner system for each field, `Decimal` everywhere, the nightly reconciliation report |
| ERP credentials leak | Encrypted at rest, never returned or logged, rotatable, typed only on the server |
| The ERP is down | Jobs retry and wait in the error queue. The CRM keeps working. Nothing is lost or sent twice. |

## Suggested order of work

1. MK0 (ADR) → MK1 → MK2 → MK3 → MK4 → MK5 → MK6 → MK7 → MK8.
2. In parallel, once the owner has answered: ERP0 (which ERP, the sandbox, who owns what).
3. IN0 → IN1 → IN2 → IN3 → IN4.
4. ERP1 → ERP2 → ERP3 → ERP4 → ERP5 → ERP6 → ERP7 → ERP8 → go-live with the owner's yes.
