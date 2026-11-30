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

## Not in Sprint 1

Sending anything, segments and audiences, templates (they will come from the Communication Center, ADR 0012),
consent and unsubscribe handling (contacts already store `email_consent`), SMS / WhatsApp / social channels, SAP,
campaign results and reports, AI features.
