# Marketing Management: business requirements

- **Status:** Draft for the owner's review (2026-11-29). Nothing here is built. No code is written
  and no table is created until the owner approves the requirements and the ADR that follows (rule 4
  in `CLAUDE.md`).
- **Business scenario:** a company that sells **industrial machinery** (B2B): CNC machines,
  compressors, packaging lines, spare parts and service contracts. Buyers are plant heads,
  maintenance managers and purchase teams. Sales cycles take weeks to months, and one deal is often
  worth lakhs or crores of rupees.
- **Relation to other documents:** [roadmap-marketing-erp.md](roadmap-marketing-erp.md) Part A
  (steps MK0-MK8) builds **Release 1** of this document. Releases 2 and 3 need their own steps,
  which will be added to the roadmap once these requirements are approved.

## Contents

1. [Summary and goals](#1-summary-and-goals)
2. [What the CRM already has](#2-what-the-crm-already-has)
3. [Users and roles](#3-users-and-roles)
4. [Business rules (non-negotiable)](#4-business-rules-non-negotiable)
5. [Releases](#5-releases)
6. [Modules](#6-modules): 15 modules, each with purpose, example, roles, screens, data, services,
   API, workers, events, security and tests
7. [User stories](#7-user-stories)
8. [Functional requirements](#8-functional-requirements)
9. [Non-functional requirements](#9-non-functional-requirements)
10. [Database relationship diagram](#10-database-relationship-diagram)
11. [API catalogue](#11-api-catalogue)
12. [Workflow diagrams](#12-workflow-diagrams)
13. [Acceptance criteria](#13-acceptance-criteria)
14. [Questions for the owner](#14-questions-for-the-owner)

---

## 1. Summary and goals

A marketing employee must be able to run the whole loop inside the CRM, without spreadsheets:

```
create campaign → choose audience → choose channel → prepare content → schedule
→ send → track delivery → track responses → find interested leads
→ hand qualified leads to sales → measure revenue and ROI
```

| Goal | How it is measured |
|---|---|
| More qualified leads from marketing | Marketing-qualified leads (MQLs) per month, and the share accepted by sales |
| No message to anyone who said no | Zero sends to a withdrawn or suppressed address (an automated test, plus the audit) |
| Sales gets leads fast | Time from "MQL reached" to "accepted by sales" (target: within 1 working day) |
| Marketing can show its value | Revenue and ROI per campaign and per channel in Reports |

**Out of scope for all releases (each needs its own later decision):**
- Buying contact lists.
- Social media ad management (Google/LinkedIn/Meta ads); only their **costs** and **UTM tags** come in.
- AI-written campaign text: possible later through the approval queue, like the deck writer.
- Tracking pixels for e-mail opens: not used, because they track people without asking.

---

## 2. What the CRM already has

The marketing modules must reuse these pieces. They must not build second copies of them.

| Existing piece | Module | Reused for |
|---|---|---|
| Leads with source, status, scoring 0-100 with reasons (`leads/scoring.py`), duplicate detection | `leads`, `relationships` | Lead capture, de-duplication and the base of lead scoring |
| Contacts with `email_consent` (unknown / granted / withdrawn, dated by the server) | `contacts` | Starting point of consent |
| E-mail templates with fixed placeholders, `send_email()`, consent re-checked before sending | `communications` (ADR 0012) | Content and sending of e-mail |
| Saved filters (private or shared) | `saved_filters` (ADR 0042) | Segments |
| Outbox, worker, retries, dead jobs, domain events | `app/core/events.py`, `app.worker` | Every background job and trigger |
| Workflow rules (triggers, conditions, actions, loop limits) | `workflows` (ADR 0006) | Marketing automation (extended, not copied) |
| Approval queue with a different approver, plus the Sentinel safety check | `approvals` (ADR 0014/0017) | Campaign approval before sending |
| Agent registry switches and budgets | `agents` (ADR 0016) | On/off switch per channel, and a kill switch |
| Verified, idempotent incoming webhook | `payment_links` (ADR 0031) | Delivery events from e-mail, SMS and WhatsApp providers |
| Public website chat with server key, honeypot and limits | `public_chat` (ADR 0013) | The pattern for public landing pages and forms |
| Input screening (`screen()`, injection patterns) | `app/core/screening.py` | Cleaning every text a visitor types |
| Reports module, CSV with audit, dashboard tiles | `reports`, `dashboard` | Marketing analytics |
| Audit log (`record_audit()`) | `app.core` | Audit history |
| Branding (colour, logo, company texts) | `branding` (ADR 0032) | E-mail footer and landing page look |

---

## 3. Users and roles

The CRM today has the roles `tenant_admin`, `sales_manager`, `sales_agent`, `support_agent`,
`customer` and `super_admin`. Marketing needs **two new roles**. Adding them is an architectural
change and needs the owner's approval (question Q1).

| Role | Who | Can do |
|---|---|---|
| **Marketing manager** (new: `marketing_manager`) | Head of marketing | Everything in marketing: approve campaigns, manage channels and scoring, see all marketing reports, see ROI |
| **Marketing executive** (new: `marketing_agent`) | Campaign staff | Build segments, templates, campaigns, landing pages and forms; send a campaign for approval; never approve their own work |
| Sales manager | Existing | Receive and assign handed-over leads; see campaign results for their leads; accept or reject MQLs |
| Sales agent | Existing | See which campaigns touched their own leads; accept or reject leads handed to them |
| Tenant admin | Existing | Connect channels (provider accounts), lift a suppression with a reason, manage roles |
| Support agent | Existing | No marketing access, except reading a contact's consent so they can answer "please stop e-mailing me" |
| Customer (portal) | Existing | Manage their own preferences on the preferences page; nothing else |
| Visitor (anonymous) | Public | Fill in a form, open a landing page, unsubscribe through a signed link |

**Permissions** (defined centrally in `app/core/auth/rbac.py` when built):

| Permission | Mkt manager | Mkt executive | Sales manager | Sales agent | Tenant admin |
|---|---|---|---|---|---|
| `marketing:read` (dashboard) | ✓ | ✓ | ✓ (own team's leads) | – | ✓ |
| `campaign:read` / `campaign:write` | ✓ / ✓ | ✓ / ✓ | ✓ / – | – | ✓ / – |
| `campaign:approve` | ✓ | – | – | – | – |
| `segment:write` | ✓ | ✓ | – | – | – |
| `marketing_template:write` | ✓ | ✓ | – | – | – |
| `channel:manage` | ✓ (limits) | – | – | – | ✓ (connections) |
| `landing_page:write` / `landing_page:publish` | ✓ / ✓ | ✓ / – | – | – | – |
| `web_form:write` | ✓ | ✓ | – | – | – |
| `automation:marketing` | ✓ | ✓ (draft only) | – | – | – |
| `scoring:manage` | ✓ | – | – | – | ✓ |
| `consent:read` / `consent:write` | ✓ / ✓ | ✓ / ✓ | ✓ / ✓ | ✓ (own) / ✓ (own) | ✓ / ✓ |
| `suppression:lift` | – | – | – | – | ✓ |
| `handoff:accept` | – | – | ✓ | ✓ (own) | – |
| `marketing_report:read` (incl. ROI) | ✓ | ✓ (no costs) | ✓ (no costs) | – | ✓ |

---

## 4. Business rules (non-negotiable)

| # | Rule | How it is enforced |
|---|---|---|
| BR-1 | **Respect consent.** Marketing goes only to people with `granted` consent **for that channel**. Unknown counts as no. | Checked when the audience is previewed, when the list is frozen and **again just before each message is sent**. Consent is per person and per channel (e-mail, SMS, WhatsApp). |
| BR-2 | **Unsubscribe is always possible and works at once.** | Every marketing e-mail has a signed one-click link and `List-Unsubscribe` headers; SMS has the opt-out text; WhatsApp honours a "STOP" reply. An unsubscribe adds the address to the suppression list, which only grows. A suppressed address can never be sent to again until a tenant admin lifts it with a written reason (audited). |
| BR-3 | **No duplicate campaign messages.** | One recipient row per (campaign, person, channel), and one per (campaign, address) even if two records share an address. The sending job is idempotent, so a retry never sends twice. A cross-campaign frequency cap (for example at most 3 marketing messages per person per 7 days, a setting) is applied when the list is frozen and at send time. |
| BR-4 | **No duplicate leads.** | Form and landing-page submissions are matched to existing leads and contacts by normalised e-mail, then phone (E.164), then company + name. A match updates the existing record and adds a touchpoint; it does not create a new lead. An unsure match waits for a person. The existing duplicate detection is reused. |
| BR-5 | **Multi-tenant isolation.** | `tenant_id` on every table, forced row-level security, tenant only from the verified token (or from the published page's slug for public pages). Provider webhooks find the tenant through a narrow database function, like the Razorpay webhook. |
| BR-6 | **Every interaction is tracked.** | An insert-only `marketing_interactions` table records each send, delivery, bounce, click, reply, form submission, unsubscribe and complaint, with its source event id stored once. |
| BR-7 | **Audit history.** | `record_audit()` for: campaign created, changed, submitted, approved, rejected, scheduled, paused, cancelled; consent changed; suppression added or lifted; channel connected; scoring changed; page published; lead handed over. Audit rows hold ids and codes, never message bodies or personal data. |
| BR-8 | **No sending without permission.** | Sending needs (a) an approved campaign, approved by a different person, (b) a connected and switched-on channel, (c) per-person consent, and (d) a sending window inside quiet hours and caps. Missing any of these means nothing is sent. |
| BR-9 | **Retry and failure handling.** | Temporary provider errors (timeouts, 429, 5xx) are retried with backoff up to N times. Permanent errors (invalid address, hard bounce, template rejected) are marked failed at once, never retried, and hard bounces are suppressed. Dead jobs appear on the campaign page with a "retry failed" action. A provider outage pauses the campaign by itself. |

Other rules:
- BR-10: money (costs, revenue, ROI) uses `Decimal` / `NUMERIC`, never `float`.
- BR-11: the sender identity (from address, SMS sender ID, WhatsApp number) is set by a tenant
  admin per channel, never typed per campaign.
- BR-12: quiet hours. No marketing is sent outside the allowed window (default 10:00-20:00 India
  time, a setting); the exact legal window for SMS is confirmed in the ADR.
- BR-13: every marketing e-mail carries the company's name and postal address from Branding.

---

## 5. Releases

| Release | Modules | Notes |
|---|---|---|
| **R1: e-mail campaigns** | 1 Dashboard (basic), 2 Campaigns, 3 Channels (e-mail only), 4 Segmentation, 5 Audiences, 6 E-mail, 11 Templates (e-mail), 13 Lead scoring (engagement points + MQL handoff), 15 Analytics (campaign report) | Matches roadmap MK0-MK8 |
| **R2: inbound and measurement** | 9 Landing pages, 10 Web forms, 14 Attribution (with costs and ROI), 1 and 15 in full | Needs public pages on a CRM domain |
| **R3: more channels and automation** | 7 SMS, 8 WhatsApp, 12 Automation (journeys) | SMS needs DLT registration with TRAI; WhatsApp needs a Meta Business account and approved templates (owner's accounts) |

---

## 6. Modules

Every module below follows the project's architecture rules:
- It lives in `backend/app/modules/<module>/` and talks to other modules only through their `api.py`.
- Tables have forced row-level security.
- The router commits once.
- Errors are `DomainError` subclasses.
- Every module has tests for the happy path, validation, tenant isolation, role denial, record-level
  denial and ID tampering. These six are not repeated under each module; only the
  marketing-specific scenarios are listed.

Backend module names: `marketing` (campaigns, audiences, interactions, dashboard), `channels`,
`marketing_templates`, `landing_pages`, `web_forms`, `attribution`. Segments reuse `saved_filters`,
automation extends `workflows`, and scoring extends `leads`.

### 6.1 Marketing Dashboard

- **Business purpose:** one page that shows the marketing manager what is running, what is
  working and which leads need sales attention today.
- **Example:** on Monday, Priya (marketing manager) opens the dashboard and sees:
  - "Compressor Expo follow-up" is 62 % sent.
  - The bounce rate is 1.2 %.
  - 14 new MQLs since Friday, 3 of them not yet accepted by sales after 24 hours.
  - The CNC webinar campaign has an ROI of 4.1× this quarter.
- **Roles:**
  - Marketing manager: everything.
  - Marketing executive: everything except costs and ROI.
  - Sales manager: the "MQLs waiting" tile for their team.
- **Screens:**
  - `/marketing` with tiles: running campaigns, sent / delivered / bounced today, new leads by
    channel, MQLs waiting for sales, top campaigns by revenue, consent health (granted vs withdrawn
    this month).
  - A period filter.
  - Each tile links to its list.
- **Database objects:** no own tables. Reads `marketing_daily_stats` (rolled-up figures per tenant,
  day, campaign and channel), `campaigns`, `marketing_handoffs` and `attribution_results`.
- **Backend services:** `marketing.dashboard.summary(principal, period)`, built from each module's
  `metrics.py` under that module's own policy (the same pattern as `dashboard`).
- **API:** `GET /api/v1/marketing/dashboard?period=`
- **Background workers:** `marketing.stats_rollup` runs every 15 minutes. It rolls interactions
  into `marketing_daily_stats` and is safe to run twice.
- **Event triggers:** none emitted; it reads only.
- **Security:**
  - Figures are aggregates only.
  - Costs and ROI are hidden from roles without `marketing_report:read` with costs.
  - A sales manager sees only leads they may read.
- **Testing:**
  - The tiles equal counts computed directly from the interactions.
  - An executive gets no cost fields.
  - Another tenant's campaigns never appear.
  - Running the rollup twice changes nothing.

### 6.2 Campaign Management

- **Business purpose:**
  - Plan, approve, schedule and control a campaign from draft to finished.
  - One campaign = one objective, one channel, one audience and one content version.
  - A **programme** (for example "Q1 Packaging Line launch") groups several campaigns.
- **Example:** Ravi (executive) creates "Packaging Line PL-400 launch - e-mail 1":
  - Objective: lead generation. Channel: e-mail. Segment: "Food & beverage plants, Telangana and AP".
  - Template "PL-400 launch v2", scheduled for Tuesday 11:00 IST, with a planned cost of ₹25,000.
  - He sends a test to himself, then submits it for approval.
  - Priya approves. The worker sends it on Tuesday in batches.
- **Roles:**
  - Executive: create, edit drafts, test-send, submit.
  - Manager: approve, reject, pause, resume, cancel.
  - Sales: read-only results.
- **Screens:**
  - Campaign list: filters by status, channel, owner and programme.
  - Creation wizard: (1) details and objective, (2) audience, (3) channel and sender, (4) content
    with preview per recipient, (5) schedule, (6) check and submit.
  - Campaign page: status, progress bar, counts, recipients table with status per person, pause /
    resume / cancel, "retry failed", results, cost entries, audit history.
  - Approval card in `/approvals`.
- **Database objects:**
  - `marketing_programmes`: id, tenant_id, name, goal, start/end dates, owner_id.
  - `campaigns`: id, tenant_id, programme_id, name, objective (`awareness` / `lead_generation` /
    `nurture` / `event` / `reactivation`), channel_id, segment_id, template_version_id, status,
    scheduled_at, timezone, utm_campaign (unique per tenant), planned_cost (NUMERIC), currency,
    owner_id, submitted_by, approved_by, approved_at, version, created_at, updated_at.
  - `campaign_status_history`: insert-only; from, to, by, at, reason.
- **Statuses and allowed moves:**
  - draft → pending_approval → (approved → scheduled) | rejected → draft
  - scheduled → sending → completed
  - sending ↔ paused
  - scheduled / sending / paused → cancelled
  - Any edit to an approved or scheduled campaign sends it back to draft and needs a new approval.
- **Backend services:** `create`, `update` (draft only, version check), `test_send` (to the
  sender only, marked as a test, never counted), `submit` (creates the approval proposal
  `campaign.send`), `approve` / `reject` (through the approvals module, approver ≠ submitter),
  `schedule`, `pause`, `resume`, `cancel`, `retry_failed`, `clone`.
- **API:** see section 11, `/api/v1/marketing/campaigns...`
- **Background workers:**
  - `marketing.campaign_start`, at `scheduled_at`: freezes the audience, then queues batches.
  - `marketing.campaign_complete`: when no recipient is left queued.
- **Event triggers:** `campaign.submitted`, `campaign.approved`, `campaign.rejected`,
  `campaign.scheduled`, `campaign.started`, `campaign.paused`, `campaign.resumed`,
  `campaign.cancelled`, `campaign.completed`. All of them are published in the same transaction
  and lead to notifications (to the submitter and to managers).
- **Security:**
  - No self-approval, enforced by the approvals module and a database check.
  - Status moves only through services, never set by the client.
  - Server-controlled fields (`status`, `approved_by`, counts) are not in input schemas.
  - The Sentinel screens the subject and body when the campaign is submitted.
- **Testing:**
  - Every allowed and forbidden status move.
  - An edit after approval goes back to draft.
  - A self-approval is refused.
  - A test send reaches only the sender.
  - Pause stops new batches within one batch.
  - Cancel leaves sent messages as they are.
  - A clone copies no recipients.
  - A stale version is refused with 409.

### 6.3 Marketing Channel Management

- **Business purpose:** connect and control the ways the company can send (e-mail provider, SMS
  gateway, WhatsApp Business number), with limits and an off switch, so that no campaign can send
  through a channel that is not ready.
- **Example:**
  - The tenant admin connects Brevo for e-mail (sender `marketing@machinery-co.in`, domain
    authenticated) and sets a 5,000-per-day cap.
  - Later they connect an SMS gateway with the DLT entity ID and sender ID `MCHNRY`.
  - When the bounce rate goes above 5 %, the channel pauses itself and alerts Priya.
- **Roles:**
  - Tenant admin: connect, disconnect, credentials.
  - Marketing manager: caps, quiet hours, switch on/off.
  - Others: read status.
- **Screens:**
  - Channels page: one card per channel with state, provider, sender identity, today's usage
    against the caps, last error and a "send test" button.
  - Connect dialog: credentials are typed once and never shown again.
- **Database objects:**
  - `marketing_channels`: id, tenant_id, kind (`email` / `sms` / `whatsapp`), provider,
    connection_id (refers to the integrations `connections` table, which stores credentials
    encrypted, roadmap IN1), sender_identity, status (`not_connected` / `ready` / `paused` /
    `disabled`), hourly_cap, daily_cap, quiet_start, quiet_end, auto_pause_bounce_pct,
    dlt_entity_id (SMS), version.
  - `channel_usage_daily`: tenant_id, channel_id, day, sent.
- **Backend services:**
  - `connect`, `verify` (a test call), `set_limits`, `switch`.
  - `capacity_left(channel, now)`, used by the sending worker.
  - `auto_pause_if_unhealthy`.
- **API:** `GET/POST /marketing/channels`, `GET/PATCH /marketing/channels/{id}`,
  `POST /marketing/channels/{id}/verify`, `POST /marketing/channels/{id}/test-send`.
- **Background workers:** `marketing.channel_health` every 10 minutes (bounce and complaint
  rates; it pauses the channel and notifies).
- **Event triggers:** `channel.connected`, `channel.paused`, `channel.disabled`.
- **Security:**
  - Credentials are encrypted at rest with `CRM_INTEGRATIONS_KEY` and never returned, logged or
    audited.
  - Each channel is also an agent-registry entry (off by default), so the platform kill switch
    stops all marketing sending.
  - Provider hosts are fixed per provider (no address from the client).
- **Testing:**
  - A disconnected or paused channel sends nothing.
  - Caps are respected across parallel workers.
  - No credential appears in the API response, the logs or the database.
  - Auto-pause happens at the threshold.
  - The platform switch stops sending mid-campaign.

### 6.4 Customer Segmentation

- **Business purpose:** describe groups of buyers by firmographic and behaviour data, so that the
  right machine is offered to the right plant.
- **Example:** segment "Pharma plants, 50+ employees, interested in compressors, not contacted in
  90 days" = accounts with industry `pharmaceuticals` and size ≥ `51-200`, whose contacts clicked a
  compressor campaign or downloaded the compressor brochure, with no campaign message in 90 days.
- **Roles:**
  - Marketing manager and executive: create and edit.
  - A shared segment is visible to the organisation's marketing users.
  - Sales manager: read-only.
- **Screens:**
  - Segment builder: field, operator and value rows with AND/OR groups, over leads, contacts and
    accounts. Fields: industry, company size, region/state, city, lead source, lead status, score,
    product interest, last purchase date, customer value, consent per channel, engagement (clicked
    campaign X, submitted form Y, attended event Z).
  - A live count.
  - Segment list with owner, shared flag and last used.
- **Database objects:**
  - `saved_filters`: reused, extended to entity types `lead` and `contact`, and with marketing
    fields.
  - `segment_definitions`: a validated JSON condition tree, version, for the engagement
    conditions that `saved_filters` cannot express.
  - Product interest: `lead_interests` / `contact_interests` (subject, product_category, source,
    at).
- **Backend services:**
  - `segments.compile(definition) -> SQL where-clause`. It uses a fixed whitelist of fields and
    operators, never raw SQL.
  - `segments.count(principal, segment)`.
  - `segments.members(principal, segment, page)`.
- **API:** `GET/POST /marketing/segments`, `GET/PUT/DELETE /marketing/segments/{id}`,
  `POST /marketing/segments/preview` (a count plus a sample of 20, before saving).
- **Background workers:** none. Segments are evaluated live; the audience is frozen in 6.5.
- **Event triggers:** `segment.created`, `segment.changed` (audit only).
- **Security:**
  - Fields come from a whitelist.
  - Values are passed as bound parameters.
  - Members are filtered in SQL by the reader's record-level rules.
  - Personal fields shown in the sample follow the reader's permissions.
- **Testing:**
  - Every operator on every field type.
  - An unknown field or operator → 422.
  - SQL-injection strings stay as data.
  - A segment never returns records the user cannot read.
  - Count and member list agree.
  - A deep AND/OR nesting above the limit → 422.

### 6.5 Campaign Audience Management

- **Business purpose:** turn a segment into the exact list of people who will receive a campaign,
  explain who is left out and why, and freeze it so that the approved list is the sent list.
- **Example:** the segment returns 2,140 contacts. The preview shows:
  - 1,612 will receive it.
  - 311 have no consent, 97 are suppressed, 64 have no e-mail address.
  - 41 share an address with someone else on the list, so they receive one message.
  - 15 hit the frequency cap.

  Priya approves; at 11:00 Tuesday the list is frozen at 1,612.
- **Roles:**
  - Executive: preview and add manual exclusions.
  - Manager: approves the frozen list together with the campaign.
- **Screens:**
  - Audience step of the wizard: counts per exclusion reason (each one opens a list), manual
    include of single records (only if consented) and exclude by upload of addresses (matched by
    hash, never stored as a new list).
  - Campaign page tab "Recipients".
- **Database objects:**
  - `campaign_audiences`: campaign_id, frozen_at, segment_version, counts by reason (JSON of
    integers).
  - `campaign_recipients`: id, tenant_id, campaign_id, subject_type (`lead` / `contact`),
    subject_id, address_hash, status (`queued` / `sending` / `sent` / `delivered` / `bounced` /
    `failed` / `skipped_consent` / `skipped_suppressed` / `skipped_cap` / `cancelled`),
    skip_reason, attempts, provider_message_id, sent_at, last_event_at.

    Unique (campaign_id, subject_type, subject_id) **and** unique (campaign_id, address_hash).
  - `campaign_exclusions`: campaign_id, subject or address_hash, reason, by.
- **Backend services:** `preview(principal, campaign)`, `freeze(campaign)` (in one transaction
  when sending starts), `exclude`, `include`.
- **API:** `GET /marketing/campaigns/{id}/audience/preview`,
  `GET /marketing/campaigns/{id}/recipients?status=`,
  `POST /marketing/campaigns/{id}/exclusions`, `POST /marketing/campaigns/{id}/inclusions`.
- **Background workers:** `marketing.audience_freeze`, part of the campaign start.
- **Event triggers:** `campaign.audience_frozen`.
- **Security:**
  - The address is never stored in recipients, only a keyed hash.
  - The real address is read from the lead or contact at send time.
  - Manual inclusion goes through the same consent and suppression checks.
  - The person freezing must be able to read every record (filtered in SQL).
- **Testing:**
  - Preview counts equal frozen counts when nothing changed.
  - A consent withdrawal between preview and freeze excludes the person.
  - Two records with one address → one message.
  - A forged subject id in an inclusion → 404.
  - The frequency cap across two campaigns.
  - Freezing twice does not duplicate rows.

### 6.6 Email Marketing

- **Business purpose:** send campaign e-mails reliably, legally and with good deliverability, and
  record what happened to each message.
- **Example:**
  - The PL-400 campaign sends 1,612 e-mails in batches of 200 per minute within the daily cap.
  - 19 hard-bounce and are suppressed automatically.
  - 2 people click "unsubscribe" and are suppressed at once, and a third campaign next week leaves
    them out.
  - 143 click "Book a demo", which opens the landing page with UTM tags.
- **Roles:** sending is done by the worker. Users only control the campaign (6.2).
- **Screens:**
  - Content step with subject, preheader, body from a template and a preview per recipient.
  - Spam-check hints: missing unsubscribe, too many links, all caps.
  - Delivery tab on the campaign page.
- **Database objects:**
  - `campaign_recipients` (6.5).
  - `marketing_interactions` (insert-only): id, tenant_id, campaign_id, recipient_id,
    subject_type, subject_id, channel, kind (`sent` / `delivered` / `soft_bounce` / `hard_bounce`
    / `clicked` / `replied` / `unsubscribed` / `complained` / `form_submitted` / `failed`),
    occurred_at, provider_event_id (unique per tenant and provider), link_id, detail_code.
  - `tracked_links`: id, campaign_id, token (random), target_url (must be on an allowed list of the
    tenant's own domains and landing pages), utm fields.
  - `provider_webhook_events`: insert-only raw-event register, like `payment_events`.
- **Backend services:**
  - `render(template_version, recipient)`: the existing placeholder engine, with no re-expansion.
  - `send_batch(campaign, batch)`.
  - `record_provider_event`.
  - `click_redirect(token)`.
  - `build_unsubscribe_link(recipient)`: signed and expiring only after 1 year.
- **API:**
  - `GET /r/{token}`: public click redirect. 302 to an allowed address only; it records `clicked`.
  - `POST /api/v1/integrations/email/{provider}/webhook`: signed.
- **Background workers:**
  - `marketing.send_batch`. It takes up to N queued recipients with `FOR UPDATE SKIP LOCKED`, then
    for each one:
    1. Re-checks consent, suppression, cap and quiet hours.
    2. Renders and sends with the recipient id as the provider idempotency key.
    3. Marks `sent`, or retries with backoff.
    4. After the last batch, queues `campaign_complete`.
  - `marketing.provider_event`: applies stored webhook events.
- **Event triggers:** `message.sent`, `message.delivered`, `message.bounced`, `message.clicked`,
  `recipient.unsubscribed`, `recipient.complained`.
- **Security and compliance:**
  - `List-Unsubscribe` and `List-Unsubscribe-Post` headers.
  - Footer with the company's name and address.
  - SPF/DKIM/DMARC on the sending domain.
  - No tracking pixel.
  - Click redirects only go to allowed hosts (no open redirect).
  - Webhooks are verified over the raw bytes, with a size cap, stored once.
  - Bodies and addresses are never logged.
- **Testing:**
  - A 1,000-person campaign into Mailpit: each person exactly once, even when a worker is killed
    mid-batch and restarted.
  - An unsubscribe during sending stops that person.
  - A hard bounce → suppressed.
  - A forged webhook → refused, nothing stored.
  - A repeated webhook → stored once.
  - A click redirect to a host not on the allowed list → 404.
  - Quiet hours hold the batch.
  - Provider 429 → retried later; provider 400 for one address → that one failed, the rest go on.

### 6.7 SMS Marketing (Release 3)

- **Business purpose:** short reminders and offers for buyers who prefer the phone, such as
  service-due reminders and trade-fair invitations.
- **Example:** "Visit us at IMTEX Hall 3, Stall B12, 23-27 Jan. Book a slot: <short link>
  -MCHNRY. Reply STOP to opt out." It goes to 800 maintenance managers who gave SMS consent.
- **Roles:** the same as e-mail. The tenant admin registers DLT details.
- **Screens:**
  - SMS content step with a character and segment counter, the DLT template picker (only
    registered templates), variables and a preview.
  - Delivery tab.
- **Database objects:**
  - `marketing_template_versions` with `channel = sms`: body, dlt_template_id, variables.
  - Recipients and interactions are shared with e-mail, keyed by channel.
  - The phone is stored on the lead or contact in E.164 format; only its hash is kept in recipients.
- **Backend services:** `sms.send_batch` through a provider adapter (interface: send, status,
  verify_webhook); `sms.handle_inbound` for STOP and other keywords.
- **API:** `POST /api/v1/integrations/sms/{provider}/webhook` (delivery reports and inbound
  replies).
- **Background workers:** `marketing.send_batch` (channel `sms`), `marketing.provider_event`.
- **Event triggers:** the same message events; `recipient.unsubscribed` on a STOP reply.
- **Security and compliance:**
  - India DLT: the entity, header and template must be registered, and the body must match the
    registered template; this is checked before sending.
  - Promotional time window per TRAI (confirmed in the ADR).
  - National customer preference (DND) handling is done by the provider; we record its refusal
    code.
  - Short links point only to the CRM's own redirect.
- **Testing:**
  - A body that does not match the DLT template → refused before sending.
  - A STOP reply → suppressed for SMS only (e-mail stays as it was).
  - A delivery report for an unknown message → counted, not stored.
  - Unicode (Hindi/Telugu) segment counting.

### 6.8 WhatsApp Marketing (Release 3)

- **Business purpose:** rich messages (product image, brochure PDF, "Book demo" button) on the
  channel most Indian buyers read first, only to people who opted in on WhatsApp.
- **Example:** an approved Meta template "new_machine_launch" with a header image of the PL-400,
  the variables {{1}} = first name and {{2}} = city, and a quick-reply button "Send me the
  brochure". A reply opens a 24-hour service window in which a sales agent can answer by hand.
- **Roles:**
  - The executive builds the campaign.
  - The tenant admin connects the WhatsApp Business account.
  - Sales agents answer replies in the conversation view.
- **Screens:**
  - Template list synced from Meta, with approval status (only `APPROVED` can be chosen).
  - Variable mapping.
  - Preview in a phone frame.
  - Reply inbox per campaign: replies become interactions, and "interested" replies create or
    update a lead.
- **Database objects:**
  - `marketing_template_versions` with `channel = whatsapp`: provider_template_name, language,
    category, provider_status, variable_map.
  - `whatsapp_conversations`: tenant, subject, window_expires_at.
  - Interactions as above, plus `replied` and `button_clicked`.
- **Backend services:** `whatsapp.sync_templates`, `whatsapp.send_batch`, `whatsapp.handle_inbound`
  (keyword STOP, button payloads, free text → screened, stored as an interaction and shown to
  sales as plain text).
- **API:** `POST /api/v1/integrations/whatsapp/webhook` (signature checked),
  `GET /marketing/whatsapp/templates`, `POST /marketing/whatsapp/templates/sync`.
- **Background workers:** `marketing.send_batch` (channel `whatsapp`),
  `marketing.whatsapp_template_sync` every hour, `marketing.provider_event`.
- **Event triggers:** the message events, `whatsapp.reply_received`, `lead.interest_expressed`.
- **Security and compliance:**
  - Only to numbers with WhatsApp opt-in.
  - Only approved templates outside the 24-hour window.
  - Inbound text is untrusted: screened, never followed as instructions, shown as plain text.
  - Media comes only from the tenant's own document store through signed links.
  - The webhook verify token and app secret are kept encrypted.
- **Testing:**
  - A non-approved template cannot be chosen.
  - Sending without opt-in → skipped.
  - A STOP reply → suppressed for WhatsApp.
  - A reply with a prompt-injection text stays data.
  - A forged webhook is refused.
  - The free-text answer button is blocked after the window closes.

### 6.9 Landing Page Management (Release 2)

- **Business purpose:** campaign-specific pages ("PL-400 packaging line: book a live demo") that
  turn clicks into leads, without a developer and without a separate website tool.
- **Example:** Ravi builds `/p/machinery-co/pl-400-demo`:
  - Hero image, three benefit blocks, a spec table, the brochure download (gated by the demo form)
    and a testimonial.
  - He previews it on a phone and a desktop.
  - Priya publishes it, and the campaign's button links there with UTM tags.
- **Roles:** the executive edits drafts; the manager publishes and unpublishes.
- **Screens:**
  - Page list.
  - Block editor (fixed block types: hero, text, image, benefits, spec table, form, brochure
    download, testimonial, call-to-action, footer).
  - Version history.
  - Preview.
  - Publish dialog.
  - Page analytics (visits, form conversion rate).
- **Database objects:**
  - `landing_pages`: id, tenant_id, slug (unique per tenant), title, status (`draft` /
    `published` / `unpublished`), current_version_id, campaign_id (optional).
  - `landing_page_versions`: insert-only; blocks as validated JSON (no raw HTML or scripts),
    seo_title, seo_description, created_by.
  - `page_visits_daily`: page_id, day, visits, unique_visitors_hash_count, form_starts,
    form_submits.
- **Backend services:** `create`, `save_version` (validates every block against its schema;
  texts are cleaned with `screen()`; images come from the tenant's documents), `publish`,
  `unpublish`, `render_public(slug)`.
- **API:** `GET/POST /marketing/landing-pages`, `GET/PUT /marketing/landing-pages/{id}`,
  `POST /marketing/landing-pages/{id}/publish` / `unpublish`,
  `GET /marketing/landing-pages/{id}/versions`; public `GET /p/{tenant_slug}/{page_slug}` (served
  by the Next.js app, data from `GET /api/v1/public/pages/{tenant_slug}/{page_slug}`).
- **Background workers:** `marketing.page_stats_rollup`.
- **Event triggers:** `landing_page.published`, `landing_page.unpublished`.
- **Security:**
  - No custom HTML, CSS or JavaScript: block types only, rendered by our components, so stored XSS
    is impossible by design.
  - A strict CSP on public pages.
  - Tenant from the slug, read through a narrow database function.
  - Unpublished pages → 404.
  - No cookies except the consent-free visit counter (hashed, no personal data).
  - Rate limits per IP.
- **Testing:**
  - A block with `<script>` text renders as text.
  - An unknown block type → 422.
  - An image from another tenant → refused.
  - An unpublished page → 404.
  - Another tenant's slug never shows this tenant's page.
  - Publishing needs the manager.
  - A new version does not change the published page until it is published.

### 6.10 Web Form Management (Release 2)

- **Business purpose:** capture enquiries from landing pages and the company website (embed),
  with consent, without duplicates and with the campaign that brought the person.
- **Example:** the "Book a PL-400 demo" form asks for name, company, work e-mail, phone, plant
  location and expected purchase timeline. It has two consent tick boxes, both unticked: "E-mail me
  about products" and "WhatsApp me". A visitor from the campaign link submits it:
  - Their e-mail matches an existing contact, so no new lead is created.
  - A touchpoint is added, consent for e-mail becomes `granted` with the form as evidence, and
    their score goes up 25.
  - A double opt-in e-mail confirms the WhatsApp consent.
- **Roles:**
  - Executive: build forms.
  - Manager: publish.
  - Visitors: submit.
- **Screens:**
  - Form builder: fixed field types (text, e-mail, phone, number, select, multi-select, country/
    state, consent checkbox, hidden UTM fields), required flags, validation, the thank-you message
    or redirect to an allowed page, and the owner rule for new leads.
  - An embed snippet (an iframe from the CRM domain, no third-party script).
  - Submissions list with the match outcome.
- **Database objects:**
  - `web_forms`: id, tenant_id, name, status, fields (validated JSON), consent_texts (versioned),
    lead_owner_rule, double_opt_in (bool), version.
  - `form_submissions`: insert-only; form_id, version, submitted_at, cleaned values (encrypted
    personal fields), consent_given (per channel, with the text version), utm_* fields,
    referrer_host, ip_hash, outcome (`new_lead` / `matched_lead` / `matched_contact` /
    `needs_review` / `rejected_spam`), lead_id or contact_id.
  - `consent_confirmations`: token_hash, subject, channel, expires_at, confirmed_at.
- **Backend services:**
  - `submit_public(form, payload, ip)`. Its steps:
    1. Honeypot and rate limit.
    2. Schema validation.
    3. Cleaning with `screen()`.
    4. Normalise e-mail and phone.
    5. **De-duplicate** (BR-4).
    6. Create or update the lead.
    7. Write consent events.
    8. Add a touchpoint.
    9. Queue double opt-in.
  - `confirm_consent(token)`.
- **API:** `GET/POST /marketing/forms`, `GET/PUT /marketing/forms/{id}`,
  `GET /marketing/forms/{id}/submissions`; public `POST /api/v1/public/forms/{tenant_slug}/{form_id}`
  and `GET /api/v1/public/consent/confirm/{token}`.
- **Background workers:** `marketing.form_submission_process` (matching that needs more time),
  `marketing.double_opt_in_email`.
- **Event triggers:** `form.submitted`, `lead.created_from_marketing`, `consent.granted`,
  `lead.duplicate_suspected` (to the review queue).
- **Security:**
  - Only the fields the form defines are accepted; unknown fields → 422.
  - Consent boxes are never pre-ticked (checked by the server: a consent value without the box
    shown is refused).
  - Honeypot field.
  - Per-IP and per-form limits.
  - A CAPTCHA alternative is out of scope; rate limits and honeypot first.
  - Personal data is encrypted in submissions and kept for N days (a setting).
  - The redirect target is only an allowed page.
- **Testing:**
  - The same e-mail submitted twice → one lead.
  - The e-mail in a different case or with spaces → matched.
  - A phone in different formats → matched.
  - The honeypot is filled → `rejected_spam`, no lead.
  - An unknown field → 422.
  - Consent claimed for a channel the form does not offer → refused.
  - Double opt-in: unconfirmed → consent stays `unknown`; an expired token → nothing changes.
  - Another tenant's form id with this tenant's slug → 404.

### 6.11 Marketing Templates

- **Business purpose:** reusable, approved content blocks per channel, with a consistent brand,
  so that executives do not write every message from scratch and legal text is never forgotten.
- **Example:** templates "Product launch (e-mail)", "Trade-fair invitation (SMS, DLT
  1107…)", "Service reminder (WhatsApp, approved)", each with placeholders
  `{{contact.first_name}}`, `{{account.name}}`, `{{campaign.cta_link}}` and a fixed footer.
- **Roles:** executive and manager write; the manager marks a template "approved for use".
- **Screens:** template library (filter by channel and status), editor with placeholder picker,
  preview with a sample record, versions, "used in N campaigns".
- **Database objects:**
  - `marketing_templates`: id, tenant_id, channel, name, status (`draft` / `approved` / `retired`).
  - `marketing_template_versions`: insert-only; subject, preheader, body, channel-specific fields
    (DLT id, WhatsApp name and language), placeholders used, created_by.

  The e-mail body format reuses the Communication Center's safe placeholder engine.
- **Backend services:** `create`, `new_version`, `approve`, `retire`, `preview(version, sample)`
  (unknown placeholder → 422), `lint` (unsubscribe present, footer present, links on allowed
  hosts, length limits per channel).
- **API:** `GET/POST /marketing/templates`, `GET /marketing/templates/{id}`,
  `POST /marketing/templates/{id}/versions`, `POST /marketing/templates/{id}/approve`,
  `POST /marketing/templates/{id}/retire`, `POST /marketing/templates/{id}/preview`,
  `GET /marketing/templates/placeholders`.
- **Background workers:** none (WhatsApp sync is in 6.8).
- **Event triggers:** `marketing_template.approved` (audit).
- **Security:**
  - Fixed placeholders only, no template logic, no re-expansion of values.
  - HTML e-mail is built from blocks or sanitised to an allowed tag list.
  - Links are checked against allowed hosts.
  - The Sentinel screens the text on approval.
  - A campaign always points to a version, so later edits never change an approved campaign.
- **Testing:**
  - An unknown placeholder → 422.
  - A placeholder value containing `{{...}}` is not expanded.
  - Lint refuses an e-mail without an unsubscribe.
  - An approved campaign keeps its old version after the template changes.
  - A retired template cannot be chosen.

### 6.12 Marketing Automation (Release 3)

- **Business purpose:** nurture long B2B sales cycles automatically, with step-by-step journeys
  that react to what each buyer does.
- **Example:** journey "Demo form → nurture":
  1. Day 0: a thank-you e-mail with the brochure.
  2. Day 3: if the person did not book a slot, a case-study e-mail.
  3. Day 7: if their score is ≥ 60, hand them to sales; otherwise a WhatsApp invite to the
     webinar (only if opted in).
  4. They leave the journey when they become an opportunity or unsubscribe.
- **Roles:** the executive drafts; the manager activates (activation is approved like a campaign).
- **Screens:**
  - Journey canvas with fixed node types: trigger, wait, condition, send e-mail/SMS/WhatsApp,
    update field, add score, create task, hand over to sales, exit.
  - Enrolment list.
  - Per-step statistics.
  - Pause and stop.
- **Database objects:** these extend the `workflows` module (ADR 0006) and add:
  - `journeys`: tenant, name, status, version.
  - `journey_versions`: insert-only node graph, validated.
  - `journey_enrollments`: journey, subject, current_node, status, entered_at, exited_at,
    exit_reason. Unique (journey, subject) while active.
  - `journey_step_runs`: insert-only; enrollment, node, ran_at, outcome.
- **Backend services:** `enroll` (on a trigger event, re-entry rules), `advance` (evaluate the
  node, apply the action through the owning module's `api.py`), `exit`. Sends go through the same
  campaign sending rules (consent, suppression, caps, quiet hours).
- **API:** `GET/POST /marketing/journeys`, `GET/PUT /marketing/journeys/{id}`,
  `POST /marketing/journeys/{id}/submit` / `activate` / `pause` / `stop`,
  `GET /marketing/journeys/{id}/enrollments`.
- **Background workers:** `marketing.journey_tick` every minute (due waits); event subscribers
  for triggers (safe to run twice).
- **Event triggers consumed:** `form.submitted`, `message.clicked`, `lead.score_changed`,
  `recipient.unsubscribed` (forces an exit), `opportunity.created` (exit). Emitted:
  `journey.enrolled`, `journey.exited`.
- **Security:**
  - Loop depth and hourly limits (existing workflow limits).
  - A person is never in the same journey twice at once.
  - An unsubscribe exits all journeys at once.
  - Actions run as the per-tenant Automation identity with only the permissions it needs.
- **Testing:**
  - The same trigger event delivered twice → one enrolment.
  - Wait and condition branching with a frozen clock.
  - An unsubscribe mid-journey → exit, no further sends.
  - A graph with a cycle → refused.
  - Pausing keeps people in place; resuming continues.

### 6.13 Lead Scoring

- **Business purpose:** rank leads by **fit** (who they are) and **engagement** (what they did),
  so that sales gets the ready ones first and marketing keeps nurturing the rest.
- **Example:**
  - Fit: industry in the target list +15, company size 200+ +10, job title "plant head" +10,
    state in the sales territory +5.
  - Engagement: clicked a launch e-mail +5 (at most 15), submitted the demo form +25, downloaded
    the spec sheet +10, attended a webinar +15, no activity for 30 days −10.
  - At 60 the lead becomes an **MQL** and is offered to sales.
- **Roles:**
  - Marketing manager: sets the rules.
  - Everyone who can read the lead: sees the score and its reasons.
  - Sales: accepts or rejects an MQL with a reason.
- **Screens:**
  - Scoring rules page: fit rules and engagement rules with points and caps, the MQL threshold,
    a decay rule, a simulation on the last 90 days ("how many MQLs this would have given").
  - The lead page shows the score with each reason and its date.
  - **MQL queue** for sales managers: accept (assign to an agent) or reject (reason: not a fit,
    already a customer, no budget, …; this goes back to nurture).
- **Database objects:**
  - Extends `leads/scoring.py`.
  - `scoring_models`: tenant, version, rules JSON, threshold, active (one active per tenant).
  - `lead_score_events`: insert-only; lead, rule, points, source interaction, at.
  - Leads gain `marketing_stage` (`subscriber` / `lead` / `mql` / `sql` / `opportunity` /
    `customer` / `recycled`), `mql_at` and `score_engagement`.
  - `marketing_handoffs`: lead, score at handoff, offered_at, decided_by, decision (`accepted` /
    `rejected`), reason, decided_at, sla_due_at.
- **Backend services:** `apply_interaction(interaction)` (adds engagement points), `recompute(lead)`,
  `simulate(rules)`, `handoff(lead)`, `accept`/`reject`. Scoring stays explainable and has the same
  value in SQL and in Python (an existing test pattern).
- **API:** `GET/PUT /marketing/scoring/model`, `POST /marketing/scoring/simulate`,
  `GET /leads/{id}/score` (exists; it gains engagement reasons), `GET /marketing/handoffs?status=`,
  `POST /marketing/handoffs/{id}/accept`, `POST /marketing/handoffs/{id}/reject`.
- **Background workers:** `marketing.score_on_interaction` (event subscriber),
  `marketing.score_decay` nightly, `marketing.handoff_sla` hourly (reminds the sales manager).
- **Event triggers:** `lead.score_changed`, `lead.mql_reached`, `lead.handed_off`,
  `handoff.accepted`, `handoff.rejected`, `handoff.sla_breached`.
- **Security:**
  - Rules use a whitelist of signals.
  - Points are bounded.
  - A score change never changes the owner by itself; the handoff decision does, and it is audited.
  - The Qualifier AI (existing) may suggest; only people decide.
- **Testing:**
  - The SQL and Python scores agree.
  - A repeated interaction event → points once.
  - Caps are respected.
  - Crossing the threshold → exactly one handoff.
  - A rejected MQL is recycled and can come back only after new engagement.
  - The simulation changes nothing.
  - A sales agent cannot accept a handoff for another team.

### 6.14 Marketing Attribution (Release 2)

- **Business purpose:** answer "which campaigns and channels produced pipeline and revenue?", so
  that budget goes to what works.
- **Example:** the Coimbatore Textiles deal (₹48,00,000, won) had these touchpoints:
  1. The Google ad (UTM, cost imported).
  2. The demo form on the landing page.
  3. The webinar e-mail.
  4. The WhatsApp invite.

  Credit by model:
  - First-touch: 100 % to the Google ad.
  - Last-touch: 100 % to WhatsApp.
  - Linear: 25 % each, so ₹12,00,000 per touch.

  Campaign ROI = (attributed revenue − cost) / cost.
- **Roles:**
  - Marketing manager: everything, incl. costs.
  - Executive and sales managers: revenue without costs.
- **Screens:**
  - Attribution report: model picker (first, last, linear, position-based 40/20/40), period and
    group by campaign / channel / programme / source.
  - The deal page "How this customer found us" (its touchpoint timeline).
  - Cost entry per campaign (manual or CSV import from ad platforms).
- **Database objects:**
  - `touchpoints`: insert-only; tenant, subject (lead/contact/account), campaign_id, channel,
    kind, utm_source / medium / campaign / content / term, occurred_at, interaction_id. Built from
    interactions and from UTM on form submissions and chat.
  - `campaign_costs`: campaign_id, amount (NUMERIC 14,2), currency, incurred_on, description,
    entered_by.
  - `attribution_results`: opportunity_id, model, campaign_id, credit (NUMERIC 7,6),
    attributed_amount (NUMERIC), computed_at. Rebuilt; never typed by hand.
- **Backend services:** `link_touchpoints(lead → contact → account → opportunity)` when a lead
  is converted (the existing conversion), `compute(opportunity, model)` (credits add up to exactly
  1; amounts are rounded with the remainder to the last touch so they sum to the deal amount),
  `roi(campaign, period)`.
- **API:** `GET /marketing/attribution?model=&group_by=&from=&to=`,
  `GET /opportunities/{id}/touchpoints`, `GET/POST /marketing/campaigns/{id}/costs`,
  `POST /marketing/costs/import` (CSV, validated).
- **Background workers:** `marketing.attribution_recalc` on `opportunity.won` / `lost` / amount
  change, plus a nightly rebuild.
- **Event triggers consumed:** `lead.converted`, `opportunity.won`, `opportunity.lost`,
  `opportunity.amount_changed`.
- **Security:**
  - Costs are visible only with cost permission.
  - Revenue only for deals the reader may read (filtered in SQL).
  - CSV import is protected against formula injection, has a size cap and validates the currency.
  - `Decimal` throughout.
- **Testing:**
  - Each model's credits add up to exactly 1, and amounts to the deal amount to the paisa.
  - A deal without touchpoints → "unattributed".
  - The lead's touchpoints survive conversion.
  - ROI with cost 0 → shown as "no cost entered", never a division error.
  - Recalculating twice → the same rows.
  - An executive cannot see costs.

### 6.15 Marketing Analytics

- **Business purpose:** detailed, exportable reports for planning and for reporting to
  management.
- **Example:** the quarterly review shows:
  - The e-mail funnel per campaign: sent → delivered → clicked → form → MQL → SQL → opportunity →
    won.
  - The channel comparison (cost per lead, cost per MQL, revenue per channel).
  - Consent growth.
  - The best day and hour for clicks.
  - Segments that convert best.
- **Roles:** as for attribution. CSV export needs `marketing_report:read` and is audited.
- **Screens:** report pages in the existing Reports module:
  - Campaign performance
  - Channel comparison
  - Funnel
  - Lead source and MQL quality (accepted versus rejected by sales)
  - Consent and unsubscribes
  - Deliverability (bounce and complaint rates per channel)
  - Landing pages and forms

  Each has filters, a chart and a CSV export.
- **Database objects:** `marketing_daily_stats` (aggregates per tenant / day / campaign / channel
  / metric). Reads the other modules through their `metrics.py`.
- **Backend services:** one report function per report in `reports`, built from module `metrics.py`.
- **API:** `GET /api/v1/reports/marketing/{report_key}?...` and `.../export.csv`.
- **Background workers:** `marketing.stats_rollup` (shared with 6.1).
- **Event triggers:** `report.exported` (audit; exists).
- **Security:**
  - Aggregates only, except lists of the reader's own readable records.
  - CSV formula-injection protection (exists).
  - Costs hidden without the cost permission.
- **Testing:**
  - Report totals equal raw interaction counts.
  - Rates with zero denominators.
  - The CSV export is audited and escaped.
  - Tenant isolation of aggregates.
  - The time zone of "day" is IST and the same in every report.

---

## 7. User stories

Format: *As a … I want … so that …*. Priority: **M** = must (R1), **S** = should (R2), **C** =
could (R3).

| ID | Story | Pri | Module |
|---|---|---|---|
| US-01 | As a marketing executive I want to create a campaign with an objective, channel and owner, so that work is planned in one place | M | 6.2 |
| US-02 | As a marketing executive I want to build a segment from industry, size, region and behaviour, so that the right machine reaches the right plant | M | 6.4 |
| US-03 | As a marketing executive I want to see how many people will receive a campaign and why others are left out, so that I can trust the audience | M | 6.5 |
| US-04 | As a marketing executive I want to choose an approved template and preview it for a real recipient, so that I catch mistakes before sending | M | 6.11 |
| US-05 | As a marketing executive I want to send a test to myself, so that I see the real e-mail | M | 6.2 |
| US-06 | As a marketing manager I want to approve or reject a campaign someone else prepared, so that nothing goes out unchecked | M | 6.2 |
| US-07 | As a marketing executive I want to schedule a campaign for a date and time in IST, so that it arrives when buyers read e-mail | M | 6.2 |
| US-08 | As a marketing manager I want to pause, resume or cancel a sending campaign, so that I can stop a mistake | M | 6.2 |
| US-09 | As a marketing manager I want to see delivered, bounced and failed counts per campaign, so that I can judge deliverability | M | 6.6 |
| US-10 | As a recipient I want to unsubscribe with one click and never get marketing again, so that my choice is respected | M | 6.6 |
| US-11 | As a recipient I want to choose which channels I hear on, so that I am contacted the way I like | S | 6.6 |
| US-12 | As a marketing manager I want clicks and replies recorded per person, so that I know who is interested | M | 6.6 |
| US-13 | As a marketing manager I want leads scored by fit and engagement, so that sales gets the ready ones | M | 6.13 |
| US-14 | As a sales manager I want an MQL queue to accept and assign leads or reject them with a reason, so that handover is clear | M | 6.13 |
| US-15 | As a sales agent I want to see which campaigns touched my lead, so that my first call is relevant | M | 6.13 |
| US-16 | As a marketing manager I want campaign results in Reports with CSV export, so that I can report to management | M | 6.15 |
| US-17 | As a tenant admin I want to connect the e-mail provider with caps and quiet hours, so that sending is safe | M | 6.3 |
| US-18 | As a marketing executive I want to build a landing page from blocks without code, so that campaigns have a place to convert | S | 6.9 |
| US-19 | As a visitor I want to request a demo through a short form, so that a salesperson contacts me | S | 6.10 |
| US-20 | As a marketing manager I want a repeated form submission to update the existing lead, so that sales never sees duplicates | S | 6.10 |
| US-21 | As a marketing manager I want to enter campaign costs, so that ROI is calculated | S | 6.14 |
| US-22 | As a marketing manager I want revenue attributed to campaigns by a chosen model, so that I can compare channels | S | 6.14 |
| US-23 | As a marketing executive I want to send DLT-approved SMS, so that I reach buyers who do not read e-mail | C | 6.7 |
| US-24 | As a marketing executive I want to send approved WhatsApp templates with a brochure, so that buyers can reply with one tap | C | 6.8 |
| US-25 | As a marketing manager I want nurture journeys with waits and conditions, so that long sales cycles are followed up automatically | C | 6.12 |
| US-26 | As a tenant admin I want to lift a suppression only with a reason, so that mistakes can be corrected and are traceable | M | 6.6 |
| US-27 | As an auditor I want a history of every campaign change, approval and consent change, so that we can prove compliance | M | all |
| US-28 | As a marketing manager I want the dashboard to show what needs attention today, so that I start the day in one place | M | 6.1 |

---

## 8. Functional requirements

| ID | Requirement | Story |
|---|---|---|
| FR-01 | The system shall store campaigns with name, programme, objective, channel, segment, template version, schedule, planned cost, owner and status. | US-01 |
| FR-02 | The system shall allow status changes only along the allowed moves in 6.2, and record each in an insert-only history. | US-01, US-08 |
| FR-03 | Any change to an approved or scheduled campaign shall return it to draft. | US-06 |
| FR-04 | A campaign shall be sent only after approval by a user with `campaign:approve` who is not the submitter. | US-06 |
| FR-05 | Segments shall be built from a whitelisted set of fields and operators over leads, contacts and accounts, with AND/OR groups up to depth 3. | US-02 |
| FR-06 | The audience preview shall show the number of recipients and the count per exclusion reason: no consent, suppressed, no address, duplicate address, frequency cap, manual exclusion. | US-03 |
| FR-07 | The recipient list shall be frozen when sending starts; the frozen list is what is sent. | US-03 |
| FR-08 | Consent and suppression shall be re-checked for each recipient immediately before sending. | US-10 |
| FR-09 | Each person shall receive at most one message per campaign, and each address at most one. | BR-3 |
| FR-10 | A cross-campaign frequency cap per person and channel shall apply (default 3 per 7 days, a setting). | BR-3 |
| FR-11 | Sending shall respect the channel's hourly and daily caps and quiet hours. | US-17 |
| FR-12 | Every marketing e-mail shall contain a signed one-click unsubscribe link, `List-Unsubscribe` headers and the company's address. | US-10 |
| FR-13 | An unsubscribe, hard bounce or spam complaint shall add the address to the channel's suppression list within one minute. | US-10 |
| FR-14 | A preferences page shall let a recipient change consent per channel without signing in (signed link). | US-11 |
| FR-15 | Provider webhooks shall be verified, size-capped and stored once per event id. | US-09 |
| FR-16 | Every send, delivery, bounce, click, reply, form submission, unsubscribe and complaint shall be stored as an insert-only interaction. | US-12 |
| FR-17 | Clicks shall be recorded through the CRM's own redirect, which only goes to allowed hosts. | US-12 |
| FR-18 | Temporary send failures shall be retried with exponential backoff up to 5 times; permanent failures shall not be retried. | BR-9 |
| FR-19 | A channel shall pause itself when its bounce or complaint rate passes the set threshold, and notify the marketing manager. | US-17 |
| FR-20 | Templates shall be versioned; a campaign shall always refer to one version. | US-04 |
| FR-21 | Template preview shall render with a real record the user may read; unknown placeholders shall be refused. | US-04 |
| FR-22 | A test send shall go only to the signed-in user's own address and shall not count in results. | US-05 |
| FR-23 | Lead scores shall combine fit and engagement rules with points and caps, and show each reason. | US-13 |
| FR-24 | When a lead's score reaches the MQL threshold, the system shall create exactly one handoff for sales. | US-14 |
| FR-25 | A sales manager shall accept (with an assignee) or reject (with a reason) a handoff; a rejected lead goes back to nurture. | US-14 |
| FR-26 | A lead page shall list the campaigns and interactions that touched the lead. | US-15 |
| FR-27 | Form submissions shall be de-duplicated against leads and contacts by e-mail, then phone, then company + name; unsure matches go to a review queue. | US-20 |
| FR-28 | Form consent boxes shall be unticked by default; consent shall store the exact text version shown. | US-19 |
| FR-29 | Double opt-in shall be available per form; consent stays `unknown` until confirmed. | US-19 |
| FR-30 | Landing pages shall be built from fixed block types; no custom HTML or scripts. | US-18 |
| FR-31 | UTM tags on landing pages, forms and the website chat shall be stored as touchpoints. | US-22 |
| FR-32 | Attribution shall support first-touch, last-touch, linear and position-based models; credits per deal shall sum to exactly 1. | US-22 |
| FR-33 | Campaign costs shall be entered manually or imported by CSV in `Decimal`; ROI = (attributed revenue − cost) / cost. | US-21 |
| FR-34 | Reports shall offer campaign performance, channel comparison, funnel, MQL quality, consent and deliverability, each with an audited CSV export. | US-16 |
| FR-35 | SMS sending shall only use DLT-registered templates whose body matches the registration. | US-23 |
| FR-36 | WhatsApp sending outside the 24-hour window shall only use provider-approved templates. | US-24 |
| FR-37 | A "STOP" reply on SMS or WhatsApp shall suppress that channel for the sender. | US-10 |
| FR-38 | Journeys shall support triggers, waits, conditions, sends, field updates, score changes, tasks, handoff and exit; an unsubscribe exits all journeys. | US-25 |
| FR-39 | Lifting a suppression shall need `suppression:lift` and a written reason and shall be audited. | US-26 |
| FR-40 | Every action in BR-7 shall write an audit entry with ids and codes only. | US-27 |
| FR-41 | The dashboard shall show running campaigns, today's delivery figures, new leads by channel, MQLs waiting, top campaigns and consent health. | US-28 |

---

## 9. Non-functional requirements

| ID | Area | Requirement |
|---|---|---|
| NFR-01 | Security | All endpoints need authentication and a permission, except the public form, page, click, unsubscribe and webhook endpoints, each of which has its own verification and rate limit. |
| NFR-02 | Tenant isolation | Forced RLS on every new table; the guard test `test_rls_tenant_tables.py` must pass; tenant only from the token, the published slug or the verified webhook. |
| NFR-03 | Privacy (DPDP Act 2023) | Consent is specific, informed, recorded with its text version and as easy to withdraw as to give. Personal data in form submissions is encrypted and deleted after a retention period (default 365 days, a setting). Addresses in recipients and suppression are keyed hashes. |
| NFR-04 | No secrets in code | Provider credentials only encrypted in the database (key from the environment) and typed by the tenant admin; never in responses, logs or audit. |
| NFR-05 | Performance | Audience preview of 50,000 records < 3 s; campaign page < 1 s; public landing page < 1.5 s (p95); public form submit < 1 s (p95). |
| NFR-06 | Throughput | The worker sends at least 20,000 e-mails per hour per tenant when the provider allows, limited by caps. |
| NFR-07 | Reliability | Exactly-once delivery per recipient under worker crashes and retries (idempotency keys + row locks); no message lost when the provider is down (jobs wait and retry). |
| NFR-08 | Availability | A provider outage pauses sending but never blocks the rest of the CRM. |
| NFR-09 | Observability | Prometheus metrics without tenant or personal labels: messages sent/failed by channel, webhook events by outcome, queue depth, send latency; alerts for high bounce rate and stuck campaigns; runbook sections. |
| NFR-10 | Auditability | Insert-only history tables for status, consent, suppression, interactions, submissions; 365-day minimum retention. |
| NFR-11 | Accessibility | Screens meet WCAG 2.1 AA; public pages work on a phone; e-mails have a plain-text part. |
| NFR-12 | Languages | Public pages, unsubscribe and preferences in English, Hindi and Telugu (native read-through before go-live). |
| NFR-13 | Money | `Decimal` / `NUMERIC` everywhere; `scripts/check_money_types.py` passes. |
| NFR-14 | Deliverability | SPF, DKIM and DMARC on the sending domain; bounce rate alert at 5 %, complaint rate alert at 0.1 %. |
| NFR-15 | Maintainability | Module boundaries enforced by import-linter; every module has `api.py`; provider adapters behind one interface per channel, with a fake provider for tests. |
| NFR-16 | Testability | All tests run against real PostgreSQL and Mailpit; no test sends a real message; live provider tests are opt-in. |
| NFR-17 | Time | All timestamps UTC in the database; schedules and quiet hours entered and shown in the tenant's time zone (default IST). |

---

## 10. Database relationship diagram

New tables (marketing) and the existing tables they refer to. Every table also has `tenant_id`,
`created_at` and, where it can change, `updated_at` and `version`. These are left out of the
diagram so it stays readable.

```mermaid
erDiagram
    marketing_programmes ||--o{ campaigns : groups
    marketing_channels ||--o{ campaigns : "sends through"
    connections ||--o| marketing_channels : "credentials (integrations)"
    saved_filters ||--o{ campaigns : "audience from"
    segment_definitions |o--o| saved_filters : "engagement rules"
    marketing_templates ||--o{ marketing_template_versions : versions
    marketing_template_versions ||--o{ campaigns : "content"
    campaigns ||--o{ campaign_status_history : history
    campaigns ||--|| campaign_audiences : "frozen as"
    campaigns ||--o{ campaign_recipients : "has"
    campaigns ||--o{ campaign_exclusions : "excludes"
    campaigns ||--o{ tracked_links : "links"
    campaigns ||--o{ campaign_costs : "costs"
    campaign_recipients ||--o{ marketing_interactions : "events"
    tracked_links ||--o{ marketing_interactions : "clicks"
    provider_webhook_events ||--o| marketing_interactions : "becomes"
    leads ||--o{ campaign_recipients : "receives"
    contacts ||--o{ campaign_recipients : "receives"
    leads ||--o{ marketing_consents : "consent per channel"
    contacts ||--o{ marketing_consents : "consent per channel"
    marketing_consents ||--o{ consent_events : "history"
    suppression_entries }o--|| marketing_channels : "per channel"
    landing_pages ||--o{ landing_page_versions : versions
    landing_pages }o--o| campaigns : "for"
    landing_page_versions }o--o{ web_forms : "embeds"
    web_forms ||--o{ form_submissions : receives
    form_submissions }o--o| leads : "creates or matches"
    form_submissions }o--o| contacts : "matches"
    leads ||--o{ touchpoints : "touched by"
    contacts ||--o{ touchpoints : "touched by"
    campaigns ||--o{ touchpoints : "source"
    opportunities ||--o{ attribution_results : "credited"
    campaigns ||--o{ attribution_results : "earns"
    scoring_models ||--o{ lead_score_events : "rules"
    leads ||--o{ lead_score_events : "scored"
    leads ||--o{ marketing_handoffs : "handed to sales"
    journeys ||--o{ journey_versions : versions
    journeys ||--o{ journey_enrollments : enrolls
    journey_enrollments ||--o{ journey_step_runs : runs

    campaigns {
        uuid id PK
        uuid programme_id FK
        uuid channel_id FK
        uuid segment_id FK
        uuid template_version_id FK
        string status
        timestamptz scheduled_at
        numeric planned_cost
        string utm_campaign
        uuid approved_by
    }
    campaign_recipients {
        uuid id PK
        uuid campaign_id FK
        string subject_type
        uuid subject_id
        bytes address_hash
        string status
        int attempts
        string provider_message_id
    }
    marketing_interactions {
        uuid id PK
        uuid recipient_id FK
        string channel
        string kind
        string provider_event_id UK
        timestamptz occurred_at
    }
    marketing_consents {
        uuid id PK
        string subject_type
        uuid subject_id
        string channel
        string status
        string notice_version
        timestamptz changed_at
    }
    suppression_entries {
        uuid id PK
        string channel
        bytes address_hash
        string reason
        timestamptz created_at
    }
    form_submissions {
        uuid id PK
        uuid form_id FK
        string outcome
        jsonb consent_given
        string utm_campaign
        uuid lead_id FK
    }
    attribution_results {
        uuid opportunity_id FK
        uuid campaign_id FK
        string model
        numeric credit
        numeric attributed_amount
    }
    marketing_handoffs {
        uuid id PK
        uuid lead_id FK
        int score
        string decision
        timestamptz sla_due_at
    }
```

Insert-only tables (a trigger refuses UPDATE, and the application role has no UPDATE or
TRUNCATE): `campaign_status_history`, `marketing_interactions`, `consent_events`,
`suppression_entries` (lifting writes a separate `suppression_lifts` row), `form_submissions`,
`provider_webhook_events`, `marketing_template_versions`, `landing_page_versions`,
`journey_versions`, `journey_step_runs`, `lead_score_events`, `touchpoints`.

---

## 11. API catalogue

All paths start with `/api/v1`. "Perm" is the required permission. In every case the record-level
rules apply as well, and a record that may not be read returns 404.

**Dashboard and campaigns**

| Method | Path | Perm | Purpose |
|---|---|---|---|
| GET | `/marketing/dashboard` | `marketing:read` | Dashboard tiles |
| GET, POST | `/marketing/programmes` | `campaign:read` / `campaign:write` | List / create programmes |
| GET | `/marketing/campaigns` | `campaign:read` | List with filters and paging |
| POST | `/marketing/campaigns` | `campaign:write` | Create a draft |
| GET, PATCH | `/marketing/campaigns/{id}` | read / write | Read; edit a draft (version check) |
| POST | `/marketing/campaigns/{id}/clone` | `campaign:write` | Copy as a new draft |
| POST | `/marketing/campaigns/{id}/test-send` | `campaign:write` | Test to own address |
| POST | `/marketing/campaigns/{id}/submit` | `campaign:write` | Send for approval |
| POST | `/marketing/campaigns/{id}/approve` | `campaign:approve` | Approve (not own) |
| POST | `/marketing/campaigns/{id}/reject` | `campaign:approve` | Reject with a note |
| POST | `/marketing/campaigns/{id}/pause` | `campaign:approve` | Pause sending |
| POST | `/marketing/campaigns/{id}/resume` | `campaign:approve` | Resume |
| POST | `/marketing/campaigns/{id}/cancel` | `campaign:approve` | Cancel |
| POST | `/marketing/campaigns/{id}/retry-failed` | `campaign:approve` | Re-queue temporary failures |
| GET | `/marketing/campaigns/{id}/history` | `campaign:read` | Status and audit history |
| GET | `/marketing/campaigns/{id}/results` | `campaign:read` | Counts and funnel |

**Audience and segments**

| Method | Path | Perm | Purpose |
|---|---|---|---|
| GET | `/marketing/campaigns/{id}/audience/preview` | `campaign:read` | Counts per exclusion reason |
| GET | `/marketing/campaigns/{id}/recipients` | `campaign:read` | Recipient list with status |
| POST | `/marketing/campaigns/{id}/exclusions` | `campaign:write` | Exclude records or addresses |
| POST | `/marketing/campaigns/{id}/inclusions` | `campaign:write` | Include single consented records |
| GET, POST | `/marketing/segments` | `campaign:read` / `segment:write` | List / create |
| GET, PUT, DELETE | `/marketing/segments/{id}` | read / `segment:write` | Read / change / delete |
| POST | `/marketing/segments/preview` | `campaign:read` | Count and sample before saving |
| GET | `/marketing/segments/fields` | `campaign:read` | Allowed fields and operators |

**Channels and templates**

| Method | Path | Perm | Purpose |
|---|---|---|---|
| GET, POST | `/marketing/channels` | `marketing:read` / `channel:manage` | List / connect |
| GET, PATCH | `/marketing/channels/{id}` | read / `channel:manage` | Limits, switch |
| POST | `/marketing/channels/{id}/verify` | `channel:manage` | Test the connection |
| GET, POST | `/marketing/templates` | read / `marketing_template:write` | List / create |
| GET | `/marketing/templates/{id}` | `campaign:read` | Read with versions |
| POST | `/marketing/templates/{id}/versions` | `marketing_template:write` | New version |
| POST | `/marketing/templates/{id}/approve` | `campaign:approve` | Approve for use |
| POST | `/marketing/templates/{id}/retire` | `marketing_template:write` | Retire |
| POST | `/marketing/templates/{id}/preview` | `campaign:read` | Render with a record |
| GET | `/marketing/templates/placeholders` | `campaign:read` | Placeholder list |
| GET, POST | `/marketing/whatsapp/templates` (+ `/sync`) | read / `channel:manage` | Meta templates (R3) |

**Consent, suppression and leads**

| Method | Path | Perm | Purpose |
|---|---|---|---|
| GET | `/leads/{id}/consent`, `/contacts/{id}/consent` | `consent:read` | Consent per channel with history |
| POST | `/leads/{id}/consent`, `/contacts/{id}/consent` | `consent:write` | Record consent given or withdrawn (with source) |
| GET | `/marketing/suppressions?channel=` | `marketing:read` | List (hashes; matched address only if readable) |
| POST | `/marketing/suppressions` | `consent:write` | Add an address by hand |
| POST | `/marketing/suppressions/{id}/lift` | `suppression:lift` | Lift with a reason |
| GET | `/leads/{id}/marketing-timeline` | `lead:read` | Campaigns and interactions for a lead |
| GET | `/marketing/scoring/model` | `marketing:read` | Active scoring rules |
| PUT | `/marketing/scoring/model` | `scoring:manage` | New version of the rules |
| POST | `/marketing/scoring/simulate` | `scoring:manage` | What-if on past data |
| GET | `/marketing/handoffs` | `handoff:accept` | MQL queue |
| POST | `/marketing/handoffs/{id}/accept` | `handoff:accept` | Accept and assign |
| POST | `/marketing/handoffs/{id}/reject` | `handoff:accept` | Reject with a reason |

**Landing pages, forms, automation (R2/R3)**

| Method | Path | Perm | Purpose |
|---|---|---|---|
| GET, POST | `/marketing/landing-pages` | read / `landing_page:write` | List / create |
| GET, PUT | `/marketing/landing-pages/{id}` | read / write | Read / new version |
| POST | `/marketing/landing-pages/{id}/publish`, `/unpublish` | `landing_page:publish` | Publish / take down |
| GET, POST | `/marketing/forms` | read / `web_form:write` | List / create |
| GET, PUT | `/marketing/forms/{id}` | read / write | Read / change |
| GET | `/marketing/forms/{id}/submissions` | `campaign:read` | Submissions and match outcome |
| GET, POST | `/marketing/journeys` | read / `automation:marketing` | List / create |
| GET, PUT | `/marketing/journeys/{id}` | read / write | Read / change draft |
| POST | `/marketing/journeys/{id}/submit`, `/activate`, `/pause`, `/stop` | write / `campaign:approve` | Lifecycle |
| GET | `/marketing/journeys/{id}/enrollments` | `campaign:read` | Who is where |

**Attribution and reports**

| Method | Path | Perm | Purpose |
|---|---|---|---|
| GET | `/marketing/attribution` | `marketing_report:read` | Revenue by model and grouping |
| GET | `/opportunities/{id}/touchpoints` | `opportunity:read` | How a customer found us |
| GET, POST | `/marketing/campaigns/{id}/costs` | cost permission | Costs |
| POST | `/marketing/costs/import` | cost permission | CSV import |
| GET | `/reports/marketing/{report_key}` | `marketing_report:read` | Report data |
| GET | `/reports/marketing/{report_key}/export.csv` | `marketing_report:read` | Audited export |

**Public endpoints (no sign-in; each with its own verification and rate limit)**

| Method | Path | Protection |
|---|---|---|
| GET | `/r/{token}` | Random token; redirect only to allowed hosts |
| GET, POST | `/public/unsubscribe/{token}` | Signed token; POST for one-click (RFC 8058) |
| GET, POST | `/public/preferences/{token}` | Signed token; per-channel choices |
| GET | `/public/pages/{tenant_slug}/{page_slug}` | Published pages only |
| POST | `/public/forms/{tenant_slug}/{form_id}` | Honeypot, rate limit, strict schema |
| GET | `/public/consent/confirm/{token}` | Double opt-in token, expires |
| POST | `/integrations/email/{provider}/webhook` | Signature over raw bytes, size cap, stored once |
| POST | `/integrations/sms/{provider}/webhook` | Same (R3) |
| POST | `/integrations/whatsapp/webhook` | Same, Meta signature (R3) |

---

## 12. Workflow diagrams

### 12.1 End-to-end marketing loop

```mermaid
flowchart LR
    A[Create campaign] --> B[Choose segment]
    B --> C[Audience preview<br/>consent, suppression, caps]
    C --> D[Choose channel and template]
    D --> E[Test send]
    E --> F[Submit for approval]
    F -->|second manager approves| G[Scheduled]
    F -->|rejected| A
    G --> H[Freeze audience]
    H --> I[Worker sends in batches]
    I --> J[Delivery events]
    I --> K[Clicks, replies, forms]
    K --> L[Engagement score]
    L -->|score >= MQL threshold| M[Handoff to sales]
    M -->|accepted| N[Opportunity]
    M -->|rejected| O[Back to nurture]
    N -->|won| P[Attribution and ROI]
```

### 12.2 Campaign status

```mermaid
stateDiagram-v2
    [*] --> draft
    draft --> pending_approval: submit
    pending_approval --> scheduled: approved by another manager
    pending_approval --> draft: rejected
    scheduled --> draft: edited
    scheduled --> sending: schedule time reached
    sending --> paused: pause / channel unhealthy
    paused --> sending: resume
    sending --> completed: nothing left queued
    scheduled --> cancelled: cancel
    sending --> cancelled: cancel
    paused --> cancelled: cancel
    completed --> [*]
    cancelled --> [*]
```

### 12.3 Sending one recipient (worker)

```mermaid
sequenceDiagram
    participant W as Worker (send_batch)
    participant DB as PostgreSQL
    participant P as Provider (Brevo / SMS / WhatsApp)
    W->>DB: lock up to N queued recipients (SKIP LOCKED)
    loop each recipient
        W->>DB: campaign still sending? channel ready? quiet hours? caps left?
        W->>DB: consent granted for channel? not suppressed? frequency cap ok?
        alt any check fails
            W->>DB: status = skipped_* (reason), no send
        else all pass
            W->>P: send(idempotency key = recipient id)
            alt accepted
                W->>DB: status = sent, interaction "sent"
            else temporary error (timeout, 429, 5xx)
                W->>DB: attempts+1, retry later with backoff
            else permanent error
                W->>DB: status = failed (code); hard bounce -> suppression
            end
        end
    end
    W->>DB: queue next batch or campaign_complete
```

### 12.4 Unsubscribe and provider events

```mermaid
sequenceDiagram
    participant R as Recipient
    participant API as CRM public API
    participant DB as PostgreSQL
    participant P as Provider
    R->>API: one-click unsubscribe (signed token)
    API->>DB: verify token, consent -> withdrawn, add suppression, audit
    API-->>R: "You are unsubscribed" (en / hi / te)
    P->>API: webhook (bounce / complaint / delivered)
    API->>API: verify signature over raw bytes, size cap
    API->>DB: store event once (provider_event_id unique)
    API->>DB: queue marketing.provider_event
    Note over DB: worker applies: interaction row,<br/>hard bounce or complaint -> suppression
```

### 12.5 Inbound lead from a form (R2)

```mermaid
flowchart TD
    V[Visitor submits form] --> S{Honeypot / rate limit ok?}
    S -->|no| X[Rejected as spam, nothing created]
    S -->|yes| C[Validate fields, clean text, normalise e-mail and phone]
    C --> D{Match existing lead or contact?}
    D -->|sure match| U[Update record, add touchpoint]
    D -->|unsure| Q[Review queue for a person]
    D -->|no match| N[New lead: source web, campaign from UTM]
    U --> K[Record consent with text version]
    N --> K
    K --> O{Double opt-in on?}
    O -->|yes| E[Send confirm e-mail; consent unknown until confirmed]
    O -->|no| G[Consent granted]
    E --> SC[Score: +form points]
    G --> SC
    SC --> T{Score >= MQL?}
    T -->|yes| H[Handoff to sales queue]
    T -->|no| J[Nurture journey]
```

### 12.6 Lead handoff to sales

```mermaid
sequenceDiagram
    participant S as Scoring
    participant H as Handoff queue
    participant SM as Sales manager
    participant SA as Sales agent
    S->>H: lead reached MQL (one handoff only)
    H->>SM: notification + SLA due in 1 working day
    alt accepted
        SM->>H: accept, assign agent
        H->>SA: lead assigned (stage SQL), campaign history visible
    else rejected
        SM->>H: reject with reason
        H->>S: stage recycled, back to nurture
    end
    Note over H: SLA breached -> reminder to manager
```

---

## 13. Acceptance criteria

Written as *Given / When / Then*. Each one becomes at least one automated test (pytest,
Vitest or Playwright) before its release is called done.

**Campaigns and approval**
- **AC-01** Given a draft campaign by executive A, when A approves it, then the API answers 403 or
  409 and the status stays `pending_approval`.
- **AC-02** Given an approved, scheduled campaign, when anyone edits its content, then it returns to
  `draft` and needs a new approval.
- **AC-03** Given a sending campaign, when a manager pauses it, then no new message is sent after
  the current batch, and resuming continues without re-sending anyone.
- **AC-04** Given a test send, then exactly one e-mail reaches the sender's own address, marked
  "[TEST]", and the campaign results do not count it.

**Consent, unsubscribe and duplicates**
- **AC-05** Given a contact with e-mail consent `unknown` or `withdrawn`, when a campaign is
  previewed, frozen or sent, then that contact is excluded at all three points with reason
  `no_consent`.
- **AC-06** Given a recipient who unsubscribes while the campaign is sending, then no further
  message of this or any later campaign on that channel reaches them, and the suppression is
  recorded within one minute.
- **AC-07** Given two contacts sharing one e-mail address in a segment, then exactly one message
  is sent to that address.
- **AC-08** Given a worker that crashes after sending to a recipient but before marking it, when
  the job is retried, then the provider receives the same idempotency key and the person gets one
  message.
- **AC-09** Given a person who already received 3 marketing e-mails in 7 days, then a fourth
  campaign skips them with reason `frequency_cap`.
- **AC-10** Given a forged or expired unsubscribe token, then nothing changes and the page shows a
  neutral message.

**Delivery, retry and webhooks**
- **AC-11** Given a provider webhook with a wrong signature, then the answer is 401 and nothing is
  stored.
- **AC-12** Given the same provider event delivered twice, then one interaction row exists.
- **AC-13** Given a hard bounce, then the address is suppressed for e-mail and the recipient
  status is `bounced`.
- **AC-14** Given the provider answers 503 for 10 minutes, then the messages are retried with
  backoff and delivered once the provider is back; no message is lost or doubled.
- **AC-15** Given a bounce rate above the channel threshold, then the channel and its sending
  campaigns pause and the marketing manager is notified.

**Leads, scoring and handoff**
- **AC-16** Given a form submitted twice with the same e-mail (different case and spaces), then
  one lead exists, with two touchpoints.
- **AC-17** Given a lead whose score crosses the MQL threshold, then exactly one handoff appears in
  the sales queue, even if several events arrive at the same moment.
- **AC-18** Given a sales manager who rejects a handoff with a reason, then the lead's stage is
  `recycled`, the reason is stored and audited, and the lead is not handed over again until new
  engagement adds points.
- **AC-19** Given a sales agent opening a lead, then the lead page lists the campaigns and
  interactions that touched it.

**Attribution and analytics**
- **AC-20** Given a won deal with four touchpoints, then for every model the credits sum to
  exactly 1 and the attributed amounts sum to the deal amount to the paisa.
- **AC-21** Given a campaign with no costs entered, then ROI shows "no cost entered" and no error.
- **AC-22** Given a marketing executive, then cost and ROI fields are absent from every API answer
  and screen they can reach.
- **AC-23** Given a report CSV export, then the export is audited and cells starting with `=`,
  `+`, `-` or `@` are escaped.

**Security and isolation (apply to every module)**
- **AC-24** Given a user of organisation B, when they request any campaign, segment, template,
  page, form or report id of organisation A, then the answer is 404 and nothing of A is revealed.
- **AC-25** Given a sales agent or support agent, when they call any campaign write endpoint, then
  the answer is 403.
- **AC-26** Given a request body containing `tenant_id`, `status`, `approved_by` or counts, then
  those fields are refused (422) or ignored by the input schema; they never change data.
- **AC-27** Given text containing `<script>` in a template, landing page or form submission, then
  it is shown as plain text everywhere and never executed.
- **AC-28** Given the platform kill switch is turned on mid-campaign, then no further marketing
  message is sent on any channel.

**End-to-end (Playwright, R1)**
- **AC-29** A marketing executive builds a segment and a campaign, a different manager approves
  it, the worker sends it to Mailpit, one recipient unsubscribes through the link, and the next
  campaign leaves that recipient out. The campaign report shows sent, delivered and unsubscribed
  counts that match.

---

## 14. Questions for the owner

| # | Question | Recommendation |
|---|---|---|
| Q1 | Add the roles `marketing_manager` and `marketing_agent`? | Yes. Today only sales roles exist, and marketing should not get sales permissions. |
| Q2 | Release order R1 → R2 → R3 as in section 5? | Yes. E-mail first: it needs no new accounts. |
| Q3 | Who may approve campaigns: only marketing managers, or also tenant admins? | A marketing manager who is not the submitter; a tenant admin only as a fallback. |
| Q4 | Default MQL threshold and SLA? | 60 points; sales decides within 1 working day. |
| Q5 | Frequency cap? | At most 3 marketing messages per person per 7 days, across channels. |
| Q6 | Quiet hours? | 10:00-20:00 IST, Monday to Saturday; the exact SMS window is confirmed against TRAI rules in the ADR. |
| Q7 | Double opt-in for new form sign-ups? | Yes for WhatsApp and SMS; optional per form for e-mail. |
| Q8 | Attribution model shown by default? | Linear, with first and last touch one click away. |
| Q9 | Provider accounts: Brevo for e-mail now; which SMS gateway and WhatsApp Business provider for R3? | Decide before R3; both need the owner's own accounts and registrations. |
| Q10 | The CRM so far is tuned to real estate (RERA, property wishes). Should industrial-machinery fields (industry, plant size, machine interest) become standard lead and account fields? | Yes, as general B2B fields that every organisation may use. |

**Next step after approval:** write the ADR for marketing (MK0 in the roadmap), with the answers
above, then build Release 1 step by step (MK1-MK8), each step as its own reviewed pull request.
