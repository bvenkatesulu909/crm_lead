/**
 * Marketing campaigns (Sprint 1): types, labels and the status steps the screens offer.
 *
 * Everything here is display only. The API decides who may do what and which status moves are
 * legal (backend/app/modules/marketing/rules.py); a button shown here can still be refused.
 */

export const CAMPAIGN_STATUSES = [
  "draft",
  "pending_approval",
  "scheduled",
  "active",
  "paused",
  "completed",
  "archived",
] as const;
export type CampaignStatus = (typeof CAMPAIGN_STATUSES)[number];

export type Campaign = {
  id: string;
  name: string;
  description: string | null;
  channel: string;
  status: CampaignStatus;
  start_date: string | null;
  end_date: string | null;
  created_by: string;
  archived_at: string | null;
  version: number;
  created_at: string;
  updated_at: string;
  /** Approval. Empty for sales agents, who never see who asked or approved. */
  submitted_by?: string | null;
  submitted_at?: string | null;
  approved_by?: string | null;
  approved_at?: string | null;
  /** Why the last approval request was rejected (kept until the next request). */
  decision_note?: string | null;
  /** The audience. Empty for sales agents (they never see segments) and when none is chosen. */
  segment_id: string | null;
  segment_name: string | null;
  segment_archived: boolean;
  /** The message text, hidden from sales agents in the same way. */
  template_id: string | null;
  template_name: string | null;
  template_inactive: boolean;
};

/** The campaign's e-mail as the API fills it in (nothing is sent). */
export type CampaignMessagePreview = {
  subject: string;
  body: string;
  /** Placeholders that had no value and were left empty. */
  missing: string[];
  /** True: the words sent for approval. False: the template as it is now. */
  frozen: boolean;
};

export type CampaignPage = {
  items: Campaign[];
  total: number;
  limit: number;
  offset: number;
};

export type CampaignChannel = { code: string; available: boolean };

export type CampaignSummary = {
  total: number;
  by_status: Partial<Record<CampaignStatus, number>>;
  channels: CampaignChannel[];
};

export const CAMPAIGN_STATUS_LABELS: Record<CampaignStatus, string> = {
  draft: "Draft",
  pending_approval: "Waiting for approval",
  scheduled: "Scheduled",
  active: "Active",
  paused: "Paused",
  completed: "Completed",
  archived: "Archived",
};

/** Tailwind classes of the status badge: colour is never the only signal (the label is shown). */
export const CAMPAIGN_STATUS_STYLE: Record<CampaignStatus, string> = {
  draft: "bg-slate-100 text-slate-700",
  pending_approval: "bg-violet-100 text-violet-800",
  scheduled: "bg-sky-100 text-sky-800",
  active: "bg-emerald-100 text-emerald-800",
  paused: "bg-amber-100 text-amber-900",
  completed: "bg-indigo-100 text-indigo-800",
  archived: "bg-slate-200 text-slate-600",
};

export const CAMPAIGN_STATUS_HINTS: Record<CampaignStatus, string> = {
  draft: "Being prepared. Only managers and administrators can see it.",
  pending_approval:
    "Sent for approval. A different sales manager must approve it before it can run.",
  scheduled: "Approved and planned to start on its start date.",
  active: "Running. The whole sales team can see it.",
  paused: "Stopped for now. It can be resumed.",
  completed: "Finished. It can only be archived.",
  archived: "Put away. An administrator can restore it as a draft.",
};

const CHANNEL_LABELS: Record<string, string> = {
  email: "E-mail",
  sms: "SMS",
  whatsapp: "WhatsApp",
  social_media: "Social media",
};

/** A readable channel name; a code this screen does not know yet is shown as it is. */
export const channelLabel = (code: string) => CHANNEL_LABELS[code] ?? code;

export type CampaignStep = {
  target: CampaignStatus;
  label: string;
  title: string;
  description: string;
  variant: "primary" | "secondary" | "danger";
  /** Needs the archive right (administrators). */
  admin?: boolean;
};

