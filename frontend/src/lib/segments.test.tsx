import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import MarketingPage from "@/app/(app)/marketing/page";
import {
  archiveSegment,
  createSegment,
  previewAudience,
  updateSegment,
} from "@/app/(app)/marketing/segments/actions";
import EditSegmentPage from "@/app/(app)/marketing/segments/[id]/edit/page";
import SegmentPage from "@/app/(app)/marketing/segments/[id]/page";
import NewSegmentPage from "@/app/(app)/marketing/segments/new/page";
import SegmentsPage from "@/app/(app)/marketing/segments/page";
import { SegmentActions } from "@/components/segment-actions";
import { SegmentForm } from "@/components/segment-form";
import { AudienceSummary } from "@/components/segment-views";
import { ApiError } from "@/lib/api-error";
import { initialDialogState } from "@/lib/dialog-state";
import { initialFormState, type FormState } from "@/lib/form-state";
import {
  conditionsFromForm,
  formValuesOf,
  leftOut,
  type AudienceCounts,
  type Segment,
} from "@/lib/segments";

const apiFetch = vi.fn();
const getMe = vi.fn();
vi.mock("@/lib/server/api", () => ({
  apiFetch: (...a: unknown[]) => apiFetch(...a),
  getMe: () => getMe(),
}));
vi.mock("next/navigation", () => ({
  redirect: (to: string) => {
    throw new Error(`REDIRECT:${to}`);
  },
  notFound: () => {
    throw new Error("NOT_FOUND");
  },
}));

const ID = "11111111-1111-4111-8111-111111111111";
const OWNER = "22222222-2222-4222-8222-222222222222";
const MANAGER = { permissions: ["marketing:read", "marketing:write"] };
const AGENT = { permissions: ["marketing:read"] };

const COUNTS: AudienceCounts = {
  matching: 10,
  reachable: 6,
  no_email: 2,
  consent_unknown: 1,
  consent_withdrawn: 1,
  suppressed: 0,
};

function segment(changes: Partial<Segment> = {}): Segment {
  return {
    id: ID,
    name: "Telugu buyers",
    description: "Buyers who prefer Telugu",
    conditions: { preferred_languages: ["te"] },
    summary: [
      "Has an e-mail address and has agreed to receive e-mail",
      "Prefers: te",
    ],
    created_by: "u1",
    archived_at: null,
    version: 3,
    created_at: "2026-12-01T09:00:00Z",
    updated_at: "2026-12-02T09:00:00Z",
    audience: COUNTS,
    ...changes,
  };
}

const page = (items: Segment[] = [segment({ audience: null })]) => ({
  items,
  total: items.length,
  limit: 25,
  offset: 0,
});

const USERS = [
  { id: OWNER, display_name: "Alex Agent", assignable: true, support: false },
  {
    id: "33333333-3333-4333-8333-333333333333",
    display_name: "Sam Support",
    assignable: false,
    support: true,
  },
];

function form(entries: [string, string][]) {
  const data = new FormData();
  for (const [k, v] of entries) data.append(k, v);
  return data;
}

function apiError(status: number, code: string) {
  return new ApiError(status, {
    title: "x",
    status,
    detail: "Server words",
    code,
    request_id: "r",
  });
}

function serve(routes: Record<string, unknown>) {
  apiFetch.mockImplementation(async (path: string) => {
    const key = Object.keys(routes).find((k) => path.startsWith(k));
    if (key === undefined) throw new Error(`unexpected API call ${path}`);
    const value = routes[key];
    if (value instanceof Error) throw value;
    return value;
  });
}

const search = (q: Record<string, string> = {}) =>
  ({ searchParams: Promise.resolve(q) }) as never;
const withId = (id: string, q: Record<string, string> = {}) =>
  ({
    params: Promise.resolve({ id }),
    searchParams: Promise.resolve(q),
  }) as never;

beforeEach(() => {
  apiFetch.mockReset();
  getMe.mockReset();
});

