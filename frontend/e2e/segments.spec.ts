import { expect, test, type Browser, type Page } from "@playwright/test";

import { USERS, login, requireCredentials, uniqueName } from "./helpers";

/**
 * Audience segments (Marketing Sprint 2b), end to end.
 * A manager counts a "Dutch speakers" audience, adds four fictional contacts (agreed, not yet asked,
 * opted out, agreed but no address) and sees that only the one who agreed AND has an address is
 * reached; saves, edits and archives the segment. Sales agents, support staff and another
 * organisation get nothing. Creates clearly fictional "E2E…" records; nothing is sent.
 */
test.beforeEach(() => requireCredentials());

async function signedIn(browser: Browser, user: string, target = "/") {
  const page = await (await browser.newContext()).newPage();
  await login(page, user, target);
  return page;
}

/** Counts the audience of the form as it is filled in. */
async function count(page: Page) {
  // Wait for the server's answer to this click (a Server Action POST), not for any number.
  const answered = page.waitForResponse(
    (r) =>
      r.request().method() === "POST" &&
      r.request().headers()["next-action"] !== undefined,
  );
  await page.getByRole("button", { name: "Count who this reaches" }).click();
  await answered;
  const reachable = page.getByTestId("reachable");
  await expect(reachable).toBeVisible();
  const matching = await page
    .getByText(/contacts? match(es)? the conditions/)
    .textContent();
  return {
    reachable: Number(await reachable.textContent()),
    matching: Number(/(\d+)/.exec(matching ?? "")?.[1]),
  };
}

async function addContact(
  page: Page,
  lastName: string,
  consent: string,
  email: string | null,
) {
  await page.goto("/contacts/new");
  await page.getByLabel(/Last name/).fill(lastName);
  if (email) await page.getByLabel(/^E-mail/).fill(email);
  await page.getByLabel("Marketing e-mail consent").selectOption(consent);
  await page.getByLabel("Preferred language").selectOption({ label: "Dutch" });
  await page.getByRole("button", { name: "Create contact" }).click();
  await expect(page.getByText("The contact was created.")).toBeVisible();
}

