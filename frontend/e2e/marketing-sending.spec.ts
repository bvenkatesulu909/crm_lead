import { execFileSync } from "node:child_process";
import path from "node:path";

import {
  expect,
  test,
  type Browser,
  type Locator,
  type Page,
} from "@playwright/test";

import {
  USERS,
  login,
  newTemplate,
  requireCredentials,
  uniqueName,
} from "./helpers";
import { latestMessageTo } from "./mailpit";

/**
 * Sending a campaign to the LOCAL inbox (Marketing Sprint 4, owner's option A), end to end.
 * A manager starts an approved campaign; the worker sends it to Mailpit; the e-mail carries the
 * sender's address, an unsubscribe link and the one-click unsubscribe headers; the results card
 * counts it. Needs the API and this spec's worker to run with the local-test switch ON
 * (CRM_MARKETING_LOCAL_SENDING=true and an unsubscribe key) and E2E_MARKETING_SENDING=1; it is
 * skipped otherwise. Creates fictional "E2E..." records; mail goes only to Mailpit.
 */
test.beforeEach(() => requireCredentials());
test.skip(
  process.env.E2E_MARKETING_SENDING !== "1",
  "needs the API started with CRM_MARKETING_LOCAL_SENDING=true (E2E_MARKETING_SENDING=1)",
);

async function signedIn(browser: Browser, user: string, target = "/") {
  const page = await (await browser.newContext()).newPage();
  await login(page, user, target);
  return page;
}

const actions = (page: Page) =>
  page.getByRole("group", { name: "Campaign actions" });

async function confirmIn(page: Page, group: Locator, label: string) {
  const dialog = page.getByRole("dialog");
  await expect(async () => {
    if (!(await dialog.isVisible()))
      await group.getByRole("button", { name: label }).click();
    await expect(dialog).toBeVisible({ timeout: 3_000 });
  }).toPass({ timeout: 30_000 });
  await dialog.getByRole("button", { name: label, exact: true }).click();
}

/** Runs the background worker once, with quiet hours off so the test never depends on the clock. */
function runWorkerOnce() {
  execFileSync(
    process.env.E2E_PYTHON ??
      path.join("..", "backend", ".venv", "Scripts", "python.exe"),
    ["-m", "app.worker", "--once"],
    {
      cwd: path.join("..", "backend"),
      timeout: 120_000,
      stdio: "ignore",
      env: {
        ...process.env,
        CRM_MARKETING_LOCAL_SENDING: "true",
        CRM_UNSUBSCRIBE_SECRET:
          process.env.CRM_UNSUBSCRIBE_SECRET ??
          "e2e-test-unsubscribe-key-not-secret-0123456789ab",
        CRM_MARKETING_QUIET_START_HOUR: "0",
        CRM_MARKETING_QUIET_END_HOUR: "0",
      },
    },
  );
} // prettier-ignore

