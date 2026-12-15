import { render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { createCampaign, updateCampaign } from "@/app/(app)/marketing/actions";
import CampaignsPage from "@/app/(app)/marketing/campaigns/page";
import CampaignPage from "@/app/(app)/marketing/campaigns/[id]/page";
import EditCampaignPage from "@/app/(app)/marketing/campaigns/[id]/edit/page";
import NewCampaignPage from "@/app/(app)/marketing/campaigns/new/page";
import SegmentPage from "@/app/(app)/marketing/segments/[id]/page";
import { CampaignForm } from "@/components/campaign-form";
import { ApiError } from "@/lib/api-error";
import { initialFormState } from "@/lib/form-state";
import type { Campaign } from "@/lib/marketing";
import type { Segment } from "@/lib/segments";
import { campaignSchema } from "@/lib/validation/marketing";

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
const SEG = "44444444-4444-4444-8444-444444444444";
const OTHER = "55555555-5555-4555-8555-555555555555";
const AGENT = { permissions: ["marketing:read"] };
const MANAGER = { permissions: ["marketing:read", "marketing:write"] };

const CHANNELS = [
  { code: "email", available: true },
  { code: "sms", available: false },
];

function campaign(changes: Partial<Campaign> = {}): Campaign {
  return {
    id: ID,
    name: "Diwali offer",
    description: null,
    channel: "email",
    status: "draft",
    start_date: null,
    end_date: null,
    created_by: "u1",
    archived_at: null,
    segment_id: SEG,
    segment_name: "Dutch speakers",
    segment_archived: false,
    template_id: null,
    template_name: null,
    template_inactive: false,
    version: 4,
    created_at: "2026-12-01T09:00:00Z",
    updated_at: "2026-12-02T09:00:00Z",
    ...changes,
  };
}

function segment(changes: Partial<Segment> = {}): Segment {
  return {
    id: SEG,
    name: "Dutch speakers",
    description: null,
    conditions: { preferred_languages: ["nl"] },
    summary: [
      "Has an e-mail address and has agreed to receive e-mail",
      "Prefers: nl",
    ],
    created_by: "u1",
    archived_at: null,
    version: 2,
    created_at: "2026-12-01T09:00:00Z",
    updated_at: "2026-12-01T09:00:00Z",
    audience: {
      matching: 9,
      reachable: 5,
      no_email: 2,
      consent_unknown: 1,
      consent_withdrawn: 1,
      suppressed: 0,
    },
    ...changes,
  };
}

const segmentPage = (items: Segment[] = [segment({ audience: null })]) => ({
  items,
  total: items.length,
  limit: 100,
  offset: 0,
});
const campaignPage = (items: Campaign[] = [campaign()]) => ({
  items,
  total: items.length,
  limit: 25,
  offset: 0,
});
const SUMMARY = { total: 0, by_status: {}, channels: CHANNELS };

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
    // Longest matching prefix wins, so "/marketing/segments/<id>" is not "/marketing/segments".
    const all: Record<string, unknown> = {
      "/communications/templates": [],
      ...routes,
    };
    const key = Object.keys(all)
      .filter((k) => path.startsWith(k))
      .sort((a, b) => b.length - a.length)[0];
    if (key === undefined) throw new Error(`unexpected API call ${path}`);
    const value = all[key];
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

// --- the form rules and the Server Actions ---------------------------------------------------

describe("the audience in the form rules", () => {
  const base = {
    name: "Diwali",
    description: "",
    channel: "email",
    template_id: "",
    start_date: "",
    end_date: "",
  };

  it("an empty choice means no audience and a segment id is kept", () => {
    expect(
      campaignSchema.parse({ ...base, segment_id: "" }).segment_id,
    ).toBeNull();
    expect(
      campaignSchema.parse({ ...base, segment_id: ` ${SEG} ` }).segment_id,
    ).toBe(SEG);
  });

  it("something that is not an id is refused", () => {
    const result = campaignSchema.safeParse({
      ...base,
      segment_id: "everyone",
    });
    expect(result.success).toBe(false);
    if (!result.success)
      expect(result.error.issues.map((i) => i.path[0])).toContain("segment_id");
  });
});

describe("the audience in the Server Actions", () => {
  const values: [string, string][] = [
    ["name", "Diwali offer"],
    ["channel", "email"],
    ["description", ""],
    ["start_date", ""],
    ["end_date", ""],
  ];

  it("creating sends the chosen segment, and only the id", async () => {
    apiFetch.mockResolvedValue({ id: ID });
    await expect(
      createCampaign(
        initialFormState,
        form([...values, ["segment_id", SEG], ["segment_name", "Secret"]]),
      ),
    ).rejects.toThrow("REDIRECT");
    expect(JSON.parse(apiFetch.mock.calls[0][1].body)).toMatchObject({
      segment_id: SEG,
    });
    expect(apiFetch.mock.calls[0][1].body).not.toContain("Secret");
  });

  it("creating without a choice sends no audience", async () => {
    apiFetch.mockResolvedValue({ id: ID });
    await expect(
      createCampaign(initialFormState, form([...values, ["segment_id", ""]])),
    ).rejects.toThrow("REDIRECT");
    expect(JSON.parse(apiFetch.mock.calls[0][1].body).segment_id).toBeNull();
  });

  it("a made-up choice never reaches the API and what was typed is kept", async () => {
    const state = await createCampaign(
      initialFormState,
      form([...values, ["segment_id", "not-an-id"]]),
    );
    expect(apiFetch).not.toHaveBeenCalled();
    expect(Object.keys(state.fieldErrors)).toEqual(["segment_id"]);
    expect(state.values.name).toBe("Diwali offer");
  });

  it("the API's refusal of a segment is shown to the person", async () => {
    apiFetch.mockRejectedValue(apiError(422, "segment_not_available"));
    const state = await createCampaign(
      initialFormState,
      form([...values, ["segment_id", SEG]]),
    );
    expect(state.error?.code).toBe("segment_not_available");
    expect(state.values.segment_id).toBe(SEG);
  });

  it("updating keeps the segment that is chosen and clears it when none is", async () => {
    apiFetch.mockResolvedValue({});
    await expect(
      updateCampaign(
        ID,
        4,
        initialFormState,
        form([...values, ["segment_id", OTHER]]),
      ),
    ).rejects.toThrow("REDIRECT");
    let body = JSON.parse(apiFetch.mock.calls[0][1].body);
    expect(body.segment_id).toBe(OTHER);
    expect(body.clear).not.toContain("segment_id");

    await expect(
      updateCampaign(
        ID,
        4,
        initialFormState,
        form([...values, ["segment_id", ""]]),
      ),
    ).rejects.toThrow("REDIRECT");
    body = JSON.parse(apiFetch.mock.calls[1][1].body);
    expect(body.segment_id).toBeUndefined();
    expect(body.clear).toContain("segment_id");
  });
});

// --- the form --------------------------------------------------------------------------------

describe("the audience choice in the form", () => {
  const show = (
    c?: Campaign,
    segments = [{ id: SEG, name: "Dutch speakers" }],
  ) =>
    render(
      <CampaignForm
        templates={[]}
        action={async (s) => s}
        initialState={initialFormState}
        campaign={c}
        channels={CHANNELS}
        segments={segments}
        cancelHref="/x"
        submitLabel="Save"
      />,
    );

  it("offers 'no audience yet' first, then the live segments", () => {
    show(undefined, [
      { id: SEG, name: "Dutch speakers" },
      { id: OTHER, name: "Hindi speakers" },
    ]);
    const options = within(screen.getByLabelText(/Audience/)).getAllByRole(
      "option",
    );
    expect(options.map((o) => o.textContent)).toEqual([
      "No audience yet",
      "Dutch speakers",
      "Hindi speakers",
    ]);
    expect(screen.getByLabelText(/Audience/)).toHaveValue("");
  });

  it("shows the audience a campaign already has", () => {
    show(campaign());
    expect(screen.getByLabelText(/Audience/)).toHaveValue(SEG);
    expect(screen.getByLabelText(/Audience/)).toBeEnabled();
  });

  it("locks the audience while the campaign runs but still sends it unchanged", () => {
    const { container } = show(campaign({ status: "active" }));
    expect(screen.getByLabelText(/Audience/)).toBeDisabled();
    expect(
      screen.getByText(/The audience can only change while/),
    ).toBeInTheDocument();
    const hidden = container.querySelector(
      'input[type="hidden"][name="segment_id"]',
    );
    expect(hidden).toHaveValue(SEG);
  });

  it("a running campaign without an audience sends an empty one (nothing to detach)", () => {
    const { container } = show(
      campaign({ status: "paused", segment_id: null, segment_name: null }),
    );
    expect(
      container.querySelector('input[type="hidden"][name="segment_id"]'),
    ).toHaveValue("");
  });
});

// --- pages -----------------------------------------------------------------------------------

describe("the new and edit pages", () => {
  it("the new page offers the live segments", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({
      "/marketing/summary": SUMMARY,
      "/marketing/segments": segmentPage(),
    });
    render(await NewCampaignPage());
    expect(
      within(screen.getByLabelText(/Audience/))
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual(["No audience yet", "Dutch speakers"]);
  });

  it("the edit page keeps an archived audience in the list, marked, and selected", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({
      "/marketing/campaigns/": campaign({ segment_archived: true }),
      "/marketing/summary": SUMMARY,
      "/marketing/segments": segmentPage([]), // the archived one is not in the live list
    });
    render(await EditCampaignPage(withId(ID)));
    const select = screen.getByLabelText(/Audience/);
    expect(select).toHaveValue(SEG);
    expect(
      within(select).getByRole("option", { name: "Dutch speakers (archived)" }),
    ).toBeInTheDocument();
  });

  it("the edit page does not duplicate a segment that is still live", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({
      "/marketing/campaigns/": campaign(),
      "/marketing/summary": SUMMARY,
      "/marketing/segments": segmentPage(),
    });
    render(await EditCampaignPage(withId(ID)));
    expect(
      within(screen.getByLabelText(/Audience/))
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual(["No audience yet", "Dutch speakers"]);
  });
});

