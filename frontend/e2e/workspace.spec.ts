import { test, expect } from "@playwright/test";
import { signIn } from "./desk-fixture";
for (const width of [390, 768, 1440]) {
  test("Owner schedule " + width, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 });
    await signIn(page, "OWNER");
    await expect(page.getByText("Dr Mira Sen")).toBeVisible();
    await expect(page.getByText("Appointments · 7 of 10 left")).toBeVisible();
    await expect(page.getByText("Tokens · 0 of 18 left")).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(width);
    await page.screenshot({ path: info.outputPath("desk.png") });
    await page.getByText("Weekly hours").click();
    await expect(
      page.getByLabel("Repeat through", { exact: false }),
    ).toBeVisible();
    await page.getByRole("button", { name: "Doctors", exact: true }).click();
    await expect(page.getByText("Connect a verified doctor")).toBeVisible();
    await page.route("**/team", (r) =>
      r.fulfill({ json: { members: [], invitations: [] } }),
    );
    await page.getByRole("button", { name: "Team" }).click();
    await page.getByText("Invite staff").click();
    await expect(page.getByLabel("Recipient account ID")).toBeVisible();
  });
}
test("Reception search, registration and privacy lock", async ({ page }) => {
  await signIn(page, "RECEPTION");
  await expect(page.getByText("Dr Mira Sen")).toBeVisible();
  await expect(page.getByText("Add session")).toHaveCount(0);
  await page.route("**/patients/search", (r) =>
    r.fulfill({
      json: {
        candidates: [
          {
            patientId: "pt",
            displayName: "Synthetic Relative",
            localRef: "PT-0001",
            phoneMasked: "••••1234",
          },
        ],
      },
    }),
  );
  await page.getByText("Patients").click();
  await page.getByLabel("Name, phone or patient ID").fill("Relative");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByText("Synthetic Relative")).toBeVisible();
  await page.route("**/patients/visits", r => {
    expect(r.request().postDataJSON()).toEqual({patientId:"pt"});
    return r.fulfill({json:{visits:[{id:"v",day:"2030-10-10",doctor:"Dr Test",token:1,status:"CANCELLED"}]}});
  });
  await page.getByRole("button",{name:/View visits/}).click();
  await expect(page.getByRole("region",{name:"Recent visits"})).toContainText("Cancelled");
  const recent=page.getByRole("region",{name:"Recent visits"});
  expect((await recent.boundingBox())!.height).toBeLessThan(240);
  await page.getByText("Register patient").click();
  await page.route("**/patients", (r) => {
    expect(r.request().headers()["idempotency-key"]).toBeTruthy();
    return r.fulfill({ status: 201, json: { localRef: "PT-0022" } });
  });
  await page.getByLabel("Full name").fill("Local Test");
  await page.getByLabel("Phone", { exact: true }).fill("9876543210");
  await page.getByText("Save patient").click();
  await expect(page.getByText(/PT-0022/)).toBeVisible();
  await page.route("**/auth/logout", (r) =>
    r.fulfill({ json: { loggedOut: true } }),
  );
  await page.getByRole("button", { name: "Lock desk" }).click();
  await expect(page.getByText("Desk locked")).toBeVisible();
  await expect(page.getByText(/PT-0022/)).toHaveCount(0);
});
test("Doctor view", async ({ page }) => {
  await signIn(page, "DOCTOR");
  await expect(page.getByText("Dr Mira Sen")).toBeVisible();
  await expect(page.getByText("Patients", { exact: true })).toHaveCount(0);
  await expect(page.getByText("Team", { exact: true })).toHaveCount(0);
});
test("Platform tools", async ({ page }) => {
  await page.route("**/platform/overview?*", (route) =>
    route.fulfill({
      json: {
        organizations: 0,
        branches: 0,
        pending: 0,
        verified: 0,
        paused: 0,
        items: [],
        capabilities: ["audit.read", "clinics.manage", "sessions.revoke"],
        more: false,
        activity: [],
      },
    }),
  );
  await signIn(page, "OPERATOR");
  await page.getByRole("navigation").getByText("New clinic").click();
  await expect(page.getByLabel("Owner name")).toBeVisible();
  await page.getByText("Verification").click();
  await expect(page.getByLabel("Practitioner ID")).toBeVisible();
});

test("W08 failed lock stays private across reload and retries logout", async ({
  page,
}) => {
  await signIn(page, "RECEPTION");
  await expect(page.getByText("Dr Mira Sen")).toBeVisible();
  let attempts = 0;
  await page.route("**/auth/logout", (r) =>
    r.fulfill({ status: ++attempts === 1 ? 503 : 204 }),
  );
  await page.getByRole("button", { name: "Lock desk" }).click();
  await expect(page.getByText(/Sign-out could not be confirmed/)).toBeVisible();
  await page.reload();
  await expect(page.getByText("Desk locked")).toBeVisible();
  await expect.poll(() => attempts).toBe(2);
  await expect(page.getByText("Dr Mira Sen")).toHaveCount(0);
});