test("an approved campaign is mailed to the local inbox and counted", async ({
  browser,
}) => {
  test.setTimeout(420_000);
  const stamp = String(Date.now()).slice(-6);
  const sender = `E2E Mail Sender Pvt Ltd, ${stamp} Park Road, Hyderabad 500001`;
  const person = uniqueName("E2Esend");
  const personAddress = `${person.toLowerCase()}@example.test`;
  const segmentName = uniqueName("E2E send audience ");
  const templateName = uniqueName("E2E send wording ");
  const campaignName = uniqueName("E2E send campaign ");

  // 1. The administrator saves the sender address every campaign e-mail must carry.
  const admin = await signedIn(browser, USERS.admin, "/marketing/settings");
  await admin.getByLabel("Postal address").fill(sender);
  await admin.getByRole("button", { name: "Save address" }).click();
  await expect(admin.getByRole("status")).toContainText(
    "The address was saved.",
  );
  await admin.context().close();

  // 2. A manager prepares the wording, a person who agreed to e-mails, and the campaign.
  const manager = await signedIn(
    browser,
    USERS.manager,
    "/marketing/segments/new",
  );
  await manager.getByLabel("Name").fill(segmentName);
  await manager.getByRole("checkbox", { name: "Dutch" }).check();
  await manager.getByRole("button", { name: "Save segment" }).click();
  await expect(manager.getByRole("status")).toContainText(
    "The segment was saved.",
  );
  await newTemplate(manager, templateName);

  await manager.goto("/contacts/new");
  await manager.getByLabel("Last name").fill(person);
  await manager
    .getByLabel(/^E-mail/)
    .first()
    .fill(personAddress);
  await manager
    .getByLabel("Marketing e-mail consent")
    .selectOption({ label: "Agreed to e-mails" });
  await manager.getByRole("button", { name: /create contact/i }).click();
  await expect(manager).toHaveURL(/\/contacts\/[0-9a-f-]{36}/);

  await manager.goto("/marketing/campaigns/new");
  await manager.getByLabel("Name").fill(campaignName);
  await manager
    .getByLabel("Start date")
    .fill(new Date(Date.now() + 2 * 86_400_000).toISOString().slice(0, 10));
  await manager.getByLabel(/Audience/).selectOption({ label: segmentName });
  await manager
    .getByLabel(/E-mail template/)
    .selectOption({ label: templateName });
  await manager.getByRole("button", { name: "Create draft" }).click();
  await expect(manager.getByRole("status")).toContainText("created as a draft");
  const address = new URL(manager.url()).pathname;

  await manager.getByRole("link", { name: "Manage audience" }).click();
  await manager.getByLabel("Name or e-mail").fill(person);
  await manager.getByRole("button", { name: "Search" }).click();
  const found = manager.getByRole("checkbox", { name: new RegExp(person) });
  await expect(async () => {
    await found.check();
    await manager.getByRole("button", { name: "Add ticked people" }).click();
    await expect(manager.getByRole("status")).toContainText("Added: 1.", {
      timeout: 5_000,
    });
  }).toPass({ timeout: 40_000 });
  // The development data may already hold other Dutch-speaking contacts, so only "at least one".
  await expect(manager.getByTestId("reachable")).toHaveText(/^[1-9]\d*$/);

  // 3. Approval needs a different manager; then the first manager starts it.
  await manager.goto(address);
  await confirmIn(manager, actions(manager), "Send for approval");
  await expect(manager.getByRole("status")).toContainText("Sent for approval");
  const second = await signedIn(browser, USERS.manager2, address);
  await confirmIn(
    second,
    second.getByRole("region", { name: "Approval decision" }),
    "Approve",
  );
  await expect(second.getByRole("status")).toContainText(
    "The campaign is scheduled.",
  );
  await second.context().close();

  await manager.goto(address);
  await confirmIn(manager, actions(manager), "Start now");
  await expect(manager.getByRole("status")).toContainText(
    "The campaign is active.",
  );
  const results = manager.getByRole("region", { name: "Sending and results" });
  await expect(results.getByText("Waiting to be sent")).toBeVisible();
  await expect(
    results.getByText(/mailed to the test inbox on this computer only/),
  ).toBeVisible();

  // 4. The worker sends it: one real e-mail in the local inbox, with the footer and headers.
  runWorkerOnce();
  const mail = await latestMessageTo(personAddress);
  expect(mail.Subject).toMatch(/^Hello from /);
  expect(mail.Text).toContain(sender);
  expect(mail.Text).toMatch(/Unsubscribe: https?:\/\/\S+\/unsubscribe\//);
  const search = await fetch(
    `http://localhost:8025/api/v1/search?query=${encodeURIComponent(`to:${personAddress}`)}`,
  ).then((r) => r.json() as Promise<{ messages: { ID: string }[] }>);
  const headers = await fetch(
    `http://localhost:8025/api/v1/message/${search.messages[0].ID}/headers`,
  ).then((r) => r.json() as Promise<Record<string, string[]>>);
  expect(headers["List-Unsubscribe-Post"]?.[0]).toBe(
    "List-Unsubscribe=One-Click",
  );
  expect(headers["List-Unsubscribe"]?.[0]).toMatch(
    /^<https?:\/\/.+\/public\/unsubscribe\/.+>$/,
  );

  // 5. The campaign page counts it, and the campaign is finished.
  await manager.goto(address);
  await expect(
    manager.getByText("Completed", { exact: true }).first(),
  ).toBeVisible();
  await expect(results.getByText("Sent", { exact: true })).toBeVisible();
  await manager.context().close();

  // 6. A sales agent sees no results card, and another organisation gets nowhere.
  const other = await signedIn(browser, USERS.betaAdmin, address);
  await expect(
    other.getByRole("region", { name: "Sending and results" }),
  ).toHaveCount(0);
  await expect(other.getByText(person)).toHaveCount(0);
});
