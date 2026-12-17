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

/**
 * Attaching an audience segment to a campaign (Marketing Sprint 2c), end to end.
 * A manager saves a segment, gives a campaign that audience and sees the numbers; the audience can
 * be changed or removed while the campaign is a draft, is locked while it runs (other details can
 * still change) and survives the segment being archived. Sales agents never see which segment a
 * campaign uses. Creates clearly fictional "E2E…" records; nothing is sent.
 */
test.beforeEach(() => requireCredentials());

async function signedIn(browser: Browser, user: string, target = "/") {
  const page = await (await browser.newContext()).newPage();
  await login(page, user, target);
  return page;
}

const actions = (page: Page) =>
  page.getByRole("group", { name: "Campaign actions" });

/**
 * Opens a step's confirmation dialog and confirms it. A click that lands before the page is
 * interactive is lost (the dialog never opens), so the click is repeated until the dialog shows.
 */
async function confirmStep(page: Page, group: Locator, label: string) {
  const dialog = page.getByRole("dialog");
  await expect(async () => {
    if (!(await dialog.isVisible()))
      await group.getByRole("button", { name: label }).click();
    await expect(dialog).toBeVisible({ timeout: 3_000 });
  }).toPass({ timeout: 30_000 });
  await dialog.getByRole("button", { name: label, exact: true }).click();
}

async function newSegment(page: Page, name: string) {
  await page.goto("/marketing/segments/new");
  await page.getByLabel("Name").fill(name);
  await page.getByRole("checkbox", { name: "Dutch" }).check();
  await page.getByRole("button", { name: "Save segment" }).click();
  await expect(page.getByRole("status")).toContainText(
    "The segment was saved.",
  );
  return new URL(page.url()).pathname;
}

async function newCampaign(
  page: Page,
  name: string,
  audience: string | null,
  template: string | null = null,
) {
  await page.goto("/marketing/campaigns/new");
  await page.getByLabel("Name").fill(name);
  // A start date is needed before a campaign can be sent for approval.
  await page
    .getByLabel("Start date")
    .fill(new Date(Date.now() + 2 * 86_400_000).toISOString().slice(0, 10));
  if (audience)
    await page.getByLabel(/Audience/).selectOption({ label: audience });
  // The words are copied when the campaign is sent for approval, so it needs a template then.
  if (template)
    await page.getByLabel(/E-mail template/).selectOption({ label: template });
  await page.getByRole("button", { name: "Create draft" }).click();
  await expect(page.getByRole("status")).toContainText("created as a draft");
  return new URL(page.url()).pathname;
}

