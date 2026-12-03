/**
 * Audience segments (Marketing Sprint 2b): types, the conditions a form can build and the words
 * for the counts. Display only: the API checks every condition and decides who is counted
 * (backend/app/modules/marketing/segment_rules.py). Nothing is sent to anyone.
 */

export type AudienceCounts = {
  matching: number;
  reachable: number;
  no_email: number;
  consent_unknown: number;
  consent_withdrawn: number;
};

export type SegmentConditions = {
  preferred_languages?: string[];
  owner_id?: string;
  primary_only?: boolean;
  has_account?: boolean;
};

export type Segment = {
  id: string;
  name: string;
  description: string | null;
  conditions: SegmentConditions;
  summary: string[];
  created_by: string;
  archived_at: string | null;
  version: number;
  created_at: string;
  updated_at: string;
  audience: AudienceCounts | null;
};

export type SegmentPage = {
  items: Segment[];
  total: number;
  limit: number;
  offset: number;
};

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export const MAX_LANGUAGES = 5;

/** The form's three-way choice for "works at an account". */
export const HAS_ACCOUNT_CHOICES = [
  ["", "Either"],
  ["yes", "Only contacts at an account"],
  ["no", "Only contacts without an account"],
] as const;

/**
 * The conditions a segment form describes. Only what is set is sent, and only the four documented
 * keys exist, so a form can never send `email_consent` or `tenant_id`. Problems are in plain words.
 */
export function conditionsFromForm(formData: FormData): {
  conditions: SegmentConditions;
  errors: Record<string, string>;
} {
  const errors: Record<string, string> = {};
  const conditions: SegmentConditions = {};

  const languages = [...new Set(formData.getAll("languages").map(String))];
  if (languages.some((l) => !/^[a-z]{2}$/.test(l)))
    errors.languages = "A language is a two-letter code.";
  else if (languages.length > MAX_LANGUAGES)
    errors.languages = `Choose at most ${MAX_LANGUAGES} languages.`;
  else if (languages.length > 0)
    conditions.preferred_languages = languages.sort();

  const owner = String(formData.get("owner_id") ?? "").trim();
  if (owner !== "") {
    if (UUID.test(owner)) conditions.owner_id = owner;
    else errors.owner_id = "Choose a person from the list.";
  }

  if (formData.get("primary_only") === "on") conditions.primary_only = true;

  const account = String(formData.get("has_account") ?? "");
  if (account === "yes") conditions.has_account = true;
  else if (account === "no") conditions.has_account = false;
  else if (account !== "") errors.has_account = "Choose one of the options.";

  return { conditions, errors };
}

/** The form's own field values for a segment (used to fill an edit form). */
export function formValuesOf(conditions: SegmentConditions) {
  return {
    languages: conditions.preferred_languages ?? [],
    owner_id: conditions.owner_id ?? "",
    primary_only: conditions.primary_only === true,
    has_account:
      conditions.has_account === true
        ? "yes"
        : conditions.has_account === false
          ? "no"
          : "",
  };
}

/**
 * Who is left out and why, in the order the API checks the reasons (each contact is counted once).
 * Zero rows are not shown.
 */
export function leftOut(counts: AudienceCounts) {
  return [
    {
      key: "no_email",
      count: counts.no_email,
      text: "have no e-mail address",
    },
    {
      key: "consent_unknown",
      count: counts.consent_unknown,
      text: "have not said yes or no to e-mail yet",
    },
    {
      key: "consent_withdrawn",
      count: counts.consent_withdrawn,
      text: "said no to e-mail",
    },
  ].filter((row) => row.count > 0);
}

export const plural = (n: number, one: string, many: string) =>
  `${n} ${n === 1 ? one : many}`;
