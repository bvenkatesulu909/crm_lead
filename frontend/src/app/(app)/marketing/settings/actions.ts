"use server";

import { redirect } from "next/navigation";

import { toErrorInfo } from "@/lib/api-error";
import type { FormState } from "@/lib/form-state";
import { apiFetch } from "@/lib/server/api";

/**
 * Saves the organisation's postal address (administrators). Only the address and the version the
 * person saw are sent - never an organisation or a person. The API checks the permission, the
 * address and the version again. A typed address is kept when the server refuses it.
 */
export async function saveSettings(
  currentVersion: number,
  previous: FormState,
  formData: FormData,
): Promise<FormState> {
  if (!Number.isInteger(currentVersion) || currentVersion < 0)
    throw new Error("invalid version");
  const attempt = previous.attempt + 1;
  const address = String(formData.get("postal_address") ?? "");
  const values = { postal_address: address };
  if (address.trim() === "")
    return {
      attempt,
      values,
      fieldErrors: { postal_address: "Enter the postal address." },
      error: null,
    };
  try {
    await apiFetch("/marketing/settings", {
      method: "PUT",
      body: JSON.stringify({
        postal_address: address,
        version: currentVersion,
      }),
    });
  } catch (error) {
    const info = toErrorInfo(error);
    return { attempt, values, fieldErrors: info.fieldErrors, error: info };
  }
  redirect("/marketing/settings?done=saved");
}
