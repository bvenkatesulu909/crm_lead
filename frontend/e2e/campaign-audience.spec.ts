import { expect, test, type Browser, type Page } from "@playwright/test";

import { USERS, login, requireCredentials, uniqueName } from "./helpers";

/**
 * Campaign template and audience screens (MKT-401), end to end: a manager makes a template and a
 * contact, attaches the template to a campaign, reads the preview, adds and removes the contact.
 * Sales agents and another organisation get nowhere. Clearly fictional "E2E…" records; nothing
 * is sent.
 */
test.beforeEach(() => requireCredentials());

async function signedIn(browser: Browser, user: string, target = "/") {
  const page = await (await browser.newContext()).newPage();
  await login(page, user, target);
  return page;
}

async function newContact(page: Page, lastName: string) {
  await page.goto("/contacts/new");
  await page.getByLabel("Last name").fill(lastName);
  await page
    .getByLabel(/^E-mail/)
    .first()
    .fill(`${lastName.toLowerCase().replace(/\W/g, "")}@example.test`);
  await page.getByRole("button", { name: /create contact/i }).click();
  await expect(page).toHaveURL(/\/contacts\/[0-9a-f-]{36}/);
}

test("a manager chooses a template and builds the audience by hand", async ({
  browser,
}) => {
  test.setTimeout(300_000);
  const templateName = uniqueName("E2E wording ");
  const person = uniqueName("E2Eperson");
  const campaignName = uniqueName("E2E audience campaign ");

  const manager = await signedIn(
    browser,
    USERS.manager,
    "/communications/templates/new",
  );
  await manager.getByLabel("Name").fill(templateName);
  await manager.getByLabel("Subject").fill("Hello from {{organisation.name}}");
  await manager
    .getByLabel("Text")
    .fill("Dear {{recipient.first_name}}, this is a test.");
  await manager.getByRole("button", { name: /save|create/i }).click();
  await expect(manager.getByRole("status")).toContainText(
    "The template was created.",
  );

  // The template page shows the saved version with sample values.
  await manager.getByRole("link", { name: templateName }).click();
  await expect(manager.getByRole("heading", { name: "Preview" })).toBeVisible();
  await expect(manager.getByText(/^Subject: Hello from /)).toBeVisible();

  await newContact(manager, person);

  await manager.goto("/marketing/campaigns/new");
  await manager.getByLabel("Name").fill(campaignName);
  await manager
    .getByLabel(/E-mail template/)
    .selectOption({ label: templateName });
  await manager.getByRole("button", { name: "Create draft" }).click();
  await expect(manager.getByRole("status")).toContainText("created as a draft");
  const address = new URL(manager.url()).pathname;
  await expect(
    manager.getByRole("heading", { name: "E-mail message" }),
  ).toBeVisible();
  await expect(manager.getByText(/^Subject: Hello from /)).toBeVisible();

  await manager.getByRole("link", { name: "Manage audience" }).click();
  await expect(manager.getByText("No members yet")).toBeVisible();
  await manager.getByLabel("Name or e-mail").fill(person);
  await manager.getByRole("button", { name: "Search" }).click();
  const found = manager.getByRole("checkbox", { name: new RegExp(person) });
  await expect(found).not.toBeChecked();
  await expect(manager.getByText("No consent recorded")).toBeVisible();
  // A click that lands before the page is interactive is lost, so tick and add until it shows.
  await expect(async () => {
    await found.check();
    await manager.getByRole("button", { name: "Add ticked people" }).click();
    await expect(manager.getByRole("status")).toContainText("Added: 1.", {
      timeout: 5_000,
    });
  }).toPass({ timeout: 40_000 });
  // Nobody agreed to e-mail, so nobody can be written to.
  await expect(manager.getByTestId("reachable")).toHaveText("0");
  await expect(manager.getByText("No consent recorded: 1")).toBeVisible();

  const dialog = manager.getByRole("dialog");
  await expect(async () => {
    if (!(await dialog.isVisible()))
      await manager.getByRole("button", { name: "Remove" }).click();
    await expect(dialog).toBeVisible({ timeout: 3_000 });
  }).toPass({ timeout: 30_000 });
  await dialog.getByRole("button", { name: "Remove", exact: true }).click();
  await expect(manager.getByRole("status")).toContainText(
    "Removed from the campaign.",
  );
  await expect(manager.getByText(/Contact · Removed/)).toBeVisible();

  // A sales agent and another organisation get nothing.
  // One signed-in window at a time, to keep the browser's memory use down.
  await manager.context().close();
  const agent = await signedIn(browser, USERS.agent1, `${address}/audience`);
  await expect(
    agent.getByText("You don't have access to this page"),
  ).toBeVisible();
  await expect(agent.getByText(person)).toHaveCount(0);
  await agent.context().close();
  const other = await signedIn(browser, USERS.betaAdmin, `${address}/audience`);
  await expect(other.getByText(person)).toHaveCount(0);
  await expect(
    other.getByRole("heading", { name: "Campaign audience" }),
  ).toHaveCount(0);
});
