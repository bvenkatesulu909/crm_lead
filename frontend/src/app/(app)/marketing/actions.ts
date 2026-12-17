"use server";

import { redirect } from "next/navigation";

import { toErrorInfo } from "@/lib/api-error";
import type { DialogState } from "@/lib/dialog-state";
import type { FormState } from "@/lib/form-state";
import {
  CAMPAIGN_STATUSES,
  type Campaign,
  type CampaignStatus,
} from "@/lib/marketing";
import { apiFetch } from "@/lib/server/api";
import { campaignErrors, campaignSchema } from "@/lib/validation/marketing";

/**
 * Campaign Server Actions. IDs, versions and statuses from the browser are untrusted: the API
 * checks access, the version, who may archive and which status moves are legal. They send only
 * the documented fields - never an organisation, a creator or an archive time.
 */
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const campaignPath = (id: string) => {
  if (!UUID.test(id)) throw new Error("invalid campaign id");
  return `/marketing/campaigns/${id}`;
};
const version = (v: number) => {
  if (!Number.isInteger(v) || v < 1) throw new Error("invalid version");
  return v;
};
const FIELDS = [
  "name",
  "description",
  "channel",
  "segment_id",
  "template_id",
  "start_date",
  "end_date",
] as const;

function read(formData: FormData) {
  return Object.fromEntries(
    FIELDS.map((f) => [f, String(formData.get(f) ?? "")]),
  ) as Record<(typeof FIELDS)[number], string>;
}

export async function createCampaign(
  previous: FormState,
  formData: FormData,
): Promise<FormState> {
  const values = read(formData);
  const attempt = previous.attempt + 1;
  const parsed = campaignSchema.safeParse(values);
  if (!parsed.success)
    return {
      attempt,
      values,
      fieldErrors: campaignErrors(parsed.error),
      error: null,
    };
  let campaign: Campaign;
  try {
    campaign = await apiFetch<Campaign>("/marketing/campaigns", {
      method: "POST",
      body: JSON.stringify(parsed.data),
    });
  } catch (error) {
    const info = toErrorInfo(error);
    return { attempt, values, fieldErrors: info.fieldErrors, error: info };
  }
  redirect(`/marketing/campaigns/${campaign.id}?done=created`);
}

export async function updateCampaign(
  campaignId: string,
  currentVersion: number,
  previous: FormState,
  formData: FormData,
): Promise<FormState> {
  const path = campaignPath(campaignId);
  const checkedVersion = version(currentVersion); // before the request, so a bad value fails loudly
  const values = read(formData);
  const attempt = previous.attempt + 1;
  const parsed = campaignSchema.safeParse(values);
  if (!parsed.success)
    return {
      attempt,
      values,
      fieldErrors: campaignErrors(parsed.error),
      error: null,
    };
  // An emptied optional field means "clear it"; the API only clears these five.
  const clear = (
    [
      "description",
      "start_date",
      "end_date",
      "segment_id",
      "template_id",
    ] as const
  ).filter((f) => parsed.data[f] === null);
  try {
    await apiFetch(path, {
      method: "PATCH",
      body: JSON.stringify({
        version: checkedVersion,
        name: parsed.data.name,
        channel: parsed.data.channel,
        segment_id: parsed.data.segment_id ?? undefined,
        template_id: parsed.data.template_id ?? undefined,
        description: parsed.data.description ?? undefined,
        start_date: parsed.data.start_date ?? undefined,
        end_date: parsed.data.end_date ?? undefined,
        clear,
      }),
    });
  } catch (error) {
    const info = toErrorInfo(error);
    return { attempt, values, fieldErrors: info.fieldErrors, error: info };
  }
  redirect(`${path}?done=updated`);
}

const DONE: Record<CampaignStatus, string> = {
  draft: "draft",
  pending_approval: "submitted",
  scheduled: "scheduled",
  active: "started",
  paused: "paused",
  completed: "completed",
  archived: "archived",
};

/**
 * One status step (start, pause, complete, withdraw, archive, restore). "Send for approval" is
 * the same button but its own endpoint: the plain status endpoint cannot reach it.
 */
export async function campaignStep(
  campaignId: string,
  currentVersion: number,
  target: CampaignStatus,
  previous: DialogState,
): Promise<DialogState> {
  const path = campaignPath(campaignId);
  if (!(CAMPAIGN_STATUSES as readonly string[]).includes(target))
    throw new Error("invalid status");
  if (target === "pending_approval")
    return decide(path, currentVersion, "submit", undefined, previous);
  const checkedVersion = version(currentVersion);
  const attempt = previous.attempt + 1;
  try {
    await apiFetch<Campaign>(`${path}/status`, {
      method: "POST",
      body: JSON.stringify({
        version: checkedVersion,
        status: target,
      }),
    });
  } catch (error) {
    const info = toErrorInfo(error);
    return { attempt, fieldErrors: info.fieldErrors, error: info };
  }
  redirect(`${path}?done=${DONE[target]}`);
}

/** Send for approval, approve or reject: only the version (and a rejection's reason) is sent. */
async function decide(
  path: string,
  currentVersion: number,
  action: "submit" | "approve" | "reject",
  note: string | undefined,
  previous: DialogState,
): Promise<DialogState> {
  const checkedVersion = version(currentVersion);
  const attempt = previous.attempt + 1;
  try {
    await apiFetch<Campaign>(`${path}/${action}`, {
      method: "POST",
      body: JSON.stringify(
        note === undefined
          ? { version: checkedVersion }
          : { version: checkedVersion, note },
      ),
    });
  } catch (error) {
    const info = toErrorInfo(error);
    return { attempt, fieldErrors: info.fieldErrors, error: info };
  }
  redirect(
    `${path}?done=${action === "submit" ? "submitted" : action === "approve" ? "approved" : "rejected"}`,
  );
}

/** A different sales manager approves: the campaign becomes scheduled. */
export async function approveCampaign(
  campaignId: string,
  currentVersion: number,
  previous: DialogState,
): Promise<DialogState> {
  return decide(
    campaignPath(campaignId),
    currentVersion,
    "approve",
    undefined,
    previous,
  );
}

/** A rejection needs a reason, so the author knows what to change. */
export async function rejectCampaign(
  campaignId: string,
  currentVersion: number,
  previous: DialogState,
  formData: FormData,
): Promise<DialogState> {
  const path = campaignPath(campaignId);
  const note = String(formData.get("note") ?? "").trim();
  if (!note)
    return {
      attempt: previous.attempt + 1,
      fieldErrors: {
        note: "Give a reason, so the author knows what to change.",
      },
      error: null,
    };
  return decide(path, currentVersion, "reject", note, previous);
}
