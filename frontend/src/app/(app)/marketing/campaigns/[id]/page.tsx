import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import type { ReactNode } from "react";

import { CampaignActions } from "@/components/campaign-actions";
import { CampaignApproval } from "@/components/campaign-approval";
import { CampaignResultsCard } from "@/components/campaign-results-card";
import { CampaignMessageCard } from "@/components/campaign-message-card";
import { CampaignStatusBadge } from "@/components/campaign-view";
import { AudienceSummary } from "@/components/segment-views";
import { Card, Forbidden, SuccessAlert } from "@/components/ui";
import { ApiError } from "@/lib/api-error";
import { formatDate, formatDateTime } from "@/lib/format";
import {
  CAMPAIGN_STATUS_HINTS,
  campaignPeriod,
  canDecide,
  channelLabel,
  isEditable,
  type Campaign,
  type CampaignFigures,
  type CampaignMessagePreview,
  type CampaignStatus,
} from "@/lib/marketing";
import {
  canApproveMarketing,
  canArchiveMarketing,
  canReadMarketing,
  canWriteMarketing,
} from "@/lib/permissions";
import type { Segment } from "@/lib/segments";
import { apiFetch, getMe } from "@/lib/server/api";

import { approveCampaign, campaignStep, rejectCampaign } from "../../actions";

export const metadata: Metadata = { title: "Campaign" };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const DONE: Record<string, string> = {
  created: "The campaign was created as a draft.",
  updated: "Your changes were saved.",
  draft: "The campaign is a draft.",
  submitted: "Sent for approval. A different sales manager must now decide.",
  approved: "Approved. The campaign is scheduled.",
  rejected: "Rejected. The campaign is a draft again, with your reason.",
  scheduled: "The campaign is scheduled.",
  started: "The campaign is active. The whole sales team can see it.",
  paused: "The campaign is paused.",
  completed: "The campaign is completed.",
  archived: "The campaign was archived.",
};

