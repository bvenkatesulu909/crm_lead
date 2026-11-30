import { cx } from "@/components/ui";
import {
  CAMPAIGN_STATUS_LABELS,
  CAMPAIGN_STATUS_STYLE,
  type CampaignStatus,
} from "@/lib/marketing";

/** The status as a badge. The word is always shown, so colour is never the only signal. */
export function CampaignStatusBadge({ status }: { status: CampaignStatus }) {
  return (
    <span
      className={cx(
        "inline-flex rounded-full px-2.5 py-0.5 text-xs font-medium",
        CAMPAIGN_STATUS_STYLE[status],
      )}
    >
      {CAMPAIGN_STATUS_LABELS[status]}
    </span>
  );
}
