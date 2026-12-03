# Architecture Decision Records (ADRs)

An ADR is a short document that records **one important decision**: the situation, the choice,
and its consequences. They explain *why* the project looks the way it does.

Rules:

- One decision per file, numbered: `NNNN-short-title.md`.
- Never rewrite an accepted ADR. If a decision changes, write a new ADR that supersedes it and
  mark the old one `Superseded by ADR NNNN`.
- Decisions marked **[ADR]** in [architecture.md](../../architecture.md) need an ADR and owner approval to change.

| # | Title | Status |
|---|---|---|
| [0001](0001-modular-monolith.md) | Start as a modular monolith | Accepted |
| [0002](0002-tenant-from-crm-user-mapping.md) | Tenant from CRM user mapping, not a token claim | Accepted |
| [0003](0003-ai-assistant-foundations.md) | AI assistant: Claude API, local embeddings + pgvector, prerequisites first | Accepted |
| [0004](0004-user-onboarding.md) | User onboarding: admin-created users, portal invitations, sign-up with approval | Accepted |
| [0005](0005-file-storage-outbox-worker.md) | S3 file storage (SeaweedFS), outbox + worker, e-mailed quote PDFs | Accepted |
| [0006](0006-domain-events-notifications-workflows.md) | Domain events, notifications and workflow rules | Accepted |
| [0007](0007-online-deployment.md) | Online deployment (Netlify for the web app, hosting for the rest) | Accepted |
| [0008](0008-teams-visibility.md) | Teams and team-scoped visibility | Accepted |
| [0009](0009-row-level-security.md) | PostgreSQL Row-Level Security as defence in depth | Accepted (staged) |
| [0010](0010-knowledge-search-pgvector-embeddings.md) | Knowledge search: pgvector image, embedding model and index | Accepted |
| [0011](0011-chunking-and-hybrid-search.md) | Chunking and hybrid search: starting settings | Accepted |
| [0012](0012-communication-center.md) | Communication Center: one-to-one e-mail, templates, conversation history | Accepted |
| [0013](0013-public-chat-save-lead.md) | Public website chat that saves real-estate leads (BP-01) | Accepted |
| [0014](0014-agent-action-approvals.md) | Approval queue for AI-proposed actions (BP-05) | Accepted |
| [0015](0015-crm-mcp-server-standard.md) | A standard CRM MCP server for IDEs and workplace agents (BP-11) | Accepted |
| [0016](0016-agent-registry-budgets-kill-switch.md) | Agent registry, monthly token budgets and a kill switch (BP-14) | Accepted |
| [0017](0017-sentinel-action-verifier.md) | Sentinel: rule-based second check on AI proposals and input screening (BP-21) | Accepted |
| [0018](0018-verification-artifacts-and-injection-defences.md) | Verification artifacts and the ForcedLeak / BodySnatcher defences (BP-29) | Accepted |
| [0019](0019-live-web-check-rera-and-company.md) | Live web check of a RERA number or a company (BP-15) | Accepted; Amendment A (form search, AP RERA) accepted 2026-11-09; Amendment B (host from the lead, BP-02) accepted 2026-11-10 |
| [0020](0020-mcp-propose-tools.md) | Propose-only tools in the CRM MCP server (BP-11, step MCP5) | Accepted |
| [0021](0021-one-host-deployment.md) | One-host deployment: API, worker, database and sign-in on one server (CRM-112; amends 0007) | Accepted |
| [0022](0022-lead-agent-langgraph.md) | An optional lead agent built with LangGraph (CRM-114) | Proposed |
| [0023](0023-live-voice-assistant.md) | Live voice mode for the staff AI Assistant (Phase 20c) | Accepted |
| [0024](0024-deal-desk-and-account-research.md) | Deal desk: several AI reviewers on one deal, plus parallel account research (CRM-114) | Accepted |
| [0025](0025-direct-uploads-signed-links.md) | Large files go straight to the file store through short-lived signed links | Accepted |
| [0026](0026-lead-company-enrichment.md) | One-click company details on a lead from the company's own website (BP-02) | Accepted |
| [0027](0027-hindi-telugu-voice-lead-capture.md) | Hindi and Telugu voice lead capture on the website chat | Accepted |
| [0028](0028-buyer-memory.md) | Buyer memory: every detail labelled a fact, an assumption or a gap | Accepted |
| [0029](0029-site-visit-brief.md) | The rep's brief before a site visit | Accepted |
| [0030](0030-call-recordings-clear-audio.md) | Call recordings: clear audio and transcripts in Hinglish and Telugu | Accepted |
| [0031](0031-upi-payments-razorpay.md) | UPI payments on invoices through Razorpay payment links (BP-17) | Accepted |
| [0032](0032-branded-proposal-decks.md) | Branded proposal decks from a quote | Accepted |
| [0033](0033-call-highlight-clips.md) | Highlight clips from recorded sales calls (BP-25) | Accepted |
| [0034](0034-no-code-agent-builder.md) | A no-code agent builder for administrators (BP-18, second half) | Accepted |
| [0035](0035-call-notes-deal-checklist.md) | Call notes and a deal checklist (BANT or MEDDIC) from a call transcript | Accepted |
| [0036](0036-automatic-follow-up-messages.md) | Automatic follow-up messages: drafted by the system, sent only after approval (owner list, item 13) | Accepted |
| [0037](0037-deal-risk-forecast.md) | Deal risk forecast: a transparent score with plain reasons | Accepted |
| [0038](0038-live-voice-receptionist.md) | A live Telugu and Hindi voice receptionist (browser first, phone number later) | Accepted |
| [0039](0039-property-photo-enhancer.md) | Property photo enhancer (honest enhancement, original kept) | Accepted |
| [0040](0040-upi-reserve-pay-rules.md) | UPI reserve-pay rules: token / booking amount to hold a property | Accepted |
| [0041](0041-avatar-video-briefs.md) | Avatar video briefs: the CRM writes the brief, a person or a tool makes the video | Accepted |
| [0042](0042-bulk-account-research.md) | Research up to 100 accounts at once (a batch of account briefs) | Accepted |
| [0043](0043-marketing-foundation.md) | Marketing foundation: members, messages, delivery events, a consent ledger and lead attribution | Accepted |
