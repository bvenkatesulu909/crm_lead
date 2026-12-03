"use client";

import { ActionDialog } from "@/components/action-dialog";
import { ButtonLink } from "@/components/ui";
import type { DialogState } from "@/lib/dialog-state";
import { initialDialogState } from "@/lib/dialog-state";
import {
  campaignSteps,
  isEditable,
  type CampaignStatus,
} from "@/lib/marketing";

type Action = (state: DialogState, formData: FormData) => Promise<DialogState>;

/**
 * Buttons for a campaign's next steps. Which buttons appear is display only - the API checks
 * permissions, the version and the status flow again.
 */
export function CampaignActions({
  id,
  status,
  can,
  act,
}: {
  id: string;
  status: CampaignStatus;
  can: { write: boolean; archive: boolean };
  /** One Server Action per target status, already bound to this campaign and its version. */
  act: Record<CampaignStatus, Action>;
}) {
  const canEdit = can.write && isEditable(status);
  const steps = campaignSteps(status, can);
  // Nothing to offer (a read-only person, or no step applies): leave no empty group behind.
  if (!canEdit && steps.length === 0) return null;
  return (
    <div
      role="group"
      aria-label="Campaign actions"
      className="flex flex-wrap gap-2"
    >
      {canEdit && (
        <ButtonLink
          href={`/marketing/campaigns/${id}/edit`}
          variant="secondary"
        >
          Edit
        </ButtonLink>
      )}
      {steps.map((s) => (
        <ActionDialog
          key={s.target}
          triggerLabel={s.label}
          triggerVariant={s.variant === "danger" ? "secondary" : s.variant}
          title={s.title}
          description={s.description}
          confirmLabel={s.label}
          confirmVariant={s.variant}
          action={act[s.target]}
          initialState={initialDialogState}
        />
      ))}
    </div>
  );
}
