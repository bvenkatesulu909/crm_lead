import type { Metadata } from "next";
import Link from "next/link";
import { headers } from "next/headers";
import { connection } from "next/server";

import { checkLink } from "@/lib/server/unsubscribe";
import {
  LANGUAGE_NAMES,
  UNSUBSCRIBE_LANGUAGES,
  UNSUBSCRIBE_TEXT,
  isLinkToken,
  pickLanguage,
} from "@/lib/unsubscribe";

import { confirmUnsubscribe } from "./actions";

// The link is a secret: keep it out of the Referer header and out of search engines.
export const metadata: Metadata = {
  title: "Unsubscribe",
  referrer: "no-referrer",
  robots: { index: false, follow: false },
};

/**
 * The page an e-mail's unsubscribe link opens (ADR 0043, MK1b). No menu, no sign-in. Opening
 * it only CHECKS the link; nobody is unsubscribed until the button is pressed (mail scanners
 * that open links must not unsubscribe anyone). English, Hindi and Telugu.
 */
export default async function UnsubscribePage({
  params,
  searchParams,
}: PageProps<"/unsubscribe/[token]">) {
  await connection();
  const { token } = await params;
  const query = await searchParams;
  const lang = pickLanguage(
    query.lang,
    (await headers()).get("accept-language"),
  );
  const text = UNSUBSCRIBE_TEXT[lang];
  const result = Array.isArray(query.result) ? query.result[0] : query.result;

  // What to show: the outcome of a press, or else whether the link is valid.
  let state: "ask" | "done" | "invalid" | "unavailable";
  if (!isLinkToken(token)) state = "invalid";
  else if (result === "done") state = "done";
  else if (result === "unavailable") state = "unavailable";
  else if (result === "invalid") state = "invalid";
  else {
    const check = await checkLink(token);
    state =
      check === "ok" ? "ask" : check === "invalid" ? "invalid" : "unavailable";
  }

  const heading =
    state === "done"
      ? text.doneTitle
      : state === "invalid"
        ? text.invalidTitle
        : text.title;
  return (
    <main lang={lang} className="mx-auto flex min-h-dvh max-w-lg flex-col justify-center px-4 py-8">
      <div className="rounded-lg bg-white p-6 shadow-sm ring-1 ring-slate-200">
        <h1 className="text-xl font-semibold tracking-tight text-slate-900">{heading}</h1>
        {state === "ask" && (
          <>
            <p className="mt-3 text-sm text-slate-700">{text.intro}</p>
            <form action={confirmUnsubscribe.bind(null, token, lang)} className="mt-5">
              <button
                type="submit"
                className="rounded-md bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600"
              >
                {text.button}
              </button>
            </form>
          </>
        )}
        {state === "done" && (
          <>
            <p className="mt-3 text-sm text-slate-700" role="status">{text.done}</p>
            <p className="mt-3 text-sm text-slate-600">{text.again}</p>
          </>
        )}
        {state === "invalid" && <p className="mt-3 text-sm text-slate-700">{text.invalid}</p>}
        {state === "unavailable" && (
          <p className="mt-3 text-sm text-slate-700" role="alert">{text.unavailable}</p>
        )}
      </div>
      <nav aria-label="Language" className="mt-4 flex justify-center gap-4 text-sm">
        {UNSUBSCRIBE_LANGUAGES.map((code) => (
          <Link
            key={code}
            href={`/unsubscribe/${token}?lang=${code}${result ? `&result=${encodeURIComponent(result)}` : ""}`}
            lang={code}
            aria-current={code === lang ? "true" : undefined}
            className={code === lang ? "font-semibold text-slate-900" : "text-brand-700 hover:underline"}
          >
            {LANGUAGE_NAMES[code]}
          </Link>
        ))}
      </nav>
    </main>
  ); // prettier-ignore
}
