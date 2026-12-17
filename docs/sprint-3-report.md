# Sprint 3 report: marketing campaign management (backend)

Written 2026-12-10, updated 2026-12-12. Detail for each task is in [marketing.md](marketing.md).

## 1. Where it stands

| Task | What | State |
|---|---|---|
| MKT-301 | Campaign create, read, change, archive | Built before this sprint's work began (pull request 246); kept |
| MKT-302 | Lifecycle with approval by a different manager | Built before this sprint's work began (pull request 246); kept |
| MKT-303 | Campaign members | Merged (248) |
| MKT-304 | Audience filters and the list of who matches | Merged (249) |
| MKT-305 | Keep the approved words, preview the message | Merged (250) |
| MKT-306 | One consent rule everywhere | Merged (251) |
| fix | Converting a lead lost the consent history | Merged (252) |
| MKT-307 | Campaign figures | Merged (253) |
| MKT-308 | Security tests | Merged (254) |
| fix | Segment screens: editing could drop company filters and widen the audience | Merged (255) |

**Nothing sends e-mail.** The staging server has none of Sprint 3.

## 2. APIs

All under `/api/v1/marketing` unless shown. "Managers" means sales managers and tenant administrators.

| Method and path | What | Who |
|---|---|---|
| GET `/summary` | Dashboard counts | Managers; agents count active campaigns only |
| GET `/campaigns`, GET `/campaigns/{id}` | List and read | Managers; agents see active only |
| POST `/campaigns`, PATCH `/campaigns/{id}` | Create (always a draft) and change | Managers |
| POST `/campaigns/{id}/status` | Withdraw, start, pause, finish; archive and restore | Managers; archive and restore: administrators |
| POST `/campaigns/{id}/submit` | Send for approval | Managers |
| POST `/campaigns/{id}/approve`, `/reject` | Decide (never your own) | Sales managers only |
| GET, POST `/campaigns/{id}/members` | List, add contacts and leads | Managers |
| GET `/campaigns/{id}/members/{member_id}`, POST `.../remove` | Read, remove (row kept) | Managers |
| GET `/campaigns/{id}/message-preview` | The e-mail with sample values or for one contact | Managers |
| GET `/campaigns/{id}/consent-check` | Who would be reached today, and why not | Managers |
| GET `/campaigns/{id}/report`, GET `/report` | Figures (numbers only) | Managers |
| GET, POST `/segments`, GET, PATCH `/segments/{id}`, POST `.../archive` | Saved audiences | Managers |
| POST `/segments/preview`, GET `/segments/{id}/people` | Counts, and who matches | Managers |
| GET `/suppressions`, POST `/suppressions/check`, POST `/suppressions/{id}/lift` | Do-not-mail list | Administrators |
| GET, POST `/api/v1/public/unsubscribe/{token}` | Unsubscribe from a signed link | Anyone holding the link |

### Examples

Create a campaign:

```json
POST /api/v1/marketing/campaigns
{"name": "Diwali offer", "channel": "email", "start_date": "2026-12-20"}
```

Save an audience:

```json
POST /api/v1/marketing/segments
{"name": "Vijayawada enterprise", "conditions": {"cities": ["Vijayawada"], "account_segments": ["enterprise"]}}
```

Add members (`<id>` stands for a real record id):

```json
POST /api/v1/marketing/campaigns/<id>/members
{"contact_ids": ["<id>"], "lead_ids": ["<id>"]}
-> {"added": 2, "restored": 0, "already_members": 0}
```

Consent check (names, never addresses):

```json
GET /api/v1/marketing/campaigns/<id>/consent-check
-> {"total": 2, "reachable": 1, "reasons": {"consent_unknown": 1},
    "items": [{"contact_id": "<id>", "lead_id": null, "name": "Asha Rao", "reachable": true, "reason": null}],
    "limit": 25, "offset": 0}
```

## 3. Rules and services

