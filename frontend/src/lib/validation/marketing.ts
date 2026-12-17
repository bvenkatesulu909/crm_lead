import { z } from "zod";

/**
 * Campaign form rules - the same limits as backend/app/modules/marketing/rules.py. The API
 * checks everything again (the server never trusts the browser).
 */
const DATE = /^\d{4}-\d{2}-\d{2}$/;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
// Characters that are invisible or control codes (the API refuses them too).
const HIDDEN = new RegExp(
  "[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2060-\u2064\ufeff]",
);

const optionalDate = (message: string) =>
  z
    .string()
    .trim()
    .refine((v) => v === "" || DATE.test(v), message)
    .transform((v) => (v === "" ? null : v));

export const campaignSchema = z
  .object({
    name: z
      .string()
      .trim()
      .min(1, "Give the campaign a name.")
      .max(120, "The name can be at most 120 characters.")
      .refine((v) => !HIDDEN.test(v), "The name has a hidden character."),
    description: z
      .string()
      .trim()
      .max(2000, "The description can be at most 2000 characters.")
      .refine((v) => !HIDDEN.test(v), "The description has a hidden character.")
      .transform((v) => (v === "" ? null : v)),
    channel: z.string().trim().min(1, "Choose a channel."),
    segment_id: z
      .string()
      .trim()
      .refine(
        (v) => v === "" || UUID.test(v),
        "Choose a segment from the list.",
      )
      .transform((v) => (v === "" ? null : v)),
    template_id: z
      .string()
      .trim()
      .refine(
        (v) => v === "" || UUID.test(v),
        "Choose a template from the list.",
      )
      .transform((v) => (v === "" ? null : v)),
    start_date: optionalDate("Enter the start date."),
    end_date: optionalDate("Enter the end date."),
  })
  .refine((v) => !(v.start_date && v.end_date && v.end_date < v.start_date), {
    path: ["end_date"],
    message: "The end date cannot be before the start date.",
  });

export function campaignErrors(error: z.ZodError): Record<string, string> {
  const errors: Record<string, string> = {};
  for (const issue of error.issues)
    errors[String(issue.path[0])] ??= issue.message;
  return errors;
}