test("a manager builds, counts, edits and archives an audience", async ({
  browser,
}) => {
  test.setTimeout(300_000);
  const name = uniqueName("E2E segment ");
  const tag = uniqueName("Dutch").toLowerCase();

  const manager = await signedIn(browser, USERS.manager, "/marketing");
  await manager.getByRole("link", { name: "Open segments" }).click();
  await expect(
    manager.getByRole("heading", { name: "Segments", level: 1 }),
  ).toBeVisible();
  await manager.getByRole("link", { name: "New segment" }).first().click();

  // 1. The form checks what it can before sending; the consent rule cannot be switched off.
  await expect(manager.getByText(/cannot be\s+switched off/)).toBeVisible();
  await manager.getByRole("button", { name: "Save segment" }).click();
  await expect(
    manager.getByText("Give the segment a name.").first(),
  ).toBeVisible();

  // 2. Count the Dutch-speaking audience before and after adding four contacts.
  await manager.getByLabel("Name").fill(name);
  await manager.getByRole("checkbox", { name: "Dutch" }).check();
  const before = await count(manager);
  // What was typed is still there after counting.
  await expect(manager.getByLabel("Name")).toHaveValue(name);
  await expect(manager.getByRole("checkbox", { name: "Dutch" })).toBeChecked();

  const helper = await signedIn(browser, USERS.manager, "/contacts/new");
  await addContact(
    helper,
    `Agreed${tag}`,
    "granted",
    `agreed.${tag}@example.test`,
  );
  await addContact(
    helper,
    `Unasked${tag}`,
    "unknown",
    `unasked.${tag}@example.test`,
  );
  await addContact(
    helper,
    `Optedout${tag}`,
    "withdrawn",
    `optedout.${tag}@example.test`,
  );
  await addContact(helper, `Noaddress${tag}`, "granted", null);

  const after = await count(manager);
  expect(after.matching).toBe(before.matching + 4);
  expect(after.reachable).toBe(before.reachable + 1); // only "agreed" AND has an address
  await expect(manager.getByText("Left out:")).toBeVisible();

  // 3. Save it and see it on its page and in the list.
  await manager.getByRole("button", { name: "Save segment" }).click();
  await expect(manager.getByRole("status")).toContainText(
    "The segment was saved.",
  );
  const address = new URL(manager.url()).pathname;
  await expect(manager.getByRole("heading", { name, level: 1 })).toBeVisible();
  await expect(manager.getByTestId("reachable")).toHaveText(
    String(after.reachable),
  );
  await manager.goto("/marketing/segments");
  await expect(manager.getByRole("link", { name })).toBeVisible();

  // 4. Edit: drop the language condition - the audience can only grow.
  await manager.goto(`${address}/edit`);
  await expect(manager.getByRole("checkbox", { name: "Dutch" })).toBeChecked();
  await manager.getByRole("checkbox", { name: "Dutch" }).uncheck();
  await manager.getByLabel("Name").fill(`${name} v2`);
  await manager.getByRole("button", { name: "Save changes" }).click();
  await expect(manager.getByRole("status")).toContainText(
    "Your changes were saved.",
  );
  await expect(
    manager.getByRole("heading", { name: `${name} v2`, level: 1 }),
  ).toBeVisible();
  await expect(manager.getByText("Prefers:")).toHaveCount(0);
  expect(
    Number(await manager.getByTestId("reachable").textContent()),
  ).toBeGreaterThanOrEqual(after.reachable);

  // 5. Agents and support staff are refused, by address too.
  const agent = await signedIn(browser, USERS.agent1, address);
  await expect(
    agent.getByText("You don't have access to this page"),
  ).toBeVisible();
  await expect(
    agent.getByRole("heading", { name: `${name} v2`, level: 1 }),
  ).toHaveCount(0);
  await agent.goto("/marketing/segments/new");
  await expect(agent.getByLabel("Name")).toHaveCount(0);
  const support = await signedIn(browser, USERS.support, "/marketing/segments");
  await expect(support.getByRole("link", { name: "New segment" })).toHaveCount(
    0,
  );

  // 6. Another organisation never finds it.
  const other = await signedIn(browser, USERS.betaAdmin, "/marketing/segments");
  await expect(other.getByRole("link", { name: `${name} v2` })).toHaveCount(0);
  await other.goto(address);
  await expect(
    other.getByRole("heading", { name: `${name} v2`, level: 1 }),
  ).toHaveCount(0);

  // 7. Archive it: it leaves the list, shows under Archived and can no longer be changed.
  await manager.goto(address);
  await manager
    .getByRole("group", { name: "Segment actions" })
    .getByRole("button", { name: "Archive" })
    .click();
  await manager
    .getByRole("dialog")
    .getByRole("button", { name: "Archive", exact: true })
    .click();
  await expect(manager.getByRole("status")).toContainText(
    "The segment was archived.",
  );
  await expect(
    manager.getByRole("group", { name: "Segment actions" }),
  ).toHaveCount(0);
  await manager.goto("/marketing/segments");
  await expect(manager.getByRole("link", { name: `${name} v2` })).toHaveCount(
    0,
  );
  await manager.goto("/marketing/segments?archived=1");
  await expect(manager.getByRole("link", { name: `${name} v2` })).toBeVisible();
  await manager.goto(`${address}/edit`);
  await expect(
    manager.getByText(/archived segment can no longer be changed/),
  ).toBeVisible();
});

test("editing a segment keeps its company conditions", async ({ browser }) => {
  test.setTimeout(180_000);
  const name = uniqueName("E2E company segment ");
  const manager = await signedIn(
    browser,
    USERS.manager,
    "/marketing/segments/new",
  );
  await manager.getByLabel("Name").fill(name);
  await manager.getByRole("checkbox", { name: "Enterprise" }).check();
  await manager.getByLabel("Company city").fill("Guntur");
  await manager.getByRole("button", { name: "Save segment" }).click();
  await expect(manager.getByRole("status")).toContainText(
    "The segment was saved.",
  );
  const address = new URL(manager.url()).pathname;

  // Rename only: both conditions must still be there afterwards.
  await manager.goto(`${address}/edit`);
  await expect(
    manager.getByRole("checkbox", { name: "Enterprise" }),
  ).toBeChecked();
  await expect(manager.getByLabel("Company city")).toHaveValue("guntur");
  await manager.getByLabel("Name").fill(`${name} v2`);
  await manager.getByRole("button", { name: "Save changes" }).click();
  await expect(manager.getByRole("status")).toContainText(
    "Your changes were saved.",
  );
  await expect(manager.getByText("Company city: guntur")).toBeVisible();
  await expect(manager.getByText("Customer segment: enterprise")).toBeVisible();
});