const STEPS: Record<CampaignStatus, CampaignStep[]> = {
  draft: [
    {
      // Not a plain status move: it runs the "send for approval" action (see the page).
      target: "pending_approval",
      label: "Send for approval",
      title: "Send this campaign for approval?",
      description:
        "It needs a start date and an audience. A different sales manager must approve it before it can be scheduled or started. You cannot edit it while it waits.",
      variant: "primary",
    },
    {
      target: "archived",
      label: "Archive",
      title: "Archive this campaign?",
      description:
        "It disappears from the lists. An administrator can restore it later.",
      variant: "secondary",
      admin: true,
    },
  ],
  pending_approval: [
    {
      target: "draft",
      label: "Withdraw",
      title: "Withdraw this request?",
      description: "It goes back to draft and can be edited again.",
      variant: "secondary",
    },
  ],
  scheduled: [
    {
      target: "active",
      label: "Start now",
      title: "Start this campaign now?",
      description: "From now on the whole sales team can see it.",
      variant: "primary",
    },
    {
      target: "draft",
      label: "Back to draft",
      title: "Move back to draft?",
      description:
        "It is no longer scheduled and loses its approval. It must be sent for approval again.",
      variant: "secondary",
    },
    {
      target: "archived",
      label: "Archive",
      title: "Archive this campaign?",
      description:
        "It disappears from the lists. An administrator can restore it later.",
      variant: "secondary",
      admin: true,
    },
  ],
  active: [
    {
      target: "paused",
      label: "Pause",
      title: "Pause this campaign?",
      description: "Sales agents will no longer see it until it is resumed.",
      variant: "secondary",
    },
    {
      target: "completed",
      label: "Mark completed",
      title: "Mark this campaign as completed?",
      description: "A completed campaign cannot be started again.",
      variant: "primary",
    },
  ],
  paused: [
    {
      target: "active",
      label: "Resume",
      title: "Resume this campaign?",
      description: "The whole sales team can see it again.",
      variant: "primary",
    },
    {
      target: "completed",
      label: "Mark completed",
      title: "Mark this campaign as completed?",
      description: "A completed campaign cannot be started again.",
      variant: "secondary",
    },
  ],
  completed: [
    {
      target: "archived",
      label: "Archive",
      title: "Archive this campaign?",
      description:
        "It disappears from the lists. An administrator can restore it later.",
      variant: "secondary",
      admin: true,
    },
  ],
  archived: [
    {
      target: "draft",
      label: "Restore as draft",
      title: "Restore this campaign as a draft?",
      description: "It comes back to the lists as a draft.",
      variant: "primary",
      admin: true,
    },
  ],
};

/** The steps to offer for a campaign in `status` (display only). */
export function campaignSteps(
  status: CampaignStatus,
  can: { write: boolean; archive: boolean },
): CampaignStep[] {
  if (!can.write) return [];
  return STEPS[status].filter((step) => !step.admin || can.archive);
}

/**
 * May this person decide on the request? Display only. Nobody approves what they sent
 * themselves; the API and the database enforce it.
 */
export function canDecide(
  campaign: Pick<Campaign, "status" | "submitted_by">,
  me: { user_id: string | null },
  approver: boolean,
): boolean {
  return (
    approver &&
    campaign.status === "pending_approval" &&
    campaign.submitted_by !== me.user_id
  );
}

/** Can the details of a campaign in this state still be edited? (The API checks again.) */
export const isEditable = (status: CampaignStatus) =>
  status === "draft" ||
  status === "scheduled" ||
  status === "active" ||
  status === "paused";

/** "1 Nov 2026 – 30 Nov 2026", or what is known so far. */
export function campaignPeriod(
  campaign: Pick<Campaign, "start_date" | "end_date">,
  format: (iso: string) => string,
): string {
  const { start_date: start, end_date: end } = campaign;
  if (start && end) return `${format(start)} – ${format(end)}`;
  if (start) return `From ${format(start)}`;
  if (end) return `Until ${format(end)}`;
  return "No dates set";
}

// --- Campaign audience (MKT-401) ------------------------------------------------------------

