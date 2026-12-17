# Marketing campaigns (Sprint 1)

*Built 2026-11-30 on branch `feat/marketing-sprint1`. Sprint 1 is the foundation only: you can plan and
track campaigns. **Nothing is sent to anyone**, no outside provider (SMS, WhatsApp, social media, SAP) is
connected, and there are no segments yet.*

## What it is, in plain words

A **campaign** is a planned marketing effort with a name, a description, a channel, optional start and end
dates and a **status** that says where it stands. Managers create and run campaigns; sales agents can see
the ones that are running.

## Who can do what

| | Sales agent | Sales manager | Tenant administrator | Support agent, customers |
|---|---|---|---|---|
| See **active** campaigns | yes | yes | yes | no |
| See draft, scheduled, paused, completed and archived campaigns | **no** | yes | yes | no |
| Create, change, schedule, start, pause, resume, complete | no | yes | yes | no |
| Archive and restore | no | no | **yes** | no |

For an agent a campaign that is not active simply does not exist: the list leaves it out (the filter is
applied in SQL, not after loading) and asking for it by address gives "not found", the same answer as for a
made-up id or another organisation's campaign. Every rule is enforced by the API; the menu and buttons only
mirror it. Permissions: `marketing:read`, `marketing:write`, `marketing:archive` (`app/core/auth/rbac.py`).

## The status flow

```
draft ──► scheduled ──► active ◄──► paused
  │  ╲        │            │          │
  │   ╲───────┘            ▼          ▼
  │                    completed ◄─────┘
  ▼                        │
archived ◄─────────────────┘      (archived ──► draft: restore, administrators only)
```

Allowed moves (anything else answers 409 `invalid_status_move`):
draft → scheduled, active, archived · scheduled → active, draft, archived · active → paused, completed ·
paused → active, completed · completed → archived · archived → draft.
Scheduling needs a **start date** (422). A completed or archived campaign cannot be edited. The channel can only
change while a campaign is a draft or scheduled. Restoring an archived campaign is refused when its name has been
taken meanwhile.

## Channels

Known channels: `email`, `sms`, `whatsapp`, `social_media`. **Only `email` can be chosen today**; the others are
shown as "coming soon" and the API answers 422 `channel_not_available`. The database only checks the *shape* of a
channel code (`^[a-z_]{2,30}$`), so enabling a channel later is a change to `IMPLEMENTED_CHANNELS` in
`app/modules/marketing/rules.py`, not a migration.

## The data

One table, `campaigns` (migration `0088`): `name` (1-120 characters, unique per organisation ignoring capitals
among non-archived campaigns), `description` (up to 2,000), `channel`, `status`, `start_date`, `end_date`
(not before the start), `created_by`, `archived_at` (set exactly when archived, checked by the database),
`version`, `created_at`, `updated_at`, `tenant_id`.

- **Row-level security:** ENABLE + FORCE and the tenant policy; `test_rls_tenant_tables.py` covers it.
- **No hard delete:** the application role has no DELETE or TRUNCATE privilege. "Delete" means archive.
- **Audit:** `campaign.created`, `.updated` (field names and old/new values; the description text is never
  copied into the audit trail), `.status_changed`, `.archived`, `.restored`, written in the same transaction.
- No tags table and no status-history table (not requested); the audit log is the history.

## The API (`/api/v1/marketing`)

| Method and path | What | Who |
|---|---|---|
| `GET /summary` | counts per status + the channel list with availability | `marketing:read` |
| `GET /campaigns` | list; filters `status`, `channel`, `q`, `include_archived`; paging | `marketing:read` |
| `POST /campaigns` | create (always a draft) | `marketing:write` |
| `GET /campaigns/{id}` | one campaign | `marketing:read` |
| `PATCH /campaigns/{id}` | change details; `version` guards against lost updates; `clear` empties the description or a date | `marketing:write` |
| `POST /campaigns/{id}/status` | move to another status; `version` required | `marketing:write` (archive/restore: `marketing:archive`) |

Input bodies accept only the documented fields: `tenant_id`, `created_by`, `status` on create, `archived_at`
and `id` are refused with 422. The organisation always comes from the verified token.

## On screen

Menu entry **Marketing** (everyone with `marketing:read`):
`/marketing` (status tiles, latest campaigns, channels), `/marketing/campaigns` (search, status and channel
filters, paging), `/marketing/campaigns/new`, `/marketing/campaigns/{id}` (status badge with the word, details,
buttons for the next steps, a confirmation for each) and `/marketing/campaigns/{id}/edit`. Descriptions are shown
as plain text. After a refused save the form keeps what was typed.

## Tests

