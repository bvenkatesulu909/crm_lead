import "server-only";

import { serverConfig } from "@/lib/server/config";
import { isLinkToken } from "@/lib/unsubscribe";

/**
 * The public unsubscribe call, made from this server (ADR 0043, MK1b). No sign-in: the signed
 * token in the link is the proof, and the API checks it. Never throws and never logs the token.
 */
export type LinkOutcome = "ok" | "invalid" | "unavailable";

async function call(
  token: string,
  method: "GET" | "POST",
): Promise<LinkOutcome> {
  // Only a token of the right shape is ever put into the API address.
  if (!isLinkToken(token)) return "invalid";
  try {
    const response = await fetch(
      `${serverConfig().API_BASE_URL}/public/unsubscribe/${token}`,
      {
        method,
        headers: { Accept: "application/json" },
        cache: "no-store",
        signal: AbortSignal.timeout(10_000),
      },
    );
    if (response.ok) return "ok";
    // 400 = forged, edited, old or unknown (the API says the same for all of them).
    return response.status === 400 ||
      response.status === 404 ||
      response.status === 422
      ? "invalid"
      : "unavailable";
  } catch {
    return "unavailable";
  }
}

/** Is the link valid? Changes nothing (a GET), so a mail scanner that opens it is harmless. */
export const checkLink = (token: string) => call(token, "GET");
/** Unsubscribes the person the link was made for. Safe to repeat. */
export const unsubscribeByLink = (token: string) => call(token, "POST");