describe("the campaign page", () => {
  it("shows a manager the audience with its numbers", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({
      "/marketing/campaigns/": campaign(),
      "/marketing/segments/": segment(),
    });
    render(await CampaignPage(withId(ID)));
    const link = screen.getByRole("link", { name: "Dutch speakers" });
    expect(link).toHaveAttribute("href", `/marketing/segments/${SEG}`);
    expect(screen.getByTestId("reachable")).toHaveTextContent("5");
    expect(
      screen.getByText("Who this campaign would reach"),
    ).toBeInTheDocument();
  });

  it("still works when the numbers cannot be loaded", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({
      "/marketing/campaigns/": campaign(),
      "/marketing/segments/": apiError(500, "internal_error"),
    });
    render(await CampaignPage(withId(ID)));
    expect(
      screen.getByRole("link", { name: "Dutch speakers" }),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("reachable")).toBeNull();
  });

  it("says when the audience's segment has been archived", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({
      "/marketing/campaigns/": campaign({ segment_archived: true }),
      "/marketing/segments/": segment({ archived_at: "2026-12-03T00:00:00Z" }),
    });
    render(await CampaignPage(withId(ID)));
    expect(
      screen.getByText("Archived", { selector: "span" }),
    ).toBeInTheDocument();
  });

  it("invites a manager to choose an audience while the campaign can still change", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({
      "/marketing/campaigns/": campaign({
        segment_id: null,
        segment_name: null,
      }),
    });
    const { unmount } = render(await CampaignPage(withId(ID)));
    expect(screen.getByText(/No audience chosen yet/)).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Choose a segment" }),
    ).toHaveAttribute("href", `/marketing/campaigns/${ID}/edit`);
    const asked = apiFetch.mock.calls.map((c) => String(c[0]));
    expect(asked.some((path) => path.includes("/segments"))).toBe(false);
    unmount();
    serve({
      "/marketing/campaigns/": campaign({
        segment_id: null,
        segment_name: null,
        status: "completed",
      }),
    });
    render(await CampaignPage(withId(ID)));
    expect(screen.queryByRole("link", { name: "Choose a segment" })).toBeNull();
  });

  it("shows an agent nothing about the audience and never asks for it", async () => {
    getMe.mockResolvedValue(AGENT);
    serve({
      "/marketing/campaigns/": campaign({
        status: "active",
        segment_id: null,
        segment_name: null,
      }),
    });
    render(await CampaignPage(withId(ID)));
    expect(screen.queryByText("Audience")).toBeNull();
    expect(screen.queryByText(/No audience chosen yet/)).toBeNull();
    expect(apiFetch).toHaveBeenCalledTimes(1);
  });
});