- `backend/tests/test_marketing_rules.py` - pure rules (47).
- `backend/tests/db/test_marketing_schema.py` - constraints, RLS, no DELETE, unique names (21).
- `backend/tests/db/test_marketing_api.py` - the API: happy paths, validation, roles, the agent's view, tenant
  isolation, tampered ids, audit (60).
- `frontend/src/lib/marketing.test.tsx` - helpers, form rules, Server Actions, components and the five pages (62).
- `frontend/e2e/marketing.spec.ts` - a manager runs a campaign from draft to completed, an agent sees only the
  active one, an administrator archives it; support staff and another organisation see nothing (3).

## Sprint 2: audience segments (backend, 2026-12-01)

A **segment** is a saved audience: a named set of conditions over **contacts**. It is the list a later
campaign will be sent to. Nothing is sent in this sprint.

**Conditions** are a fixed list (no free query language, so a segment cannot reach a field it should
not): `preferred_languages` (up to 5 two-letter codes), `owner_id`, `primary_only`, `has_account`. Anything
else - including `email_consent` or `tenant_id` - is refused with 422.

**The consent rule is not a condition.** Everyone a segment reaches has an e-mail address and a *granted*
e-mail consent. No setting can switch that off. The counts say why the others are left out, once each and in
this order: `no_email`, then `consent_unknown`, then `consent_withdrawn`. `matching` = `reachable` + those three.

**Who may use it.** Sales managers and administrators (`marketing:write`) create, change, preview and archive
segments. Sales agents, support staff and customers get 403 everywhere. Counts are made *as the person asking*
through `contacts.api.audience_counts`, which applies the contact list's own read rule, so they only include
contacts that person may read, and they are numbers only (no names or addresses leave the contacts module).
A segment is archived, never deleted (the application role has no DELETE privilege, migration 0089).

API under `/api/v1/marketing/segments`: `GET` (list, no counts per row), `POST /preview` (count unsaved
conditions), `POST` (save), `GET /{id}` (with counts), `PATCH /{id}` (version check; `clear_description`),
`POST /{id}/archive`. Audit: `segment.created`, `segment.updated` (field names; the description text is not
copied), `segment.archived`.

Tests (run 2026-12-01, private database `crm_mk_test`): `tests/test_segment_rules.py` (15, pure) and
`tests/db/test_segments_api.py` (47: happy paths, every condition, the reasons for not being reachable, validation,
server-controlled fields, version conflicts, roles incl. a direct service-level check, tenant isolation, made-up ids,
audit). The screens are described below (Sprint 2b).

## Sprint 2c: an audience for a campaign (2026-12-02)

A campaign can point at **one segment** as its audience. Nothing is sent: the link only says who a campaign
would reach once sending exists.

- **Data:** one nullable column `campaigns.segment_id` (migration 0090) with a *composite* foreign key
  `(tenant_id, segment_id)` to `segments`, so the database itself refuses another organisation's segment. RESTRICT:
  a used segment cannot be deleted (segments are only archived anyway).
- **Who:** managers and administrators choose it (`marketing:write`). **Sales agents never learn which segment a
  campaign uses**: `segment_id`, `segment_name` and `segment_archived` are always empty for them, in the list and on the
  campaign, and the `segment_id` filter is ignored for them (so it cannot be used to probe links).
- **Rules:** only a live segment of the same organisation can be chosen (a made-up id, another organisation's segment
  and an archived one all answer 422 `segment_not_available`). Like the channel, the audience can only change while a
  campaign is a **draft or scheduled** (409 `campaign_not_editable` otherwise); other details can still change while it
  runs. `clear: ["segment_id"]` removes the audience. A segment archived *after* it was attached stays on the campaign,
  which shows it as archived; it can be kept through unrelated edits or replaced by a live one.
- **API:** `POST` and `PATCH /marketing/campaigns` take `segment_id`; reads return `segment_id`, `segment_name`,
  `segment_archived`; `GET /marketing/campaigns?segment_id=` lists the campaigns that use a segment. Audit: the
  segment id is part of `campaign.created` and `campaign.updated` (ids only).
- **Screens:** an **Audience** choice in the campaign form (locked, but still sent unchanged, while the campaign runs;
  an archived audience stays in the list, marked), an **Audience** card on the campaign page with the segment's
  numbers (who can be written to, who is left out and why), an Audience column and a "campaigns using one segment"
  filter in the list, and a **Campaigns using this segment** link on the segment page. Managers only.
- **Not done:** requiring an audience before a campaign can start, refusing to archive a segment that a running
  campaign uses (it is allowed on purpose: the campaign keeps working), and any sending.

Tests: `backend/tests/db/test_campaign_segments_api.py` (17), `frontend/src/lib/campaign-segments.test.tsx` (24) and
`frontend/e2e/campaign-segments.spec.ts` (2).

## Sprint 2b: the segment screens (2026-12-01)