export default async function CampaignPage({
  params,
  searchParams,
}: PageProps<"/marketing/campaigns/[id]">) {
  const [{ id }, query] = await Promise.all([params, searchParams]);
  if (!UUID.test(id)) notFound();
  const me = await getMe();
  if (!canReadMarketing(me)) return <Forbidden />;
  let campaign: Campaign;
  try {
    // A campaign an agent may not see (anything but active) is "not found" for them.
    campaign = await apiFetch<Campaign>(`/marketing/campaigns/${id}`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
    if (error instanceof ApiError && error.status === 403) return <Forbidden />;
    throw error;
  }
  const done = typeof query.done === "string" ? DONE[query.done] : undefined;
  const can = {
    write: canWriteMarketing(me),
    archive: canArchiveMarketing(me),
  };
  // One Server Action per target status, bound to this campaign and the version shown here.
  const step = (target: CampaignStatus) =>
    campaignStep.bind(null, campaign.id, campaign.version, target);
  const act = {
    draft: step("draft"),
    pending_approval: step("pending_approval"),
    scheduled: step("scheduled"),
    active: step("active"),
    paused: step("paused"),
    completed: step("completed"),
    archived: step("archived"),
  };

  // The audience's numbers, for people who may change campaigns. The campaign page still works
  // when they cannot be loaded (for example the segment was archived: the API still answers).
  const audience =
    can.write && campaign.segment_id
      ? await apiFetch<Segment>(
          `/marketing/segments/${campaign.segment_id}`,
        ).catch(() => null)
      : null;
  // A copy taken at approval can be shown even if the template changed since.
  const preview =
    can.write && campaign.template_id
      ? await apiFetch<CampaignMessagePreview>(
          `/marketing/campaigns/${campaign.id}/message-preview`,
        ).catch(() => null)
      : null;
  // How many people were added by hand. The page works without it.
  const figures = can.write
    ? await apiFetch<CampaignFigures>(
        `/marketing/campaigns/${campaign.id}/report`,
      ).catch(() => null)
    : null;
  const decide = canDecide(campaign, me, canApproveMarketing(me));
  const sentByMe =
    campaign.status === "pending_approval" &&
    can.write &&
    campaign.submitted_by === me.user_id;
  const details: [string, ReactNode][] = [
    ["Channel", channelLabel(campaign.channel)],
    ["Period", campaignPeriod(campaign, formatDate)],
    ...(campaign.submitted_at
      ? ([["Sent for approval", formatDateTime(campaign.submitted_at)]] as [string, ReactNode][])
      : []),
    ...(campaign.approved_at
      ? ([["Approved", formatDateTime(campaign.approved_at)]] as [string, ReactNode][])
      : []),
    ["Created", formatDateTime(campaign.created_at)],
    ["Last changed", formatDateTime(campaign.updated_at)],
    ...(campaign.archived_at
      ? ([["Archived", formatDateTime(campaign.archived_at)]] as [string, ReactNode][])
      : []),
  ]; // prettier-ignore

  return (
    <>
      <nav aria-label="Breadcrumb" className="mb-4 text-sm">
        <Link href="/marketing/campaigns" className="font-medium text-brand-700 hover:underline">
          ← Campaigns
        </Link>
      </nav>
      {done && <div className="mb-4"><SuccessAlert>{done}</SuccessAlert></div>}
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{campaign.name}</h1>
          <div className="mt-2 flex items-center gap-3">
            <CampaignStatusBadge status={campaign.status} />
            <span className="text-sm text-slate-600">{CAMPAIGN_STATUS_HINTS[campaign.status]}</span>
          </div>
        </div>
        <CampaignActions
          key={campaign.version}
          id={campaign.id}
          status={campaign.status}
          can={can}
          act={act}
        />
      </div>

      {decide && (
        <CampaignApproval
          key={campaign.version}
          approve={approveCampaign.bind(null, campaign.id, campaign.version)}
          reject={rejectCampaign.bind(null, campaign.id, campaign.version)}
        />
      )}
      {sentByMe && (
        <p className="mb-6 rounded-md bg-violet-50 px-4 py-3 text-sm text-violet-900">
          You sent this campaign for approval. A different sales manager must
          decide; you can withdraw it to edit it again.
        </p>
      )}
      {campaign.status === "draft" && campaign.decision_note && can.write && (
        <div
          role="note"
          className="mb-6 rounded-md border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900"
        >
          <p className="font-medium">The last request was rejected. Reason:</p>
          {/* Plain text only: React escapes it, and line breaks are kept. */}
          <p className="mt-1 whitespace-pre-line">{campaign.decision_note}</p>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <h2 className="border-b border-slate-200 px-5 py-4 text-base font-semibold text-slate-900">Description</h2>
          {campaign.description ? (
            // Plain text only: React escapes it, and line breaks are kept.
            <p className="whitespace-pre-line px-5 py-4 text-sm text-slate-700">{campaign.description}</p>
          ) : (
            <p className="px-5 py-6 text-sm text-slate-600">No description yet.</p>
          )}
        </Card>
        <Card>
          <h2 className="border-b border-slate-200 px-5 py-4 text-base font-semibold text-slate-900">Details</h2>
          <dl className="space-y-3 px-5 py-4 text-sm">
            {details.map(([label, value]) => (
              <div key={label}>
                <dt className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</dt>
                <dd className="mt-0.5 text-slate-900">{value}</dd>
              </div>
            ))}
          </dl>
        </Card>
        {can.write && (
          <Card className="p-5 lg:col-span-2">
            <h2 className="mb-3 text-base font-semibold text-slate-900">Audience</h2>
            {campaign.segment_id ? (
              <div className="space-y-4 text-sm">
                <p>
                  <Link href={`/marketing/segments/${campaign.segment_id}`} className="font-medium text-brand-700 hover:underline">
                    {campaign.segment_name ?? "Segment"}
                  </Link>
                  {campaign.segment_archived && <span className="ml-2 rounded-full bg-slate-200 px-2 py-0.5 text-xs text-slate-600">Archived</span>}
                </p>
                {audience?.audience && <AudienceSummary counts={audience.audience} title="Who this campaign would reach" />}
              </div>
            ) : (
              <p className="text-sm text-slate-600">
                No audience chosen yet.{" "}
                {isEditable(campaign.status) && (
                  <Link href={`/marketing/campaigns/${campaign.id}/edit`} className="font-medium text-brand-700 hover:underline">Choose a segment</Link>
                )}
              </p>
            )}
            <p className="mt-4 border-t border-slate-100 pt-3 text-sm text-slate-700">
              {figures?.members && (
                <span className="mr-2">
                  People added by hand: {figures.members.total - (figures.members.by_status.removed ?? 0)}.
                </span>
              )}
              <Link href={`/marketing/campaigns/${campaign.id}/audience`} className="font-medium text-brand-700 hover:underline">Manage audience</Link>
            </p>
          </Card>
        )}
        {can.write && <CampaignMessageCard campaign={campaign} preview={preview} />}
        {can.write && <CampaignResultsCard campaign={campaign} figures={figures} />}
      </div>
    </>
  ); // prettier-ignore
}
