import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { updateCampaign } from "@/app/(app)/marketing/actions";
import MarketingPage from "@/app/(app)/marketing/page";
import CampaignPage from "@/app/(app)/marketing/campaigns/[id]/page";
import {
  addMembers,
  removeMember,
} from "@/app/(app)/marketing/campaigns/[id]/audience/actions";
import AudiencePage from "@/app/(app)/marketing/campaigns/[id]/audience/page";
import TemplatePage from "@/app/(app)/communications/templates/[id]/page";
import { CampaignForm } from "@/components/campaign-form";
import { CampaignMessageCard } from "@/components/campaign-message-card";
import { ApiError } from "@/lib/api-error";
import { initialDialogState } from "@/lib/dialog-state";
import { initialFormState } from "@/lib/form-state";
import {
  isAudienceEditable,
  isRemovable,
  reasonLabel,
  recordConsentText,
  type Campaign,
  type CampaignStatus,
} from "@/lib/marketing";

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
const PERSON = "22222222-2222-4222-8222-222222222222";
const MEMBER = "33333333-3333-4333-8333-333333333333";
const TEMPLATE = "44444444-4444-4444-8444-444444444444";

const AGENT = { permissions: ["marketing:read"] };
const MANAGER = {
  permissions: [
    "marketing:read",
    "marketing:write",
    "communication:template:manage",
  ],
};

function campaign(changes: Partial<Campaign> = {}): Campaign {
  return {
    id: ID,
    name: "Diwali offer",
    description: null,
    channel: "email",
    status: "draft",
    start_date: "2026-11-01",
    end_date: null,
    created_by: "u1",
    archived_at: null,
    version: 4,
    created_at: "2026-11-01T09:00:00Z",
    updated_at: "2026-11-02T09:00:00Z",
    segment_id: null,
    segment_name: null,
    segment_archived: false,
    template_id: null,
    template_name: null,
    template_inactive: false,
    ...changes,
  };
}

const member = (changes = {}) => ({
  id: MEMBER,
  campaign_id: ID,
  contact_id: PERSON,
  lead_id: null,
  name: "Asha Rao",
  status: "pending",
  added_via: "manual",
  skip_reason: null,
  created_at: "2026-11-01T09:00:00Z",
  ...changes,
});

const members = (items = [member()]) => ({
  items,
  total: items.length,
  limit: 25,
  offset: 0,
});

const check = (changes = {}) => ({
  total: 2,
  reachable: 1,
  reasons: { no_email: 0, consent_unknown: 1 },
  items: [
    {
      contact_id: PERSON,
      lead_id: null,
      name: "Asha Rao",
      reachable: true,
      reason: null,
    },
    {
      contact_id: MEMBER,
      lead_id: null,
      name: "Ravi Kumar",
      reachable: false,
      reason: "consent_unknown",
    },
  ],
  limit: 25,
  offset: 0,
  ...changes,
});

function apiError(status: number) {
  return new ApiError(status, {
    title: "x",
    status,
    detail: "Server words",
    code: "nope",
    request_id: "r",
  });
}

/** Answers API paths; the longest matching key wins. */
function serve(routes: Record<string, unknown>) {
  apiFetch.mockImplementation(async (path: string) => {
    const key = Object.keys(routes)
      .filter((k) => path.startsWith(k))
      .sort((a, b) => b.length - a.length)[0];
    if (key === undefined) throw new Error(`unexpected API call ${path}`);
    const value = routes[key];
    if (value instanceof Error) throw value;
    return value;
  });
}

const BASE = `/marketing/campaigns/${ID}`;
const audienceRoutes = (
  c = campaign(),
  extra: Record<string, unknown> = {},
) => ({
  [BASE]: c,
  [`${BASE}/members`]: members(),
  [`${BASE}/consent-check`]: check(),
  ...extra,
});

const audiencePage = async (query: Record<string, string> = {}) =>
  render(
    await AudiencePage({
      params: Promise.resolve({ id: ID }),
      searchParams: Promise.resolve(query),
    }),
  );

const called = () => apiFetch.mock.calls.map((c) => String(c[0]));

function form(values: [string, string][]) {
  const data = new FormData();
  for (const [k, v] of values) data.append(k, v);
  return data;
}

beforeEach(() => {
  apiFetch.mockReset();
  getMe.mockReset();
  getMe.mockResolvedValue(MANAGER);
});

