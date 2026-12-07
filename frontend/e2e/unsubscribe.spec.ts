import { execFileSync } from "node:child_process";

import { expect, test, type Browser } from "@playwright/test";

import { USERS, login, requireCredentials, uniqueName } from "./helpers";

/**
 * Marketing MK1b (ADR 0043), end to end: a person opens the unsubscribe link from an e-mail
 * (no sign-in, English / Hindi / Telugu), opening it changes nothing, pressing the button
 * unsubscribes them; an administrator finds the address on the suppression list (which shows no
 * address), lifts it with a reason and sees it in the history; managers and agents have no way in.
 *
 * Needs the API to run with CRM_UNSUBSCRIBE_SECRET, and the same secret plus the migration
 * database address in this test's environment (the link is signed with the secret):
 *   E2E_UNSUBSCRIBE_SECRET=<the same 32+ characters>
 * Creates a clearly fictional "E2e Unsub…" lead. Nothing is sent to anyone.
 */
test.beforeEach(() => {
  requireCredentials();
  test.skip(
    !process.env.E2E_UNSUBSCRIBE_SECRET ||
      !process.env.CRM_MIGRATION_DATABASE_URL,
    "E2E_UNSUBSCRIBE_SECRET and CRM_MIGRATION_DATABASE_URL are not set",
  );
});

/** Signs a link the way the sending step will, with the backend's own code. */
function mintToken(leadId: string): string {
  const code = [
    "import os, sys, uuid",
    "from sqlalchemy import create_engine, text",
    "from app.modules.communications import unsubscribe_rules as r",
    "engine = create_engine(os.environ['CRM_MIGRATION_DATABASE_URL'])",
    "with engine.connect() as c:",
    "    tenant = c.execute(text(\"select id from tenants where slug = 'alpha-demo'\")).scalar_one()",
    "print(r.make_token(os.environ['E2E_UNSUBSCRIBE_SECRET'], tenant_id=tenant, lead_id=uuid.UUID(sys.argv[1])))",
  ].join("\n");
  return execFileSync(
    "..\\backend\\.venv\\Scripts\\python.exe",
    ["-c", code, leadId],
    {
      cwd: "../backend",
      env: {
        ...process.env,
        CRM_UNSUBSCRIBE_SECRET: process.env.E2E_UNSUBSCRIBE_SECRET,
      },
    },
  )
    .toString()
    .trim();
}

async function signedIn(browser: Browser, user: string, target = "/") {
  const page = await (await browser.newContext()).newPage();
  await login(page, user, target);
  return page;
}