// --- helpers ---------------------------------------------------------------------------------

describe("conditionsFromForm", () => {
  it("an empty form means no conditions", () => {
    expect(conditionsFromForm(form([]))).toEqual({
      conditions: {},
      errors: {},
    });
  });

  it("builds only what is set, with languages sorted and without repeats", () => {
    const { conditions, errors } = conditionsFromForm(
      form([
        ["languages", "te"],
        ["languages", "hi"],
        ["languages", "te"],
        ["owner_id", OWNER],
        ["primary_only", "on"],
        ["has_account", "no"],
      ]),
    );
    expect(errors).toEqual({});
    expect(conditions).toEqual({
      preferred_languages: ["hi", "te"],
      owner_id: OWNER,
      primary_only: true,
      has_account: false,
    });
  });

  it("'yes' means has an account and an empty choice means either", () => {
    expect(
      conditionsFromForm(form([["has_account", "yes"]])).conditions,
    ).toEqual({
      has_account: true,
    });
    expect(conditionsFromForm(form([["has_account", ""]])).conditions).toEqual(
      {},
    );
  });

  it("can never send a key the API does not document", () => {
    const { conditions } = conditionsFromForm(
      form([
        ["languages", "hi"],
        ["email_consent", "granted"],
        ["tenant_id", "evil"],
        ["conditions", "{}"],
      ]),
    );
    expect(Object.keys(conditions)).toEqual(["preferred_languages"]);
  });

  it.each([
    [[["languages", "Hindi"]], "languages"],
    [[["languages", "h"]], "languages"],
    [[["owner_id", "not-an-id"]], "owner_id"],
    [[["has_account", "maybe"]], "has_account"],
    [
      ["en", "hi", "te", "ta", "kn", "mr"].map((l) => ["languages", l]),
      "languages",
    ],
  ] as [[string, string][], string][])("refuses %j", (entries, field) => {
    expect(Object.keys(conditionsFromForm(form(entries)).errors)).toEqual([
      field,
    ]);
  });

  it("form values of a saved segment round-trip", () => {
    expect(
      formValuesOf({
        preferred_languages: ["hi"],
        owner_id: OWNER,
        primary_only: true,
        has_account: false,
      }),
    ).toEqual({
      languages: ["hi"],
      owner_id: OWNER,
      primary_only: true,
      has_account: "no",
      countries: "",
      regions: "",
      cities: "",
      industries: "",
      account_segments: [],
    });
    expect(formValuesOf({})).toMatchObject({
      languages: [],
      owner_id: "",
      primary_only: false,
      has_account: "",
    });
  });
});

describe("leftOut", () => {
  it("lists the reasons in the order the API checks them and hides zeros", () => {
    expect(leftOut(COUNTS).map((r) => r.key)).toEqual([
      "no_email",
      "consent_unknown",
      "consent_withdrawn",
    ]);
    expect(
      leftOut({
        matching: 3,
        reachable: 3,
        no_email: 0,
        consent_unknown: 0,
        consent_withdrawn: 0,
        suppressed: 0,
      }),
    ).toEqual([]);
    expect(
      leftOut({ ...COUNTS, no_email: 0, consent_unknown: 0 }).map((r) => r.key),
    ).toEqual(["consent_withdrawn"]);
  });
});

// --- server actions --------------------------------------------------------------------------

