# ADR 0043 — Marketing foundation: members, messages, delivery events, a consent ledger and lead attribution

- **Status:** Accepted (2026-12-02). The owner said to start the implementation after reading the proposal; the
  five recommended answers in section 6 therefore apply.
- **Date:** 2026-12-02
- **Deciders:** Project owner
- **Depends on:** ADR 0012 (Communication Center: templates and one-to-one e-mail live in `communications`; marketing
  reuses the templates; consent rule), ADR 0009 (row-level security), ADR 0005 and 0006 (outbox, worker, domain events),
  Marketing Sprints 1 to 2c (campaigns, segments, audience on a campaign)
- **Amends:** nothing. ADR 0012's decision 3 (no second template system) is kept.

## 1. The problem

Campaigns and segments exist, but a campaign cannot yet hold its **recipients**, keep the **messages** it made, record
what happened to each one, or prove **who agreed to be written to**. Those four things must exist, with their rules in
the database, before any sending is built. This ADR covers the tables only: **no provider, no sending job, no API,
no screens**.

## 2. What already exists and is reused, not duplicated

| Need | Existing | Decision |
|---|---|---|
| Campaigns, segments | `campaigns`, `segments` | unchanged |
| E-mail templates | `email_templates` (`communications`) | reused; **no marketing template table** |
| Current e-mail consent | `contacts.email_consent` + `email_consent_at` | kept as the current answer, kept in step with the ledger |
| One-to-one e-mail history | `email_messages` | untouched: bulk rows would flood every contact's timeline |
| Lead source | `leads.source` (free text) | kept; a campaign link is added beside it |

## 3. Decisions

1. **`campaign_members`** - one row per recipient (a contact or a lead, exactly one) per campaign. It is a **frozen
   copy** of the audience made when the campaign starts, so later changes to a contact or a segment never change a
   running campaign. A member is never deleted: it is marked `removed`. A member that cannot be written to is
   `skipped` with a reason code (`no_email`, `consent_unknown`, `consent_withdrawn`, `bounced`).
2. **`marketing_messages`** - one row per member per channel, with the rendered subject and body, the recipient address
   (stored plainly, like `email_messages`), a status, the provider's name and message id (empty until a provider
   exists) and the template it came from. **`channel` is a shape check only** (`^[a-z_]{2,30}$`), like campaigns, so
   WhatsApp, SMS and social media need a rules change, not a migration; only `email` is allowed by the application.
   The member must belong to the same campaign (a three-column key), so a message can never point at another
   campaign's member.
3. **`marketing_delivery_events`** - what happened to a message (`queued`, `sent`, `delivered`, `bounced`,
   `complained`, `unsubscribed`, `failed`). **Insert-only** (a trigger refuses every UPDATE and any DELETE younger than
   365 days, and the application role has no UPDATE or TRUNCATE). A provider event id is unique per message, so a
   repeated webhook is ignored. Opens and clicks are **not** recorded: they track people without a need.
4. **`communication_consents`** - an **append-only ledger** per person and channel: `granted` or `withdrawn`, where it
   was recorded (`contact_form`, `import`, `website_chat`, `phone`, `email_reply`, `unsubscribe_link`, `staff`,
   `migration`), by whom and when. "Unknown" is the absence of a row. The newest row is the current answer. It lives in
   `communications` (which already enforces consent for sending); marketing will read it through that module's
   `api.py`. Existing contacts with a granted or withdrawn answer get one starting row (`migration`, dated with their
   own consent date). **Not in this step:** the writer that keeps `contacts.email_consent` and the ledger in step on
   every change - until it exists, nothing reads the ledger.
5. **Lead attribution** - a nullable `leads.source_campaign_id` (composite foreign key to `campaigns`), so a lead can say
   which campaign brought it in. `leads.source` is unchanged.

Every new table has `tenant_id`, forced row-level security, a tenant policy, composite foreign keys (the database
refuses another organisation's row) and **no DELETE** for the application role.

## 4. Extensibility

Nothing in a column or constraint names e-mail except the allowed-values list in application code. A new channel is a
change to `IMPLEMENTED_CHANNELS` plus its own provider; consent, members, messages and events are already per channel.

## 5. Not in this step

A real e-mail provider (only a fake one is planned, with Mailpit in development), the sending job, unsubscribe links,
the consent writer, APIs, screens, opens and clicks, and exposing `source_campaign_id` on the lead screens.

## 6. The owner's questions and the answers used

1. Ledger beside the contact field, kept in step in one transaction, backfilled - **yes** (the writer comes next).
2. Frozen audience copy when a campaign starts - **yes**.
3. Plain recipient address on messages - **yes**, same retention as other messages.
4. Consent in `communications` - **yes**.
5. An ADR first - **this document**.
