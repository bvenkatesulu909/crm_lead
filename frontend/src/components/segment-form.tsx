"use client";

import Link from "next/link";
import { useActionState, useRef, useState, useTransition } from "react";

import {
  previewAudience,
  type PreviewResult,
} from "@/app/(app)/marketing/segments/actions";
import { DialogField } from "@/components/action-dialog";
import { AudienceSummary } from "@/components/segment-views";
import { ErrorAlert, buttonClass } from "@/components/ui";
import { SEGMENTS } from "@/lib/api-types";
import { LANGUAGES, SEGMENT_LABELS } from "@/lib/customer-data";
import type { FormState } from "@/lib/form-state";
import {
  COMPANY_TEXT_FIELDS,
  HAS_ACCOUNT_CHOICES,
  MAX_COMPANY_VALUES,
  MAX_LANGUAGES,
  formValuesOf,
  type Segment,
} from "@/lib/segments";

export type OwnerOption = { id: string; name: string };

/**
 * Create or edit a segment. The conditions are a fixed list (languages, owner, primary contacts,
 * account, company) - there is nothing to type that could reach another field. "Count who this reaches"
 * asks the API for numbers without saving; it is a button handler, not a form action, so the
 * typed values are never reset. The API checks everything again.
 */
export function SegmentForm({
  action,
  initialState,
  segment,
  owners,
  cancelHref,
  submitLabel,
}: {
  action: (state: FormState, formData: FormData) => Promise<FormState>;
  initialState: FormState;
  /** Present when editing. */
  segment?: Segment;
  owners: OwnerOption[];
  cancelHref: string;
  submitLabel: string;
}) {
  const [state, formAction, pending] = useActionState(action, initialState);
  const formRef = useRef<HTMLFormElement>(null);
  const [counting, startCounting] = useTransition();
  const [preview, setPreview] = useState<PreviewResult | null>(null);
  // Bumped whenever the form changes, so a count still on its way cannot describe old conditions.
  const generation = useRef(0);
  const v = state.values;
  const e = state.fieldErrors;
  const count = Object.keys(e).length;
  const base = segment ? formValuesOf(segment.conditions) : null;
  const text = (name: string, fallback: string | null | undefined) =>
    v[name] ?? fallback ?? "";
  const chosenLanguages =
    v.languages !== undefined
      ? v.languages.split(",").filter(Boolean)
      : (base?.languages ?? []);
  const primary =
    v.primary_only !== undefined
      ? v.primary_only === "on"
      : (base?.primary_only ?? false);

  const chosenSegments =
    v.account_segments !== undefined
      ? v.account_segments.split(",").filter(Boolean)
      : (base?.account_segments ?? []);

  function countAudience() {
    if (!formRef.current) return;
    const data = new FormData(formRef.current);
    const mine = generation.current;
    setPreview(null);
    startCounting(async () => {
      const result = await previewAudience(data);
      if (generation.current === mine) setPreview(result);
    });
  }

  return (
    <form
      ref={formRef}
      key={state.attempt}
      action={formAction}
      onChange={() => {
        generation.current += 1;
        setPreview(null);
      }}
      noValidate
      className="space-y-6"
    >
      {state.error && <ErrorAlert title="The segment could not be saved" error={state.error} />}
      {count > 0 && (
        <div role="alert" className="rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
          Please correct: {Object.values(e).join(" ")}
        </div>
      )}
      <div className="grid gap-5 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <DialogField id="segment-name" label="Name" error={e.name} hint="e.g. Telugu-speaking buyers">
            {(p) => <input name="name" maxLength={120} defaultValue={text("name", segment?.name)} {...p} />}
          </DialogField>
        </div>
        <div className="sm:col-span-2">
          <DialogField id="segment-description" label="Description" optional error={e.description} hint="What this audience is for. Plain text only.">
            {(p) => <textarea name="description" rows={3} maxLength={2000} defaultValue={text("description", segment?.description)} {...p} />}
          </DialogField>
        </div>
      </div>

      <fieldset className="space-y-5 rounded-md border border-slate-200 p-4">
        <legend className="px-1 text-sm font-semibold text-slate-900">Who is in it</legend>
        <p className="text-sm text-slate-600">
          Everyone in a segment has an e-mail address and has agreed to receive e-mail. That cannot be
          switched off. Leave a condition empty to ignore it.
        </p>
        <fieldset>
          <legend className="text-sm font-medium text-slate-700">
            Preferred language <span className="font-normal text-slate-500">(optional, up to {MAX_LANGUAGES})</span>
          </legend>
          <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
            {LANGUAGES.map(([code, name]) => (
              <label key={code} className="flex items-center gap-2 text-sm text-slate-800">
                <input type="checkbox" name="languages" value={code} defaultChecked={chosenLanguages.includes(code)} className="size-4 rounded border-slate-300" />
                {name}
              </label>
            ))}
          </div>
          {e.languages && <p className="mt-1 text-sm text-red-700">{e.languages}</p>}
        </fieldset>
        <div className="grid gap-5 sm:grid-cols-2">
          <DialogField id="segment-owner" label="Owned by" optional error={e.owner_id}>
            {(p) => (
              <select name="owner_id" defaultValue={text("owner_id", base?.owner_id)} {...p}>
                <option value="">Anyone</option>
                {owners.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
              </select>
            )}
          </DialogField>
          <DialogField id="segment-account" label="Account" optional error={e.has_account}>
            {(p) => (
              <select name="has_account" defaultValue={text("has_account", base?.has_account)} {...p}>
                {HAS_ACCOUNT_CHOICES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            )}
          </DialogField>
        </div>
        <label className="flex items-start gap-3 text-sm text-slate-800">
          <input type="checkbox" name="primary_only" defaultChecked={primary} className="mt-0.5 size-4 rounded border-slate-300" />
          <span>
            <span className="font-medium">Primary contacts only</span>
            <span className="block text-slate-600">Only the main contact of each account.</span>
          </span>
        </label>

        <fieldset className="space-y-5 border-t border-slate-200 pt-4">
          <legend className="text-sm font-medium text-slate-700">
            Their company <span className="font-normal text-slate-500">(optional, up to {MAX_COMPANY_VALUES} values each)</span>
          </legend>
          <fieldset>
            <legend className="text-sm text-slate-700">Customer segment</legend>
            <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-3">
              {SEGMENTS.map((value) => (
                <label key={value} className="flex items-center gap-2 text-sm text-slate-800">
                  <input type="checkbox" name="account_segments" value={value} defaultChecked={chosenSegments.includes(value)} className="size-4 rounded border-slate-300" />
                  {SEGMENT_LABELS[value]}
                </label>
              ))}
            </div>
            {e.account_segments && <p className="mt-1 text-sm text-red-700">{e.account_segments}</p>}
          </fieldset>
          <div className="grid gap-5 sm:grid-cols-2">
            <DialogField id="segment-countries" label="Company country" optional error={e.countries} hint="Two-letter codes, e.g. IN, NL">
              {(p) => <input name="countries" defaultValue={text("countries", base?.countries)} {...p} />}
            </DialogField>
            {COMPANY_TEXT_FIELDS.map(([key, label]) => (
              <DialogField key={key} id={`segment-${key}`} label={label} optional error={e[key]} hint="One per line">
                {(p) => <textarea name={key} rows={3} defaultValue={text(key, base?.[key])} {...p} />}
              </DialogField>
            ))}
          </div>
        </fieldset>
      </fieldset>

      <div className="space-y-3 rounded-md bg-slate-50 p-4">
        <button type="button" onClick={countAudience} disabled={counting} className={buttonClass("secondary")}>
          {counting ? "Counting…" : "Count who this reaches"}
        </button>
        <div aria-live="polite">
          {preview?.ok === true && <AudienceSummary counts={preview.counts} />}
          {preview?.ok === false && <p role="alert" className="text-sm text-red-700">{preview.message}</p>}
        </div>
      </div>

      <div className="flex justify-end gap-3 border-t border-slate-200 pt-5">
        <Link href={cancelHref} className={buttonClass("secondary")}>Cancel</Link>
        <button type="submit" disabled={pending} className={buttonClass("primary")}>
          {pending ? "Saving…" : submitLabel}
        </button>
      </div>
    </form>
  ); // prettier-ignore
}
