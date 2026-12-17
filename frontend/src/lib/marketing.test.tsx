import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  approveCampaign,
  campaignStep,
  createCampaign,
  rejectCampaign,
  updateCampaign,
} from "@/app/(app)/marketing/actions";
import MarketingPage from "@/app/(app)/marketing/page";
import CampaignsPage from "@/app/(app)/marketing/campaigns/page";
import CampaignPage from "@/app/(app)/marketing/campaigns/[id]/page";
import EditCampaignPage from "@/app/(app)/marketing/campaigns/[id]/edit/page";
import NewCampaignPage from "@/app/(app)/marketing/campaigns/new/page";
import { CampaignActions } from "@/components/campaign-actions";
import { CampaignApproval } from "@/components/campaign-approval";
import { CampaignForm } from "@/components/campaign-form";
import { CampaignStatusBadge } from "@/components/campaign-view";
import { ApiError } from "@/lib/api-error";
import { initialDialogState } from "@/lib/dialog-state";
import { initialFormState, type FormState } from "@/lib/form-state";
import {
  CAMPAIGN_STATUSES,
  CAMPAIGN_STATUS_LABELS,
  campaignPeriod,
  campaignSteps,
  canDecide,
  channelLabel,
  isEditable,
  type Campaign,
  type CampaignStatus,
  type CampaignSummary,
} from "@/lib/marketing";
import {
  PERMISSION_LABELS,
  canApproveMarketing,
  canArchiveMarketing,
  canReadMarketing,
  canWriteMarketing,
  navigationFor,
} from "@/lib/permissions";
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
const AGENT = { permissions: ["marketing:read"] };
const MANAGER = { permissions: ["marketing:read", "marketing:write"] };
const ADMIN = {
  permissions: ["marketing:read", "marketing:write", "marketing:archive"],
};

const CHANNELS = [
  { code: "email", available: true },
  { code: "sms", available: false },
  { code: "whatsapp", available: false },
  { code: "social_media", available: false },
];

function campaign(changes: Partial<Campaign> = {}): Campaign {
  return {
    id: ID,
    name: "Diwali offer",
    description: "Festive season",
    channel: "email",
    status: "draft",
    start_date: "2026-11-01",
    end_date: null,
    created_by: "u1",
    archived_at: null,
    segment_id: null,
    segment_name: null,
    segment_archived: false,
    template_id: null,
    template_name: null,
    template_inactive: false,
    version: 4,
    created_at: "2026-11-01T09:00:00Z",
    updated_at: "2026-11-02T09:00:00Z",
    ...changes,
  };
}

function summary(
  by_status: CampaignSummary["by_status"] = {},
): CampaignSummary {
  return {
    total: Object.values(by_status).reduce((a, b) => a + (b ?? 0), 0),
    by_status,
    channels: CHANNELS,
  };
}

function page(items: Campaign[] = [campaign()]) {
  return { items, total: items.length, limit: 25, offset: 0 };
}

function segments() {
  return { items: [], total: 0, limit: 100, offset: 0 };
}