For sales managers and administrators (`marketing:write`); agents, support staff and customers are refused (the
pages show "you don't have access", the API answers 403). Entry point: the **Audience segments** card on the
Marketing dashboard.

- `/marketing/segments` - the list with two tabs, **Segments** and **Archived** (the API option
  `archived_only=true` returns archived segments only; `include_archived` still means both). Each row shows the
  conditions in words, leaving out the first line that is true for everyone (address + consent).
- `/marketing/segments/new` and `/{id}/edit` - name, description and the four fixed conditions: preferred language
  (up to five), owner (only people who can own contacts), primary contacts only, and account / no account.
  **There is no consent field** - the rule cannot be switched off. **Count who this reaches** asks the API for numbers
  without saving anything. It is a button handler, not a form action, so typed values are never reset, and the numbers
  disappear the moment any field changes (a count that arrives late is ignored), so they never describe other conditions.
- `/marketing/segments/{id}` - the conditions, the numbers (who can be written to, how many match, and who is left out
  and why: no address, not asked yet, said no) and the Edit / Archive buttons. An archived segment shows a badge, no
  buttons, and its edit page says it can no longer be changed. Descriptions are plain text.

Server Actions send only the documented fields; the conditions come from one function that can build only the four
documented keys, so a form can never send `email_consent` or `tenant_id`.

Tests: `frontend/src/lib/segments.test.tsx` (51), `frontend/e2e/segments.spec.ts` (adds four fictional Dutch-speaking
contacts - agreed, not asked, opted out, agreed without an address - and checks that exactly one more person is
reached), and one new backend test for `archived_only`.

## MK1a: consent writer, suppression list and the unsubscribe link (2026-12-03)

First half of roadmap step MK1 (`docs/roadmap-marketing-erp.md`). Backend only; nothing is sent yet.

- **The ledger is now written.** Whenever staff change a contact's or lead's e-mail consent, the
  same transaction appends a row to `communication_consents` (source `staff`, who did it). Setting an
  answer back to "unknown" is written as `withdrawn`: the ledger never says yes after a reset.
- **Suppression list** (`email_suppressions`, migration 0092): addresses that never receive marketing
  e-mail - `unsubscribed`, `bounced`, `complained`, `manual`. Only the SHA-256 of the lower-cased
  address is stored. One active entry per address and organisation; the database refuses DELETE,
  TRUNCATE and any edit except lifting an entry once. An administrator (`marketing:archive`) lifts an
  entry with a reason; the row stays as history, is audited (without the address), and the person's own
  consent is not changed - they must say yes again.
- **Signed unsubscribe links** (`unsubscribe_rules.py`): the link names the organisation, one contact
  or one lead and the channel, signed with `CRM_UNSUBSCRIBE_SECRET` (32+ characters; without it every
  link answers 503). A forged, edited, old (`CRM_UNSUBSCRIBE_LINK_DAYS`, 730) or unknown link gets one
  and the same 400 `invalid_unsubscribe_link` and changes nothing.
- **Public endpoint** `/api/v1/public/unsubscribe/{token}`: `POST` withdraws consent, appends a ledger
  row (`unsubscribe_link`), suppresses the address and audits `consent.unsubscribed`, all in one
  transaction, as the organisation's Automation identity; safe to repeat. `GET` only says whether the
  link is valid, so a mail scanner opening links cannot unsubscribe anyone.
- **Not yet (MK1b):** the public page `/unsubscribe/{token}` and the `List-Unsubscribe` headers (the
  sending step), an administrators' list-and-lift screen, and the check that makes the sending step
  refuse suppressed addresses (MK4). Nothing reads the ledger or the list for sending yet.

## MK1b: the unsubscribe page and the suppression list screen (2026-12-04)

**The public page** `/unsubscribe/{token}` (no menu, no sign-in, works on a phone) is what the
link in a marketing e-mail opens. English, Hindi and Telugu: `?lang=` first, then the browser's
language, else English; links on the page switch language. *Opening* the link only asks the API
whether it is valid (a GET); nobody is unsubscribed until the person presses the button, so mail
scanners that open every link cannot unsubscribe anyone. After the press the page says so in the
same language. A forged, edited, old or unknown link shows one plain "this link is not valid"
message; if signing is not set up on the server (`CRM_UNSUBSCRIBE_SECRET` missing) or the API is
down, it says unsubscribing is not available right now. The page keeps the link out of the
`Referer` header and out of search engines. The Next.js server forwards the call; only a path of
the right shape (`part.part`, at most 600 characters) is ever sent on, and the token is never
logged. The Hindi and Telugu words still need a read-through by native speakers.

