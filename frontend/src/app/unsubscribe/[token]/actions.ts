"use server";

import { redirect } from "next/navigation";

import { unsubscribeByLink } from "@/lib/server/unsubscribe";
import { isLinkToken, isUnsubscribeLanguage } from "@/lib/unsubscribe";

/**
 * The button on the unsubscribe page. The token comes from the page address and is untrusted:
 * only a token of the right shape is sent on, and the API checks the signature. Whatever happens
 * the person lands on the same page again, which shows the result in their language.
 */
export async function confirmUnsubscribe(token: string, language: string) {
  const lang = isUnsubscribeLanguage(language) ? language : "en";
  if (!isLinkToken(token)) redirect(`/unsubscribe/invalid?lang=${lang}`);
  const outcome = await unsubscribeByLink(token);
  const result =
    outcome === "ok"
      ? "done"
      : outcome === "invalid"
        ? "invalid"
        : "unavailable";
  redirect(`/unsubscribe/${token}?lang=${lang}&result=${result}`);
}
