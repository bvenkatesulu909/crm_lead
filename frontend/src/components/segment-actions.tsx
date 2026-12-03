"use client";

import { ActionDialog } from "@/components/action-dialog";
import { ButtonLink } from "@/components/ui";
import type { DialogState } from "@/lib/dialog-state";
import { initialDialogState } from "@/lib/dialog-state";

type Action = (state: DialogState, formData: FormData) => Promise<DialogState>;

/**
 * Edit and archive for a live segment. Display only - the API checks permissions and the version
 * again. An archived segment has no actions, and nothing is rendered when there is nothing to do.
 */
export function SegmentActions({
  id,
  archived,
  canWrite,
  archive,
}: {
  id: string;
  archived: boolean;
  canWrite: boolean;
  /** The Server Action, already bound to this segment and its version. */
  archive: Action;
}) {
  if (archived || !canWrite) return null;
  return (
    <div
      role="group"
      aria-label="Segment actions"
      className="flex flex-wrap gap-2"
    >
      <ButtonLink href={`/marketing/segments/${id}/edit`} variant="secondary">
        Edit
      </ButtonLink>
      <ActionDialog
        triggerLabel="Archive"
        title="Archive this segment?"
        description="It disappears from the list. It is never deleted, so campaigns that used it keep working."
        confirmLabel="Archive"
        confirmVariant="primary"
        action={archive}
        initialState={initialDialogState}
      />
    </div>
  );
}
