"use client";

import { ActionDialog, DialogField } from "@/components/action-dialog";
import { initialDialogState, type DialogState } from "@/lib/dialog-state";

type Action = (state: DialogState, formData: FormData) => Promise<DialogState>;

/**
 * The decision on a campaign that waits for approval. Display only: the API refuses everyone but
 * a sales manager, refuses the person who sent it, checks the version, and the database refuses a
 * self-approval too. A rejection needs a reason, which the author then sees on the draft.
 */
export function CampaignApproval({
  approve,
  reject,
}: {
  /** Server Actions already bound to this campaign and the version shown on the page. */
  approve: Action;
  reject: Action;
}) {
  return (
    <section
      aria-label="Approval decision"
      className="mb-6 rounded-xl border border-violet-200 bg-violet-50 p-5"
    >
      <h2 className="text-base font-semibold text-violet-900">
        This campaign is waiting for your decision
      </h2>
      <p className="mt-1 text-sm text-violet-900">
        Check the audience and the dates. Approving schedules it; rejecting
        sends it back to draft with your reason.
      </p>
      <div className="mt-4 flex flex-wrap gap-2">
        <ActionDialog
          triggerLabel="Approve"
          triggerVariant="primary"
          title="Approve this campaign?"
          description="It becomes scheduled and can then be started. Nothing is sent by approving."
          confirmLabel="Approve"
          action={approve}
          initialState={initialDialogState}
        />
        <ActionDialog
          triggerLabel="Reject"
          triggerVariant="secondary"
          title="Reject this campaign?"
          description="It goes back to draft. The person who sent it will see your reason."
          confirmLabel="Reject"
          confirmVariant="danger"
          action={reject}
          initialState={initialDialogState}
        >
          {(errors) => (
            <DialogField
              id="reject-note"
              label="Reason"
              error={errors.note}
              hint="Say what needs to change. Up to 1000 characters."
            >
              {(props) => (
                <textarea name="note" rows={4} maxLength={1000} {...props} />
              )}
            </DialogField>
          )}
        </ActionDialog>
      </div>
    </section>
  );
}
