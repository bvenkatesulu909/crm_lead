"use client";

import { useActionState } from "react";

import { ActionDialog, DialogField } from "@/components/action-dialog";
import { ErrorAlert, buttonClass } from "@/components/ui";
import { type DialogState, initialDialogState } from "@/lib/dialog-state";
import {
  suppressionReason,
  suppressionSource,
  type CheckState,
} from "@/lib/unsubscribe";

type DialogAction = (
  state: DialogState,
  formData: FormData,
) => Promise<DialogState>;

type CheckAction = (
  state: CheckState,
  formData: FormData,
) => Promise<CheckState>;

/**
 * Lift one entry: a confirmation with a required reason. Display only - the API checks that the
 * person is an administrator and that the entry is this organisation's. Lifting does NOT give
 * the person's consent back; they must say yes to e-mail again.
 */
export function LiftSuppression({
  id,
  lift,
}: {
  id: string;
  /** The Server Action, already bound to this entry. */
  lift: DialogAction;
}) {
  return (
    <ActionDialog
      triggerLabel="Lift"
      title="Lift this suppression?"
      description="The address can be e-mailed again only if the person has agreed to e-mail. Their own answer is not changed. The entry stays in the history."
      confirmLabel="Lift suppression"
      action={lift}
      initialState={initialDialogState}
    >
      {(errors) => (
        <DialogField id={`lift-note-${id}`} label="Why?" error={errors.note}>
          {(props) => (
            <textarea name="note" rows={3} maxLength={200} {...props} />
          )}
        </DialogField>
      )}
    </ActionDialog>
  );
}

/** Type one address to see whether it is suppressed. It is hashed on the server, never kept. */
export function AddressCheck({
  check,
  initial,
  lift,
}: {
  check: CheckAction;
  initial: CheckState;
  /** The lift Server Action itself (a page cannot hand a client component an inline function);
   * it is bound to the entry the check found. */
  lift: (
    id: string,
    state: DialogState,
    formData: FormData,
  ) => Promise<DialogState>;
}) {
  const [state, action, pending] = useActionState(check, initial);
  const entry = state.result?.entry ?? null;
  return (
    <div>
      <form
        key={state.attempt}
        action={action}
        className="flex flex-wrap items-end gap-3"
      >
        <div className="min-w-64 flex-1">
          <label
            htmlFor="check-address"
            className="text-sm font-medium text-slate-700"
          >
            E-mail address
          </label>
          <input
            id="check-address"
            name="address"
            type="text"
            inputMode="email"
            autoComplete="off"
            maxLength={320}
            defaultValue={state.address}
            className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
        </div>
        <button
          type="submit"
          disabled={pending}
          className={buttonClass("secondary")}
        >
          Check
        </button>
      </form>
      <div className="mt-3" aria-live="polite">
        {state.error && (
          <ErrorAlert title="The check did not work" error={state.error} />
        )}
        {state.result && !state.result.suppressed && (
          <p className="text-sm text-slate-700">
            This address is not on the list.
          </p>
        )}
        {entry && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-md bg-amber-50 p-3 text-sm text-amber-900">
            <p>
              On the list: {suppressionReason(entry.reason)} (
              {suppressionSource(entry.source)}).
            </p>
            <LiftSuppression id={entry.id} lift={lift.bind(null, entry.id)} />
          </div>
        )}
      </div>
    </div>
  );
}
