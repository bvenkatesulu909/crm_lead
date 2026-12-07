// The Hindi and Telugu review sheet (docs/translation-review.md) is generated from the words
// visitors see. This fails when someone changes a word without regenerating the sheet, so a
// native speaker is never shown (or signs off) a sentence the site no longer says.
import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { CHAT_TEXT } from "@/lib/public-chat";
import { VOICE_TEXT } from "@/lib/public-voice";
import { UNSUBSCRIBE_TEXT } from "@/lib/unsubscribe";

const sheet = readFileSync(
  path.resolve(import.meta.dirname, "../../../docs/translation-review.md"),
  "utf8",
);

const all = { UNSUBSCRIBE_TEXT, CHAT_TEXT, VOICE_TEXT } as const;

describe("the translation review sheet", () => {
  it.each(Object.entries(all))(
    "has every sentence of %s in all three languages",
    (_name, texts) => {
      for (const language of ["en", "hi", "te"] as const) {
        for (const value of Object.values(texts[language])) {
          if (typeof value !== "string") continue;
          const cell = value.replaceAll("|", "\\|").replaceAll("\n", " ");
          expect(sheet, `${language}: ${value}`).toContain(cell);
        }
      }
    },
  );

  it("says plainly that no native speaker has reviewed it yet", () => {
    expect(sheet).toContain("NOT reviewed by a native speaker");
  });
});