describe("createSegment", () => {
  const entries: [string, string][] = [
    ["name", " Telugu buyers "],
    ["description", "Buyers"],
    ["languages", "te"],
    ["owner_id", OWNER],
    ["primary_only", "on"],
    ["has_account", "yes"],
  ];

  it("sends only the documented fields and goes to the new segment", async () => {
    apiFetch.mockResolvedValue({ id: ID });
    await expect(
      createSegment(
        initialFormState,
        form([
          ...entries,
          ["tenant_id", "evil"],
          ["created_by", "x"],
          ["email_consent", "granted"],
        ]),
      ),
    ).rejects.toThrow(`REDIRECT:/marketing/segments/${ID}?done=created`);
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe("/marketing/segments");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({
      name: "Telugu buyers",
      description: "Buyers",
      conditions: {
        preferred_languages: ["te"],
        owner_id: OWNER,
        primary_only: true,
        has_account: true,
      },
    });
  });

  it("an empty description is sent as null", async () => {
    apiFetch.mockResolvedValue({ id: ID });
    await expect(
      createSegment(
        initialFormState,
        form([
          ["name", "All"],
          ["description", "  "],
        ]),
      ),
    ).rejects.toThrow("REDIRECT");
    expect(JSON.parse(apiFetch.mock.calls[0][1].body)).toEqual({
      name: "All",
      description: null,
      conditions: {},
    });
  });

  it("does not call the API for a bad form and keeps what was typed", async () => {
    const state = await createSegment(
      initialFormState,
      form([
        ["name", "  "],
        ["description", "x".repeat(2001)],
        ["languages", "hi"],
        ["owner_id", "nope"],
      ]),
    );
    expect(apiFetch).not.toHaveBeenCalled();
    expect(Object.keys(state.fieldErrors).sort()).toEqual([
      "description",
      "name",
      "owner_id",
    ]);
    expect(state.values.languages).toBe("hi");
    expect(state.attempt).toBe(1);
  });

  it("shows the API's reason and keeps the typed values", async () => {
    apiFetch.mockRejectedValue(apiError(409, "segment_name_taken"));
    const state = await createSegment(initialFormState, form(entries));
    expect(state.error?.code).toBe("segment_name_taken");
    expect(state.values).toMatchObject({
      name: " Telugu buyers ",
      languages: "te",
      primary_only: "on",
    });
  });
});

