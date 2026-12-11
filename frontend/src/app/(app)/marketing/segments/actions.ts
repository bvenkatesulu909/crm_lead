"use server";

import { redirect } from "next/navigation";

import { toErrorInfo } from "@/lib/api-error";
import type { DialogState } from "@/lib/dialog-state";
import type { FormState } from "@/lib/form-state";
import {
  conditionsFromForm,
  type AudienceCounts,
  type Segment,
} from "@/lib/segments";
import { apiFetch } from "@/lib/server/api";

/**
 * Segment Server Actions. IDs and versions from the browser are untrusted: the API checks who may
 * do this, the version and every condition. They send only the documented fields - never an
 * organisation or a creator - and the conditions come from `conditionsFromForm`, which can only
 * build the documented keys.
 */
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const segmentPath = (id: string) => {
  if (!UUID.test(id)) throw new Error("invalid segment id");
  return `/marketing/segments/${id}`;
};
const version = (v: number) => {
  if (!Number.isInteger(v) || v < 1) throw new Error("invalid version");
  return v;
};

/** What a form shows again after a refusal: what the person typed, as plain strings. */
function typed(formData: FormData): Record<string, string> {
  return {
    name: String(formData.get("name") ?? ""),
    description: String(formData.get("description") ?? ""),
    languages: formData.getAll("languages").map(String).join(","),
    owner_id: String(formData.get("owner_id") ?? ""),
    primary_only: formData.get("primary_only") === "on" ? "on" : "",
    has_account: String(formData.get("has_account") ?? ""),
    countries: String(formData.get("countries") ?? ""),
    regions: String(formData.get("regions") ?? ""),
    cities: String(formData.get("cities") ?? ""),
    industries: String(formData.get("industries") ?? ""),
    account_segments: formData.getAll("account_segments").map(String).join(","),
  };
}

function checkText(values: Record<string, string>) {
  const errors: Record<string, string> = {};
  const name = values.name.trim();
  if (name === "") errors.name = "Give the segment a name.";
  else if (name.length > 120)
    errors.name = "The name can be at most 120 characters.";
  if (values.description.trim().length > 2000)
    errors.description = "The description can be at most 2000 characters.";
  return errors;
}

export async function createSegment(
  previous: FormState,
  formData: FormData,
): Promise<FormState> {
  const values = typed(formData);
  const attempt = previous.attempt + 1;
  const { conditions, errors } = conditionsFromForm(formData);
  const fieldErrors = { ...checkText(values), ...errors };
  if (Object.keys(fieldErrors).length > 0)
    return { attempt, values, fieldErrors, error: null };
  let segment: Segment;
  try {
    segment = await apiFetch<Segment>("/marketing/segments", {
      method: "POST",
      body: JSON.stringify({
        name: values.name.trim(),
        description: values.description.trim() || null,
        conditions,
      }),
    });
  } catch (error) {
    const info = toErrorInfo(error);
    return { attempt, values, fieldErrors: info.fieldErrors, error: info };
  }
  redirect(`/marketing/segments/${segment.id}?done=created`);
}

export async function updateSegment(
  segmentId: string,
  currentVersion: number,
  previous: FormState,
  formData: FormData,
): Promise<FormState> {
  const path = segmentPath(segmentId);
  const checkedVersion = version(currentVersion);
  const values = typed(formData);
  const attempt = previous.attempt + 1;
  const { conditions, errors } = conditionsFromForm(formData);
  const fieldErrors = { ...checkText(values), ...errors };
  if (Object.keys(fieldErrors).length > 0)
    return { attempt, values, fieldErrors, error: null };
  const description = values.description.trim();
  try {
    await apiFetch(path, {
      method: "PATCH",
      body: JSON.stringify({
        version: checkedVersion,
        name: values.name.trim(),
        description: description === "" ? undefined : description,
        clear_description: description === "",
        // The whole set is sent, so a condition that was switched off is really removed.
        conditions,
      }),
    });
  } catch (error) {
    const info = toErrorInfo(error);
    return { attempt, values, fieldErrors: info.fieldErrors, error: info };
  }
  redirect(`${path}?done=updated`);
}

export async function archiveSegment(
  segmentId: string,
  currentVersion: number,
  previous: DialogState,
): Promise<DialogState> {
  const path = segmentPath(segmentId);
  const checkedVersion = version(currentVersion);
  const attempt = previous.attempt + 1;
  try {
    await apiFetch<Segment>(`${path}/archive`, {
      method: "POST",
      body: JSON.stringify({ version: checkedVersion }),
    });
  } catch (error) {
    const info = toErrorInfo(error);
    return { attempt, fieldErrors: info.fieldErrors, error: info };
  }
  redirect(`${path}?done=archived`);
}

export type PreviewResult =
  { ok: true; counts: AudienceCounts } | { ok: false; message: string };

/** Counts who a set of unsaved conditions would reach. Saves nothing; numbers only. */
export async function previewAudience(
  formData: FormData,
): Promise<PreviewResult> {
  const { conditions, errors } = conditionsFromForm(formData);
  const problem = Object.values(errors)[0];
  if (problem) return { ok: false, message: problem };
  try {
    const counts = await apiFetch<AudienceCounts>(
      "/marketing/segments/preview",
      {
        method: "POST",
        body: JSON.stringify({ conditions }),
      },
    );
    return { ok: true, counts };
  } catch (error) {
    return { ok: false, message: toErrorInfo(error).message };
  }
}
