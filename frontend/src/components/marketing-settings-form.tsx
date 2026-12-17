"use client";

import { useActionState } from "react";

import { DialogField } from "@/components/action-dialog";
import { ErrorAlert, buttonClass } from "@/components/ui";
import type { FormState } from "@/lib/form-state";

/**
 * The sender's postal address. Display only: the API checks who may save it and what it contains.
 * What was typed stays in the box when the server refuses it.
 */
export function MarketingSettingsForm({
  action,
  initialState,
  address,
}: {
  action: (state: FormState, formData: FormData) => Promise<FormState>;
  initialState: FormState;
  /** The saved address, or null when none is saved yet. */
  address: string | null;
}) {
  const [state, formAction, pending] = useActionState(action, initialState);
  return (
    <form key={state.attempt} action={formAction} noValidate className="space-y-4 px-5 py-4">
      {state.error && <ErrorAlert title="The address could not be saved" error={state.error} />}
      <DialogField
        id="postal-address"
        label="Postal address"
        error={state.fieldErrors.postal_address}
        hint="Street or building and number, city and PIN code. It is printed above the unsubscribe link. No web or e-mail address."
      >
        {(p) => (
          <textarea
            {...p}
            name="postal_address"
            rows={4}
            maxLength={600}
            defaultValue={state.values.postal_address ?? address ?? ""}
          />
        )}
      </DialogField>
      <button type="submit" disabled={pending} className={buttonClass("primary")}>
        {pending ? "Saving…" : "Save address"}
      </button>
    </form>
  ); // prettier-ignore
}
