/**
 * Marketing campaigns (Sprint 1): types, labels and the status steps the screens offer.
 *
 * Everything here is display only. The API decides who may do what and which status moves are
 * legal (backend/app/modules/marketing/rules.py); a button shown here can still be refused.
 */

export const CAMPAIGN_STATUSES = [
  "draft",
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
  /** The audience. Empty for sales agents (they never see segments) and when none is chosen. */
  segment_id: string | null;
  segment_name: string | null;
  segment_archived: boolean;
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
  scheduled: "Scheduled",
  active: "Active",
  paused: "Paused",
  completed: "Completed",
  archived: "Archived",
};

/** Tailwind classes of the status badge: colour is never the only signal (the label is shown). */
export const CAMPAIGN_STATUS_STYLE: Record<CampaignStatus, string> = {
  draft: "bg-slate-100 text-slate-700",
  scheduled: "bg-sky-100 text-sky-800",
  active: "bg-emerald-100 text-emerald-800",
  paused: "bg-amber-100 text-amber-900",
  completed: "bg-indigo-100 text-indigo-800",
  archived: "bg-slate-200 text-slate-600",
};

export const CAMPAIGN_STATUS_HINTS: Record<CampaignStatus, string> = {
  draft: "Being prepared. Only managers and administrators can see it.",
  scheduled: "Planned to start on its start date.",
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
      target: "scheduled",
      label: "Schedule",
      title: "Schedule this campaign?",
      description:
        "It needs a start date. It will be shown to the team once it is started.",
      variant: "primary",
    },
    {
      target: "active",
      label: "Start now",
      title: "Start this campaign now?",
      description:
        "From now on the whole sales team can see it. Nothing is sent in this version.",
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
      description: "It is no longer scheduled.",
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
