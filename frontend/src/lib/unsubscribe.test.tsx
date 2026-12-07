// Marketing MK1b (ADR 0043): the public unsubscribe page in three languages and the
// administrators' suppression list. The page never unsubscribes on its own (opening a link is
// not consent); the list never shows an address.
import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import SuppressionsPage from "@/app/(app)/marketing/suppressions/page";
import {
  checkAddress,
  liftSuppression,
} from "@/app/(app)/marketing/suppressions/actions";
import { confirmUnsubscribe } from "@/app/unsubscribe/[token]/actions";
import UnsubscribePage from "@/app/unsubscribe/[token]/page";
import { ApiError } from "@/lib/api-error";
import { initialDialogState } from "@/lib/dialog-state";
import {
  UNSUBSCRIBE_LANGUAGES,
  UNSUBSCRIBE_TEXT,
  initialCheckState,
  isLinkToken,
  pickLanguage,
  type Suppression,
} from "@/lib/unsubscribe";

const apiFetch = vi.fn();
const getMe = vi.fn();
vi.mock("@/lib/server/api", () => ({
  apiFetch: (...a: unknown[]) => apiFetch(...a),
  getMe: () => getMe(),
}));
vi.mock("@/lib/server/config", () => ({
  serverConfig: () => ({ API_BASE_URL: "http://api.test/api/v1" }),
}));
const acceptLanguage = vi.fn<() => string | null>(() => null);
vi.mock("next/headers", () => ({
  headers: async () => ({ get: () => acceptLanguage() }),
}));
vi.mock("next/server", () => ({ connection: async () => undefined }));
vi.mock("next/navigation", () => ({
  redirect: (to: string) => {
    throw new Error(`REDIRECT:${to}`);
  },
}));

const TOKEN = "eyJjIjpudWxsfQ.c2lnbmF0dXJlMTIzNDU2";
const ID = "11111111-1111-4111-8111-111111111111";
const ADMIN = {
  permissions: ["marketing:read", "marketing:write", "marketing:archive"],
};
const MANAGER = { permissions: ["marketing:read", "marketing:write"] };

function entry(changes: Partial<Suppression> = {}): Suppression {
  return {
    id: ID,
    reason: "unsubscribed",
    source: "unsubscribe_link",
    hash_prefix: "ab12cd34",
    created_at: "2026-12-03T09:00:00Z",
    lifted_at: null,
    lift_note: null,
    ...changes,
  };
}

