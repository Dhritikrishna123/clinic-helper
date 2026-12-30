import { expect, test } from "@playwright/test";

test("W02 new account submits a clinic for review without self-granting", async ({
  page,
}, info) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const requests: Record<string, string>[] = [];
  await page.route("**/api/v1/context/activity", r => r.fulfill({status:204}));
  await page.route("**/api/v1/context", (r) =>
    r.fulfill({
      json: {
        accountId: "synthetic-account",
        realm: "clinic",
        scopeVersion: 1,
        csrfToken: "proof",
        availableBranches: [],
      },
    }),
  );
  await page.route("**/api/v1/account", (r) =>
    r.fulfill({ json: { applications: requests, sessions: [] } }),
  );
  await page.route("**/account/requests", (r) => {
    expect(r.request().headers()["x-csrf-token"]).toBe("proof");
    expect(r.request().headers()["idempotency-key"]).toBeTruthy();
    requests.push({
      ...r.request().postDataJSON(),
      id: "one",
      status: "PENDING",
    });
    return r.fulfill({ json: { status: "OK" } });
  });
  await page.goto("/en");
  await expect(page.getByText("Set up your workspace")).toBeVisible();
  await page.getByText("Register a clinic or medical shop").click();
  await page.getByLabel("Clinic or shop name").fill("Lakeview Clinic");
  await page.getByLabel("First branch name").fill("Main branch");
  await page.getByLabel("Owner name").fill("Demo owner");
  await expect(
    page.getByRole("button", { name: "Send for review" }),
  ).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  );
  await page.screenshot({ path: info.outputPath("join.png"), fullPage: true });
  await page.getByRole("button", { name: "Send for review" }).click();
  await expect(page.getByText(/CLINIC · PENDING/i)).toBeVisible();
  await expect(page.getByLabel("Active branch")).toHaveCount(0);
});
test("W05 show only live grants with the last authorized branch first", async ({
  page,
}, info) => {
  const branches = [
    {
      orgId: "a",
      branchId: "1",
      displayName: "Lakeview Clinic",
      role: "OWNER",
    },
    {
      orgId: "b",
      branchId: "2",
      displayName: "Harbor Pharmacy",
      role: "DOCTOR",
    },
  ];
  await page.route("**/api/v1/context/activity", r => r.fulfill({status:204}));
  await page.route("**/api/v1/context", (r) =>
    r.fulfill({
      json: {
        accountId: "staff",
        realm: "clinic",
        scopeVersion: 1,
        csrfToken: "proof",
        recentBranchId: "2",
        availableBranches: branches,
      },
    }),
  );
  await page.route("**/api/v1/account", (r) =>
    r.fulfill({ json: { applications: [], sessions: [] } }),
  );
  await page.goto("/en");
  await expect(page.locator(".branches button").first()).toContainText(
    "Harbor Pharmacy",
  );
  await expect(page.locator(".branches button")).toHaveCount(2);
  await expect(page.getByText(/Last used/)).toBeVisible();
  await page.screenshot({
    path: info.outputPath("selector.png"),
    fullPage: true,
  });
});
test("W01 staff and admin entry are distinct", async ({ page }) => {
  await page.route("**/api/v1/context/activity", r => r.fulfill({status:204}));
  await page.route("**/api/v1/context", (r) =>
    r.fulfill({ status: 401, json: {} }),
  );
  await page.goto("/en");
  await expect(
    page.getByRole("heading", { name: "Welcome back" }),
  ).toBeVisible();
  await expect(page.getByText("Platform sign in")).toHaveCount(0);
  await page.goto("/en/admin");
  await expect(
    page.getByRole("heading", { name: "Platform access" }),
  ).toBeVisible();
  await expect(page.getByText("Create a clinic or staff account")).toHaveCount(
    0,
  );
});
