import { test, expect } from "@playwright/test";

for (const [width, height] of [
  [390, 844],
  [768, 1024],
  [1440, 900],
]) {
  test("R06 sign-in at " + width, async ({ page }, info) => {
    await page.setViewportSize({ width, height });
    await page.route("**/api/v1/context/activity", r => r.fulfill({status:204}));
  await page.route("**/api/v1/context", (route) =>
      route.fulfill({ status: 401, json: {} }),
    );
    await page.goto("/en");
    const login = page.getByRole("button", {
      name: /Sign in with passkey|Sign in to Clinic Desk/,
    });
    await expect(login).toBeVisible();
    await page.keyboard.press("Tab");
    await expect(login).toBeFocused();
    await page.evaluate(() => document.fonts.ready);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(width);
    await page.screenshot({ path: info.outputPath("login.png") });
    await page.emulateMedia({ colorScheme: "dark" });
    await page.screenshot({ path: info.outputPath("dark.png") });
  });
}

test("R05 selectable branches and logout", async ({ page }) => {
  const branch = {
    orgId: "east",
    branchId: "one",
    displayName: "East Clinic",
    role: "RECEPTION",
  };
  const context = {
    availableBranches: [branch],
    scopeVersion: 1,
    csrfToken: "synthetic",
  };
  await page.route("**/api/v1/context/activity", r => r.fulfill({status:204}));
  await page.route("**/api/v1/context", (r) => r.fulfill({ json: context }));
  await page.route("**/api/v1/context/select", (r) => {
    expect(r.request().headers()["x-csrf-token"]).toBe("synthetic");
    return r.fulfill({
      json: {
        ...context,
        scopeVersion: 2,
        activeBranchId: "one",
        csrfToken: "rotated",
      },
    });
  });
  await page.route("**/api/v1/auth/logout", (r) => {
    expect(r.request().headers()["x-csrf-token"]).toBe("rotated");
    return r.fulfill({ json: { loggedOut: true } });
  });
  await page.route("**/engagements", (r) => r.fulfill({ json: [] }));
  await page.route("**/desk?day=*", (r) =>
    r.fulfill({ json: { sessions: [] } }),
  );
  await page.goto("/en");
  await expect(page.getByRole("heading", { name: "Front desk" })).toBeVisible();
  await expect(page.getByLabel("Active branch")).toHaveValue("one");
  await page.getByText("Sign out").click();
  await expect(page.getByText("Welcome back")).toBeVisible();
  await expect(page.getByText("East Clinic")).toHaveCount(0);
});