describe("updateSegment", () => {
  it("sends the version, the whole condition set and clears an emptied description", async () => {
    apiFetch.mockResolvedValue({});
    await expect(
      updateSegment(
        ID,
        3,
        initialFormState,
        form([
          ["name", "Renamed"],
          ["description", ""],
          ["languages", "hi"],
        ]),
      ),
    ).rejects.toThrow(`REDIRECT:/marketing/segments/${ID}?done=updated`);
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe(`/marketing/segments/${ID}`);
    expect(init.method).toBe("PATCH");
    expect(JSON.parse(init.body)).toEqual({
      version: 3,
      name: "Renamed",
      clear_description: true,
      conditions: { preferred_languages: ["hi"] },
    });
  });

  it("a condition switched off is really removed (an empty set is sent)", async () => {
    apiFetch.mockResolvedValue({});
    await expect(
      updateSegment(
        ID,
        3,
        initialFormState,
        form([
          ["name", "Same"],
          ["description", "Text"],
        ]),
      ),
    ).rejects.toThrow("REDIRECT");
    expect(JSON.parse(apiFetch.mock.calls[0][1].body)).toMatchObject({
      description: "Text",
      clear_description: false,
      conditions: {},
    });
  });

  it("refuses a made-up id or version before calling the API", async () => {
    await expect(
      updateSegment("x", 3, initialFormState, form([["name", "A"]])),
    ).rejects.toThrow("invalid segment id");
    await expect(
      updateSegment(ID, 0, initialFormState, form([["name", "A"]])),
    ).rejects.toThrow("invalid version");
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("returns a version conflict to the form", async () => {
    apiFetch.mockRejectedValue(apiError(409, "version_conflict"));
    const state = await updateSegment(
      ID,
      3,
      initialFormState,
      form([["name", "A"]]),
    );
    expect(state.error?.code).toBe("version_conflict");
    expect(state.values.name).toBe("A");
  });
});

describe("archiveSegment", () => {
  it("sends only the version", async () => {
    apiFetch.mockResolvedValue({});
    await expect(archiveSegment(ID, 4, initialDialogState)).rejects.toThrow(
      `REDIRECT:/marketing/segments/${ID}?done=archived`,
    );
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe(`/marketing/segments/${ID}/archive`);
    expect(JSON.parse(init.body)).toEqual({ version: 4 });
  });

  it("refuses a made-up id or version, and shows the API's refusal", async () => {
    await expect(archiveSegment("x", 1, initialDialogState)).rejects.toThrow(
      "invalid segment id",
    );
    await expect(archiveSegment(ID, 0.5, initialDialogState)).rejects.toThrow(
      "invalid version",
    );
    expect(apiFetch).not.toHaveBeenCalled();
    apiFetch.mockRejectedValue(apiError(409, "version_conflict"));
    const state = await archiveSegment(ID, 1, initialDialogState);
    expect(state.error?.code).toBe("version_conflict");
  });
});

describe("previewAudience", () => {
  it("asks for numbers with the typed conditions and saves nothing", async () => {
    apiFetch.mockResolvedValue(COUNTS);
    const result = await previewAudience(
      form([
        ["languages", "hi"],
        ["primary_only", "on"],
      ]),
    );
    expect(result).toEqual({ ok: true, counts: COUNTS });
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe("/marketing/segments/preview");
    expect(JSON.parse(init.body)).toEqual({
      conditions: { preferred_languages: ["hi"], primary_only: true },
    });
  });

  it("does not ask the API about a condition that is not valid", async () => {
    const result = await previewAudience(form([["owner_id", "nope"]]));
    expect(result).toEqual({
      ok: false,
      message: "Choose a person from the list.",
    });
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("returns the API's refusal as words", async () => {
    apiFetch.mockRejectedValue(apiError(403, "forbidden"));
    const result = await previewAudience(form([]));
    expect(result.ok).toBe(false);
  });
});

// --- components ------------------------------------------------------------------------------

describe("AudienceSummary", () => {
  it("shows who can be written to and why the others are left out", () => {
    render(<AudienceSummary counts={COUNTS} />);
    expect(screen.getByTestId("reachable")).toHaveTextContent("6");
    expect(
      screen.getByText(/10 contacts match the conditions/),
    ).toBeInTheDocument();
    const left = screen.getByRole("list");
    expect(
      within(left)
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual([
      "2 have no e-mail address",
      "1 has not said yes or no to e-mail yet",
      "1 said no to e-mail",
    ]);
    expect(
      screen.getByText(/Nothing is sent in this version/),
    ).toBeInTheDocument();
  });

  it("says one contact in the singular and hides the list when nobody is left out", () => {
    render(
      <AudienceSummary
        counts={{
          matching: 1,
          reachable: 1,
          no_email: 0,
          consent_unknown: 0,
          consent_withdrawn: 0,
          suppressed: 0,
        }}
      />,
    );
    expect(screen.getByText("contact can be written to")).toBeInTheDocument();
    expect(
      screen.getByText(/1 contact matches the conditions/),
    ).toBeInTheDocument();
    expect(screen.queryByText("Left out:")).toBeNull();
  });
});

describe("SegmentForm", () => {
  const owners = [{ id: OWNER, name: "Alex Agent" }];
  const show = (
    action: (s: FormState, f: FormData) => Promise<FormState> = async (s) => s,
    seg?: Segment,
  ) =>
    render(
      <SegmentForm
        action={action}
        initialState={initialFormState}
        segment={seg}
        owners={owners}
        cancelHref="/marketing/segments"
        submitLabel="Save segment"
      />,
    );

  it("offers the fixed conditions and says the consent rule cannot be switched off", () => {
    show();
    expect(screen.getByRole("checkbox", { name: "Hindi" })).not.toBeChecked();
    expect(screen.getByLabelText(/Owned by/)).toBeInTheDocument();
    expect(
      screen.getByRole("checkbox", { name: /Primary contacts only/ }),
    ).toBeInTheDocument();
    expect(screen.getByText(/cannot be\s+switched off/)).toBeInTheDocument();
    expect(screen.queryByLabelText(/consent/i)).toBeNull();
  });

  it("fills in a saved segment", () => {
    show(
      undefined,
      segment({
        conditions: {
          preferred_languages: ["te"],
          owner_id: OWNER,
          primary_only: true,
          has_account: true,
        },
      }),
    );
    expect(screen.getByLabelText("Name")).toHaveValue("Telugu buyers");
    expect(screen.getByRole("checkbox", { name: "Telugu" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Hindi" })).not.toBeChecked();
    expect(screen.getByLabelText(/Owned by/)).toHaveValue(OWNER);
    expect(screen.getByLabelText(/Account/)).toHaveValue("yes");
    expect(
      screen.getByRole("checkbox", { name: /Primary contacts only/ }),
    ).toBeChecked();
  });

  it("keeps everything that was typed when the server refuses", async () => {
    const refused: FormState = {
      attempt: 1,
      values: {
        name: "My typed name",
        description: "My text",
        languages: "hi,te",
        owner_id: OWNER,
        primary_only: "on",
        has_account: "no",
      },
      fieldErrors: { name: "A segment with this name already exists." },
      error: null,
    };
    show(async () => refused);
    await userEvent.click(screen.getByRole("button", { name: "Save segment" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "A segment with this name already exists.",
    );
    expect(screen.getByLabelText("Name")).toHaveValue("My typed name");
    expect(screen.getByRole("checkbox", { name: "Hindi" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Telugu" })).toBeChecked();
    expect(screen.getByLabelText(/Owned by/)).toHaveValue(OWNER);
    expect(screen.getByLabelText(/Account/)).toHaveValue("no");
    expect(
      screen.getByRole("checkbox", { name: /Primary contacts only/ }),
    ).toBeChecked();
  });

  it("counts the audience from what is typed without resetting the form", async () => {
    apiFetch.mockResolvedValue(COUNTS);
    show();
    await userEvent.type(screen.getByLabelText("Name"), "Draft idea");
    await userEvent.click(screen.getByRole("checkbox", { name: "Hindi" }));
    await userEvent.click(
      screen.getByRole("button", { name: "Count who this reaches" }),
    );
    expect(await screen.findByTestId("reachable")).toHaveTextContent("6");
    expect(JSON.parse(apiFetch.mock.calls[0][1].body)).toEqual({
      conditions: { preferred_languages: ["hi"] },
    });
    // Counting is not a form submission: nothing typed was lost.
    expect(screen.getByLabelText("Name")).toHaveValue("Draft idea");
    expect(screen.getByRole("checkbox", { name: "Hindi" })).toBeChecked();
  });

  it("removes the numbers as soon as a condition changes, so they never describe other conditions", async () => {
    apiFetch.mockResolvedValue(COUNTS);
    show();
    await userEvent.click(
      screen.getByRole("button", { name: "Count who this reaches" }),
    );
    expect(await screen.findByTestId("reachable")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("checkbox", { name: "Hindi" }));
    expect(screen.queryByTestId("reachable")).toBeNull();
    // Counting again shows the numbers again, and a new count clears the old one first.
    await userEvent.click(
      screen.getByRole("button", { name: "Count who this reaches" }),
    );
    expect(await screen.findByTestId("reachable")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Name"), "x");
    expect(screen.queryByTestId("reachable")).toBeNull();
  });

  it("ignores a count that arrives after the conditions were changed", async () => {
    let arrive: (counts: AudienceCounts) => void = () => {};
    apiFetch.mockReturnValue(
      new Promise<AudienceCounts>((resolve) => (arrive = resolve)),
    );
    show();
    await userEvent.click(
      screen.getByRole("button", { name: "Count who this reaches" }),
    );
    await userEvent.click(screen.getByRole("checkbox", { name: "Hindi" })); // changed while counting
    arrive(COUNTS);
    await screen.findByRole("button", { name: "Count who this reaches" });
    expect(screen.queryByTestId("reachable")).toBeNull();
  });

  it("shows why a count could not be made", async () => {
    apiFetch.mockRejectedValue(apiError(403, "forbidden"));
    show();
    await userEvent.click(
      screen.getByRole("button", { name: "Count who this reaches" }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(/permission/i);
  });
});

describe("SegmentActions", () => {
  const archive = vi.fn(async () => initialDialogState);
  it("offers edit and archive for a live segment", () => {
    render(
      <SegmentActions id={ID} archived={false} canWrite archive={archive} />,
    );
    expect(screen.getByRole("link", { name: "Edit" })).toHaveAttribute(
      "href",
      `/marketing/segments/${ID}/edit`,
    );
    expect(screen.getAllByRole("button").map((b) => b.textContent)).toContain(
      "Archive",
    );
  });

  it("renders nothing for an archived segment or a read-only person", () => {
    const { container, rerender } = render(
      <SegmentActions id={ID} archived canWrite archive={archive} />,
    );
    expect(container).toBeEmptyDOMElement();
    rerender(
      <SegmentActions
        id={ID}
        archived={false}
        canWrite={false}
        archive={archive}
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});

// --- pages -----------------------------------------------------------------------------------

describe("the segment list", () => {
  it("is for people who may write campaigns; an agent is refused without a request", async () => {
    getMe.mockResolvedValue(AGENT);
    render(await SegmentsPage(search()));
    expect(apiFetch).not.toHaveBeenCalled();
    expect(screen.queryByRole("link", { name: "New segment" })).toBeNull();
  });

  it("lists segments with their conditions but without the always-true first line", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({ "/marketing/segments": page() });
    render(await SegmentsPage(search()));
    const table = screen.getByRole("table");
    expect(
      within(table).getByRole("link", { name: "Telugu buyers" }),
    ).toHaveAttribute("href", `/marketing/segments/${ID}`);
    expect(within(table).getByText("Prefers: te")).toBeInTheDocument();
    expect(within(table).queryByText(/agreed to receive e-mail/)).toBeNull();
    expect(screen.getByRole("link", { name: "New segment" })).toHaveAttribute(
      "href",
      "/marketing/segments/new",
    );
    expect(apiFetch.mock.calls[0][0]).not.toContain("archived_only");
  });

  it("the archived tab asks for archived segments only", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({
      "/marketing/segments": page([
        segment({ archived_at: "2026-12-03T00:00:00Z", audience: null }),
      ]),
    });
    render(await SegmentsPage(search({ archived: "1" })));
    expect(apiFetch.mock.calls[0][0]).toContain("archived_only=true");
    expect(apiFetch.mock.calls[0][0]).not.toContain("include_archived");
    expect(screen.getByRole("link", { name: "Archived" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("shows an empty state and explains a failed load", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({ "/marketing/segments": page([]) });
    const { unmount } = render(await SegmentsPage(search()));
    expect(screen.getByText("No segments yet")).toBeInTheDocument();
    unmount();
    apiFetch.mockRejectedValue(apiError(500, "internal_error"));
    render(await SegmentsPage(search()));
    expect(
      screen.getByText("Segments could not be loaded"),
    ).toBeInTheDocument();
  });
});

describe("the new segment page", () => {
  it("is for people who may write campaigns", async () => {
    getMe.mockResolvedValue(AGENT);
    render(await NewSegmentPage());
    expect(apiFetch).not.toHaveBeenCalled();
    expect(screen.queryByLabelText("Name")).toBeNull();
  });

  it("offers only people who can own contacts", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({ "/users": USERS });
    render(await NewSegmentPage());
    const options = within(screen.getByLabelText(/Owned by/))
      .getAllByRole("option")
      .map((o) => o.textContent);
    expect(options).toEqual(["Anyone", "Alex Agent"]);
  });
});

describe("the segment page", () => {
  it("is 'not found' for something that is not an id or that the API does not know", async () => {
    getMe.mockResolvedValue(MANAGER);
    await expect(SegmentPage(withId("nope"))).rejects.toThrow("NOT_FOUND");
    expect(apiFetch).not.toHaveBeenCalled();
    apiFetch.mockRejectedValue(apiError(404, "segment_not_found"));
    await expect(SegmentPage(withId(ID))).rejects.toThrow("NOT_FOUND");
  });

  it("shows the conditions, the numbers and the actions", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({ "/marketing/segments/": segment() });
    render(await SegmentPage(withId(ID)));
    expect(
      screen.getByRole("heading", { name: "Telugu buyers", level: 1 }),
    ).toBeInTheDocument();
    expect(screen.getByText("Prefers: te")).toBeInTheDocument();
    expect(screen.getByTestId("reachable")).toHaveTextContent("6");
    expect(screen.getByRole("link", { name: "Edit" })).toBeInTheDocument();
    expect(screen.getAllByRole("button").map((b) => b.textContent)).toContain(
      "Archive",
    );
  });

  it("an archived segment shows a badge and no actions", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({
      "/marketing/segments/": segment({
        archived_at: "2026-12-03T00:00:00Z",
        audience: null,
      }),
    });
    render(await SegmentPage(withId(ID)));
    expect(screen.getByText("Archived", { selector: "p" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Edit" })).toBeNull();
    expect(screen.queryAllByRole("button")).toEqual([]);
  });

  it("shows the description as plain text and ignores an unknown message", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({
      "/marketing/segments/": segment({
        description: '<img src=x onerror="alert(1)"><script>alert(2)</script>',
      }),
    });
    const { container, unmount } = render(
      await SegmentPage(withId(ID, { done: "created" })),
    );
    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText(/<img src=x onerror/)).toBeInTheDocument();
    expect(screen.getByText("The segment was saved.")).toBeInTheDocument();
    unmount();
    render(await SegmentPage(withId(ID, { done: "<b>hack</b>" })));
    expect(screen.queryByText("hack")).toBeNull();
  });

  it("is refused for an agent without asking the API", async () => {
    getMe.mockResolvedValue(AGENT);
    render(await SegmentPage(withId(ID)));
    expect(apiFetch).not.toHaveBeenCalled();
    expect(screen.queryByRole("heading", { name: "Telugu buyers" })).toBeNull();
  });
});

describe("the edit segment page", () => {
  it("explains that an archived segment can no longer be changed", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({
      "/marketing/segments/": segment({ archived_at: "2026-12-03T00:00:00Z" }),
      "/users": USERS,
    });
    render(await EditSegmentPage(withId(ID)));
    expect(
      screen.getByText(/archived segment can no longer be changed/),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText("Name")).toBeNull();
  });

  it("shows the form filled in", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({ "/marketing/segments/": segment(), "/users": USERS });
    render(await EditSegmentPage(withId(ID)));
    expect(screen.getByLabelText("Name")).toHaveValue("Telugu buyers");
    expect(screen.getByRole("checkbox", { name: "Telugu" })).toBeChecked();
  });

  it("is refused for an agent", async () => {
    getMe.mockResolvedValue(AGENT);
    render(await EditSegmentPage(withId(ID)));
    expect(apiFetch).not.toHaveBeenCalled();
  });
});

describe("the Marketing dashboard", () => {
  const routes = {
    "/marketing/summary": {
      total: 0,
      by_status: {},
      channels: [{ code: "email", available: true }],
    },
    "/marketing/campaigns": { items: [], total: 0, limit: 5, offset: 0 },
  };

  it("links managers to the segments and makes no extra request for it", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve(routes);
    render(await MarketingPage());
    expect(screen.getByRole("link", { name: "Open segments" })).toHaveAttribute(
      "href",
      "/marketing/segments",
    );
    expect(apiFetch).toHaveBeenCalledTimes(2);
  });

  it("does not show agents anything about segments", async () => {
    getMe.mockResolvedValue(AGENT);
    serve(routes);
    render(await MarketingPage());
    expect(screen.queryByText("Audience segments")).toBeNull();
    expect(screen.queryByRole("link", { name: "Open segments" })).toBeNull();
  });
});

// --- company conditions ----------------------------------------------------------------------

const COMPANY = {
  countries: ["IN", "NL"],
  regions: ["andhra pradesh"],
  cities: ["guntur", "vijayawada"],
  industries: ["it, software and services"],
  account_segments: ["enterprise", "mid_market"],
};

describe("company conditions", () => {
  it("are read from the form: countries in capitals, one value per line", () => {
    const { conditions, errors } = conditionsFromForm(
      form([
        ["countries", "in, nl"],
        ["regions", "andhra pradesh"],
        ["cities", " guntur \r\n\r\nvijayawada\nGuntur"],
        ["industries", "it, software and services"],
        ["account_segments", "mid_market"],
        ["account_segments", "enterprise"],
      ]),
    );
    expect(errors).toEqual({});
    expect(conditions).toEqual(COMPANY);
  });

  it.each([
    ["countries", "India"],
    ["cities", "a\nb\nc\nd\ne\nf\ng\nh\ni\nj\nk"],
    ["industries", "x".repeat(101)],
    ["account_segments", "everyone"],
  ])("refuses a bad %s", (key, value) => {
    expect(
      Object.keys(conditionsFromForm(form([[key, value]])).errors),
    ).toEqual([key]);
  });

  it("cannot be used for people without a company", () => {
    const { errors } = conditionsFromForm(
      form([
        ["has_account", "no"],
        ["cities", "guntur"],
      ]),
    );
    expect(Object.keys(errors)).toEqual(["has_account"]);
  });

  it("editing and saving without a change keeps every one of them", async () => {
    getMe.mockResolvedValue(MANAGER);
    const saved = segment({ conditions: COMPANY });
    serve({ "/marketing/segments/": saved, "/users": USERS });
    render(await EditSegmentPage(withId(ID)));
    // A refused save: the request is what matters, and nothing redirects.
    apiFetch.mockRejectedValue(apiError(409, "version_conflict"));
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    const patch = apiFetch.mock.calls.find((c) => c[1]?.method === "PATCH");
    expect(patch).toBeDefined();
    expect(JSON.parse(patch![1].body).conditions).toEqual(COMPANY);
  });

  it("a refused save keeps what was typed in them", async () => {
    apiFetch.mockRejectedValue(apiError(409, "segment_name_taken"));
    const state = await createSegment(
      initialFormState,
      form([
        ["name", "A"],
        ["cities", "Guntur\nVijayawada"],
        ["account_segments", "enterprise"],
      ]),
    );
    expect(state.values).toMatchObject({
      cities: "Guntur\nVijayawada",
      account_segments: "enterprise",
    });
  });

  it("a condition the form does not know blocks editing instead of being dropped", async () => {
    getMe.mockResolvedValue(MANAGER);
    const saved = segment({
      conditions: { lead_source: "web" } as unknown as Segment["conditions"],
    });
    serve({ "/marketing/segments/": saved, "/users": USERS });
    render(await EditSegmentPage(withId(ID)));
    expect(screen.getByText(/cannot be edited on this screen/)).toBeVisible();
    expect(
      screen.queryByRole("button", { name: "Save changes" }),
    ).not.toBeInTheDocument();
  });
});

describe("suppressed people", () => {
  it("are listed as left out, in singular and plural", () => {
    expect(leftOut({ ...COUNTS, suppressed: 2 }).map((r) => r.key)).toContain(
      "suppressed",
    );
    render(<AudienceSummary counts={{ ...COUNTS, suppressed: 1 }} />);
    expect(
      screen.getByText(/1 is on the do-not-e-mail list/),
    ).toBeInTheDocument();
  });
});
