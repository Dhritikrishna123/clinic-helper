import { execFileSync } from "node:child_process";
import { createHash, createHmac, randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";

function readDemoPassword(): string {
  if (process.env.DEMO_USER_PASSWORD) return process.env.DEMO_USER_PASSWORD;
  const envPath = resolve(process.cwd(), "..", "infra", ".env.local");
  const lines = readFileSync(envPath, "utf8").split(/\r?\n/);
  for (const line of lines) {
    if (line.startsWith("DEMO_USER_PASSWORD=")) {
      return line.slice("DEMO_USER_PASSWORD=".length).trim();
    }
  }
  throw new Error("DEMO_USER_PASSWORD not found in infra/.env.local");
}

// RFC 6238 with the pinned demo realm's default six-digit SHA-1 policy.
// Only a freshly generated disposable test credential is held in memory.
function demoCode(secret: string) {
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000)));
  const mac = createHmac("sha1", secret).update(counter).digest();
  return String(
    (mac.readUInt32BE(mac[19] & 15) & 0x7fffffff) % 1000000,
  ).padStart(6, "0");
}
async function loginThroughKeycloak(
  page: Page,
  username: string,
  password: string,
) {
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("WebAuthn.enable");
  await cdp.send("WebAuthn.addVirtualAuthenticator", {
    options: {
      protocol: "ctap2",
      transport: "internal",
      hasResidentKey: true,
      hasUserVerification: true,
      isUserVerified: true,
      automaticPresenceSimulation: true,
    },
  });
  const platform = username === "op.local";
  const staff = username === "doctor.01" || username === "reception.sunrise";
  const otpOnly = username === "reception.sunrise";
  const login = async (method: string) => {
    await page.goto(
      platform ? "http://localhost:3000/en/admin" : "http://localhost:3000/en",
    );
    if (method === "setup")
      await page.getByText("Need help signing in?").click();
    await page.locator('button[name="method"][value="' + method + '"]').click();
    const realm = platform ? "platform-local" : "clinic-local";
    await page.waitForURL("http://localhost:8080/realms/" + realm + "/**");
    await expect(page.locator(".brand")).toContainText("Clinic Desk");
    if (method === "passkey") {
      await expect(page.locator("#password")).toHaveCount(0);
      return;
    }
    await page.locator("#username").fill(username);
    await page.locator("#password").fill(password);
    await page.locator("#kc-login").click();
  };
  await login(
    staff
      ? otpOnly
        ? "continue"
        : "setup"
      : platform
        ? "password"
        : "continue",
  );
  expect((await page.request.get("/api/v1/context")).status()).toBe(401);
  let secret = "";
  if (staff) {
    secret = await page.locator("#totpSecret").inputValue();
    await page.locator("#userLabel").fill("Disposable authenticator");
    await page.locator("#totp").fill(demoCode(secret));
  }
  if (!otpOnly) {
    if (staff) await page.locator("#saveTOTPBtn").click();
    await expect(page.locator("#registerWebAuthn")).toBeVisible();
    await page.locator("#device-name").fill("Disposable test key");
    expect((await page.request.get("/api/v1/context")).status()).toBe(401);
  }
  const denied = page.waitForResponse(
    (r) => new URL(r.url()).pathname === "/api/v1/auth/callback",
  );
  await page.locator(otpOnly ? "#saveTOTPBtn" : "#registerWebAuthn").click();
  expect((await denied).status()).toBe(401);
  await expect(
    page.getByRole("link", { name: "Return to sign in" }),
  ).toBeVisible();
  expect((await page.request.get("/api/v1/context")).status()).toBe(401);
  if (otpOnly) {
    await login("continue");
    await expect(page.locator("#otp")).toBeVisible();
    // Do not reuse the time step used to enroll.
    await page.waitForTimeout(31000 - (Date.now() % 30000));
    await page.locator("#otp").fill(demoCode(secret));
    await page.locator("#kc-login").click();
    await page.waitForURL(
      platform ? "http://localhost:3000/en/admin" : "http://localhost:3000/en",
    );
    return;
  }
  await login(platform ? "password" : "passkey");
  await expect(page.locator("#authenticateWebAuthnButton")).toBeVisible();
  expect((await page.request.get("/api/v1/context")).status()).toBe(401);
  await page.locator("#authenticateWebAuthnButton").click();
  await page.waitForURL(
    platform ? "http://localhost:3000/en/admin" : "http://localhost:3000/en",
  );
}

