import type { Metadata } from "next";

import { CampaignForm } from "@/components/campaign-form";
import { Card, ErrorAlert, Forbidden, PageHeader } from "@/components/ui";
import { toErrorInfo } from "@/lib/api-error";
import type { EmailTemplate } from "@/lib/api-types";
import { initialFormState } from "@/lib/form-state";
import type { CampaignSummary } from "@/lib/marketing";
import type { SegmentPage } from "@/lib/segments";
import { canWriteMarketing } from "@/lib/permissions";
import { apiFetch, getMe } from "@/lib/server/api";

import { createCampaign } from "../../actions";

export const metadata: Metadata = { title: "New campaign" };

export default async function NewCampaignPage() {
  const me = await getMe();
  if (!canWriteMarketing(me)) return <Forbidden />;
  let summary: CampaignSummary;
  let segments: SegmentPage;
  let templates: EmailTemplate[];
  try {
    [summary, segments, templates] = await Promise.all([
      apiFetch<CampaignSummary>("/marketing/summary"),
      apiFetch<SegmentPage>("/marketing/segments?limit=100"),
      apiFetch<EmailTemplate[]>("/communications/templates"),
    ]);
  } catch (error) {
    return (
      <ErrorAlert
        title="The form could not be loaded"
        error={toErrorInfo(error)}
      />
    );
  }
  return (
    <>
      <PageHeader
        title="New campaign"
        description="A new campaign starts as a draft. Schedule or start it when it is ready."
      />
      <Card className="max-w-3xl p-6">
        <CampaignForm
          action={createCampaign}
          initialState={initialFormState}
          channels={summary.channels}
          segments={segments.items.map((s) => ({ id: s.id, name: s.name }))}
          templates={templates.map((t) => ({ id: t.id, name: t.name }))}
          cancelHref="/marketing/campaigns"
          submitLabel="Create draft"
        />
      </Card>
    </>
  );
}