test("a person unsubscribes from the link and an administrator lifts it again", async ({
  browser,
}) => {
  test.setTimeout(240_000);
  const lastName = uniqueName("E2e Unsub");
  const note = `E2E: resume ${lastName}`; // history keeps every earlier run's entries
  const address = `${lastName.toLowerCase().replace(/[^a-z0-9]/g, "")}@example.test`;

  // 1. A fictional lead with an address (made by a sales agent).
  const agent = await signedIn(browser, USERS.agent1, "/leads/new");
  await agent.getByLabel(/Last name/).fill(lastName);
  await agent.getByLabel(/^E-mail/).fill(address);
  await agent.getByRole("button", { name: "Create lead" }).click();
  await agent
    .getByRole("link", { name: new RegExp(lastName) })
    .first()
    .click();
  await expect(agent).toHaveURL(/\/leads\/[0-9a-f-]{36}$/);
  const leadId = agent.url().split("/").pop() as string;
  const token = mintToken(leadId);

  // 2. The link, opened by someone who is not signed in. Opening it only checks it.
  const visitor = await (await browser.newContext()).newPage();
  await visitor.goto(`/unsubscribe/${token}?lang=en`);
  await expect(
    visitor.getByRole("heading", { name: "Unsubscribe from marketing e-mail" }),
  ).toBeVisible();
  await visitor.reload(); // a mail scanner opening it again changes nothing either
  await agent.reload();
  await expect(agent.getByRole("main")).not.toContainText(
    "Opted out of e-mails",
  );

  // 3. The page speaks Hindi and Telugu; a damaged link is refused in plain words.
  await visitor.getByRole("link", { name: "हिन्दी" }).click();
  await expect(
    visitor.getByRole("button", { name: "हाँ, मेरी सदस्यता समाप्त करें" }),
  ).toBeVisible();
  await visitor.getByRole("link", { name: "తెలుగు" }).click();
  await expect(
    visitor.getByRole("button", { name: "అవును, నా చందాను రద్దు చేయండి" }),
  ).toBeVisible();
  await visitor.goto(`/unsubscribe/${token.slice(0, -3)}abc?lang=en`);
  await expect(
    visitor.getByRole("heading", { name: "This link is not valid" }),
  ).toBeVisible();
  await expect(visitor.getByRole("main").getByRole("button")).toHaveCount(0);

  // 4. Pressing the button unsubscribes the person; pressing it again is harmless.
  await visitor.goto(`/unsubscribe/${token}?lang=en`);
  await visitor.getByRole("button", { name: "Yes, unsubscribe me" }).click();
  await expect(
    visitor.getByRole("heading", { name: "You are unsubscribed" }),
  ).toBeVisible();
  await visitor.goto(`/unsubscribe/${token}?lang=en`);
  await visitor.getByRole("button", { name: "Yes, unsubscribe me" }).click();
  await expect(
    visitor.getByRole("heading", { name: "You are unsubscribed" }),
  ).toBeVisible();
  await agent.reload();
  await expect(agent.getByRole("main")).toContainText("Opted out of e-mails");

  // 5. Managers and agents have no way into the list; the dashboard shows no card for them.
  const manager = await signedIn(
    browser,
    USERS.manager,
    "/marketing/suppressions",
  );
  await expect(
    manager.getByText("You don't have access to this page"),
  ).toBeVisible();
  await manager.goto("/marketing");
  await expect(
    manager.getByRole("link", { name: "Open the list" }),
  ).toHaveCount(0);

  // 6. The administrator finds the address (typed; the list itself shows none), and lifts it.
  const admin = await signedIn(browser, USERS.admin, "/marketing");
  await admin.getByRole("link", { name: "Open the list" }).click();
  await expect(
    admin.getByRole("heading", { name: "E-mail suppression list", level: 1 }),
  ).toBeVisible();
  await expect(admin.getByRole("main")).not.toContainText(address);
  await admin.getByLabel("E-mail address").fill("nobody.at.all@example.test");
  await admin.getByRole("button", { name: "Check" }).click();
  await expect(
    admin.getByText("This address is not on the list."),
  ).toBeVisible();
  await admin.getByLabel("E-mail address").fill(`  ${address.toUpperCase()} `);
  await admin.getByRole("button", { name: "Check" }).click();
  await expect(admin.getByText(/On the list: Unsubscribed/)).toBeVisible();
  await expect(admin.getByRole("main")).not.toContainText(
    address.toUpperCase(),
  );

  await admin.getByRole("button", { name: "Lift" }).first().click();
  const dialog = admin.getByRole("dialog");
  await dialog.getByRole("button", { name: "Lift suppression" }).click();
  await expect(dialog.getByText("Say why in a few words.")).toBeVisible();
  await dialog.getByLabel("Why?").fill(note);
  await dialog.getByRole("button", { name: "Lift suppression" }).click();
  await expect(admin.getByText("The suppression was lifted.")).toBeVisible();

  // 7. The address is no longer on the list; the entry stays in the history with the reason.
  await admin.getByLabel("E-mail address").fill(address);
  await admin.getByRole("button", { name: "Check" }).click();
  await expect(
    admin.getByText("This address is not on the list."),
  ).toBeVisible();
  await admin.getByRole("link", { name: "Lifted (history)" }).click();
  await expect(admin.getByText(note)).toBeVisible();
  // Lifting does not give the person's consent back.
  await agent.reload();
  await expect(agent.getByRole("main")).toContainText("Opted out of e-mails");
});
