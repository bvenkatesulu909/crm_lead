"use client";

import Link from "next/link";
import { useActionState } from "react";

import { DialogField } from "@/components/action-dialog";
import { ErrorAlert, buttonClass } from "@/components/ui";
import type { FormState } from "@/lib/form-state";
import {
  channelLabel,
  type Campaign,
  type CampaignChannel,
} from "@/lib/marketing";

/**
 * Create or edit a campaign. Channels that are planned but not connected yet are shown greyed out
 * ("coming soon"); the list comes from the API, which also refuses them. Display only: the API
 * checks every rule again. A typed value is kept when the server refuses the form.
 */
export type SegmentOption = { id: string; name: string };
export type TemplateOption = { id: string; name: string };

export function CampaignForm({
  action,
  initialState,
  campaign,
  channels,
  segments,
  templates,
  cancelHref,
  submitLabel,
}: {
  action: (state: FormState, formData: FormData) => Promise<FormState>;
  initialState: FormState;
  /** Present when editing. */
  campaign?: Campaign;
  channels: CampaignChannel[];
  /** The live segments a campaign may be given as its audience. */
  segments: SegmentOption[];
  /** The active e-mail templates a campaign may be given. */
  templates: TemplateOption[];
  cancelHref: string;
  submitLabel: string;
}) {
  const [state, formAction, pending] = useActionState(action, initialState);
  const v = state.values;
  const e = state.fieldErrors;
  const count = Object.keys(e).length;
  const text = (name: string, fallback: string | null | undefined) =>
    v[name] ?? fallback ?? "";
  // The channel can only change while the campaign is still a draft or scheduled.
  const channelLocked =
    campaign !== undefined &&
    campaign.status !== "draft" &&
    campaign.status !== "scheduled";

  return (
    <form key={state.attempt} action={formAction} noValidate className="space-y-6">
      {state.error && <ErrorAlert title="The campaign could not be saved" error={state.error} />}
      {count > 0 && (
        <div role="alert" className="rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
          Please correct: {Object.values(e).join(" ")}
        </div>
      )}
      <div className="grid gap-5 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <DialogField id="campaign-name" label="Name" error={e.name} hint="e.g. Diwali offer 2026">
            {(p) => <input name="name" maxLength={120} defaultValue={text("name", campaign?.name)} {...p} />}
          </DialogField>
        </div>
        <div className="sm:col-span-2">
          <DialogField id="campaign-channel" label="Channel" error={e.channel} hint={channelLocked ? "The channel can only change while the campaign is a draft or scheduled." : "Only e-mail is available in this version."}>
            {(p) => (
              <select name="channel" disabled={channelLocked} defaultValue={text("channel", campaign?.channel ?? "email")} {...p}>
                {channels.map((c) => (
                  <option key={c.code} value={c.code} disabled={!c.available}>
                    {channelLabel(c.code)}{c.available ? "" : " (coming soon)"}
                  </option>
                ))}
              </select>
            )}
          </DialogField>
          {channelLocked && <input type="hidden" name="channel" value={campaign?.channel} />}
        </div>
        <div className="sm:col-span-2">
          <DialogField id="campaign-segment" label="Audience" optional error={e.segment_id} hint={channelLocked ? "The audience can only change while the campaign is a draft or scheduled." : "A saved segment of contacts. Only people who agreed to e-mail are ever reached."}>
            {(p) => (
              <select name="segment_id" disabled={channelLocked} defaultValue={text("segment_id", campaign?.segment_id)} {...p}>
                <option value="">No audience yet</option>
                {segments.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
            )}
          </DialogField>
          {channelLocked && <input type="hidden" name="segment_id" value={campaign?.segment_id ?? ""} />}
        </div>
        <div className="sm:col-span-2">
          <DialogField id="campaign-template" label="E-mail template" error={e.template_id} hint={channelLocked ? "The template can only change while the campaign is a draft or scheduled." : templates.length === 0 ? "There are no active templates yet. Create one under E-mail templates." : "The wording of the e-mail. Required before the campaign can be sent for approval, when it is copied."}>
            {(p) => (
              <select name="template_id" disabled={channelLocked} defaultValue={text("template_id", campaign?.template_id)} {...p}>
                <option value="">No template yet</option>
                {templates.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
              </select>
            )}
          </DialogField>
          {channelLocked && <input type="hidden" name="template_id" value={campaign?.template_id ?? ""} />}
        </div>
        <DialogField id="campaign-start" label="Start date" optional error={e.start_date} hint="Needed before the campaign can be scheduled.">
          {(p) => <input type="date" name="start_date" defaultValue={text("start_date", campaign?.start_date)} {...p} />}
        </DialogField>
        <DialogField id="campaign-end" label="End date" optional error={e.end_date}>
          {(p) => <input type="date" name="end_date" defaultValue={text("end_date", campaign?.end_date)} {...p} />}
        </DialogField>
        <div className="sm:col-span-2">
          <DialogField id="campaign-description" label="Description" optional error={e.description} hint="What the campaign is for. Plain text only.">
            {(p) => <textarea name="description" rows={5} maxLength={2000} defaultValue={text("description", campaign?.description)} {...p} />}
          </DialogField>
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