function form(values: Record<string, string>) {
  const data = new FormData();
  for (const [k, v] of Object.entries(values)) data.set(k, v);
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

/** Answers the API paths a campaign page asks for. */
function serve(routes: Record<string, unknown>) {
  apiFetch.mockImplementation(async (path: string) => {
    const all: Record<string, unknown> = {
      "/communications/templates": [],
      ...routes,
    };
    const key = Object.keys(all).find((k) => path.startsWith(k));
    if (key === undefined) throw new Error(`unexpected API call ${path}`);
    const value = all[key];
    if (value instanceof Error) throw value;
    return value;
  });
}

beforeEach(() => {
  apiFetch.mockReset();
  getMe.mockReset();
});

// --- helpers ---------------------------------------------------------------------------------

// The moves the backend allows (backend/app/modules/marketing/rules.py). Only the targets the
// screens offer must be a subset of these, and an administrator is offered every one of them.
const BACKEND_MOVES: Record<CampaignStatus, CampaignStatus[]> = {
  draft: ["pending_approval", "archived"],
  pending_approval: ["draft"],
  scheduled: ["active", "draft", "archived"],
  active: ["paused", "completed"],
  paused: ["active", "completed"],
  completed: ["archived"],
  archived: ["draft"],
};

describe("helpers", () => {
  it("every status has a label and the words are what people read", () => {
    expect(CAMPAIGN_STATUSES.map((s) => CAMPAIGN_STATUS_LABELS[s])).toEqual([
      "Draft",
      "Waiting for approval",
      "Scheduled",
      "Active",
      "Paused",
      "Completed",
      "Archived",
    ]);
  });

  it("an administrator is offered exactly the moves the backend allows", () => {
    for (const status of CAMPAIGN_STATUSES) {
      const offered = campaignSteps(status, { write: true, archive: true })
        .map((s) => s.target)
        .sort();
      expect(offered).toEqual([...BACKEND_MOVES[status]].sort());
    }
  });

  it("a manager is never offered archive or restore", () => {
    for (const status of CAMPAIGN_STATUSES) {
      const targets = campaignSteps(status, { write: true, archive: false });
      expect(targets.some((s) => s.target === "archived")).toBe(false);
      expect(targets.every((s) => !s.admin)).toBe(true);
      for (const s of targets)
        expect(BACKEND_MOVES[status]).toContain(s.target);
    }
    expect(campaignSteps("archived", { write: true, archive: false })).toEqual(
      [],
    );
    expect(campaignSteps("completed", { write: true, archive: false })).toEqual(
      [],
    );
  });

  it("a person without the write right is offered nothing, even with archive", () => {
    for (const status of CAMPAIGN_STATUSES)
      expect(campaignSteps(status, { write: false, archive: true })).toEqual(
        [],
      );
  });

  it("only draft, scheduled, active and paused campaigns can be edited", () => {
    expect(CAMPAIGN_STATUSES.filter(isEditable)).toEqual([
      "draft",
      "scheduled",
      "active",
      "paused",
    ]);
  });

  it("channels have readable names and an unknown code is shown as it is", () => {
    expect(channelLabel("email")).toBe("E-mail");
    expect(channelLabel("social_media")).toBe("Social media");
    expect(channelLabel("push_notice")).toBe("push_notice");
  });

  it("the period says what is known", () => {
    const f = (iso: string) => `<${iso}>`;
    expect(campaignPeriod({ start_date: "a", end_date: "b" }, f)).toBe(
      "<a> – <b>",
    );
    expect(campaignPeriod({ start_date: "a", end_date: null }, f)).toBe(
      "From <a>",
    );
    expect(campaignPeriod({ start_date: null, end_date: "b" }, f)).toBe(
      "Until <b>",
    );
    expect(campaignPeriod({ start_date: null, end_date: null }, f)).toBe(
      "No dates set",
    );
  });
});

describe("permissions and menu", () => {
  it("the three marketing rights have plain-words labels", () => {
    for (const p of ["marketing:read", "marketing:write", "marketing:archive"])
      expect(PERMISSION_LABELS[p]).toBeTruthy();
  });

  it("the helpers follow the permissions", () => {
    expect(canReadMarketing(AGENT)).toBe(true);
    expect(canWriteMarketing(AGENT)).toBe(false);
    expect(canArchiveMarketing(MANAGER)).toBe(false);
    expect(canWriteMarketing(MANAGER)).toBe(true);
    expect(canArchiveMarketing(ADMIN)).toBe(true);
    expect(canReadMarketing({ permissions: ["lead:read:own"] })).toBe(false);
  });

  it("the menu shows Marketing only to people who may read campaigns", () => {
    const menu = (permissions: string[]) =>
      navigationFor({ permissions, user_type: "staff" }).map((i) => i.href);
    expect(menu(["marketing:read"])).toContain("/marketing");
    expect(menu(["lead:read:own"])).not.toContain("/marketing");
    expect(
      navigationFor({ permissions: ["marketing:read"], user_type: "customer" }),
    ).toEqual([]);
  });
});

// --- validation ------------------------------------------------------------------------------

describe("the campaign form rules", () => {
  const ok = {
    name: "Diwali",
    description: "",
    channel: "email",
    segment_id: "",
    template_id: "",
    start_date: "",
    end_date: "",
  };

  it("accepts a tidy campaign and turns empty optional fields into null", () => {
    const parsed = campaignSchema.parse({ ...ok, name: "  Diwali  " });
    expect(parsed).toEqual({
      name: "Diwali",
      description: null,
      channel: "email",
      segment_id: null,
      template_id: null,
      start_date: null,
      end_date: null,
    });
  });

  it.each([
    [{ name: "" }, "name"],
    [{ name: "   " }, "name"],
    [{ name: "x".repeat(121) }, "name"],
    [{ name: "hid​den" }, "name"],
    [{ description: "x".repeat(2001) }, "description"],
    [{ description: "bell\u0007" }, "description"],
    [{ channel: "  " }, "channel"],
    [{ start_date: "1 Nov" }, "start_date"],
    [{ end_date: "2026/11/01" }, "end_date"],
    [{ start_date: "2026-12-02", end_date: "2026-12-01" }, "end_date"],
  ])("refuses %j", (changes, field) => {
    const result = campaignSchema.safeParse({ ...ok, ...changes });
    expect(result.success).toBe(false);
    if (!result.success)
      expect(result.error.issues.map((i) => i.path[0])).toContain(field);
  });

  it("keeps line breaks in a description", () => {
    const parsed = campaignSchema.parse({ ...ok, description: "One\nTwo" });
    expect(parsed.description).toBe("One\nTwo");
  });
});

// --- server actions --------------------------------------------------------------------------

describe("createCampaign", () => {
  const values = {
    name: " Diwali offer ",
    description: "Festive",
    channel: "email",
    start_date: "2026-11-01",
    end_date: "",
  };

  it("sends only the documented fields and goes to the new campaign", async () => {
    apiFetch.mockResolvedValue({ id: ID });
    await expect(
      createCampaign(
        initialFormState,
        form({
          ...values,
          tenant_id: "evil",
          status: "active",
          created_by: "x",
        }),
      ),
    ).rejects.toThrow(`REDIRECT:/marketing/campaigns/${ID}?done=created`);
    expect(apiFetch).toHaveBeenCalledTimes(1);
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe("/marketing/campaigns");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({
      name: "Diwali offer",
      description: "Festive",
      channel: "email",
      start_date: "2026-11-01",
      end_date: null,
      segment_id: null,
      template_id: null,
    });
  });

  it("does not call the API for an invalid form and keeps what was typed", async () => {
    const state = await createCampaign(
      initialFormState,
      form({ ...values, name: "", end_date: "2026-10-01" }),
    );
    expect(apiFetch).not.toHaveBeenCalled();
    expect(state.attempt).toBe(1);
    expect(state.values.description).toBe("Festive");
    expect(Object.keys(state.fieldErrors).sort()).toEqual(["end_date", "name"]);
  });

  it("shows the API's reason and keeps the typed values when it refuses", async () => {
    apiFetch.mockRejectedValue(apiError(409, "campaign_name_taken"));
    const state = await createCampaign(initialFormState, form(values));
    expect(state.error?.code).toBe("campaign_name_taken");
    expect(state.values.name).toBe(" Diwali offer ");
    expect(state.attempt).toBe(1);
  });
});

describe("updateCampaign", () => {
  const values = {
    name: "Renamed",
    description: "",
    channel: "email",
    start_date: "2026-11-01",
    end_date: "",
  };

  it("sends the version it was shown and asks to clear what was emptied", async () => {
    apiFetch.mockResolvedValue({});
    await expect(
      updateCampaign(ID, 4, initialFormState, form(values)),
    ).rejects.toThrow(`REDIRECT:/marketing/campaigns/${ID}?done=updated`);
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe(`/marketing/campaigns/${ID}`);
    expect(init.method).toBe("PATCH");
    expect(JSON.parse(init.body)).toEqual({
      version: 4,
      name: "Renamed",
      channel: "email",
      start_date: "2026-11-01",
      clear: ["description", "end_date", "segment_id", "template_id"],
    });
  });

  it("refuses a made-up id or version before calling the API", async () => {
    await expect(
      updateCampaign("not-an-id", 4, initialFormState, form(values)),
    ).rejects.toThrow("invalid campaign id");
    await expect(
      updateCampaign(ID, 0, initialFormState, form(values)),
    ).rejects.toThrow("invalid version");
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("returns a version conflict to the form", async () => {
    apiFetch.mockRejectedValue(apiError(409, "version_conflict"));
    const state = await updateCampaign(ID, 4, initialFormState, form(values));
    expect(state.error?.code).toBe("version_conflict");
    expect(state.values.name).toBe("Renamed");
  });
});

describe("campaignStep", () => {
  it("sends only the version and the target status", async () => {
    apiFetch.mockResolvedValue({});
    await expect(
      campaignStep(ID, 7, "active", initialDialogState),
    ).rejects.toThrow(`REDIRECT:/marketing/campaigns/${ID}?done=started`);
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe(`/marketing/campaigns/${ID}/status`);
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({ version: 7, status: "active" });
  });

  it("refuses a made-up id, version or status before calling the API", async () => {
    await expect(
      campaignStep("x", 1, "active", initialDialogState),
    ).rejects.toThrow("invalid campaign id");
    await expect(
      campaignStep(ID, 1.5, "active", initialDialogState),
    ).rejects.toThrow("invalid version");
    await expect(
      campaignStep(ID, 1, "deleted" as never, initialDialogState),
    ).rejects.toThrow("invalid status");
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("shows the API's refusal (for example a manager trying to archive)", async () => {
    apiFetch.mockRejectedValue(apiError(403, "forbidden"));
    const state = await campaignStep(ID, 1, "archived", initialDialogState);
    expect(state.error?.status).toBe(403);
    expect(state.attempt).toBe(1);
  });
});

describe("send for approval, approve and reject", () => {
  it("sending for approval uses its own endpoint and sends only the version", async () => {
    apiFetch.mockResolvedValue({});
    await expect(
      campaignStep(ID, 3, "pending_approval", initialDialogState),
    ).rejects.toThrow(`REDIRECT:/marketing/campaigns/${ID}?done=submitted`);
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe(`/marketing/campaigns/${ID}/submit`);
    expect(JSON.parse(init.body)).toEqual({ version: 3 });
  });

  it("approving sends only the version", async () => {
    apiFetch.mockResolvedValue({});
    await expect(approveCampaign(ID, 5, initialDialogState)).rejects.toThrow(
      `REDIRECT:/marketing/campaigns/${ID}?done=approved`,
    );
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe(`/marketing/campaigns/${ID}/approve`);
    expect(JSON.parse(init.body)).toEqual({ version: 5 });
  });

  it("rejecting sends the version and the trimmed reason", async () => {
    apiFetch.mockResolvedValue({});
    await expect(
      rejectCampaign(
        ID,
        5,
        initialDialogState,
        form({ note: "  Wrong list  " }),
      ),
    ).rejects.toThrow(`REDIRECT:/marketing/campaigns/${ID}?done=rejected`);
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe(`/marketing/campaigns/${ID}/reject`);
    expect(JSON.parse(init.body)).toEqual({ version: 5, note: "Wrong list" });
  });

  it("rejecting without a reason asks for one and does not call the API", async () => {
    for (const note of ["", "   "]) {
      const state = await rejectCampaign(
        ID,
        5,
        initialDialogState,
        form({ note }),
      );
      expect(state.fieldErrors.note).toMatch(/reason/i);
    }
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("refuses a made-up id or version before calling the API", async () => {
    await expect(approveCampaign("x", 1, initialDialogState)).rejects.toThrow(
      "invalid campaign id",
    );
    await expect(approveCampaign(ID, 0, initialDialogState)).rejects.toThrow(
      "invalid version",
    );
    await expect(
      rejectCampaign("x", 1, initialDialogState, form({ note: "n" })),
    ).rejects.toThrow("invalid campaign id");
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("shows the API's refusal, for example approving what you sent yourself", async () => {
    apiFetch.mockRejectedValue(apiError(403, "forbidden"));
    const state = await approveCampaign(ID, 1, initialDialogState);
    expect(state.error?.status).toBe(403);
  });
});

describe("who may decide", () => {
  it("only an approver who did not send it, while it waits", () => {
    const waiting = { status: "pending_approval" as const, submitted_by: "u1" };
    expect(canDecide(waiting, { user_id: "u2" }, true)).toBe(true);
    expect(canDecide(waiting, { user_id: "u1" }, true)).toBe(false);
    expect(canDecide(waiting, { user_id: "u2" }, false)).toBe(false);
    expect(
      canDecide({ ...waiting, status: "draft" }, { user_id: "u2" }, true),
    ).toBe(false);
    // An unknown user is never "someone else".
    expect(
      canDecide(
        { status: "pending_approval", submitted_by: null },
        { user_id: null },
        true,
      ),
    ).toBe(false);
  });

  it("the permission has its own helper and label", () => {
    expect(canApproveMarketing({ permissions: ["marketing:approve"] })).toBe(
      true,
    );
    expect(canApproveMarketing({ permissions: ["marketing:write"] })).toBe(
      false,
    );
    expect(PERMISSION_LABELS["marketing:approve"]).toMatch(/approve/i);
  });
});

describe("CampaignApproval", () => {
  it("offers Approve and Reject, and a rejection asks for a reason", async () => {
    const approve = vi.fn(async () => initialDialogState);
    const reject = vi.fn(async () => initialDialogState);
    render(<CampaignApproval approve={approve} reject={reject} />);
    expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reject" })).toBeInTheDocument();
    expect(document.querySelector("textarea[name='note']")).not.toBeNull();
  });
});

describe("the campaign page and approval", () => {
  const APPROVER = {
    user_id: "u2",
    permissions: ["marketing:read", "marketing:write", "marketing:approve"],
  };
  const SENDER = { ...APPROVER, user_id: "u1" };
  const waiting = () =>
    campaign({
      status: "pending_approval",
      submitted_by: "u1",
      submitted_at: "2026-11-03T09:00:00Z",
    });
  const buttons = () => screen.getAllByRole("button").map((b) => b.textContent);

  it("shows the decision panel to a different approver", async () => {
    getMe.mockResolvedValue(APPROVER);
    serve({ "/marketing/campaigns/": waiting() });
    render(await CampaignPage(withId(ID)));
    expect(buttons()).toEqual(expect.arrayContaining(["Approve", "Reject"]));
  });

  it("offers the person who sent it no way to approve, only to withdraw", async () => {
    getMe.mockResolvedValue(SENDER);
    serve({ "/marketing/campaigns/": waiting() });
    render(await CampaignPage(withId(ID)));
    expect(buttons()).not.toContain("Approve");
    expect(buttons()).not.toContain("Reject");
    expect(buttons()).toContain("Withdraw");
    expect(
      screen.getByText(/different sales manager must decide/i),
    ).toBeInTheDocument();
  });

  it("a manager without the approve right cannot decide", async () => {
    getMe.mockResolvedValue({ user_id: "u3", ...MANAGER });
    serve({ "/marketing/campaigns/": waiting() });
    render(await CampaignPage(withId(ID)));
    expect(buttons()).not.toContain("Approve");
  });

  it("shows the last rejection's reason on the draft as plain text", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({
      "/marketing/campaigns/": campaign({
        decision_note: "<b>Wrong</b> audience",
      }),
    });
    render(await CampaignPage(withId(ID)));
    expect(screen.getByText("<b>Wrong</b> audience")).toBeInTheDocument();
  });

  it("shows no rejection note to someone who cannot change campaigns", async () => {
    getMe.mockResolvedValue(AGENT);
    serve({ "/marketing/campaigns/": campaign({ decision_note: "Secret" }) });
    render(await CampaignPage(withId(ID)));
    expect(screen.queryByText("Secret")).toBeNull();
  });
});

// --- components ------------------------------------------------------------------------------

describe("CampaignStatusBadge", () => {
  it("shows the word, not only a colour", () => {
    render(<CampaignStatusBadge status="paused" />);
    expect(screen.getByText("Paused")).toBeInTheDocument();
  });
});

describe("CampaignForm", () => {
  it("offers only e-mail now and shows the planned channels as coming soon", () => {
    render(
      <CampaignForm
        templates={[]}
        action={async (s) => s}
        initialState={initialFormState}
        channels={CHANNELS}
        segments={[]}
        cancelHref="/marketing/campaigns"
        submitLabel="Create draft"
      />,
    );
    const select = screen.getByLabelText("Channel");
    const options = within(select).getAllByRole("option");
    expect(options.map((o) => o.textContent)).toEqual([
      "E-mail",
      "SMS (coming soon)",
      "WhatsApp (coming soon)",
      "Social media (coming soon)",
    ]);
    expect(options.map((o) => (o as HTMLOptionElement).disabled)).toEqual([
      false,
      true,
      true,
      true,
    ]);
  });

  it("keeps what was typed and shows the reason when the server refuses", async () => {
    const refused: FormState = {
      attempt: 1,
      values: {
        name: "My typed name",
        description: "My typed text",
        channel: "email",
        start_date: "",
        end_date: "",
      },
      fieldErrors: { name: "A campaign with this name already exists." },
      error: null,
    };
    render(
      <CampaignForm
        templates={[]}
        action={async () => refused}
        initialState={initialFormState}
        channels={CHANNELS}
        segments={[]}
        cancelHref="/marketing/campaigns"
        submitLabel="Create draft"
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Create draft" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "A campaign with this name already exists.",
    );
    expect(screen.getByLabelText("Name")).toHaveValue("My typed name");
    expect(screen.getByLabelText(/Description/)).toHaveValue("My typed text");
  });

  it("locks the channel once the campaign is running", () => {
    render(
      <CampaignForm
        templates={[]}
        action={async (s) => s}
        initialState={initialFormState}
        campaign={campaign({ status: "active" })}
        channels={CHANNELS}
        segments={[]}
        cancelHref="/x"
        submitLabel="Save changes"
      />,
    );
    expect(screen.getByLabelText("Channel")).toBeDisabled();
    expect(
      screen.getByText(
        /The channel can only change while the campaign is a draft/,
      ),
    ).toBeInTheDocument();
  });

  it("lets a draft change its channel", () => {
    render(
      <CampaignForm
        templates={[]}
        action={async (s) => s}
        initialState={initialFormState}
        campaign={campaign()}
        channels={CHANNELS}
        segments={[]}
        cancelHref="/x"
        submitLabel="Save changes"
      />,
    );
    expect(screen.getByLabelText("Channel")).toBeEnabled();
    expect(screen.getByLabelText("Name")).toHaveValue("Diwali offer");
  });
});

describe("CampaignActions", () => {
  const act = Object.fromEntries(
    CAMPAIGN_STATUSES.map((s) => [s, vi.fn(async () => initialDialogState)]),
  ) as unknown as Parameters<typeof CampaignActions>[0]["act"];
  const labels = () =>
    screen
      .queryAllByRole("button")
      .map((b) => b.textContent)
      .filter((t): t is string => Boolean(t));

  const show = (
    status: CampaignStatus,
    can: { write: boolean; archive: boolean },
  ) => render(<CampaignActions id={ID} status={status} can={can} act={act} />);

  it("a manager of a draft can edit and send for approval - not schedule, start or archive", () => {
    show("draft", { write: true, archive: false });
    expect(labels()).toEqual(["Send for approval"]);
    expect(screen.getByRole("link", { name: "Edit" })).toHaveAttribute(
      "href",
      `/marketing/campaigns/${ID}/edit`,
    );
  });

  it("an administrator also sees Archive", () => {
    show("draft", { write: true, archive: true });
    expect(labels()).toContain("Archive");
  });

  it("a running campaign can be paused or completed", () => {
    show("active", { write: true, archive: true });
    expect(labels()).toEqual(
      expect.arrayContaining(["Pause", "Mark completed"]),
    );
    expect(labels()).not.toContain("Archive");
  });

  it("a read-only person sees no buttons and no edit link", () => {
    show("active", { write: false, archive: false });
    expect(labels()).toEqual([]);
    expect(screen.queryByRole("link", { name: "Edit" })).toBeNull();
    // No empty "Campaign actions" group is left behind for a screen reader to announce.
    expect(screen.queryByRole("group")).toBeNull();
  });

  it("renders nothing for a manager when no step applies (an archived campaign)", () => {
    show("archived", { write: true, archive: false });
    expect(screen.queryByRole("group")).toBeNull();
  });

  it("completed and archived campaigns cannot be edited", () => {
    const { unmount } = show("completed", { write: true, archive: true });
    expect(screen.queryByRole("link", { name: "Edit" })).toBeNull();
    expect(labels()).toContain("Archive");
    unmount();
    show("archived", { write: true, archive: true });
    expect(screen.queryByRole("link", { name: "Edit" })).toBeNull();
    expect(labels()).toContain("Restore as draft");
  });
});

// --- pages -----------------------------------------------------------------------------------

const search = (q: Record<string, string> = {}) =>
  ({ searchParams: Promise.resolve(q) }) as never;
const withId = (id: string, q: Record<string, string> = {}) =>
  ({
    params: Promise.resolve({ id }),
    searchParams: Promise.resolve(q),
  }) as never;

describe("the Marketing dashboard", () => {
  it("shows managers every state, the latest campaigns and the channels", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({
      "/marketing/summary": summary({ draft: 2, active: 1 }),
      "/marketing/campaigns": page([campaign({ name: "Latest one" })]),
    });
    render(await MarketingPage());
    for (const label of ["Draft", "Scheduled", "Active", "Paused", "Completed"])
      expect(screen.getByText(label, { selector: "p" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "New campaign" })).toHaveAttribute(
      "href",
      "/marketing/campaigns/new",
    );
    expect(
      screen.getByRole("link", { name: "Latest one" }),
    ).toBeInTheDocument();
    expect(screen.getByText("SMS")).toBeInTheDocument();
    expect(screen.getAllByText("Coming soon")).toHaveLength(3);
    expect(
      screen.getByText(/Nothing is sent to customers/),
    ).toBeInTheDocument();
  });

  it("shows an agent only the active tile and no way to create", async () => {
    getMe.mockResolvedValue(AGENT);
    serve({
      "/marketing/summary": summary({ active: 3 }),
      "/marketing/campaigns": page([campaign({ status: "active" })]),
    });
    render(await MarketingPage());
    const tiles = screen.getByRole("region", { name: "Campaigns by status" });
    expect(within(tiles).getAllByRole("link")).toHaveLength(1);
    expect(within(tiles).getByText("Active")).toBeInTheDocument();
    expect(within(tiles).queryByText("Draft")).toBeNull();
    expect(screen.queryByRole("link", { name: "New campaign" })).toBeNull();
  });

  it("shows 'forbidden' without asking the API when the person has no marketing right", async () => {
    getMe.mockResolvedValue({ permissions: ["lead:read:own"] });
    render(await MarketingPage());
    expect(apiFetch).not.toHaveBeenCalled();
    expect(screen.queryByText("Marketing", { selector: "h1" })).toBeNull();
  });

  it("explains a failed load instead of crashing", async () => {
    getMe.mockResolvedValue(MANAGER);
    apiFetch.mockRejectedValue(apiError(500, "internal_error"));
    render(await MarketingPage());
    expect(
      screen.getByText("Marketing could not be loaded"),
    ).toBeInTheDocument();
  });
});

describe("the campaign list", () => {
  it("passes only valid filters to the API", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({ "/marketing/campaigns": page(), "/marketing/summary": summary() });
    render(
      await CampaignsPage(
        search({
          q: "  diwali  ",
          status: "paused",
          channel: "email",
          page: "2",
        }),
      ),
    );
    const listCall = apiFetch.mock.calls.find(([p]) =>
      p.startsWith("/marketing/campaigns"),
    );
    const query = new URLSearchParams(String(listCall?.[0]).split("?")[1]);
    expect(Object.fromEntries(query)).toEqual({
      limit: "25",
      offset: "25",
      q: "diwali",
      status: "paused",
      channel: "email",
    });
  });

  it("ignores an unknown status or a channel that is not a code", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({ "/marketing/campaigns": page(), "/marketing/summary": summary() });
    render(
      await CampaignsPage(
        search({ status: "deleted", channel: "E-mail!;drop" }),
      ),
    );
    const listCall = apiFetch.mock.calls.find(([p]) =>
      p.startsWith("/marketing/campaigns"),
    );
    expect(String(listCall?.[0])).not.toContain("status=");
    expect(String(listCall?.[0])).not.toContain("channel=");
  });

  it("does not let an agent ask for another status", async () => {
    getMe.mockResolvedValue(AGENT);
    serve({
      "/marketing/campaigns": page([campaign({ status: "active" })]),
      "/marketing/summary": summary({ active: 1 }),
    });
    render(await CampaignsPage(search({ status: "draft" })));
    const listCall = apiFetch.mock.calls.find(([p]) =>
      p.startsWith("/marketing/campaigns"),
    );
    expect(String(listCall?.[0])).not.toContain("status=");
    expect(screen.queryByLabelText("Status")).toBeNull();
    expect(screen.getByText("Showing active campaigns")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "New campaign" })).toBeNull();
  });

  it("lists campaigns with their status words and an empty state", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({
      "/marketing/campaigns": page([
        campaign({ name: "Alpha", status: "active" }),
        campaign({
          id: "22222222-2222-4222-8222-222222222222",
          name: "Beta",
          status: "paused",
        }),
      ]),
      "/marketing/summary": summary(),
    });
    const { unmount } = render(await CampaignsPage(search()));
    const table = screen.getByRole("table");
    expect(within(table).getByRole("link", { name: "Alpha" })).toHaveAttribute(
      "href",
      `/marketing/campaigns/${ID}`,
    );
    expect(within(table).getByText("Active")).toBeInTheDocument();
    expect(within(table).getByText("Paused")).toBeInTheDocument();
    unmount();
    serve({
      "/marketing/campaigns": page([]),
      "/marketing/summary": summary(),
    });
    render(await CampaignsPage(search()));
    expect(screen.getByText("No campaigns yet")).toBeInTheDocument();
  });
});

describe("the new campaign page", () => {
  it("is for people who may write campaigns", async () => {
    getMe.mockResolvedValue(AGENT);
    render(await NewCampaignPage());
    expect(apiFetch).not.toHaveBeenCalled();
    expect(screen.queryByLabelText("Name")).toBeNull();
  });

  it("shows the form with the channels from the API", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({
      "/marketing/summary": summary(),
      "/marketing/segments": segments(),
    });
    render(await NewCampaignPage());
    expect(screen.getByLabelText("Name")).toBeInTheDocument();
    expect(
      screen.getByRole("option", { name: "SMS (coming soon)" }),
    ).toBeDisabled();
  });
});

describe("the campaign page", () => {
  it("is 'not found' for something that is not an id", async () => {
    getMe.mockResolvedValue(MANAGER);
    await expect(CampaignPage(withId("not-an-id"))).rejects.toThrow(
      "NOT_FOUND",
    );
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("is 'not found' when the API says so (an agent asking for a draft)", async () => {
    getMe.mockResolvedValue(AGENT);
    apiFetch.mockRejectedValue(apiError(404, "campaign_not_found"));
    await expect(CampaignPage(withId(ID))).rejects.toThrow("NOT_FOUND");
  });

  it("shows a draft to a manager with send for approval, but no archive", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({ "/marketing/campaigns/": campaign() });
    render(await CampaignPage(withId(ID)));
    expect(
      screen.getByRole("heading", { name: "Diwali offer" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Draft")).toBeInTheDocument();
    const buttons = screen.getAllByRole("button").map((b) => b.textContent);
    expect(buttons).toEqual(["Send for approval"]);
  });

  it("gives an administrator the archive step", async () => {
    getMe.mockResolvedValue(ADMIN);
    serve({ "/marketing/campaigns/": campaign() });
    render(await CampaignPage(withId(ID)));
    expect(screen.getAllByRole("button").map((b) => b.textContent)).toContain(
      "Archive",
    );
  });

  it("shows an agent an active campaign without any action", async () => {
    getMe.mockResolvedValue(AGENT);
    serve({ "/marketing/campaigns/": campaign({ status: "active" }) });
    render(await CampaignPage(withId(ID)));
    expect(screen.getByText("Active")).toBeInTheDocument();
    expect(screen.queryAllByRole("button")).toEqual([]);
    expect(screen.queryByRole("link", { name: "Edit" })).toBeNull();
  });

  it("shows the description as plain text, never as markup", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({
      "/marketing/campaigns/": campaign({
        description:
          '<img src=x onerror="alert(1)"><script>alert(2)</script>\nSecond line',
      }),
    });
    const { container } = render(await CampaignPage(withId(ID)));
    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText(/<img src=x onerror/)).toBeInTheDocument();
  });

  it("confirms what happened after a step, and ignores an unknown message", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({ "/marketing/campaigns/": campaign({ status: "active" }) });
    const { unmount } = render(
      await CampaignPage(withId(ID, { done: "started" })),
    );
    expect(screen.getByText(/The campaign is active/)).toBeInTheDocument();
    unmount();
    render(await CampaignPage(withId(ID, { done: "<b>hack</b>" })));
    expect(screen.queryByText("hack")).toBeNull();
  });
});

describe("the edit page", () => {
  it("is for people who may write campaigns", async () => {
    getMe.mockResolvedValue(AGENT);
    render(await EditCampaignPage(withId(ID)));
    expect(apiFetch).not.toHaveBeenCalled();
    expect(screen.queryByLabelText("Name")).toBeNull();
  });

  it("explains that a completed campaign can no longer be changed", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({
      "/marketing/campaigns/": campaign({ status: "completed" }),
      "/marketing/summary": summary(),
      "/marketing/segments": segments(),
    });
    render(await EditCampaignPage(withId(ID)));
    expect(
      screen.getByText(/completed campaign can no longer be changed/),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText("Name")).toBeNull();
  });

  it("shows the form filled in for an editable campaign", async () => {
    getMe.mockResolvedValue(MANAGER);
    serve({
      "/marketing/campaigns/": campaign(),
      "/marketing/summary": summary(),
      "/marketing/segments": segments(),
    });
    render(await EditCampaignPage(withId(ID)));
    expect(screen.getByLabelText("Name")).toHaveValue("Diwali offer");
    expect(
      screen.getByRole("button", { name: "Save changes" }),
    ).toBeInTheDocument();
  });
});