**The list for administrators** (`marketing:archive`) at `/marketing/suppressions`, linked from
the Marketing page: the entries on the list (reason, who added it, date, the first 8 characters
of the address's fingerprint) and a history of lifted entries. The list shows **no addresses**:
only a SHA-256 is stored. To find out about one address an administrator types it; the API hashes
it (spelling and capitals do not matter) and answers on the list or not. **Lift** needs a reason
(at most 200 characters), keeps the row as history, and does **not** give the person's consent
back: they must say yes to e-mail again.

API (`/api/v1/marketing/suppressions`, administrators only, another organisation's entries are
invisible and cannot be lifted): `GET ?state=active|lifted|all&reason=&limit=&offset=`,
`POST /check` (`{address}`), `POST /{id}/lift` (`{note}`, 204). Bodies accept only those fields.

The e-mail's own link will be `https://<web address>/unsubscribe/<token>` (MK4 builds it with
`consent_service.make_link_token`); the `List-Unsubscribe` header will point at the API's
one-click `POST` instead.

Tests (2026-12-04): backend 8 new API tests (+ the 26 of MK1a); Vitest 39 new in
`unsubscribe.test.tsx`; Playwright `e2e/unsubscribe.spec.ts` (needs `E2E_UNSUBSCRIBE_SECRET` and
the migration database address, and the API running with the same secret). The journey found one
real fault unit tests could not: the list page handed an inline function to a client component.

## MK4a: the sending core (2026-12-04)

The first, safe part of the sending engine (roadmap MK4). **Nothing is sent yet**: there is no
job, no queue and no screen. Three building blocks, each tested alone:

- **`marketing/sending_rules.py` (pure):** quiet hours in India time (default 21:00 to 08:00,
  running over midnight; start equal to end = none) and when sending may resume; the allowance of
  a batch (never past the hourly or the daily limit, never negative); the two unsubscribe
  addresses (the page a person opens, the one-click address mail programs call); the
  `List-Unsubscribe` + `List-Unsubscribe-Post: List-Unsubscribe=One-Click` headers (RFC 8058);
  and the footer with the sender's postal address and the unsubscribe link. A web address with a
  space, bracket, quote or line break is refused (header injection), and a campaign **without a
  postal address is refused** rather than sent without a footer.
- **`marketing/send_gate.py` (database):** the check for ONE person just before their e-mail.
  Everything is read again at that moment, never trusted from when the campaign was made. A person
  is sent to only if ALL agree: a usable address, "granted" on their record, "granted" as the
  newest consent-ledger answer, and no active suppression. The reasons are `no_record`,
  `no_email`, `consent_unknown`, `consent_withdrawn`, `suppressed`. The record and the ledger must
  both say yes, so a mismatch between them blocks the e-mail (the safe direction).
- **`core/mail.py`:** `Mail` can carry extra headers, but only `List-Unsubscribe` and
  `List-Unsubscribe-Post`; any other name (Bcc, From, anything) is refused.

Settings: `CRM_MARKETING_HOURLY_LIMIT` (200), `CRM_MARKETING_DAILY_LIMIT` (1000),
`CRM_MARKETING_QUIET_START_HOUR` (21), `CRM_MARKETING_QUIET_END_HOUR` (8).

Next (MK4b onwards): freeze the audience into members and queue one message each, the worker job
(batch, idempotent, pause / resume / cancel), the footer's address from Branding, and a real run
into Mailpit. MK4 also needs the campaign states and the approval of MK3.

Tests (2026-12-04): 40 pure + 16 database tests; 7 of 7 deliberate breaks caught.

## MK3: approval before a campaign can run (2026-12-05)

A campaign no longer reaches `scheduled` or `active` by a plain status move. The way is:

1. A manager or administrator (`marketing:write`) presses **send for approval** (`POST /marketing/campaigns/{id}/submit`).
   Only a draft can be sent, and it needs a start date and a live audience (segment). Status: `pending_approval`.
2. A **different** sales manager (`marketing:approve`, sales managers only) approves (`POST .../approve`, status becomes
   `scheduled`) or rejects (`POST .../reject`, a reason of 1-1000 characters is required, status goes back to `draft`
   and the reason stays on the campaign until it is sent again).
3. Nobody approves their own submission: the service refuses (403) and the database refuses too
   (`ck_campaigns_approver_not_submitter`). Administrators do not have `marketing:approve`; to let them approve, add the
   permission to `TENANT_ADMIN` in `app/core/auth/rbac.py` (one line).
4. A scheduled campaign that is edited goes back to draft and loses its approval; a waiting one cannot be edited
   (withdraw it first: `pending_approval` -> `draft` by the normal status move). From `scheduled` it can start
   (`active`) by a plain move; pause, finish and archive are unchanged.

Migration 0093 adds the status and `submitted_by/at`, `approved_by/at`, `decision_note`. Campaigns already running keep
working (no check demands an approval for them). Sales agents never see the approval fields. Audit:
`campaign.submitted`, `campaign.approved`, `campaign.rejected` (the reason is not copied into the audit trail).