for (const known of [true, false]) {
  test(
    "T07a lost registration response, known outcome " + known,
    async ({ page }) => {
      await signIn(page, "RECEPTION");
      await page.getByText("Patients").click();
      await page.getByText("Register patient").click();
      let key = "",
        sends = 0,
        checks = 0;
      await page.route("**/patients", async (route) => {
        const requestKey = route.request().headers()["idempotency-key"];
        if (++sends === 1) {
          key = requestKey;
          return route.abort("failed");
        }
        expect(requestKey).toBe(key);
        return route.fulfill({
          status: 201,
          json: { patientId: "synthetic", localRef: "PT-0023" },
        });
      });
      await page.route("**/operations/lookup", (route) => {
        checks++;
        expect(route.request().postDataJSON()).toEqual({
          operation: "patient.create",
          key,
        });
        expect(route.request().headers()["x-csrf-token"]).toBe("scope");
        return known
          ? route.fulfill({ json: { statusCode: 201, patientId: "synthetic" } })
          : route.fulfill({
              status: 404,
              json: { error: { code: "NOT_FOUND" } },
            });
      });
      await page.getByLabel("Full name").fill("Test Person");
      await page.getByLabel("Phone", { exact: true }).fill("9876543210");
      await page.getByText("Save patient").click();
      await expect(
        page.getByText(known ? /PT-0023/ : /Registration unconfirmed/),
      ).toBeVisible();
      expect(checks).toBe(1);
      expect(sends).toBe(known ? 2 : 1);
      if (!known) {
        await page.getByLabel("Full name").fill("Changed");
        await page.getByText("Check and retry registration").click();
        await expect(
          page.getByText(/previous registration is unconfirmed/),
        ).toBeVisible();
        expect(sends).toBe(1);
        await page.getByLabel("Full name").fill("Test Person");
        await page.getByText("Check and retry registration").click();
        await expect(page.getByText(/PT-0023/)).toBeVisible();
        expect(checks).toBe(2);
        expect(sends).toBe(2);
      }
    },
  );
}

for (const width of [390, 1440]) {
  test("PA06 platform overview " + width, async ({ page }, info) => {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 960 });
    let changes = 0;
    await page.route("**/platform/overview?*", (route) => {
      const url = new URL(route.request().url()),
        view = url.searchParams.get("view");
      const items = [
        "Cedar Family Clinic",
        "Harbor Pharmacy Clinic",
        "Hillview Clinic",
        "Lakeside Health Centre",
        "Lotus Medical Hall",
        "Maple Care Pharmacy",
        "Meadow Pharmacy",
        "Orchid Polyclinic",
        "Riverbend Medical Store",
        "Sunrise Care Clinic",
      ].map((name, index) => ({
        name,
        id: "clinic-" + index,
        status: changes && index === 0 ? "Paused" : "Active",
        version: 1 + changes,
        detail:
          index === 1
            ? "Harbor East Clinic, Harbor West Clinic"
            : name + " - Market Road, " + name + " - Station Road",
      }));
      return route.fulfill({
        json: {
          organizations: 10,
          branches: 20,
          pending: 0,
          verified: 50,
          paused: changes,
          items:
            view === "security"
              ? []
              : items.filter((x) =>
                  x.name.includes(url.searchParams.get("q") || ""),
                ),
          capabilities: ["audit.read", "clinics.manage", "sessions.revoke"],
          more: false,
          activity: [
            {
              time: "2026-12-26T07:00:00Z",
              actor: "operator",
              action: "platform.pause",
              outcome: "ALLOWED",
            },
          ],
        },
      });
    });
    await page.route("**/platform/controls/*", (route) => {
      expect(route.request().headers()["x-csrf-token"]).toBe("scope");
      expect(route.request().headers()["idempotency-key"]).toBeTruthy();
      expect(route.request().postDataJSON()).toEqual({
        action: "pause",
        expectedVersion: 1,
      });
      changes++;
      return route.fulfill({ json: { version: 2, affected: 1 } });
    });
    await signIn(page, "OPERATOR");
    await expect(
      page.getByText("Cedar Family Clinic", { exact: true }),
    ).toBeVisible();
    await expect(page.getByText("Superadmin")).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
    await page.screenshot({
      path: info.outputPath("dashboard.png"),
      fullPage: true,
    });
    await page.getByRole("searchbox").fill("Cedar");
    await page.getByRole("searchbox").press("Enter");
    await expect(
      page.getByText("Harbor Pharmacy Clinic", { exact: true }),
    ).toHaveCount(0);
    const pause = page.getByRole("button", {
      name: "Pause Cedar Family Clinic",
    });
    await pause.click();
    await page.getByRole("button", { name: "Cancel" }).click();
    expect(changes).toBe(0);
    await pause.click();
    await page.getByRole("button", { name: "Confirm pause" }).click();
    await expect(
      page.getByRole("button", { name: "Restore Cedar Family Clinic" }),
    ).toBeVisible();
    expect(changes).toBe(1);
    await page.getByRole("navigation").getByText("Security").click();
    await expect(page.getByText("platform.pause")).toBeVisible();
  });
}

test("R1 trusted activity only, throttled and denied on expiry", async ({page})=>{
  await signIn(page,"RECEPTION");
  let count = 0;
  await page.route("**/context/activity",r=>{
    expect(r.request().headers()["x-csrf-token"]).toBe("scope");
    return r.fulfill({status: ++count === 1 ? 204 : 401});
  });
  await expect(page.getByText("Dr Mira Sen")).toBeVisible();
  await page.clock.install();
  await page.evaluate(()=>window.dispatchEvent(new Event("pointerdown")));
  await page.clock.fastForward(31000);
  expect(count).toBe(0);
  await page.keyboard.press("Tab");
  await expect.poll(()=>count).toBe(1);
  await page.keyboard.press("Tab");
  await page.clock.fastForward(61000);
  expect(count).toBe(1);
  await page.keyboard.press("Tab");
  await expect(page.getByText("Desk locked")).toBeVisible();
  await expect(page.getByText("Front desk")).toHaveCount(0);
});