- **Statuses:** draft, pending_approval, scheduled, active, paused, completed, archived. `scheduled` is
  reached only through approval by a different sales manager; the database also refuses self-approval.
  Editing a scheduled campaign or its members sends it back to draft.
- **Consent:** to be reached a person needs a usable address, a "granted" record, a "granted" newest
  ledger answer and no suppression. Anything else is a "no", with a reason.
- **Approved words:** submitting copies the template's subject and text onto the campaign (migration 0095).
- **Code** (`backend/app/modules/marketing/`): `service`, `member_service`, `segment_service`,
  `report_service`, `consent_check`, `send_gate`, with `segment_router`, `member_router`, `router`.
  Other modules are reached only through their `api.py` (import-linter enforces it).
- **Permissions:** `marketing:read` (administrators, managers, agents), `marketing:write`
  (administrators, managers), `marketing:approve` (sales managers), `marketing:archive`
  (administrators). Support staff and portal customers have none.

## 4. Tenant isolation

Every marketing table carries `tenant_id` with forced row-level security. The organisation comes only
from the verified token. Another organisation's record is 404, and a campaign, member and message must
belong together by database keys. This is tested through the API and as the real `crm_app` role.

## 5. Tests and results

| What | Result |
|---|---|
| MKT-303 members | 21 passed |
| MKT-304 audience / contact consent fix | 17 / 4 passed |
| MKT-305 message copy | 9 passed |
| MKT-306 consent check | 6 passed |
| Lead conversion fix | 8 passed |
| MKT-307 report | 6 passed |
| MKT-308 security (six files) plus the API contract | 117 passed |

These are local runs on private test databases. The full backend suite runs in CI on each pull request;
it passed on every merged one, including 253, 254 and 255.

Protections were broken on purpose in several tasks to show the tests notice. For MKT-308 the four breaks
were all caught; breaking only one of the two consent checks was not, because the other still held.

Problems found and fixed during the sprint: creating a contact with a company and a consent answer
failed with a server error; converting a lead lost the consent history.

## 6. Limitations

- **Segment screens** (fixed in 255): the form now has the company filters, the counts show the
  `suppressed` reason, and a segment with a condition the screen does not know cannot be edited there.
  Checked with unit tests and, on 2026-12-12, two Playwright journeys in a real browser (both pass; the
  older one failed once on its first run and passed on re-run). The styled look of the form was not checked.
- No postal address is stored; a preview shows a placeholder. Sending needs a real one.
- A template is optional when submitting, and no screen can pick one. Campaigns approved before
  migration 0095 have no saved copy.
- The audience is worked out when asked, not frozen at approval.
- Report figures are mostly zero because nothing is sent. Opens and clicks are not tracked.
- Nothing records which campaign brought a lead in.
- Contacts converted from leads before the fix have no consent history (not backfilled).
- The consent check reads every matching contact; it has not been tried with large audiences.
- Not tested: sending, provider callbacks, the sending worker, the marketing screens for these features.

## 7. Remaining tasks to close Sprint 3

1. Update the status section of `CLAUDE.md` for Sprint 3.
2. Decide whether to put Sprint 3 on staging. It adds migrations up to 0095, and the server also needs any
   earlier marketing migrations it does not have yet.

## 8. Proposed Sprint 4 backlog (needs your approval)

| Order | Item |
|---|---|
| 1 | ~~Segment screens: new filters and the `suppressed` reason~~ (done, 255) |
| 2 | Postal address setting; require a template at submission, with a picker |
| 3 | Queue messages from members and the segment at start, re-checking consent for each |
| 4 | Sending worker to the local test inbox (Mailpit) only, with limits, quiet hours, pause and cancel |
| 5 | Member, consent-check and report screens |
| 6 | Lead attribution to a campaign |
| 7 | A real e-mail provider and its signed callbacks (needs your account and an architecture decision) |

Still out of scope unless you say otherwise: WhatsApp, SMS, SAP and AI-written campaigns.