Deviation from the roadmap: it planned an approval kind in the AI approvals queue. That queue is built for AI
proposals (author agent, Sentinel, "AI Approvals" screens); a person asking another person is simpler and safer on the
campaign itself. Checking the message text (Sentinel) moves to MK4, when messages exist.

### MK3c: the screens (2026-12-05)

On the campaign page:

- A draft offers **Send for approval** (instead of the old Schedule and Start now, which the API no longer allows).
  While it waits, the status reads "Waiting for approval" and the only step is **Withdraw**.
- A sales manager (`marketing:approve`) who did NOT send it sees a **decision panel**: **Approve** (it becomes
  scheduled) and **Reject** (a reason is required, 1 to 1000 characters). The person who sent it sees a note that a
  different manager must decide. This is display only; the API and the database decide.
- After a rejection the draft shows the reason, as plain text, to people who may change campaigns. Sales agents never
  see the approval fields or the reason.
- The Server Actions send only the version (and the rejection reason). The plain "status" action cannot reach
  "waiting for approval": that step uses `/submit`.

Tested with Vitest (76 tests in `marketing.test.tsx`, 1443 in the whole suite).

A second development manager, `alpha.manager2` (Jordan Manager), was added (owner's decision) to `realm-crm.json`,
`seed_dev_data.py`, `docs/auth.md` and the e2e `USERS`, because nobody approves what they sent themselves. Keycloak
imports the realm file only on its first start, so an existing local Keycloak needs the user added:
`python -m scripts.keycloak_add_users` (non-destructive, like `keycloak_add_clients`; `--dry-run` lists), then
`python -m scripts.seed_dev_data` so the CRM knows the person, and `alembic upgrade head` (migration 0093).

The Playwright journeys `marketing.spec.ts` and `campaign-segments.spec.ts` were rewritten for the approval flow
(send for approval; the sender and an administrator cannot approve; the second manager rejects with a required
reason, the author sees it; approve; then start). **Run 2026-12-06: both files passed (5 of 5 tests, 1.4 minutes)**
against the real Keycloak and API. The user was created by hand in the Keycloak console (the admin login the scripts
need was refused on this PC, HTTP 400); it must have the same password as the other dev users, or its sign-in is refused.
Both specs use a retrying click for dialog buttons, because a click that lands before the page is interactive is lost.
Not done: a check that the journeys fail when the approval code is broken, and a look at the styled page.

## MKT-303: campaign members (2026-12-08)

Who is in a campaign, under `/api/v1/marketing/campaigns/{id}/members`. **Adding someone sends nothing.**

- `POST` adds 1 to 500 contacts and/or leads (`contact_ids`, `lead_ids`). The answer counts `added`, `restored`
  (a removed person added again) and `already_members`. One unknown or unreadable id gives 404
  `recipient_not_found` and nobody is added.
- `GET` lists (filter `status`, pages of at most 100), `GET /{member_id}` reads one,
  `POST /{member_id}/remove` marks it `removed` (rows are never deleted; a sent member cannot be removed).
- Only `marketing:write` (managers, administrators). Members change only while the campaign is a draft or
  scheduled; a change sends a scheduled campaign back to draft, so it is approved again.
- Answers hold a name but no e-mail address. Audit: `campaign.members_added`, `campaign.member_removed` (ids only).
- Not here: adding a whole segment, consent eligibility (MKT-306), screens.

## MKT-304: company filters and the list of matching people (2026-12-08)

A segment can now also filter on **the company the contact works at**: `countries` (two-letter codes such as
`IN`), `regions` (state), `cities`, `industries` and `account_segments` (`enterprise`, `mid_market`,
`small_business`, `public_sector`, `non_profit`). Up to 10 values each. Values of one condition are
alternatives (Vijayawada *or* Guntur); different conditions must all hold. Capitals are ignored for region,
city and industry. A contact without a company never matches a company condition, so
`has_account: false` together with one is refused.

`GET /api/v1/marketing/segments/{id}/people?limit=25&offset=0` lists who matches now (at most 100 a page):
contact id, name, `reachable` and, if not, the reason (`no_email`, `consent_unknown`, `consent_withdrawn`).
**No e-mail addresses.** Managers and administrators only; only contacts and companies the person may read;
another organisation's segment is 404. The list and the counts use one shared condition builder. No migration.

**Known limit:** the segment *screens* do not know these filters yet. Editing such a segment on screen would
drop them and so widen the audience. Lead status and source filters are not built.

## MKT-305: the approved words stay the approved words (2026-12-08)

Templates are written in the Communication Center; a campaign only points at one. Sending a campaign for
approval now **copies the template's subject and body onto the campaign** (migration 0095). Editing or
deactivating the template later does not change that copy. Rejecting the campaign, or editing a scheduled
one back to draft, throws the copy away. A deactivated template cannot be submitted. The audit entry says
`message_frozen`, never the words.

`GET /api/v1/marketing/campaigns/{id}/message-preview[?contact_id=]` shows the e-mail with the footer:
the copy if there is one (`frozen: true`), otherwise the template as it is now. Sample values, or a contact
you may read. "Sender" means the person who sent the campaign for approval. Managers and administrators
only. Nothing is sent, and the unsubscribe link in a preview is a dummy.

**Not done:** a template is still optional at submission (the screens cannot choose one yet), so the sending
step must refuse a campaign without a copy. No postal address is stored anywhere yet; the preview shows a
placeholder and sending needs a real one. Campaigns approved before 0095 have no copy.

## MKT-306: who may be e-mailed, checked the same way everywhere (2026-12-08)

`GET /api/v1/marketing/campaigns/{id}/consent-check?limit=&offset=` says who the campaign would reach
**today**: its members (not removed ones) plus the contacts its segment finds, each once. It returns the
total, how many are reachable, a count per reason (`no_record`, `no_email`, `consent_unknown`,
`consent_withdrawn`, `suppressed`) and a page of people with names. No e-mail addresses. Managers and
administrators only. It changes nothing; sending will check each person again.

Segment counts and the people list now use the **same rule as the pre-send check** (`send_gate`): an
address, "granted" on the record, "granted" as the newest consent-history answer, and the address not
blocked. Before, they looked at the record only. Counts have a new field `suppressed`.

**Limits:** the segment screens do not list `suppressed` among the people left out yet. Counting reads every
matching contact (fine for thousands, not for millions). Converting a lead copies its consent to the new
contact but **not into the consent history**, so such a contact counts as `consent_unknown` (and would not be
sent to); to be fixed separately.

## MKT-307: campaign figures (2026-12-08)

`GET /api/v1/marketing/campaigns/{id}/report`: status and dates, who sent it for approval and who approved,
members (by status, by how they were added, by skip reason), messages by status, how many were sent,
delivered, bounced, unsubscribed and complained (each person once, however often a provider repeats an
event), and delivery / bounce / unsubscribe percentages. `GET /api/v1/marketing/report` lists the main
figures per campaign, archived ones left out. Numbers only; managers and administrators.

**Today these are mostly zero:** nothing sends e-mail yet. A percentage is `null`, not 0, until something
was sent. Opens and clicks are not tracked (ADR 0043). Lead results are not reported because nothing yet
records which campaign brought a lead in. No CSV, charts or screens.

## MKT-308: Sprint 3 security tests (2026-12-09)

Tests only: no endpoint, schema or behaviour changed. Six files under `backend/tests/db/`:

| File | What it proves |
|---|---|
| `test_marketing_security_matrix.py` | A table of every `/api/v1/marketing` operation and who may call it. Each is called as admin, both managers, an agent, support, a customer, another organisation's admin and nobody; below the group is 403, nobody is 401. A second test fails when a marketing route is not in the table, so a new endpoint needs a decision about who may use it. |
| `test_marketing_tenant_isolation.py` | Beta's campaign, segment, members, report, consent check and message preview are all 404 for alpha (and the reverse); a campaign cannot use another organisation's segment; a member must belong to the campaign's organisation; lists, the report and the dashboard counts hold nothing foreign. |
| `test_marketing_rls_app_role.py` | Seen as the real `crm_app` role (no superuser, no bypass): another organisation or no tenant sees none of what the API stored, a forged `tenant_id` on an insert is refused, nothing in the marketing tables can be deleted (delivery events only after 365 days, shown in the schema tests). |
| `test_marketing_input_tampering.py` | Every write body refuses organisation, creator, sender, approver, status, version, approval time and the frozen message words; the status route cannot skip the approval; oversized and malformed input and odd segment conditions are stopped; text with SQL in it is only text. |
| `test_marketing_no_leaks.py` | No marketing read returns an e-mail address or phone number; agents never learn a campaign's audience, template, sender, approver or rejection note. |
| `test_marketing_consent_rules.py` | Silence, a withdrawn answer and a missing address never count as a yes, a changed answer changes who can be e-mailed, being found twice cannot add up to consent, and the figures always add up. |

Checked by breaking things on purpose: opening the segment routes to a read-only role, letting a
campaign body carry unknown fields, putting an address in the consent check's answer, and making
silence count as consent in both consent checks. Each break made tests fail. (Breaking only the
record check was not caught because the ledger check is a second wall behind it.)

**Not covered:** nothing sends e-mail yet, so sending, provider callbacks and the worker are not
tested here; screens are not tested here either.

## Segment screens: company conditions (2026-12-10)

The form now holds the five company conditions (customer segment, country, region, city, industry;
region, city and industry one value per line) and shows suppressed people as left out. Before this,
saving an edit dropped them and reached more people. A segment holding a condition the screen does
not know cannot be edited there at all.

## MKT-401: the screens for Sprint 3 (Sprint 4, 2026-12-14)

Screens only: no backend, database or sending change.

| Where | What is new |
|---|---|
| Create / edit campaign | An **E-mail template** picker (active templates; a deactivated one already attached stays, marked "inactive") |
| Campaign page | **E-mail message** card (the API's preview with sample values, as plain text), people added by hand, **Manage audience** link |
| `/marketing/campaigns/{id}/audience` | Search contacts or leads, tick and add, list and remove members, and **Who could be e-mailed today** (the API's consent check). Managers and administrators only; read-only unless the campaign is a draft or scheduled |
| Marketing dashboard | **All campaigns** total (includes archived) and a link to the e-mail templates |
| E-mail template page | A preview of the saved version with sample values |

A tick list never says somebody is eligible: it repeats what the record says, and only the consent
check decides. Adding or removing people on a scheduled campaign sends it back to draft.

**Gaps in the API** (not worked around):

1. A segment or a filtered result cannot be added as members in one step.
2. Eligibility is not known before adding somebody, or per member row.
3. The member list has no search.
4. Removing a member does not exclude them if the campaign's segment also finds them.
5. Templates can only be deactivated, not archived or deleted; the list has no search or paging.
6. A campaign can be sent for approval without a template (the screen only warns).

Tests: `src/lib/campaign-audience.test.tsx`, `e2e/campaign-audience.spec.ts`.

Test results (run 2026-12-15): Vitest 1480 passed (72 files); typecheck, ESLint and Prettier (changed files) clean; `next build --webpack` passed; Playwright `campaign-audience`, `marketing`, `campaign-segments`, `segments` and `communications` 10 passed against the built app (the development web server ran out of memory on this PC). Not run: the whole Playwright suite, the backend tests (no backend change), a look at the styled pages (a webpack build in a worktree has no Tailwind).

## Sprint 4, step 1: sender address and a template at submission (2026-12-15)

The owner chose "option A" for Sprint 4: sending to the local test inbox (Mailpit) only, never to a real
provider. Nothing is sent in this step. It prepares two things the sending step needs.

**1. The organisation's postal address.** Every marketing e-mail must end with the sender's postal
address and the unsubscribe link (`sending_rules.with_footer` refuses to build a footer without an address).
- One new table `marketing_settings` (migration 0096): one row per organisation, forced row-level security,
  the application role cannot delete it, a database check on the length (10 to 500 characters).
- `GET /api/v1/marketing/settings`: people who run campaigns (`marketing:write`) read it; `PUT` changes it:
  tenant administrators only (new permission `marketing:settings:manage`). The body holds the address and
  the version the person saw (a stale version is a 409); the organisation and the person come from the token.
- The address is cleaned: lines joined with commas, no hidden characters, no web or e-mail address, at least
  one letter and one digit. Saving the same text again is refused. The audit entry says only that it changed,
  never what it says.
- The campaign message preview now prints the saved address in the footer (before: a placeholder).
- Screen: Marketing -> **Sender address** (`/marketing/settings`). Managers read it, administrators edit it.

**2. A template is required to send a campaign for approval.** The words are copied at that step, so a
campaign without a template has nothing to approve: `POST /campaigns/{id}/submit` now answers 422
`invalid_campaign` ("Choose an e-mail template before ..."). A draft can still be saved without one. The
campaign form's template field says it is required before approval (the picker itself came with MKT-401).
Campaigns approved earlier without a copy still show "no message" in the preview.

Not done in this step: nothing checks the address when a campaign is sent for approval (the sending step
refuses a campaign whose organisation has no address), no message is queued, no worker, no sending.

Test results (run 2026-12-15): backend - new `test_marketing_settings.py` 31 passed; the other marketing database tests, the security matrix, the RLS guard, migrations, API contract and role tests passed (two old tests updated for the new rules); the non-database suite 3589 passed, 1 failed (`test_roles_are_replaced_not_added`, which needs a live Keycloak admin login and fails the same way on the main checkout); 8 of 9 deliberate breaks of the new rules were caught - the survivor (another organisation's row) is also stopped by row-level security, and breaking the router's permission alone is not noticed because the service refuses the same people (both together are caught); ruff, mypy and import-linter clean. Web - Vitest 1494 passed (14 new), typecheck, ESLint, Prettier and `next build --webpack` clean; Playwright `marketing-settings`, `marketing`, `campaign-segments`, `campaign-audience` all passed against the built app (several needed a rerun on their own after the PC ran out of memory). Not run: the whole backend and Playwright suites, a look at the styled page. Development database migrated to 0096.

Tests: `tests/db/test_marketing_settings.py` (31), `src/lib/marketing-settings.test.tsx` (14),
`e2e/marketing-settings.spec.ts`; the campaign journeys `marketing.spec.ts` and
`campaign-segments.spec.ts` now choose a template.

## Sprint 4, steps 2 to 4: starting a campaign and sending it to the local inbox (2026-12-15)

Owner's option A: a campaign is only ever mailed to the **local test inbox (Mailpit)** on a developer's PC.
A real mail provider is not connected, lead attribution is not built, and nothing here can send from the
real server (see "The switch").

**The switch.** `CRM_MARKETING_LOCAL_SENDING` (default off). The server refuses to start in production with
it on. When it is on, sending also needs: a local mail server (`smtp_host` is this PC), the unsubscribe key
(`CRM_UNSUBSCRIBE_SECRET`) and a saved sender address. These are checked when a campaign starts, when it is
resumed and before every sending step, so changing a setting stops a running campaign (it is paused).
With the switch **off** (every real server) the "Start now" step only moves the status to active, exactly as
before: nothing is queued and nothing is sent. The campaign page says so in an amber note.

**Starting (step 2).** "Start now" on an approved (scheduled) campaign, in one transaction:
1. the segment's contacts are added as members (`added_via = segment`; someone already a member, even removed, stays as is);
2. everyone is checked again (address, consent on the record, consent history, blocked list);
3. each person who passes gets ONE stored message with their own words filled in, and a "queued" event;
   the others are marked skipped with the reason (no address, no consent, said no or unsubscribed). A person
   whose record has gone is marked failed;
4. the campaign becomes active and the first sending job is queued.
If nobody can be mailed, the start is refused (422 `no_reachable_recipients`) and nothing changes. Also refused:
no sender address (422 `postal_address_missing`), more than `CRM_MARKETING_MAX_RECIPIENTS` people (2,000), a
stale version (409). Only managers and administrators may start.

**Sending (step 3).** The worker job `marketing.send_batch` is one limited step: at most
`CRM_MARKETING_BATCH_SIZE` messages (50), never at night (India time 21:00 to 08:00, then it waits until 08:00),
never above the hourly and daily allowance (`CRM_MARKETING_HOURLY_LIMIT` 200, `_DAILY_LIMIT` 1,000), then it
asks for the next step after `CRM_MARKETING_BATCH_PAUSE_SECONDS` (30). Before each e-mail the person is checked
**once more**: if they withdrew or unsubscribed after the start, their message is "suppressed", not sent.
Each e-mail carries the stored words, a footer with the sender address and an unsubscribe link, and the
one-click `List-Unsubscribe` / `List-Unsubscribe-Post` headers (RFC 8058). The footer and the signed link are
added at the moment of sending, so the stored message has the words only.
- Mail server down: the messages stay queued and the step is tried again in 5 minutes.
- Refused by the mail server: that message fails with code `rejected`; the others go on.
- Pause (status "paused") stops sending; "continue" queues the work again. Finishing a campaign early
  ("completed") never sends what is still queued: those messages end as failed with `campaign_stopped`.
- When nothing is left queued the campaign becomes completed. A step that gives up for good pauses the campaign.
- Known limit: a crash between handing a mail to the server and saving the result could repeat at most one batch.

**Screens (step 4).** The campaign page has a **Sending and results** card (managers and administrators):
numbers of messages by state (waiting, sent, delivered, bounced, failed, left out at the last check), the reasons
people got no message, and the amber note when this server does not send. The members and consent-check
screens already existed (MKT-401, `/marketing/campaigns/{id}/audience`). `GET /marketing/campaigns/{id}/report`
gained `sending_available` and `sending_note`.

**What was not done / checked.** No real mail provider, no lead attribution, no delivery webhooks (a "sent" message
stays "sent"). The Playwright journey `e2e/marketing-sending.spec.ts` (run with `E2E_MARKETING_SENDING=1`, the API
started with the switch on and an unsubscribe key, the worker given the same key) mails a real e-mail into the local
inbox and checks the footer and both unsubscribe headers. It found a real fault: Python wrapped the long signed
`List-Unsubscribe` value as a MIME "encoded word", which mail programs do not decode, so the one-click button would not
have worked; `app/core/mail.py` now allows lines up to the RFC limit of 998 characters (test added).

Tests: `tests/db/test_marketing_sending.py` (20), `src/lib/campaign-results.test.tsx` (8).

## Not in Sprint 1

Sending anything, templates (they will come from the Communication Center, ADR 0012),
consent and unsubscribe handling (contacts already store `email_consent`), SMS / WhatsApp / social channels, SAP,
campaign results and reports, AI features.