const fetchMock = vi.fn();
beforeEach(() => {
  vi.clearAllMocks();
  acceptLanguage.mockReturnValue(null);
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

// --- words and small rules ------------------------------------------------------------------

describe("language choice", () => {
  it("the page's own choice comes first, then the browser's, else English", () => {
    expect(pickLanguage("te", "hi")).toBe("te");
    expect(pickLanguage(["hi", "te"], null)).toBe("hi");
    expect(pickLanguage(undefined, "te-IN,en;q=0.8")).toBe("te");
    expect(pickLanguage(undefined, "fr-FR, hi;q=0.5")).toBe("hi");
    expect(pickLanguage(undefined, "fr-FR")).toBe("en");
    expect(pickLanguage("xx", null)).toBe("en");
    expect(pickLanguage("<script>", "")).toBe("en");
  });

  it("every language has every sentence, and Hindi and Telugu use their own script", () => {
    const keys = Object.keys(UNSUBSCRIBE_TEXT.en);
    for (const lang of UNSUBSCRIBE_LANGUAGES) {
      expect(Object.keys(UNSUBSCRIBE_TEXT[lang])).toEqual(keys);
      for (const value of Object.values(UNSUBSCRIBE_TEXT[lang]))
        expect(value.trim().length).toBeGreaterThan(5);
    }
    expect(UNSUBSCRIBE_TEXT.hi.button).toMatch(/[ऀ-ॿ]/);
    expect(UNSUBSCRIBE_TEXT.te.button).toMatch(/[ఀ-౿]/);
  });
});

describe("which paths may be sent to the API", () => {
  it("accepts the shape of a signed link", () => {
    expect(isLinkToken(TOKEN)).toBe(true);
  });
  it.each([
    "",
    "short",
    "no-dot-in-this-long-text-at-all",
    "a.b.c.dddddddddd",
    "../../etc/passwd.aaaaaaaa",
    "abcd/efgh.ijklmnop",
    "abcd?x=1.ijklmnop",
    `${"a".repeat(595)}.${"b".repeat(10)}`,
    "abcdefgh.ijklmn p",
  ])("refuses %j", (value) => {
    expect(isLinkToken(value)).toBe(false);
  });
});

// --- the call to the API ---------------------------------------------------------------------

describe("the unsubscribe call", () => {
  it("checks with a GET and unsubscribes with a POST, to the token's own address", async () => {
    const { checkLink, unsubscribeByLink } =
      await import("@/lib/server/unsubscribe");
    fetchMock.mockResolvedValue({ ok: true, status: 200 });
    expect(await checkLink(TOKEN)).toBe("ok");
    expect(await unsubscribeByLink(TOKEN)).toBe("ok");
    const [first, second] = fetchMock.mock.calls;
    expect(first[0]).toBe(`http://api.test/api/v1/public/unsubscribe/${TOKEN}`);
    expect(first[1].method).toBe("GET");
    expect(second[1].method).toBe("POST");
    // No sign-in and no body: the signed link is the proof.
    expect(second[1].headers.Authorization).toBeUndefined();
    expect(second[1].body).toBeUndefined();
  });

  it("never calls the API for a path that is not a link", async () => {
    const { checkLink, unsubscribeByLink } =
      await import("@/lib/server/unsubscribe");
    expect(await checkLink("../admin")).toBe("invalid");
    expect(await unsubscribeByLink("x".repeat(700))).toBe("invalid");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("tells a refused link from an API that cannot be reached, and never throws", async () => {
    const { unsubscribeByLink } = await import("@/lib/server/unsubscribe");
    fetchMock.mockResolvedValueOnce({ ok: false, status: 400 });
    expect(await unsubscribeByLink(TOKEN)).toBe("invalid");
    fetchMock.mockResolvedValueOnce({ ok: false, status: 503 });
    expect(await unsubscribeByLink(TOKEN)).toBe("unavailable");
    fetchMock.mockResolvedValueOnce({ ok: false, status: 500 });
    expect(await unsubscribeByLink(TOKEN)).toBe("unavailable");
    fetchMock.mockRejectedValueOnce(new Error("connection refused"));
    expect(await unsubscribeByLink(TOKEN)).toBe("unavailable");
  });

  it("does not write the token to the log", async () => {
    const { unsubscribeByLink } = await import("@/lib/server/unsubscribe");
    const log = vi.spyOn(console, "error").mockImplementation(() => undefined);
    fetchMock.mockRejectedValueOnce(new Error(`failed for ${TOKEN}`));
    await unsubscribeByLink(TOKEN);
    expect(JSON.stringify(log.mock.calls)).not.toContain(TOKEN);
    log.mockRestore();
  });
});

// --- the button ------------------------------------------------------------------------------

describe("the unsubscribe button", () => {
  it("unsubscribes and comes back to the page in the same language", async () => {
    fetchMock.mockResolvedValue({ ok: true, status: 200 });
    await expect(confirmUnsubscribe(TOKEN, "hi")).rejects.toThrow(
      `REDIRECT:/unsubscribe/${TOKEN}?lang=hi&result=done`,
    );
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][1].method).toBe("POST");
  });

  it("shows a refused link and an unreachable API as such", async () => {
    fetchMock.mockResolvedValueOnce({ ok: false, status: 400 });
    await expect(confirmUnsubscribe(TOKEN, "te")).rejects.toThrow(
      "result=invalid",
    );
    fetchMock.mockResolvedValueOnce({ ok: false, status: 503 });
    await expect(confirmUnsubscribe(TOKEN, "en")).rejects.toThrow(
      "result=unavailable",
    );
  });

  it("sends nothing for a bad token and cannot be given a language of its own making", async () => {
    await expect(confirmUnsubscribe("../x", "en")).rejects.toThrow(
      "REDIRECT:/unsubscribe/invalid?lang=en",
    );
    expect(fetchMock).not.toHaveBeenCalled();
    fetchMock.mockResolvedValue({ ok: true, status: 200 });
    await expect(
      confirmUnsubscribe(TOKEN, "en&result=done<script>"),
    ).rejects.toThrowError(
      new Error(`REDIRECT:/unsubscribe/${TOKEN}?lang=en&result=done`),
    );
  });
});

// --- the page --------------------------------------------------------------------------------

async function page(searchParams: Record<string, string> = {}, token = TOKEN) {
  return render(
    await UnsubscribePage({
      params: Promise.resolve({ token }),
      searchParams: Promise.resolve(searchParams),
    } as never),
  );
}

describe("the unsubscribe page", () => {
  it("asks first: opening a valid link only checks it and unsubscribes nobody", async () => {
    fetchMock.mockResolvedValue({ ok: true, status: 200 });
    await page();
    expect(
      screen.getByRole("button", { name: UNSUBSCRIBE_TEXT.en.button }),
    ).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][1].method).toBe("GET");
  });

  it("says the link is not valid when the API refuses it", async () => {
    fetchMock.mockResolvedValue({ ok: false, status: 400 });
    await page();
    expect(
      screen.getByRole("heading", { name: UNSUBSCRIBE_TEXT.en.invalidTitle }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("says so when unsubscribing is not set up or the API is down", async () => {
    fetchMock.mockResolvedValue({ ok: false, status: 503 });
    await page();
    expect(screen.getByRole("alert")).toHaveTextContent(
      UNSUBSCRIBE_TEXT.en.unavailable,
    );
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("a path that is not a link never reaches the API", async () => {
    await page({}, "not-a-link");
    expect(
      screen.getByRole("heading", { name: UNSUBSCRIBE_TEXT.en.invalidTitle }),
    ).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("shows the confirmation after the button without asking the API again", async () => {
    await page({ result: "done" });
    expect(screen.getByRole("status")).toHaveTextContent(
      UNSUBSCRIBE_TEXT.en.done,
    );
    expect(screen.queryByRole("button")).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("uses the language in the address, else the browser's, and marks the text's language", async () => {
    fetchMock.mockResolvedValue({ ok: true, status: 200 });
    const { container, unmount } = await page({ lang: "hi" });
    expect(
      screen.getByRole("button", { name: UNSUBSCRIBE_TEXT.hi.button }),
    ).toBeInTheDocument();
    expect(container.querySelector("main")).toHaveAttribute("lang", "hi");
    unmount();
    acceptLanguage.mockReturnValue("te-IN,en;q=0.5");
    await page();
    expect(
      screen.getByRole("button", { name: UNSUBSCRIBE_TEXT.te.button }),
    ).toBeInTheDocument();
  });

  it("offers the three languages and keeps the link when switching", async () => {
    fetchMock.mockResolvedValue({ ok: true, status: 200 });
    await page({ lang: "en" });
    const nav = screen.getByRole("navigation", { name: "Language" });
    const links = nav.querySelectorAll("a");
    expect([...links].map((a) => a.textContent)).toEqual([
      "English",
      "हिन्दी",
      "తెలుగు",
    ]);
    expect(links[1]).toHaveAttribute("href", `/unsubscribe/${TOKEN}?lang=hi`);
  });

  it("keeps the link out of the Referer header and out of search engines", async () => {
    const { metadata } = await import("@/app/unsubscribe/[token]/page");
    expect(metadata.referrer).toBe("no-referrer");
    expect(metadata.robots).toMatchObject({ index: false });
  });
});

// --- the list for administrators --------------------------------------------------------------

async function list(searchParams: Record<string, string> = {}) {
  return render(
    await SuppressionsPage({
      searchParams: Promise.resolve(searchParams),
    } as never),
  );
}

describe("the suppression list page", () => {
  it("shows an administrator the entries, with a fingerprint and no address", async () => {
    getMe.mockResolvedValue(ADMIN);
    apiFetch.mockResolvedValue({
      items: [
        entry(),
        entry({
          id: "22222222-2222-4222-8222-222222222222",
          reason: "bounced",
          source: "provider",
        }),
      ],
      total: 2,
    });
    await list();
    expect(apiFetch.mock.calls[0][0]).toBe(
      "/marketing/suppressions?state=active&limit=25&offset=0",
    );
    expect(screen.getByText("Unsubscribed")).toBeInTheDocument();
    expect(screen.getByText("Address bounced")).toBeInTheDocument();
    expect(screen.getAllByText("ab12cd34", { selector: "td" })).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: "Lift" })).toHaveLength(2);
    expect(document.body.textContent).not.toMatch(/@/);
  });

  it("shows lifted entries as history with the reason, and no Lift button", async () => {
    getMe.mockResolvedValue(ADMIN);
    apiFetch.mockResolvedValue({
      items: [
        entry({
          lifted_at: "2026-12-04T09:00:00Z",
          lift_note: "Asked by phone",
        }),
      ],
      total: 1,
    });
    await list({ state: "lifted" });
    expect(apiFetch.mock.calls[0][0]).toContain("state=lifted");
    expect(screen.getByText("Asked by phone")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Lift" })).toBeNull();
  });

  it("an empty list says so", async () => {
    getMe.mockResolvedValue(ADMIN);
    apiFetch.mockResolvedValue({ items: [], total: 0 });
    await list();
    expect(screen.getByText("The list is empty")).toBeInTheDocument();
  });

  it("is for administrators only: a manager sees no data and the API is not asked", async () => {
    getMe.mockResolvedValue(MANAGER);
    await list();
    expect(
      screen.getByText("You don't have access to this page"),
    ).toBeInTheDocument();
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("shows a refusal from the API as no access", async () => {
    getMe.mockResolvedValue(ADMIN);
    apiFetch.mockRejectedValue(
      new ApiError(403, { title: "Forbidden", status: 403, detail: "No." }),
    );
    await list();
    expect(
      screen.getByText("You don't have access to this page"),
    ).toBeInTheDocument();
  });

  it("confirms a lift after the redirect", async () => {
    getMe.mockResolvedValue(ADMIN);
    apiFetch.mockResolvedValue({ items: [], total: 0 });
    await list({ done: "lifted" });
    expect(screen.getByText("The suppression was lifted.")).toBeInTheDocument();
  });
});

describe("lifting an entry", () => {
  it("sends only the reason, to the entry's own address, then goes back to the list", async () => {
    apiFetch.mockResolvedValue(undefined);
    const form = new FormData();
    form.set("note", "  Asked by phone ");
    form.set("tenant_id", "not-allowed");
    await expect(liftSuppression(ID, initialDialogState, form)).rejects.toThrow(
      "REDIRECT:/marketing/suppressions?done=lifted",
    );
    expect(apiFetch).toHaveBeenCalledWith(
      `/marketing/suppressions/${ID}/lift`,
      { method: "POST", body: JSON.stringify({ note: "Asked by phone" }) },
    );
  });

  it("asks for a reason and does not call the API without one", async () => {
    for (const note of ["", "   ", "x".repeat(201)]) {
      const form = new FormData();
      form.set("note", note);
      const state = await liftSuppression(ID, initialDialogState, form);
      expect(state.fieldErrors.note).toBeTruthy();
    }
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("refuses an id that is not an id before anything is sent", async () => {
    const form = new FormData();
    form.set("note", "ok");
    await expect(
      liftSuppression("../../x", initialDialogState, form),
    ).rejects.toThrow("invalid suppression id");
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("shows the API's reason when the lift is refused", async () => {
    apiFetch.mockRejectedValue(
      new ApiError(404, {
        title: "Not Found",
        status: 404,
        detail: "Suppression not found.",
      }),
    );
    const form = new FormData();
    form.set("note", "ok");
    const state = await liftSuppression(ID, initialDialogState, form);
    expect(state.attempt).toBe(1);
    expect(state.error?.status).toBe(404);
  });
});

describe("checking one address", () => {
  it("sends only the typed address and gives back the answer", async () => {
    apiFetch.mockResolvedValue({ suppressed: true, entry: entry() });
    const form = new FormData();
    form.set("address", "  ada@example.test ");
    form.set("tenant_id", "not-allowed");
    const state = await checkAddress(initialCheckState, form);
    expect(apiFetch).toHaveBeenCalledWith("/marketing/suppressions/check", {
      method: "POST",
      body: JSON.stringify({ address: "ada@example.test" }),
    });
    expect(state.result?.suppressed).toBe(true);
    expect(state.address).toBe("ada@example.test");
  });

  it("keeps what was typed and shows the reason when the API refuses it", async () => {
    apiFetch.mockRejectedValue(
      new ApiError(400, {
        title: "Bad Request",
        status: 400,
        detail: "That does not look like an e-mail address.",
      }),
    );
    const form = new FormData();
    form.set("address", "nonsense");
    const state = await checkAddress(initialCheckState, form);
    expect(state.address).toBe("nonsense");
    expect(state.result).toBeNull();
    expect(state.error?.message).toContain("e-mail address");
  });
});
