"use server";

import { redirect } from "next/navigation";

import { toErrorInfo } from "@/lib/api-error";
import type { DialogState } from "@/lib/dialog-state";
import { apiFetch } from "@/lib/server/api";

/**
 * Campaign member Server Actions. Every id from the browser is untrusted: the API checks that
 * the campaign may be changed and that each contact or lead can be read by this person. Only ids
 * are sent - never a name, an e-mail address or an organisation.
 */
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const MAX_PER_REQUEST = 500; // the API's limit

const checked = (id: string, what: string) => {
  if (!UUID.test(id)) throw new Error(`invalid ${what} id`);
  return id;
};
const audiencePath = (campaignId: string) =>
  `/marketing/campaigns/${checked(campaignId, "campaign")}/audience`;

export async function addMembers(
  campaignId: string,
  previous: DialogState,
  formData: FormData,
): Promise<DialogState> {
  const path = audiencePath(campaignId);
  const ids = (name: string) =>
    formData.getAll(name).map((v) => checked(String(v), "person"));
  const contact_ids = ids("contact_ids");
  const lead_ids = ids("lead_ids");
  const attempt = previous.attempt + 1;
  const count = contact_ids.length + lead_ids.length;
  if (count < 1 || count > MAX_PER_REQUEST)
    return {
      attempt,
      fieldErrors: { people: `Tick 1 to ${MAX_PER_REQUEST} people first.` },
      error: null,
    };
  let result: { added: number; restored: number; already_members: number };
  try {
    result = await apiFetch(`/marketing/campaigns/${campaignId}/members`, {
      method: "POST",
      body: JSON.stringify({ contact_ids, lead_ids }),
    });
  } catch (error) {
    const info = toErrorInfo(error);
    return { attempt, fieldErrors: info.fieldErrors, error: info };
  }
  redirect(
    `${path}?done=added&added=${result.added}&restored=${result.restored}&already=${result.already_members}`,
  );
}

export async function removeMember(
  campaignId: string,
  memberId: string,
  previous: DialogState,
): Promise<DialogState> {
  const path = audiencePath(campaignId);
  checked(memberId, "member");
  try {
    await apiFetch(
      `/marketing/campaigns/${campaignId}/members/${memberId}/remove`,
      {
        method: "POST",
      },
    );
  } catch (error) {
    const info = toErrorInfo(error);
    return {
      attempt: previous.attempt + 1,
      fieldErrors: info.fieldErrors,
      error: info,
    };
  }
  redirect(`${path}?done=removed`);
}