test("a manager gives a campaign an audience, and it stays through the campaign's life", async ({
  browser,
}) => {
  test.setTimeout(300_000);
  const segmentName = uniqueName("E2E audience ");
  const running = uniqueName("E2E running ");
  const draft = uniqueName("E2E draft ");

  const manager = await signedIn(browser, USERS.manager, "/marketing/segments");
  const segmentAddress = await newSegment(manager, segmentName);

  // 1. A campaign created with the audience shows it, with the numbers.
  const templateName = uniqueName("E2E wording ");
  await newTemplate(manager, templateName);
  const runningAddress = await newCampaign(
    manager,
    running,
    segmentName,
    templateName,
  );
  await expect(manager.getByRole("link", { name: segmentName })).toBeVisible();
  await expect(
    manager.getByText("Who this campaign would reach"),
  ).toBeVisible();
  await expect(manager.getByTestId("reachable")).toBeVisible();

  // 2. The segment page leads to the campaigns that use it.
  await manager.goto(segmentAddress);
  await manager
    .getByRole("link", { name: "Campaigns using this segment" })
    .click();
  await expect(
    manager.getByText(/Showing the campaigns that use one segment/),
  ).toBeVisible();
  await expect(manager.getByRole("link", { name: running })).toBeVisible();
  await expect(manager.getByRole("cell", { name: segmentName })).toBeVisible();

  // 3. A draft's audience can be removed again.
  const draftAddress = await newCampaign(manager, draft, segmentName);
  // Without a template there are no words to approve, so sending it for approval is refused.
  await confirmStep(manager, actions(manager), "Send for approval");
  await expect(
    manager.getByText(/Choose an e-mail template before/).first(),
  ).toBeVisible();
  await manager.keyboard.press("Escape");
  await manager.goto(`${draftAddress}/edit`);
  await expect(manager.getByLabel(/Audience/)).toHaveValue(/.+/);
  await manager
    .getByLabel(/Audience/)
    .selectOption({ label: "No audience yet" });
  await manager.getByRole("button", { name: "Save changes" }).click();
  await expect(manager.getByRole("status")).toContainText(
    "Your changes were saved.",
  );
  await expect(manager.getByText(/No audience chosen yet/)).toBeVisible();
  await expect(
    manager.getByRole("link", { name: "Choose a segment" }),
  ).toBeVisible();

  // 4. Once the campaign runs the audience is locked; other details can still change.
  // It must be approved first: a different sales manager decides.
  await manager.goto(runningAddress);
  await confirmStep(manager, actions(manager), "Send for approval");
  await expect(manager.getByRole("status")).toContainText("Sent for approval");
  const second = await signedIn(browser, USERS.manager2, runningAddress);
  await confirmStep(
    second,
    second.getByRole("region", { name: "Approval decision" }),
    "Approve",
  );
  await expect(second.getByRole("status")).toContainText(
    "The campaign is scheduled.",
  );
  await manager.goto(runningAddress);
  await confirmStep(manager, actions(manager), "Start now");
  await expect(manager.getByRole("status")).toContainText(
    "The campaign is active.",
  );
  await manager.goto(`${runningAddress}/edit`);
  await expect(manager.getByLabel(/Audience/)).toBeDisabled();
  await manager.getByLabel("Name").fill(`${running} v2`);
  await manager.getByRole("button", { name: "Save changes" }).click();
  await expect(manager.getByRole("status")).toContainText(
    "Your changes were saved.",
  );
  await expect(manager.getByRole("link", { name: segmentName })).toBeVisible(); // not dropped

  // 5. Sales agents see the active campaign but never which segment it uses.
  const agent = await signedIn(browser, USERS.agent1, runningAddress);
  await expect(
    agent.getByRole("heading", { name: `${running} v2`, level: 1 }),
  ).toBeVisible();
  await expect(agent.getByText(segmentName)).toHaveCount(0);
  await expect(agent.getByText("Audience", { exact: true })).toHaveCount(0);
  await agent.goto("/marketing/campaigns");
  await expect(
    agent.getByRole("link", { name: `${running} v2` }),
  ).toBeVisible();
  await expect(
    agent.getByRole("columnheader", { name: "Audience" }),
  ).toHaveCount(0);
  await expect(agent.getByText(segmentName)).toHaveCount(0);

  // 6. Archiving the segment does not break the campaign, which says so.
  await manager.goto(segmentAddress);
  await confirmStep(
    manager,
    manager.getByRole("group", { name: "Segment actions" }),
    "Archive",
  );
  await expect(manager.getByRole("status")).toContainText(
    "The segment was archived.",
  );
  await manager.goto(runningAddress);
  await expect(manager.getByRole("link", { name: segmentName })).toBeVisible();
  await expect(manager.getByText("Archived", { exact: true })).toBeVisible();
  // The archived segment is no longer offered for new campaigns.
  await manager.goto("/marketing/campaigns/new");
  await expect(
    manager.getByLabel(/Audience/).getByRole("option", { name: segmentName }),
  ).toHaveCount(0);
});

test("another organisation never sees the audience of these campaigns", async ({
  browser,
}) => {
  test.setTimeout(150_000);
  const segmentName = uniqueName("E2E private audience ");
  const manager = await signedIn(browser, USERS.manager, "/marketing/segments");
  await newSegment(manager, segmentName);
  const address = await newCampaign(
    manager,
    uniqueName("E2E private "),
    segmentName,
  );

  const other = await signedIn(
    browser,
    USERS.betaAdmin,
    "/marketing/campaigns/new",
  );
  await expect(
    other.getByLabel(/Audience/).getByRole("option", { name: segmentName }),
  ).toHaveCount(0);
  await other.goto(address);
  await expect(other.getByText(segmentName)).toHaveCount(0);
});