export const MEMBER_STATUSES = [
  "pending",
  "sent",
  "failed",
  "skipped",
  "removed",
] as const;
export type MemberStatus = (typeof MEMBER_STATUSES)[number];

export const MEMBER_STATUS_LABELS: Record<MemberStatus, string> = {
  pending: "Waiting",
  sent: "Sent",
  failed: "Failed",
  skipped: "Left out",
  removed: "Removed",
};

/** A member may be taken out in these states (the API checks again). */
export const isRemovable = (status: MemberStatus) =>
  status === "pending" || status === "skipped" || status === "failed";

/** People can be added or removed only before the campaign runs (the API checks again). */
export const isAudienceEditable = (status: CampaignStatus) =>
  status === "draft" || status === "scheduled";

export type CampaignMember = {
  id: string;
  campaign_id: string;
  contact_id: string | null;
  lead_id: string | null;
  /** Empty when the record can no longer be read. */
  name: string | null;
  status: MemberStatus;
  added_via: "segment" | "manual" | "lead_capture";
  skip_reason: string | null;
  created_at: string;
};

export type CampaignMemberPage = {
  items: CampaignMember[];
  total: number;
  limit: number;
  offset: number;
};

/** Why the API would not write to somebody. An unknown code is shown as it is. */
const REASON_LABELS: Record<string, string> = {
  no_record: "Record not available",
  no_email: "No e-mail address",
  consent_unknown: "No consent recorded",
  consent_withdrawn: "Consent withdrawn",
  suppressed: "On the blocked list",
  bounced: "E-mail bounced",
};
export const reasonLabel = (code: string) => REASON_LABELS[code] ?? code;

/**
 * What the person's own record says, shown before they are added. It is NOT a decision on
 * whether they can be e-mailed: only the API's consent check decides that.
 */
export function recordConsentText(
  email: string | null,
  consent: string | undefined,
): string {
  if (!email) return "No e-mail address";
  if (consent === "granted") return "Record says: agreed to e-mail";
  if (consent === "withdrawn") return "Record says: consent withdrawn";
  return "No consent recorded";
}

export type ConsentCheck = {
  total: number;
  reachable: number;
  reasons: Record<string, number>;
  items: {
    contact_id: string | null;
    lead_id: string | null;
    name: string | null;
    reachable: boolean;
    reason: string | null;
  }[];
  limit: number;
  offset: number;
};

/** The part of the campaign's figures this screen uses. */
export type CampaignFigures = {
  members: {
    total: number;
    by_status: Partial<Record<MemberStatus, number>>;
    skip_reasons?: Record<string, number>;
  };
  /** Messages by status (queued, sent, failed, ...). */
  messages?: Record<string, number>;
  /** Whether this server would e-mail the campaign, and if not, why (plain words). */
  sending_available?: boolean;
  sending_note?: string | null;
};

/** What each message status means to a person reading the results. */
export const MESSAGE_STATUS_LABELS: Record<string, string> = {
  queued: "Waiting to be sent",
  sending: "Being sent",
  sent: "Sent",
  delivered: "Delivered",
  bounced: "Bounced",
  failed: "Not sent (failed)",
  suppressed: "Left out at the last check",
};

/** Why a person in the audience got no message. */
export const SKIP_REASON_LABELS: Record<string, string> = {
  no_email: "No e-mail address",
  consent_unknown: "No consent on record",
  consent_withdrawn: "Said no or unsubscribed",
  bounced: "Address bounced",
};

/** The message rows worth showing, in the order a person expects, with counts above zero only. */
export function messageRows(
  messages: Record<string, number> | undefined,
): { status: string; label: string; count: number }[] {
  const order = [
    "queued",
    "sending",
    "sent",
    "delivered",
    "bounced",
    "failed",
    "suppressed",
  ];
  const found = messages ?? {};
  return order
    .filter((status) => (found[status] ?? 0) > 0)
    .map((status) => ({
      status,
      label: MESSAGE_STATUS_LABELS[status] ?? status,
      count: found[status],
    }));
}

/** The organisation's marketing settings: the postal address in every footer (none saved = null). */
export type MarketingSettings = {
  postal_address: string | null;
  version: number;
};
