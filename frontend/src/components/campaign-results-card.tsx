import { Card } from "@/components/ui";
import {
  SKIP_REASON_LABELS,
  messageRows,
  type Campaign,
  type CampaignFigures,
} from "@/lib/marketing";

const RUNNING = new Set(["scheduled", "active", "paused"]);

/**
 * Sending and results, for people who may change campaigns. Numbers only, plain text. It also says
 * plainly whether this server would e-mail the campaign: only a developer's PC with the local-test
 * switch on does, and then only to the local test inbox.
 */
export function CampaignResultsCard({
  campaign,
  figures,
}: {
  campaign: Campaign;
  figures: CampaignFigures | null;
}) {
  if (!figures) return null;
  const rows = messageRows(figures.messages);
  const skipped = Object.entries(figures.members?.skip_reasons ?? {}).filter(
    ([, n]) => n > 0,
  );
  const off = figures.sending_available === false;
  return (
    <Card className="p-5 lg:col-span-2" aria-labelledby="results-heading">
      <h2
        id="results-heading"
        className="mb-3 text-base font-semibold text-slate-900"
      >
        Sending and results
      </h2>
      {off && RUNNING.has(campaign.status) && (
        <p
          role="note"
          className="mb-3 rounded-md bg-amber-50 p-3 text-sm text-amber-900"
        >
          {figures.sending_note ?? "Sending is off on this server."} Starting
          this campaign does not e-mail anyone here.
        </p>
      )}
      {!off && RUNNING.has(campaign.status) && (
        <p className="mb-3 text-sm text-slate-600">
          This is a local test: the campaign is mailed to the test inbox on this
          computer only, a few at a time, never at night (9 pm to 8 am India
          time).
        </p>
      )}
      {rows.length === 0 ? (
        <p className="text-sm text-slate-600">
          No message has been made for this campaign yet.
        </p>
      ) : (
        <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-3">
          {rows.map((row) => (
            <div key={row.status}>
              <dt className="text-slate-600">{row.label}</dt>
              <dd className="text-lg font-semibold text-slate-900">
                {row.count}
              </dd>
            </div>
          ))}
        </dl>
      )}
      {skipped.length > 0 && (
        <div className="mt-4 border-t border-slate-100 pt-3 text-sm">
          <p className="font-medium text-slate-800">
            People who got no message
          </p>
          <ul className="mt-1 list-disc pl-5 text-slate-700">
            {skipped.map(([reason, count]) => (
              <li key={reason}>
                {SKIP_REASON_LABELS[reason] ?? "Another reason"}: {count}
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}