async function invalidate(page: Page, action: "expire" | "revoke") {
  const cookie = (await page.context().cookies()).find(
    (c) => c.name === "__Host-clinic_session",
  );
  if (!cookie) throw Error("Missing real session");
  execFileSync(
    resolve("../backend/.venv/Scripts/python.exe"),
    ["../backend/scripts/live_session.py", action],
    {
      input: createHash("sha256").update(cookie.value).digest("hex"),
    },
  );
  const result = await page.request.get("/api/v1/context");
  expect(result.status()).toBe(401);
  expect((await result.json()).error.code).toBe(
    action === "expire" ? "SESSION_EXPIRED" : "SESSION_REVOKED",
  );
}

test.describe("Live Keycloak + FastAPI + PostgreSQL integration (M1-LOCAL)", () => {
  test.setTimeout(90000);
  test.beforeAll(() => {
    const mode = execFileSync(
      "docker",
      [
        "inspect",
        "clinic-keycloak-dev",
        "--format",
        '{{range .Config.Env}}{{if eq . "KC_DB=dev-mem"}}isolated{{end}}{{end}}',
      ],
      { encoding: "utf8" },
    );
    expect(mode.trim()).toBe("isolated");
  });
  test.skip(
    process.env.LIVE_KEYCLOAK !== "1",
    "Set LIVE_KEYCLOAK=1 with local stack running.",
  );

  test("W02 registration is clinic only and requires a second factor",async({page})=>{
    await page.goto("/en/admin");
    await expect(page.getByText("Platform access")).toBeVisible();
    await expect(page.getByText("Create a clinic or staff account")).toHaveCount(0);
    expect((await page.request.get("/api/v1/auth/login?realm=platform&method=register")).status()).toBe(400);
    await page.goto("/en");
    await page.getByRole("button",{name:"Create a clinic or staff account"}).click();
    await page.waitForURL("http://localhost:8080/realms/clinic-local/**");
    const username="enroll-"+Date.now();
    await page.fill("#username",username);
    await page.fill("#email",username+"@example.invalid");
    await page.fill("#firstName","Disposable");
    await page.fill("#lastName","Registration");
    await page.fill("#password",readDemoPassword());
    await page.fill("#password-confirm",readDemoPassword());
    await page.locator("input[type=submit]").first().click();
    await expect(page.locator("#totp")).toBeVisible({timeout:12000});
    expect((await page.request.get("/api/v1/context")).status()).toBe(401);
  });

  test("L02 owners and operators cannot use the OTP path", async ({ page }) => {
    expect(
      (
        await page.request.get("/api/v1/auth/login?realm=platform&method=otp")
      ).status(),
    ).toBe(400);
    await page.goto("http://localhost:3000/api/v1/auth/login?method=otp");
    await page.waitForURL("http://localhost:8080/realms/clinic-local/**");
    await page.locator("#username").fill("owner.harbor");
    await page.locator("#password").fill(readDemoPassword());
    await page.locator("#kc-login").click();
    await expect(page.getByText(/Access denied/i)).toBeVisible();
    expect((await page.request.get("/api/v1/context")).status()).toBe(401);
  });

  test("LD07: platform operator login, reload and expiry", async ({ page }) => {
    const password = readDemoPassword();
    await loginThroughKeycloak(page, "op.local", password);
    await expect(page.getByText(/Platform administration/i)).toBeVisible({
      timeout: 15000,
    });
    await page.reload();
    await expect(page.getByText(/Platform administration/i)).toBeVisible({
      timeout: 15000,
    });
    await invalidate(page, "expire");
  });

  test("B05 timed returning patient bookings", async ({ page, browser }) => {
    test.skip(process.env.BOOKING_TIMING !== "1", "Disposable booking database only");
    test.setTimeout(180000);
    await loginThroughKeycloak(page, "reception.sunrise", readDemoPassword());
    const container = process.env.BOOKING_FIXTURE ?? "";
    expect(container).toMatch(/^[a-f0-9]{64}$/);
    function count(table: "appointments" | "login_sessions") {
      return Number(execFileSync("docker", [
        "exec", container, "psql", "-U", "postgres", "-d", "clinic_dev",
        "-Atc", "SELECT count(*) FROM " + table,
      ], { encoding: "utf8" }).trim());
    }
    // Verify the authenticated app actually used this fresh database before writing.
    expect(count("login_sessions")).toBeGreaterThan(0);
    expect(count("appointments")).toBe(0);
    const button = (name: string | RegExp) => page.getByRole("button", { name });
    await expect(button("Next day")).toBeVisible({timeout:15000});
    await Promise.all([
      page.waitForResponse(r => r.url().includes("/desk?day=")),
      button("Next day").click(),
    ]);
    for (const [doctor, term, patient, mode] of [
      [/Book with .*Asha/, "9000083001", /Patient Demo SM-01/, "slot"],
      [/Book with .*Vikram/, "PT-SM0003", /Patient Demo SM-03/, "token"],
    ] as const) {
      await expect(button(doctor)).toBeEnabled();
      const start = performance.now();
      await button(doctor).click();
      const field = page.getByRole("searchbox");
      await expect(field).toBeFocused();
      await page.waitForTimeout(600);
      await field.pressSequentially(term, { delay: 150 });
      await field.press("Enter");
      await expect(button(patient)).toBeVisible();
      if (mode === "slot") await expect(button(/Patient Demo SM-02/)).toBeVisible();
      await page.waitForTimeout(1100);
      await button(patient).click();
      if (mode === "slot") {
        await page.waitForTimeout(900);
        await page.locator(".book-times button").first().click();
      }
      await expect(button("Confirm booking")).toBeEnabled();
      await page.waitForTimeout(1500);
      await button("Confirm booking").click();
      await expect(page.getByRole("heading", { name: "Booking confirmed" })).toBeVisible();
      const elapsed = Math.round(performance.now() - start);
      console.log(mode, elapsed, "ms from Book to confirmation");
      expect.soft(elapsed).toBeLessThan(15000);
      await button("Done").click();
    }
    expect(count("appointments")).toBe(2);

    // Discard the real response after commit. Lookup and replay must recover its ID.
    await button(/Book with .*Vikram/).click();
    const search = page.getByRole("searchbox");
    await search.fill("PT-SM0004");
    await search.press("Enter");
    await button(/Patient Demo SM-04/).click();
    await page.getByRole("radio", { name: "Phone" }).check();
    let committed = "";
    await page.route("**/appointments", async route => {
      const response = await route.fetch();
      expect(response.status()).toBe(201);
      committed = (await response.json()).appointmentId;
      await route.abort("failed");
    }, { times: 1 });
    await Promise.all([
      page.waitForResponse(r => r.url().endsWith("/operations/lookup") && r.ok(), {timeout:15000}),
      button("Confirm booking").click(),
    ]);
    expect(committed).toBeTruthy();
    await page.getByText("Full booking ID", {exact:true}).click();
    await expect(page.getByText(committed)).toBeVisible();
    expect(count("appointments")).toBe(3);
    await button("Done").click();

    // B07. A separate authenticated command cancels before the desk recovers.
    await button(/Book with .*Vikram/).click();
    await search.fill("PT-SM0005");
    await search.press("Enter");
    await button(/Patient Demo SM-05/).click();
    let cancelled = "";
    await page.route("**/appointments", async route => {
      const created = await route.fetch();
      expect(created.status()).toBe(201);
      const visit = await created.json();
      cancelled = visit.appointmentId;
      const request = route.request();
      const result = await page.request.post(
        request.url() + "/" + cancelled + "/transitions", {
          headers: {
            Origin: new URL(request.url()).origin,
            "X-CSRF-Token": request.headers()["x-csrf-token"],
            "Idempotency-Key": randomUUID(),
          },
          data: {targetStatus:"CANCELLED", reason:"PATIENT_REQUEST", expectedVersion:visit.version},
        });
      expect(result.status()).toBe(200);
      await route.abort("failed");
    }, { times: 1 });
    await button("Confirm booking").click();
    await expect(page.getByRole("heading", { name: "Booking cancelled" })).toBeVisible({ timeout: 15000 });
    expect(cancelled).toBeTruthy();
    await expect(page.getByText(cancelled)).toBeVisible();
    await expect(page.getByText(/^Token [0-9]+$/)).toHaveCount(0);
    expect(count("appointments")).toBe(4);
    await button("Done").click();

    // Q09. Use the real slot appointment created above, including a lost check-in reply.
    await button(/Queue for .*Asha/).click();
    const panel = page.getByRole("dialog");
    const action = (name:string) => panel.getByRole("button",{name,exact:true});
    await expect(panel.getByText("Patient Demo SM-01",{exact:true})).toBeVisible();
    await page.route("**/sessions/*/queue", async route => {
      if (route.request().method() === "GET") return route.continue();
      const checkIn = await route.fetch();
      expect(checkIn.status()).toBe(200);
      await route.abort("failed");
    }, {times:1});
    await action("Check in").click();
    await action("Confirm arrival").click();
    await action("Retry same action").click();
    await expect(panel.getByRole("listitem").filter({hasText:"Patient Demo SM-01"}).getByText("Checked in",{exact:true})).toBeVisible();
    // W01-W03. A second isolated browser signs in as the linked doctor.
    const doctor = await browser.newPage({baseURL:"http://localhost:3000"});
    try {
      await loginThroughKeycloak(doctor, "doctor.01", readDemoPassword());
      const control = (name: string | RegExp) => doctor.getByRole("button", { name, exact: true });
      await control(/Sunrise Main Desk/i).click();
      await Promise.all([
        doctor.waitForResponse(r => r.url().includes("/desk?day=") && r.status() === 200),
        control("Next day").click(),
      ]);
      await control(/Queue for .*Asha/).click();
      await expect(control(/Queue for .*Vikram|Book with|Patients|Check in|Cancel visit|Reschedule|Pause session/)).toHaveCount(0);
      const visit = doctor.getByRole("listitem").filter({hasText:"Patient Demo SM-01"});
      await expect(visit).toContainText("Checked in");
      await control("Call next").click();
      await control("Confirm next patient").click();
      await expect(visit).toContainText("In consultation");
      await control("Complete").click();
      await control("Confirm visit finished").click();
      await expect(visit).toContainText("Completed");
    } finally {
      await doctor.close();
    }
    await page.bringToFront();
    await expect(panel.getByRole("listitem").filter({hasText:"Patient Demo SM-01"})).toContainText("Completed",{timeout:16000});
    await panel.getByLabel("Session delay (minutes)").fill("15");
    await action("Update delay").click();
    await action("Confirm new delay").click();
    await expect(panel.getByText(/Delayed by 15 min/)).toBeVisible();
    expect(count("appointments")).toBe(4);
    await action("Close queue").click();

    // M3-02. Move a checked-in token to a slot, then cancel the replacement.
    await button(/Queue for .*Vikram/).click();
    const source = page.getByRole("listitem").filter({hasText:"Patient Demo SM-03"});
    await source.getByRole("button",{name:"Check in"}).click();
    await action("Confirm arrival").click();
    await expect(source).toContainText("Checked in");
    await source.getByRole("button",{name:"Reschedule"}).click();
    const changes = page.locator("dialog.changes");
    const destination = changes.locator("#changes-session");
    const option = destination.locator("option").filter({hasText:/Asha/});
    await expect(option).toHaveCount(1);
    await destination.selectOption((await option.getAttribute("value"))!);
    const times = changes.locator("#changes-slot");
    await expect(times).toBeEnabled();
    await times.selectOption({index:1});
    await changes.getByRole("button",{name:"Confirm reschedule"}).click();
    await expect(changes.getByText("New booking ID")).toBeVisible();
    expect(count("appointments")).toBe(5);
    await changes.getByRole("button",{name:"Done"}).click();
    await expect(source).toHaveCount(0);
    await action("Close queue").click();
    await button(/Queue for .*Asha/).click();
    await expect(source).toContainText("Confirmed");
    await source.getByRole("button",{name:"Cancel visit"}).click();
    await changes.locator("#changes-reason").selectOption("PATIENT_REQUEST");
    await changes.getByRole("button",{name:"Confirm cancellation"}).click();
    await expect(changes).toHaveCount(0);
    await expect(source).toHaveCount(0);
    expect(count("appointments")).toBe(5);

    // A14. Only synthetic external handover attestations on the disposable DB.
    await panel.getByRole("listitem").filter({hasText:"Patient Demo SM-01"})
      .getByRole("button",{name:"Collect payment"}).click();
    await button(/Collect ₹600/).click();
    await page.getByRole("checkbox").check();
    await button("Save payment").click();
    await page.getByText(/^Receipt · /).click();
    await expect(page.getByText(/^Receipt: /)).toBeVisible();
    await button("Request refund").click();
    await page.getByLabel(/Reason/).fill("Synthetic refund review");
    await button("Send refund request").click();
    await expect(page.getByText("Synthetic refund review",{exact:false}).first()).toBeVisible();
    const ownerPage = await browser.newPage({baseURL:"http://localhost:3000"});
    try {
      await loginThroughKeycloak(ownerPage,"owner.sunrise",readDemoPassword());
      const hit = (name:string|RegExp) => ownerPage.getByRole("button",{name,exact:true}).click();
      await hit(/Sunrise Main Desk/i);
      await hit("Payments");
      await hit("Next service date");
      await hit("Approve refund");
      await ownerPage.getByLabel(/Reason/).fill("Verified synthetic return");
      await hit("Approve this refund");
      await hit("Handle this refund");
      await hit("I’ll handle this refund");
      await hit("Record refund");
      await ownerPage.getByRole("checkbox").check();
      await hit("Save refund record");
      await expect(ownerPage.getByText(/^Refund receipt: /)).toBeVisible();
      await ownerPage.getByRole("tab",{name:"Report"}).click();
      await expect(ownerPage.getByRole("table").nth(1).getByRole("row")).toHaveCount(3);
    } finally {
      await ownerPage.close();
    }
  });

  test("LD07/LD08: owner login, live sessions, reload, branch switch, and logout", async ({
    page,
  }) => {
    const password = readDemoPassword();
    await loginThroughKeycloak(page, "owner.sunrise", password);
    await page.getByRole("button", { name: /Sunrise Main Desk/i }).click();
    const branchSelect = page.getByRole("combobox", { name: /Active branch/i });
    await expect(branchSelect).toBeVisible({ timeout: 15000 });
    await expect(page.getByText(/Dr\. Asha Rao/i).first()).toBeVisible({
      timeout: 15000,
    });
    await expect(page.getByText(/Dr\. Vikram Nair/i).first()).toBeVisible({
      timeout: 15000,
    });
    await page.reload();
    await expect(branchSelect).toBeVisible({ timeout: 15000 });
    const foreign = await page.request.get(
      "/api/v1/organizations/1b5a090b-2f58-556f-b085-b98e0b19d859/branches/95e56158-83b9-5680-92fc-f7706fa151a5/engagements",
    );
    expect(foreign.status()).toBe(404);
    const northOption = await branchSelect
      .locator("option", { hasText: "Sunrise North Annexe" })
      .getAttribute("value");
    expect(northOption).toBeTruthy();
    await branchSelect.selectOption(northOption!);
    await expect(branchSelect).toHaveValue(northOption!, { timeout: 15000 });
    const loggedOut = page.waitForResponse(
      (r) =>
        r.url().endsWith("/api/v1/auth/logout") &&
        r.request().method() === "POST",
    );
    await page.getByRole("button", { name: /Sign out/i }).click();
    expect((await loggedOut).status()).toBe(200);
    expect((await page.request.get("/api/v1/context")).status()).toBe(401);
    await expect(
      page.getByRole("button", { name: /Sign in with passkey/i }),
    ).toBeVisible({
      timeout: 15000,
    });
  });

  test("LD07/LD08: receptionist login, shared-phone patient search and membership revocation", async ({
    page,
  }) => {
    const password = readDemoPassword();
    await loginThroughKeycloak(page, "reception.sunrise", password);
    await expect(
      page.getByRole("heading", { name: "Front desk" }),
    ).toBeVisible();
    await expect(
      page.getByRole("combobox", { name: /Active branch/i }),
    ).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("button", { name: "Patients" }).click();
    await page.getByRole("textbox").first().fill("9000083001");
    await page.getByRole("button", { name: /Search/i }).click();
    await expect(page.getByText("Patient Demo SM-01")).toBeVisible({
      timeout: 15000,
    });
    await expect(page.getByText("Patient Demo SM-02")).toBeVisible({
      timeout: 15000,
    });
    await invalidate(page, "revoke");
  });

  test("LD07/LD08: visiting doctor sees both org branches and no patient/fee controls", async ({
    page,
  }) => {
    const password = readDemoPassword();
    await loginThroughKeycloak(page, "doctor.01", password);
    await expect(
      page.getByRole("button", { name: /Sunrise Main Desk/i }),
    ).toBeVisible({
      timeout: 15000,
    });
    await expect(
      page.getByRole("button", { name: /Harbor East Clinic/i }),
    ).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("button", { name: /Sunrise Main Desk/i }).click();
    await expect(
      page.getByRole("combobox", { name: /Active branch/i }),
    ).toBeVisible({
      timeout: 15000,
    });
    await expect(page.getByRole("button", { name: "Patients" })).toHaveCount(0);
    const ctx = await (await page.request.get("/api/v1/context")).json();
    const branch = ctx.availableBranches.find(
      (b: { branchId: string }) => b.branchId === ctx.activeBranchId,
    );
    const doctors = await (
      await page.request.get(
        "/api/v1/organizations/" +
          branch.orgId +
          "/branches/" +
          branch.branchId +
          "/engagements",
      )
    ).json();
    expect(doctors).toHaveLength(1);
    expect(doctors[0]).not.toHaveProperty("feePaise");
    const loggedOut = page.waitForResponse(
      (r) =>
        r.url().endsWith("/api/v1/auth/logout") &&
        r.request().method() === "POST",
    );
    await page.getByRole("button", { name: /Sign out/i }).click();
    expect((await loggedOut).status()).toBe(200);
    expect((await page.request.get("/api/v1/context")).status()).toBe(401);
    await expect(
      page.getByRole("button", { name: /Sign in with passkey/i }),
    ).toBeVisible({
      timeout: 15000,
    });
    // The same enrolled credential works as a second factor, too.
    await page.goto("http://localhost:3000/api/v1/auth/login?method=password");
    await page.waitForURL("http://localhost:8080/realms/clinic-local/**");
    await page.locator("#username").fill("doctor.01");
    await page.locator("#password").fill(password);
    await page.locator("#kc-login").click();
    await expect(page.locator("#authenticateWebAuthnButton")).toBeVisible();
    expect((await page.request.get("/api/v1/context")).status()).toBe(401);
    await page.locator("#authenticateWebAuthnButton").click();
    await page.waitForURL("http://localhost:3000/en");
    await expect(
      page.getByRole("button", { name: /Sunrise Main Desk/i }),
    ).toBeVisible();
  });
});
