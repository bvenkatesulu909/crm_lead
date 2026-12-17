"use client";

import { useActionState } from "react";

import { ActionDialog } from "@/components/action-dialog";
import { ErrorAlert, buttonClass } from "@/components/ui";
import { initialDialogState, type DialogState } from "@/lib/dialog-state";

export type Candidate = {
  id: string;
  name: string;
  email: string | null;
  consent: string;
};

/**
 * The search results as a tick list. Ticking somebody never means they will be e-mailed: the
 * line under each name only repeats what their record says.
 */
export function AddPeopleForm({
  action,
  kind,
  people,
}: {
  action: (state: DialogState, formData: FormData) => Promise<DialogState>;
  kind: "contact" | "lead";
  people: Candidate[];
}) {
  const [state, formAction, pending] = useActionState(
    action,
    initialDialogState,
  );
  return (
    <form action={formAction} className="space-y-3">
      {state.error && <ErrorAlert title="Nobody was added" error={state.error} />}
      {state.fieldErrors.people && (
        <p role="alert" className="text-sm text-red-700">{state.fieldErrors.people}</p>
      )}
      <fieldset>
        <legend className="sr-only">{kind === "contact" ? "Contacts found" : "Leads found"}</legend>
        <ul className="divide-y divide-slate-100 rounded-md ring-1 ring-slate-200">
          {people.map((p) => (
            <li key={p.id}>
              <label className="flex items-start gap-3 px-3 py-2 text-sm">
                <input type="checkbox" name={`${kind}_ids`} value={p.id} className="mt-1" />
                <span className="min-w-0">
                  <span className="block font-medium text-slate-900">{p.name}</span>
                  {p.email && <span className="block break-all text-slate-600">{p.email}</span>}
                  <span className="block text-xs text-slate-500">{p.consent}</span>
                </span>
              </label>
            </li>
          ))}
        </ul>
      </fieldset>
      <button type="submit" disabled={pending} className={buttonClass("primary")}>
        {pending ? "Adding…" : "Add ticked people"}
      </button>
    </form>
  ); // prettier-ignore
}

export function RemoveMemberDialog({
  action,
  name,
  status,
}: {
  action: (state: DialogState, formData: FormData) => Promise<DialogState>;
  name: string;
  status: string;
}) {
  return (
    <ActionDialog
      triggerLabel="Remove"
      title={`Remove ${name} from this campaign?`}
      description="They stay in the CRM, and you can add them again while the campaign is a draft or scheduled. If the campaign's segment also finds them, they are still counted through the segment."
      confirmLabel="Remove"
      confirmVariant="danger"
      action={action}
      initialState={initialDialogState}
      closeWhen={status}
    />
  );
}
