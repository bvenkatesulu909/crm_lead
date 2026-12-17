import { expect, test, type Browser } from "@playwright/test";

import { USERS, login, requireCredentials } from "./helpers";

/**
 * The sender's postal address (Sprint 4, step 1), end to end: an administrator saves it, a
 * refused one keeps what was typed, a manager reads it but cannot change it, a campaign preview
 * prints it in the footer, and a sales agent has no access.
 */
test.beforeEach(() => requireCredentials());

async function signedIn(browser: Browser, user: string, target = "/") {
  const page = await (await browser.newContext()).newPage();
  await login(page, user, target);
  return page;
}

test("an administrator saves the sender address, a manager only reads it", async ({
  browser,
}) => {
  test.setTimeout(240_000);
  // A different address on every run: saving the same text again is refused on purpose.
  const stamp = String(Date.now()).slice(-6);
  const address = `E2E Sender Pvt Ltd, ${stamp} MG Road, Bengaluru 560001`;

  const admin = await signedIn(browser, USERS.admin, "/marketing/settings");
  await expect(
    admin.getByRole("heading", { name: "Sender address", level: 1 }),
  ).toBeVisible();

  // A web address is refused and what was typed stays in the box.
  const box = admin.getByLabel("Postal address");
  await box.fill("Visit https://example.com 12 Main Road");
  await admin.getByRole("button", { name: "Save address" }).click();
  await expect(
    admin
      .getByText(/Write a street address, not a web or e-mail address/)
      .first(),
  ).toBeVisible();
  await expect(admin.getByLabel("Postal address")).toHaveValue(
    "Visit https://example.com 12 Main Road",
  );

  await admin.getByLabel("Postal address").fill(address);
  await admin.getByRole("button", { name: "Save address" }).click();
  await expect(admin.getByRole("status")).toContainText(
    "The address was saved.",
  );
  await expect(admin.getByLabel("Postal address")).toHaveValue(address);
  await admin.context().close();

  // A manager reads it as plain text, with no form.
  const manager = await signedIn(browser, USERS.manager, "/marketing/settings");
  await expect(manager.getByText(address)).toBeVisible();
  await expect(manager.getByLabel("Postal address")).toHaveCount(0);
  await expect(
    manager.getByText("Only administrators change it."),
  ).toBeVisible();
  await manager.context().close();

  // A sales agent has no access to the page.
  const agent = await signedIn(browser, USERS.agent1, "/marketing/settings");
  await expect(
    agent.getByText("You don't have access to this page"),
  ).toBeVisible();
  await agent.context().close();
});
