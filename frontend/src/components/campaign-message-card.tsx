import Link from "next/link";

import { Card } from "@/components/ui";
import type { Campaign, CampaignMessagePreview } from "@/lib/marketing";

/**
 * The campaign's e-mail, for people who may change campaigns. Plain text only (React escapes
 * it), sample values, and nothing is sent. `preview` is null when it could not be loaded.
 */
export function CampaignMessageCard({
  campaign,
  preview,
}: {
  campaign: Campaign;
  preview: CampaignMessagePreview | null;
}) {
  const chosen = campaign.template_id !== null;
  return (
    <Card className="p-5 lg:col-span-2" aria-labelledby="message-heading">
      <h2 id="message-heading" className="mb-3 text-base font-semibold text-slate-900">
        E-mail message
      </h2>
      {chosen && (
        <p className="mb-3 text-sm">
          Template:{" "}
          <Link href={`/communications/templates/${campaign.template_id}`} className="font-medium text-brand-700 hover:underline">
            {campaign.template_name ?? "Template"}
          </Link>
          {campaign.template_inactive && <span className="ml-2 rounded-full bg-slate-200 px-2 py-0.5 text-xs text-slate-600">Inactive</span>}
        </p>
      )}
      {preview ? (
        <div className="text-sm">
          <p className="text-xs text-slate-600">
            {preview.frozen
              ? "These are the words that were sent for approval, shown with sample values."
              : "The template as it is now, shown with sample values. The words are copied when the campaign is sent for approval."}
          </p>
          <div className="mt-3 rounded-md bg-slate-50 p-4">
            <p className="break-words font-medium text-slate-900">Subject: {preview.subject}</p>
            <p className="mt-3 whitespace-pre-line break-words text-slate-700">{preview.body}</p>
          </div>
          {preview.missing.length > 0 && (
            <p className="mt-2 text-amber-800">Left empty: {preview.missing.join(", ")}</p>
          )}
          <p className="mt-2 text-xs text-slate-600">Nothing is sent from this page.</p>
        </div>
      ) : chosen ? (
        <p role="status" className="text-sm text-slate-600">The preview could not be loaded.</p>
      ) : (
        <p className="text-sm text-slate-600">
          No template chosen.
          {campaign.status === "draft" && " The campaign can still be sent for approval, but the approver then has no wording to read."}
        </p>
      )}
    </Card>
  ); // prettier-ignore
}
