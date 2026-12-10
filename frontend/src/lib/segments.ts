/**
 * Audience segments (Marketing Sprint 2b): types, the conditions a form can build and the words
 * for the counts. Display only: the API checks every condition and decides who is counted
 * (backend/app/modules/marketing/segment_rules.py). Nothing is sent to anyone.
 */

import { SEGMENTS as CUSTOMER_SEGMENTS } from "@/lib/api-types";

export type AudienceCounts = {
  matching: number;
  reachable: number;
  no_email: number;
  consent_unknown: number;
  consent_withdrawn: number;
  suppressed: number;
};

export type SegmentConditions = {
  preferred_languages?: string[];
  owner_id?: string;
  primary_only?: boolean;
  has_account?: boolean;
  countries?: string[];
  regions?: string[];
  cities?: string[];
  industries?: string[];
  account_segments?: string[];
};

/** Every condition this screen can show and send back. */
const FORM_KEYS = new Set([
  "preferred_languages",
  "owner_id",
  "primary_only",
  "has_account",
  "countries",
  "regions",
  "cities",
  "industries",
  "account_segments",
]);

/**
 * Conditions a saved segment holds that the form does not know. Saving sends the whole set, so
 * editing such a segment would silently drop them and reach MORE people: the edit page refuses.
 */
export const unknownConditions = (conditions: object) =>
  Object.keys(conditions).filter((key) => !FORM_KEYS.has(key));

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
export const MAX_COMPANY_VALUES = 10;
const COMPANY_VALUE_MAX = 100;

/** One value per line, so a value that holds a comma stays whole. */
export const COMPANY_TEXT_FIELDS = [
  ["regions", "Company region"],
  ["cities", "Company city"],
  ["industries", "Company industry"],
] as const;

/** The form's three-way choice for "works at an account". */
export const HAS_ACCOUNT_CHOICES = [
  ["", "Either"],
  ["yes", "Only contacts at an account"],
  ["no", "Only contacts without an account"],
] as const;

/** The typed values of one company field, without blanks or repeats (capitals ignored). */
function companyValues(raw: string, separator: RegExp) {
  const values = raw
    .split(separator)
    .map((value) => value.trim().toLowerCase())
    .filter(Boolean);
  return [...new Set(values)].sort();
}

function companyProblem(values: string[]) {
  if (values.length > MAX_COMPANY_VALUES)
    return `Choose at most ${MAX_COMPANY_VALUES} values.`;
  if (values.some((value) => value.length > COMPANY_VALUE_MAX))
    return `Each value can be at most ${COMPANY_VALUE_MAX} characters.`;
  return null;
}

/**
 * The conditions a segment form describes. Only what is set is sent, and only the documented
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

  // The API compares these ignoring capitals; countries are two capital letters.
  const countries = companyValues(
    String(formData.get("countries") ?? ""),
    /[\s,]+/,
  ).map((code) => code.toUpperCase());
  if (countries.some((code) => !/^[A-Z]{2}$/.test(code)))
    errors.countries = "A country is a two-letter code, like IN.";
  else {
    const problem = companyProblem(countries);
    if (problem) errors.countries = problem;
    else if (countries.length > 0) conditions.countries = countries;
  }

  for (const [key] of COMPANY_TEXT_FIELDS) {
    const values = companyValues(String(formData.get(key) ?? ""), /[\r\n]+/);
    const problem = companyProblem(values);
    if (problem) errors[key] = problem;
    else if (values.length > 0) conditions[key] = values;
  }

  const segments = [
    ...new Set(formData.getAll("account_segments").map(String)),
  ].sort();
  if (
    segments.some((s) => !(CUSTOMER_SEGMENTS as readonly string[]).includes(s))
  )
    errors.account_segments = "Choose from the list.";
  else if (segments.length > 0) conditions.account_segments = segments;

  const company = ["countries", "account_segments"]
    .concat(COMPANY_TEXT_FIELDS.map(([key]) => key))
    .some((key) => key in conditions);
  if (conditions.has_account === false && company)
    errors.has_account =
      "Company conditions cannot be used for people without a company.";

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
    countries: (conditions.countries ?? []).join(", "),
    regions: (conditions.regions ?? []).join("\n"),
    cities: (conditions.cities ?? []).join("\n"),
    industries: (conditions.industries ?? []).join("\n"),
    account_segments: conditions.account_segments ?? [],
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
    {
      key: "suppressed",
      count: counts.suppressed,
      text: "are on the do-not-e-mail list",
    },
  ].filter((row) => row.count > 0);
}

export const plural = (n: number, one: string, many: string) =>
  `${n} ${n === 1 ? one : many}`;
