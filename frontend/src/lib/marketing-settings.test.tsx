import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import MarketingPage from "@/app/(app)/marketing/page";
import MarketingSettingsPage from "@/app/(app)/marketing/settings/page";
import { saveSettings } from "@/app/(app)/marketing/settings/actions";
import { MarketingSettingsForm } from "@/components/marketing-settings-form";
import { ApiError } from "@/lib/api-error";
import { initialFormState } from "@/lib/form-state";
import { canManageMarketingSettings } from "@/lib/permissions";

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

const AGENT = { permissions: ["marketing:read"] };
const MANAGER = { permissions: ["marketing:read", "marketing:write"] };
const ADMIN = {
  permissions: [
    "marketing:read",
    "marketing:write",
    "marketing:settings:manage",
  ],
};
const ADDRESS = "Crm Lead Pvt Ltd, 12 MG Road, Bengaluru 560001";

beforeEach(() => {
  apiFetch.mockReset();
  getMe.mockReset();
  getMe.mockResolvedValue(ADMIN);
});

const problem = (status: number, detail: string) =>
  new ApiError(status, {
    title: "x",
    status,
    detail,
    code: "refused",
    request_id: "r",
  });

const page = (done?: string) =>
  MarketingSettingsPage({
    params: Promise.resolve({}),
    searchParams: Promise.resolve(done ? { done } : {}),
  });

describe("the sender address permission", () => {
  it("is held by administrators only", () => {
    expect(canManageMarketingSettings(ADMIN)).toBe(true);
    expect(canManageMarketingSettings(MANAGER)).toBe(false);
    expect(canManageMarketingSettings(AGENT)).toBe(false);
  });
});

describe("the sender address page", () => {
  it("lets an administrator edit the saved address", async () => {
    apiFetch.mockResolvedValue({ postal_address: ADDRESS, version: 3 });
    render(await page());
    expect(screen.getByLabelText("Postal address")).toHaveValue(ADDRESS);
    expect(
      screen.getByRole("button", { name: "Save address" }),
    ).toBeInTheDocument();
    expect(apiFetch).toHaveBeenCalledWith("/marketing/settings");
  });

  it("shows a manager the address but no form", async () => {
    getMe.mockResolvedValue(MANAGER);
    apiFetch.mockResolvedValue({ postal_address: ADDRESS, version: 3 });
    render(await page());
    expect(screen.getByText(ADDRESS)).toBeInTheDocument();
    expect(screen.queryByLabelText("Postal address")).toBeNull();
    expect(screen.getByText("Only administrators change it.")).toBeVisible();
  });

  it("tells a manager when nothing is saved yet", async () => {
    getMe.mockResolvedValue(MANAGER);
    apiFetch.mockResolvedValue({ postal_address: null, version: 0 });
    render(await page());
    expect(screen.getByText(/No address is saved yet/)).toBeInTheDocument();
  });

  it("shows a sales agent nothing and does not ask the API", async () => {
    getMe.mockResolvedValue(AGENT);
    render(await page());
    expect(
      screen.getByText("You don't have access to this page"),
    ).toBeInTheDocument();
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("shows the refusal when the API says no", async () => {
    apiFetch.mockRejectedValue(problem(403, "No."));
    render(await page());
    expect(
      screen.getByText("You don't have access to this page"),
    ).toBeInTheDocument();
  });

  it("confirms a save", async () => {
    apiFetch.mockResolvedValue({ postal_address: ADDRESS, version: 4 });
    render(await page("saved"));
    expect(screen.getByText("The address was saved.")).toBeInTheDocument();
  });
});

describe("saving the address", () => {
  const form = (address: string) => {
    const data = new FormData();
    data.set("postal_address", address);
    return data;
  };

  it("sends only the address and the version that was seen", async () => {
    apiFetch.mockResolvedValue({});
    await expect(
      saveSettings(3, initialFormState, form(ADDRESS)),
    ).rejects.toThrow("REDIRECT:/marketing/settings?done=saved");
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe("/marketing/settings");
    expect(init.method).toBe("PUT");
    expect(JSON.parse(init.body)).toEqual({
      postal_address: ADDRESS,
      version: 3,
    });
  });

  it("refuses an empty address without asking the API", async () => {
    const state = await saveSettings(0, initialFormState, form("   "));
    expect(state.fieldErrors.postal_address).toBe("Enter the postal address.");
    expect(apiFetch).not.toHaveBeenCalled();
  });

  it("keeps what was typed when the API refuses it", async () => {
    apiFetch.mockRejectedValue(
      problem(422, "Write a street address, not a web or e-mail address."),
    );
    const state = await saveSettings(0, initialFormState, form("www.x.com 12"));
    expect(state.values.postal_address).toBe("www.x.com 12");
    expect(state.error?.message).toContain("street address");
  });

  it("fails loudly on a version that is not a whole number", async () => {
    await expect(
      saveSettings(-1, initialFormState, form(ADDRESS)),
    ).rejects.toThrow("invalid version");
    expect(apiFetch).not.toHaveBeenCalled();
  });
});

describe("the form", () => {
  it("keeps the typed text after a refused save", async () => {
    const user = userEvent.setup();
    const action = vi.fn(async (_: unknown, data: FormData) => ({
      attempt: 1,
      values: { postal_address: String(data.get("postal_address")) },
      fieldErrors: { postal_address: "Too short." },
      error: null,
    }));
    render(
      <MarketingSettingsForm
        action={action}
        initialState={initialFormState}
        address={null}
      />,
    );
    await user.type(screen.getByLabelText("Postal address"), "12 MG Rd");
    await user.click(screen.getByRole("button", { name: "Save address" }));
    expect(await screen.findByText("Too short.")).toBeInTheDocument();
    expect(screen.getByLabelText("Postal address")).toHaveValue("12 MG Rd");
  });
});

describe("the dashboard card", () => {
  const routes = (path: string) =>
    path.startsWith("/marketing/summary")
      ? { total: 1, by_status: { draft: 1 }, channels: [] }
      : { items: [], total: 0, limit: 5, offset: 0 };

  it("links managers and administrators to the sender address", async () => {
    apiFetch.mockImplementation(async (path: string) => routes(path));
    getMe.mockResolvedValue(MANAGER);
    render(await MarketingPage());
    expect(
      screen.getByRole("link", { name: "Open sender address" }),
    ).toHaveAttribute("href", "/marketing/settings");
  });

  it("does not show it to a sales agent", async () => {
    apiFetch.mockImplementation(async (path: string) => routes(path));
    getMe.mockResolvedValue(AGENT);
    render(await MarketingPage());
    expect(
      screen.queryByRole("link", { name: "Open sender address" }),
    ).toBeNull();
  });
});
