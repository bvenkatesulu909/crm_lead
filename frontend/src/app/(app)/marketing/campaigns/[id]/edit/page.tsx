import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { CampaignForm } from "@/components/campaign-form";
import { Card, Forbidden, PageHeader } from "@/components/ui";
import { ApiError } from "@/lib/api-error";
import { initialFormState } from "@/lib/form-state";
import {
  isEditable,
  type Campaign,
  type CampaignSummary,
} from "@/lib/marketing";
import { canWriteMarketing } from "@/lib/permissions";
import { apiFetch, getMe } from "@/lib/server/api";

import { updateCampaign } from "../../../actions";

export const metadata: Metadata = { title: "Edit campaign" };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export default async function EditCampaignPage({
  params,
}: PageProps<"/marketing/campaigns/[id]/edit">) {
  const { id } = await params;
  if (!UUID.test(id)) notFound();
  const me = await getMe();
  if (!canWriteMarketing(me)) return <Forbidden />;
  let campaign: Campaign;
  let summary: CampaignSummary;
  try {
    [campaign, summary] = await Promise.all([
      apiFetch<Campaign>(`/marketing/campaigns/${id}`),
      apiFetch<CampaignSummary>("/marketing/summary"),
    ]);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
    if (error instanceof ApiError && error.status === 403) return <Forbidden />;
    throw error;
  }
  // Completed and archived campaigns are final (the API refuses the change as well).
  if (!isEditable(campaign.status))
    return (
      <Card className="max-w-2xl p-6 text-sm text-slate-700">
        <p>A {campaign.status} campaign can no longer be changed.</p>
        <p className="mt-3">
          <Link
            href={`/marketing/campaigns/${campaign.id}`}
            className="text-brand-700 hover:underline"
          >
            Back to the campaign
          </Link>
        </p>
      </Card>
    );
  return (
    <>
      <PageHeader title="Edit campaign" description={campaign.name} />
      <Card className="max-w-3xl p-6">
        <CampaignForm
          action={updateCampaign.bind(null, campaign.id, campaign.version)}
          initialState={initialFormState}
          campaign={campaign}
          channels={summary.channels}
          cancelHref={`/marketing/campaigns/${campaign.id}`}
          submitLabel="Save changes"
        />
      </Card>
    </>
  ); // prettier-ignore
}
