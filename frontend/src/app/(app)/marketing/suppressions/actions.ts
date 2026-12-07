"use server";

import { redirect } from "next/navigation";

import { toErrorInfo } from "@/lib/api-error";
import type { DialogState } from "@/lib/dialog-state";
import { apiFetch } from "@/lib/server/api";
import type { AddressCheckResult, CheckState } from "@/lib/unsubscribe";

/**
 * Suppression list Server Actions (administrators). The id from the browser is untrusted: the
 * API checks who may lift it and that it belongs to this organisation. They send only the
 * documented fields - never an organisation or a person.
 */
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export async function liftSuppression(
  suppressionId: string,
  previous: DialogState,
  formData: FormData,
): Promise<DialogState> {
  if (!UUID.test(suppressionId)) throw new Error("invalid suppression id");
  const attempt = previous.attempt + 1;
  const note = String(formData.get("note") ?? "").trim();
  if (note === "")
    return {
      attempt,
      fieldErrors: { note: "Say why in a few words." },
      error: null,
    };
  if (note.length > 200)
    return {
      attempt,
      fieldErrors: { note: "At most 200 characters." },
      error: null,
    };
  try {
    await apiFetch(`/marketing/suppressions/${suppressionId}/lift`, {
      method: "POST",
      body: JSON.stringify({ note }),
    });
  } catch (error) {
    const info = toErrorInfo(error);
    return { attempt, fieldErrors: info.fieldErrors, error: info };
  }
  redirect("/marketing/suppressions?done=lifted");
}

/** Asks whether one typed address is suppressed. The address is hashed by the API, not kept. */
export async function checkAddress(
  previous: CheckState,
  formData: FormData,
): Promise<CheckState> {
  const attempt = previous.attempt + 1;
  const address = String(formData.get("address") ?? "").trim();
  try {
    const result = await apiFetch<AddressCheckResult>(
      "/marketing/suppressions/check",
      { method: "POST", body: JSON.stringify({ address }) },
    );
    return { attempt, address, result, error: null };
  } catch (error) {
    return { attempt, address, result: null, error: toErrorInfo(error) };
  }
}
