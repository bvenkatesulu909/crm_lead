import { expect, test, type Browser, type Page } from "@playwright/test";

import { USERS, login, requireCredentials, uniqueName } from "./helpers";

/**
 * Marketing campaigns (Sprint 1), end to end.
 * A manager creates a draft, schedules it and starts it; sales agents see only the active
 * campaign (a draft is "not found" for them, by address too); an agent has no way to create or
 * change anything; only an administrator archives; support staff have no Marketing entry at all.
 * Creates clearly fictional "E2E…" records. Nothing is sent to anyone: Sprint 1 has no sending.
 */
test.beforeEach(() => requireCredentials());

async function signedIn(browser: Browser, user: string, target = "/") {
  const page = await (await browser.newContext()).newPage();
  await login(page, user, target);
  return page;
}

const actions = (page: Page) =>
  page.getByRole("group", { name: "Campaign actions" });

const isoDay = (offset: number) =>
  new Date(Date.now() + offset * 86_400_000).toISOString().slice(0, 10);

/** Confirms a step in its dialog (the trigger and the confirm button share the label). */
async function step(page: Page, label: string) {
  await actions(page).getByRole("button", { name: label }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: label, exact: true })
    .click();
}

test("a manager runs a campaign from draft to completed and an admin archives it", async ({
  browser,
}) => {
  test.setTimeout(240_000);
  const name = uniqueName("E2E campaign ");

  // 1. The form checks what it can before sending, and the API refuses what it must.
  const manager = await signedIn(browser, USERS.manager, "/marketing");
  await expect(
    manager.getByRole("heading", { name: "Marketing", level: 1 }),
  ).toBeVisible();
  await manager.getByRole("link", { name: "New campaign" }).first().click();
  await manager.getByRole("button", { name: "Create draft" }).click();
  await expect(
    manager.getByText("Give the campaign a name.").first(),
  ).toBeVisible();
  // Only e-mail can be chosen; the other channels are announced as coming soon.
  await expect(
    manager.getByRole("option", { name: "SMS (coming soon)" }),
  ).toBeDisabled();

  await manager.getByLabel("Name").fill(name);
  await manager.getByLabel("Start date").fill(isoDay(2));
  await manager.getByLabel("End date").fill(isoDay(-1));
  await manager.getByRole("button", { name: "Create draft" }).click();
  await expect(
    manager.getByText("The end date cannot be before the start date.").first(),
  ).toBeVisible();
  // What was typed is still there.
  await expect(manager.getByLabel("Name")).toHaveValue(name);

  await manager.getByLabel("End date").fill(isoDay(30));
  await manager
    .getByLabel(/Description/)
    .fill("Festive offer.\n<script>alert(1)</script>");
  await manager.getByRole("button", { name: "Create draft" }).click();
  await expect(manager.getByRole("status")).toContainText(
    "The campaign was created as a draft.",
  );
  const address = new URL(manager.url()).pathname;
  await expect(manager.getByRole("heading", { name, level: 1 })).toBeVisible();
  await expect(
    manager.getByText("Draft", { exact: true }).first(),
  ).toBeVisible();
  // The description is plain text: the tag is shown as typed, nothing runs.
  await expect(manager.getByText("<script>alert(1)</script>")).toBeVisible();
  // A manager schedules and starts, but is not offered Archive.
  await expect(
    actions(manager).getByRole("button", { name: "Schedule" }),
  ).toBeVisible();
  await expect(
    actions(manager).getByRole("button", { name: "Archive" }),
  ).toHaveCount(0);

  // 2. A sales agent cannot see the draft: not in the list, not by its address.
  const agent = await signedIn(browser, USERS.agent1, "/marketing/campaigns");
  await expect(agent.getByText("Showing active campaigns")).toBeVisible();
  await expect(agent.getByRole("link", { name })).toHaveCount(0);
  await agent.goto(address);
  await expect(
    agent.getByText(/not found|doesn't exist|could not be found/i).first(),
  ).toBeVisible();
  await expect(agent.getByRole("heading", { name, level: 1 })).toHaveCount(0);

  // 3. The manager schedules it - still hidden from agents - then starts it.
  await step(manager, "Schedule");
  await expect(manager.getByRole("status")).toContainText(
    "The campaign is scheduled.",
  );
  await expect(
    manager.getByText("Scheduled", { exact: true }).first(),
  ).toBeVisible();
  await agent.goto("/marketing/campaigns");
  await expect(agent.getByRole("link", { name })).toHaveCount(0);

  await step(manager, "Start now");
  await expect(manager.getByRole("status")).toContainText(
    "The campaign is active.",
  );

  // 4. Now the agent sees it - read-only: no create button, no actions, no edit.
  await agent.goto("/marketing/campaigns");
  await expect(agent.getByRole("link", { name })).toBeVisible();
  await expect(agent.getByRole("link", { name: "New campaign" })).toHaveCount(
    0,
  );
  await agent.getByRole("link", { name }).click();
  await expect(agent.getByRole("heading", { name, level: 1 })).toBeVisible();
  await expect(
    agent.getByRole("group", { name: "Campaign actions" }),
  ).toHaveCount(0);
  await agent.goto("/marketing/campaigns/new");
  await expect(agent.getByLabel("Name")).toHaveCount(0);
  await agent.goto(`${address}/edit`);
  await expect(agent.getByLabel("Name")).toHaveCount(0);

  // 5. Pausing hides it from agents again; resuming shows it.
  await step(manager, "Pause");
  await expect(manager.getByRole("status")).toContainText(
    "The campaign is paused.",
  );
  await agent.goto("/marketing/campaigns");
  await expect(agent.getByRole("link", { name })).toHaveCount(0);
  await step(manager, "Resume");
  await expect(manager.getByRole("status")).toContainText(
    "The campaign is active.",
  );

  // 6. Editing: the channel is locked while running; the name can change.
  await manager.getByRole("link", { name: "Edit" }).click();
  await expect(manager.getByLabel("Channel")).toBeDisabled();
  await manager.getByLabel("Name").fill(`${name} v2`);
  await manager.getByRole("button", { name: "Save changes" }).click();
  await expect(manager.getByRole("status")).toContainText(
    "Your changes were saved.",
  );
  await expect(
    manager.getByRole("heading", { name: `${name} v2`, level: 1 }),
  ).toBeVisible();

  // 7. Completed: no edit link any more, and only an administrator can archive it.
  await step(manager, "Mark completed");
  await expect(manager.getByRole("status")).toContainText(
    "The campaign is completed.",
  );
  await expect(manager.getByRole("link", { name: "Edit" })).toHaveCount(0);
  await expect(
    actions(manager).getByRole("button", { name: "Archive" }),
  ).toHaveCount(0);

  const admin = await signedIn(browser, USERS.admin, address);
  await step(admin, "Archive");
  await expect(admin.getByRole("status")).toContainText(
    "The campaign was archived.",
  );
  await admin.goto("/marketing/campaigns");
  await expect(admin.getByRole("link", { name: `${name} v2` })).toHaveCount(0);
  await admin.goto("/marketing/campaigns?status=archived");
  await expect(admin.getByRole("link", { name: `${name} v2` })).toBeVisible();
  await admin.getByRole("link", { name: `${name} v2` }).click();
  await expect(
    actions(admin).getByRole("button", { name: "Restore as draft" }),
  ).toBeVisible();
});

test("support staff have no Marketing entry and are refused the pages", async ({
  browser,
}) => {
  const support = await signedIn(browser, USERS.support, "/");
  await expect(
    support.getByRole("link", { name: "Marketing", exact: true }),
  ).toHaveCount(0);
  await support.goto("/marketing");
  await expect(
    support.getByRole("heading", { name: "Marketing", level: 1 }),
  ).toHaveCount(0);
  await support.goto("/marketing/campaigns/new");
  await expect(support.getByLabel("Name")).toHaveCount(0);
});

test("another organisation never sees these campaigns", async ({ browser }) => {
  test.setTimeout(150_000);
  const name = uniqueName("E2E isolated campaign ");
  const manager = await signedIn(
    browser,
    USERS.manager,
    "/marketing/campaigns/new",
  );
  await manager.getByLabel("Name").fill(name);
  await manager.getByRole("button", { name: "Create draft" }).click();
  await expect(manager.getByRole("status")).toContainText("created as a draft");
  const address = new URL(manager.url()).pathname;

  const other = await signedIn(
    browser,
    USERS.betaAdmin,
    "/marketing/campaigns",
  );
  await expect(other.getByRole("link", { name })).toHaveCount(0);
  await other.goto(address);
  await expect(other.getByRole("heading", { name, level: 1 })).toHaveCount(0);
});
