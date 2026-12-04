import type { ApiErrorInfo } from "@/lib/api-error";

/**
 * Words and small rules for the unsubscribe page and the suppression list (ADR 0043, MK1b).
 * No server code here, so the page, the Server Actions and the tests all share it.
 */

export const UNSUBSCRIBE_LANGUAGES = ["en", "hi", "te"] as const;
export type UnsubscribeLanguage = (typeof UNSUBSCRIBE_LANGUAGES)[number];

export const LANGUAGE_NAMES: Record<UnsubscribeLanguage, string> = {
  en: "English",
  hi: "हिन्दी",
  te: "తెలుగు",
};

export function isUnsubscribeLanguage(v: unknown): v is UnsubscribeLanguage {
  return (
    typeof v === "string" &&
    (UNSUBSCRIBE_LANGUAGES as readonly string[]).includes(v)
  );
}

/** The chosen language: the page's own ?lang= first, then the browser's, else English. */
export function pickLanguage(
  param: string | string[] | undefined,
  acceptLanguage: string | null,
): UnsubscribeLanguage {
  const first = Array.isArray(param) ? param[0] : param;
  if (isUnsubscribeLanguage(first)) return first;
  for (const part of (acceptLanguage ?? "").split(",")) {
    const code = part.split(";")[0]?.trim().toLowerCase().split("-")[0] ?? "";
    if (isUnsubscribeLanguage(code)) return code;
  }
  return "en";
}

/**
 * A signed link is two base64url parts joined by a dot, at most 600 characters (the API
 * checks the signature). This only keeps an odd path from being sent to the API.
 */
const TOKEN = /^[A-Za-z0-9_-]{4,590}\.[A-Za-z0-9_-]{4,590}$/;
export const isLinkToken = (v: string): boolean =>
  v.length >= 10 && v.length <= 600 && TOKEN.test(v);

export type UnsubscribeText = {
  title: string;
  intro: string;
  button: string;
  doneTitle: string;
  done: string;
  invalidTitle: string;
  invalid: string;
  unavailable: string;
  again: string;
};

// The Hindi and Telugu words still need a read-through by native speakers.
export const UNSUBSCRIBE_TEXT: Record<UnsubscribeLanguage, UnsubscribeText> = {
  en: {
    title: "Unsubscribe from marketing e-mail",
    intro:
      "You are about to stop receiving marketing e-mail from this organisation. This stops marketing e-mail only.",
    button: "Yes, unsubscribe me",
    doneTitle: "You are unsubscribed",
    done: "You will not receive marketing e-mail from us any more.",
    invalidTitle: "This link is not valid",
    invalid:
      "It may be incomplete, damaged or too old. Open the link in the latest e-mail again, or contact the sender.",
    unavailable:
      "Unsubscribing is not available right now. Please try again later.",
    again:
      "If you change your mind later, tell the sender that you want e-mail again.",
  },
  hi: {
    title: "मार्केटिंग ई-मेल की सदस्यता समाप्त करें",
    intro:
      "आप इस संस्था के मार्केटिंग ई-मेल पाना बंद करने जा रहे हैं। इससे केवल मार्केटिंग ई-मेल रुकेंगे।",
    button: "हाँ, मेरी सदस्यता समाप्त करें",
    doneTitle: "आपकी सदस्यता समाप्त हो गई है",
    done: "अब आपको हमारी ओर से मार्केटिंग ई-मेल नहीं मिलेंगे।",
    invalidTitle: "यह लिंक मान्य नहीं है",
    invalid:
      "लिंक अधूरा, बिगड़ा हुआ या बहुत पुराना हो सकता है। ई-मेल में दिया गया लिंक दोबारा खोलें, या भेजने वाले से संपर्क करें।",
    unavailable:
      "अभी सदस्यता समाप्त करना संभव नहीं है। कृपया बाद में दोबारा कोशिश करें।",
    again:
      "बाद में मन बदलने पर आप भेजने वाले को बता सकते हैं कि आप फिर से ई-मेल चाहते हैं।",
  },
  te: {
    title: "మార్కెటింగ్ ఇ-మెయిల్ చందా రద్దు చేయండి",
    intro:
      "మీరు ఈ సంస్థ నుండి మార్కెటింగ్ ఇ-మెయిల్‌లు అందుకోవడం ఆపబోతున్నారు. ఇది మార్కెటింగ్ ఇ-మెయిల్‌లను మాత్రమే ఆపుతుంది.",
    button: "అవును, నా చందాను రద్దు చేయండి",
    doneTitle: "మీ చందా రద్దు అయింది",
    done: "ఇకపై మీకు మా నుండి మార్కెటింగ్ ఇ-మెయిల్‌లు రావు.",
    invalidTitle: "ఈ లింక్ చెల్లదు",
    invalid:
      "లింక్ అసంపూర్ణంగా, పాడైపోయి లేదా చాలా పాతదై ఉండవచ్చు. ఇ-మెయిల్‌లోని లింక్‌ను మళ్లీ తెరవండి, లేదా పంపినవారిని సంప్రదించండి.",
    unavailable:
      "ప్రస్తుతం చందా రద్దు చేయడం సాధ్యం కాదు. దయచేసి కొంతసేపటి తర్వాత మళ్లీ ప్రయత్నించండి.",
    again:
      "తర్వాత మనసు మార్చుకుంటే, మీరు మళ్లీ ఇ-మెయిల్‌లు కోరుకుంటున్నారని పంపినవారికి చెప్పవచ్చు.",
  },
};

// --- the suppression list (administrators) -------------------------------------------------

export type Suppression = {
  id: string;
  reason: string;
  source: string;
  hash_prefix: string;
  created_at: string;
  lifted_at: string | null;
  lift_note: string | null;
};
export type SuppressionPage = { items: Suppression[]; total: number };
export type AddressCheckResult = {
  suppressed: boolean;
  entry: Suppression | null;
};

export const SUPPRESSION_REASON_LABELS: Record<string, string> = {
  unsubscribed: "Unsubscribed",
  bounced: "Address bounced",
  complained: "Marked as spam",
  manual: "Added by hand",
};
export const SUPPRESSION_SOURCE_LABELS: Record<string, string> = {
  unsubscribe_link: "Unsubscribe link",
  provider: "E-mail provider",
};

/** What the address check shows: what was typed and the answer (or the refusal). */
export type CheckState = {
  attempt: number;
  address: string;
  result: AddressCheckResult | null;
  error: ApiErrorInfo | null;
};
export const initialCheckState: CheckState = {
  attempt: 0,
  address: "",
  result: null,
  error: null,
};

export const suppressionReason = (code: string): string =>
  SUPPRESSION_REASON_LABELS[code] ?? "Other";
export const suppressionSource = (code: string): string =>
  SUPPRESSION_SOURCE_LABELS[code] ?? "Other";