describe("the campaign list", () => {
  const routes = {
    "/marketing/campaigns": campaignPage(),
    "/marketing/summary": SUMMARY,
  };
  const listCall = () =>
    String(
      apiFetch.mock.calls.find(([p]) =>
        p.startsWith("/marketing/campaigns"),
      )?.[0],
    );

  it("shows managers the audience of each campaign and can list one segment's campaigns", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve(routes);
    render(await CampaignsPage(search({ segment: SEG })));
    expect(
      new URLSearchParams(listCall().split("?")[1]).get("segment_id"),
    ).toBe(SEG);
    expect(
      screen.getByRole("columnheader", { name: "Audience" }),
    ).toBeInTheDocument();
    expect(
      within(screen.getByRole("table")).getByText("Dutch speakers"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Showing the campaigns that use one segment/),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Show all campaigns" }),
    ).toHaveAttribute("href", "/marketing/campaigns");
  });

  it("marks an archived audience in the list", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({
      ...routes,
      "/marketing/campaigns": campaignPage([
        campaign({ segment_archived: true }),
      ]),
    });
    render(await CampaignsPage(search()));
    expect(
      within(screen.getByRole("table")).getByText("Dutch speakers (archived)"),
    ).toBeInTheDocument();
  });

  it("ignores a segment that is not an id", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve(routes);
    render(await CampaignsPage(search({ segment: "all;drop" })));
    expect(listCall()).not.toContain("segment_id");
    expect(screen.queryByText(/use one segment/)).toBeNull();
  });

  it("gives agents no audience column and does not pass a segment on", async () => {
    getMe.mockResolvedValue(AGENT);
    serve({
      ...routes,
      "/marketing/campaigns": campaignPage([
        campaign({ status: "active", segment_id: null, segment_name: null }),
      ]),
    });
    render(await CampaignsPage(search({ segment: SEG })));
    expect(listCall()).not.toContain("segment_id");
    expect(screen.queryByRole("columnheader", { name: "Audience" })).toBeNull();
    expect(screen.queryByText(/use one segment/)).toBeNull();
  });
});

describe("the segment page", () => {
  it("links to the campaigns that use the segment", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({ "/marketing/segments/": segment() });
    render(await SegmentPage(withId(SEG)));
    expect(
      screen.getByRole("link", { name: "Campaigns using this segment" }),
    ).toHaveAttribute("href", `/marketing/campaigns?segment=${SEG}`);
  });
});