describe("audience helpers", () => {
  it("only draft and scheduled campaigns can have people added or removed", () => {
    const all: CampaignStatus[] = [
      "draft",
      "pending_approval",
      "scheduled",
      "active",
      "paused",
      "completed",
      "archived",
    ];
    expect(all.filter(isAudienceEditable)).toEqual(["draft", "scheduled"]);
    expect(
      (["pending", "skipped", "failed", "sent", "removed"] as const).filter(
        isRemovable,
      ),
    ).toEqual(["pending", "skipped", "failed"]);
  });

  it("repeats what a record says and never calls anybody eligible", () => {
    expect(recordConsentText(null, "granted")).toBe("No e-mail address");
    expect(recordConsentText("a@b.example", undefined)).toBe(
      "No consent recorded",
    );
    expect(recordConsentText("a@b.example", "unknown")).toBe(
      "No consent recorded",
    );
    expect(recordConsentText("a@b.example", "withdrawn")).toContain(
      "withdrawn",
    );
    expect(recordConsentText("a@b.example", "granted")).toMatch(/^Record says/);
    expect(reasonLabel("suppressed")).toBe("On the blocked list");
    expect(reasonLabel("something_new")).toBe("something_new");
  });
});

describe("the audience page", () => {
  it("is refused to a sales agent without asking the API for anything", async () => {
    getMe.mockResolvedValue(AGENT);
    await audiencePage();
    expect(
      screen.getByText("You don't have access to this page"),
    ).toBeInTheDocument();
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("is 'not found' for a campaign the API does not show, or a made-up id", async () => {
    serve({ [BASE]: apiError(404) });
    await expect(audiencePage()).rejects.toThrow("NOT_FOUND");
    await expect(
      AudiencePage({
        params: Promise.resolve({ id: "../x" }),
        searchParams: Promise.resolve({}),
      }),
    ).rejects.toThrow("NOT_FOUND");
  });

  it("lists members and shows who could be e-mailed, with the reasons", async () => {
    serve(audienceRoutes());
    await audiencePage();
    expect(screen.getByRole("link", { name: "Asha Rao" })).toHaveAttribute(
      "href",
      `/contacts/${PERSON}`,
    );
    expect(screen.getByTestId("reachable")).toHaveTextContent("1");
    expect(screen.getByText("No consent recorded: 1")).toBeInTheDocument();
    expect(screen.queryByText(/No e-mail address: 0/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Remove" })).toBeInTheDocument();
  });

  it("searches contacts only when something was typed", async () => {
    serve(audienceRoutes());
    await audiencePage();
    expect(called().some((p) => p.startsWith("/contacts"))).toBe(false);
  });

  it("shows search results with what their record says and ticks nobody", async () => {
    serve(
      audienceRoutes(campaign(), {
        "/leads": {
          items: [
            {
              id: PERSON,
              first_name: "Meena",
              last_name: "Iyer",
              email: "meena@example.test",
              email_consent: "unknown",
            },
          ],
          total: 1,
          limit: 25,
          offset: 0,
        },
      }),
    );
    await audiencePage({ kind: "lead", q: "meena" });
    expect(called()).toContain("/leads?q=meena&limit=25");
    const box = screen.getByRole("checkbox", { name: /Meena Iyer/ });
    expect(box).not.toBeChecked();
    expect(box).toHaveAttribute("name", "lead_ids");
    expect(
      within(box.closest("label")!).getByText("No consent recorded"),
    ).toBeInTheDocument();
  });

  it("is read-only once the campaign runs", async () => {
    serve(audienceRoutes(campaign({ status: "active" })));
    await audiencePage({ q: "meena" });
    expect(
      screen.queryByRole("search", { name: "Find people" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Remove" }),
    ).not.toBeInTheDocument();
    expect(called().some((p) => p.startsWith("/contacts"))).toBe(false);
  });

  it("warns that changing an approved campaign sends it back to draft", async () => {
    serve(audienceRoutes(campaign({ status: "scheduled" })));
    await audiencePage();
    expect(screen.getByRole("note")).toHaveTextContent("back to draft");
  });

  it("says when there is nobody, and keeps the page when one panel fails", async () => {
    serve(
      audienceRoutes(campaign(), {
        [`${BASE}/members`]: members([]),
        [`${BASE}/consent-check`]: apiError(503),
      }),
    );
    await audiencePage();
    expect(screen.getByText("No members yet")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(
      "The check could not be made",
    );
    expect(screen.queryByTestId("reachable")).not.toBeInTheDocument();
  });

  it("reports what an add did using numbers only", async () => {
    serve(audienceRoutes());
    await audiencePage({
      done: "added",
      added: "2",
      restored: "<b>",
      already: "1",
    });
    expect(screen.getByRole("status")).toHaveTextContent(
      "Added: 2. Added again: 0. Already in the campaign: 1.",
    );
  });
});

describe("member actions", () => {
  it("sends only the ticked ids", async () => {
    apiFetch.mockResolvedValue({ added: 1, restored: 0, already_members: 0 });
    await expect(
      addMembers(
        ID,
        initialDialogState,
        form([
          ["contact_ids", PERSON],
          ["tenant_id", "evil"],
        ]),
      ),
    ).rejects.toThrow(
      `REDIRECT:/marketing/campaigns/${ID}/audience?done=added&added=1&restored=0&already=0`,
    );
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe(`${BASE}/members`);
    expect(JSON.parse(init.body)).toEqual({
      contact_ids: [PERSON],
      lead_ids: [],
    });
  });

  it("asks for a tick, and refuses made-up ids, before calling the API", async () => {
    const state = await addMembers(ID, initialDialogState, form([]));
    expect(state.fieldErrors.people).toContain("Tick");
    await expect(addMembers("x", initialDialogState, form([]))).rejects.toThrow(
      "invalid campaign id",
    );
    await expect(
      addMembers(ID, initialDialogState, form([["lead_ids", "1 OR 1"]])),
    ).rejects.toThrow("invalid person id");
    await expect(removeMember(ID, "../x", initialDialogState)).rejects.toThrow(
      "invalid member id",
    );
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("shows the API's refusal", async () => {
    apiFetch.mockRejectedValue(apiError(409));
    const added = await addMembers(
      ID,
      initialDialogState,
      form([["contact_ids", PERSON]]),
    );
    expect(added.error?.message).toBeTruthy();
    const removed = await removeMember(ID, MEMBER, initialDialogState);
    expect(removed.attempt).toBe(1);
    expect(removed.error).not.toBeNull();
  });

  it("removes one member", async () => {
    apiFetch.mockResolvedValue({});
    await expect(removeMember(ID, MEMBER, initialDialogState)).rejects.toThrow(
      `REDIRECT:/marketing/campaigns/${ID}/audience?done=removed`,
    );
    expect(apiFetch).toHaveBeenCalledWith(`${BASE}/members/${MEMBER}/remove`, {
      method: "POST",
    });
  });
});

describe("the template picker", () => {
  const show = (
    c?: Campaign,
    templates = [{ id: TEMPLATE, name: "Welcome" }],
  ) =>
    render(
      <CampaignForm
        action={async (s) => s}
        initialState={initialFormState}
        campaign={c}
        channels={[{ code: "email", available: true }]}
        segments={[]}
        templates={templates}
        cancelHref="/x"
        submitLabel="Save"
      />,
    );

  it("offers the templates and can be left empty", async () => {
    show();
    const picker = screen.getByLabelText(/E-mail template/);
    expect(picker).toHaveValue("");
    await userEvent.selectOptions(picker, TEMPLATE);
    expect(picker).toHaveValue(TEMPLATE);
  });

  it("says when there are no templates", () => {
    show(undefined, []);
    expect(screen.getByText(/no active templates yet/)).toBeInTheDocument();
  });

  it("is locked, but still sends the chosen one, once the campaign runs", () => {
    const { container } = show(
      campaign({ status: "active", template_id: TEMPLATE }),
    );
    expect(screen.getByLabelText(/E-mail template/)).toBeDisabled();
    expect(
      container.querySelector('input[type="hidden"][name="template_id"]'),
    ).toHaveValue(TEMPLATE);
  });

  it("saving an emptied picker asks the API to clear the template", async () => {
    apiFetch.mockResolvedValue({});
    await expect(
      updateCampaign(
        ID,
        4,
        initialFormState,
        form([
          ["name", "N"],
          ["channel", "email"],
          ["template_id", ""],
        ]),
      ),
    ).rejects.toThrow("REDIRECT:");
    const body = JSON.parse(apiFetch.mock.calls[0][1].body);
    expect(body.clear).toContain("template_id");
    expect(body).not.toHaveProperty("template_id");
  });

  it("refuses a made-up template id before calling the API", async () => {
    const state = await updateCampaign(
      ID,
      4,
      initialFormState,
      form([
        ["name", "N"],
        ["channel", "email"],
        ["template_id", "abc"],
      ]),
    );
    expect(state.fieldErrors.template_id).toBeTruthy();
    expect(apiFetch).not.toHaveBeenCalled();
  });
});

describe("the message preview", () => {
  const preview = {
    subject: "Hello <b>",
    body: "Line one\nLine two",
    missing: ["recipient.company"],
    frozen: false,
  };

  it("shows the words as plain text and what was left empty", () => {
    const { container } = render(
      <CampaignMessageCard
        campaign={campaign({ template_id: TEMPLATE, template_name: "Welcome" })}
        preview={preview}
      />,
    );
    expect(screen.getByText("Subject: Hello <b>")).toBeInTheDocument();
    expect(container.querySelector("b")).toBeNull();
    expect(
      screen.getByText("Left empty: recipient.company"),
    ).toBeInTheDocument();
    expect(screen.getByText(/The template as it is now/)).toBeInTheDocument();
  });

  it("warns a draft without a template", () => {
    render(<CampaignMessageCard campaign={campaign()} preview={null} />);
    expect(
      screen.getByText(
        /Choose one before the campaign can be sent for approval/,
      ),
    ).toBeInTheDocument();
  });

  it("appears on the campaign page for a manager, with the audience link", async () => {
    serve({
      [BASE]: campaign({ template_id: TEMPLATE, template_name: "Welcome" }),
      [`${BASE}/message-preview`]: preview,
      [`${BASE}/report`]: {
        members: { total: 3, by_status: { removed: 1, pending: 2 } },
      },
    });
    render(
      await CampaignPage({
        params: Promise.resolve({ id: ID }),
        searchParams: Promise.resolve({}),
      }),
    );
    expect(
      screen.getByRole("heading", { name: "E-mail message" }),
    ).toBeInTheDocument();
    expect(screen.getByText("People added by hand: 2.")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Manage audience" }),
    ).toHaveAttribute("href", `${BASE}/audience`);
  });

  it("is not asked for, or shown, to a sales agent", async () => {
    getMe.mockResolvedValue(AGENT);
    serve({ [BASE]: campaign({ status: "active" }) });
    render(
      await CampaignPage({
        params: Promise.resolve({ id: ID }),
        searchParams: Promise.resolve({}),
      }),
    );
    expect(
      screen.queryByRole("heading", { name: "E-mail message" }),
    ).not.toBeInTheDocument();
    expect(called()).toEqual([BASE]);
  });
});

describe("dashboard and template additions", () => {
  const summary = {
    total: 7,
    by_status: { draft: 4, archived: 3 },
    channels: [],
  };
  const routes = {
    "/marketing/summary": summary,
    "/marketing/campaigns": { items: [], total: 0, limit: 5, offset: 0 },
  };

  it("shows the total from the API and a way to the templates", async () => {
    serve(routes);
    render(await MarketingPage());
    const tile = screen
      .getByText("All campaigns", { selector: "p" })
      .closest("a")!;
    expect(tile).toHaveTextContent("7");
    expect(
      screen.getByRole("link", { name: "Open templates" }),
    ).toBeInTheDocument();
  });

  it("shows neither to a sales agent", async () => {
    getMe.mockResolvedValue(AGENT);
    serve(routes);
    render(await MarketingPage());
    expect(
      screen.queryByText("All campaigns", { selector: "p" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Open templates" }),
    ).not.toBeInTheDocument();
  });

  it("previews the saved template with sample values", async () => {
    serve({
      [`/communications/templates/${TEMPLATE}`]: {
        id: TEMPLATE,
        name: "Welcome",
        subject: "Hi",
        body: "Text",
        is_active: true,
        version: 1,
      },
      [`/communications/templates/${TEMPLATE}/preview`]: {
        subject: "Hi Asha",
        body: "Filled text",
        missing: [],
      },
      "/communications/placeholders": [],
    });
    render(
      await TemplatePage({
        params: Promise.resolve({ id: TEMPLATE }),
        searchParams: Promise.resolve({}),
      }),
    );
    expect(screen.getByText("Subject: Hi Asha")).toBeInTheDocument();
  });
});
