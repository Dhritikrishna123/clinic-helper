import { test, expect, type Page } from "@playwright/test";
import { signIn } from "./desk-fixture";
const slot = "2030-10-10T09:00:00+05:30";
const next = "2030-10-10T09:30:00+05:30";
type DeskOptions = {
  appointmentStatus?: string | null;
  lookupFailures?: { status: number; code: string }[];
  holdFirstPost?: Promise<void>;
};
async function desk(
  page: Page,
  mode = "SLOT",
  failure = "",
  options: DeskOptions = {},
) {
  const posts: { key: string; body: Record<string, unknown> }[] = [];
  let lookups = 0;
  await page.route("**/sessions/1/availability", (r) =>
    r.fulfill({
      json: {
        sessionId: "1",
        mode,
        status: "OPEN",
        remainingCapacity: 2,
        feePaise: failure === "FEE_CHANGED" && posts.length ? 50000 : 45000,
        slotStarts:
          mode === "TOKEN" ? [] : posts.length ? [next] : [slot, next],
      },
    }),
  );
  await page.route("**/patients/search", (r) =>
    r.fulfill({
      json: {
        candidates: ["Maya Das", "Mira Das"].map((displayName, i) => ({
          displayName,
          patientId: String(i),
          localRef: "PT-101" + i,
          phoneMasked: "••••••1234",
          birthYear: 1990 + i,
        })),
      },
    }),
  );
  await page.route("**/appointments", async (r) => {
    const request = r.request(),
      body = request.postDataJSON(),
      headers = request.headers();
    expect(headers["x-csrf-token"]).toBe("scope");
    expect(headers["idempotency-key"]).toBeTruthy();
    posts.push({ key: headers["idempotency-key"], body });
    if (posts.length === 1 && failure) {
      if (failure.startsWith("lost")) return r.abort();
      if (failure === "RESOURCE_BUSY")
        return r.fulfill({
          status: 503,
          headers: { "Retry-After": "1" },
          json: { error: { code: "RESOURCE_BUSY" } },
        });
      return r.fulfill({
        status: failure === "DENIED" ? 403 : 409,
        json: { error: { code: failure } },
      });
    }
    const responseHeaders: Record<string, string> = {};
    const appointmentStatus =
      options.appointmentStatus === undefined
        ? "CONFIRMED"
        : options.appointmentStatus;
    if (appointmentStatus !== null)
      responseHeaders["X-Appointment-Status"] = appointmentStatus;
    const response = {
      status: 201,
      headers: responseHeaders,
      json: {
        appointmentId: "ref-123",
        sessionId: "1",
        status: "CONFIRMED",
        feePaise: body.expectedFeePaise,
        slotStart: body.slotStart,
        tokenNumber: mode === "TOKEN" ? 4 : null,
      },
    };
    if (posts.length === 1 && options.holdFirstPost) {
      await options.holdFirstPost;
      try {
        return await r.fulfill(response);
      } catch {
        return;
      }
    }
    return r.fulfill(response);
  });
  await page.route("**/operations/lookup", (r) => {
    const index = lookups++;
    expect(r.request().postDataJSON()).toEqual({
      key: posts[0].key,
      operation: "appointment.create",
    });
    const lookupFailure = options.lookupFailures?.[index];
    if (lookupFailure)
      return r.fulfill({
        status: lookupFailure.status,
        headers:
          lookupFailure.status === 503 ? { "Retry-After": "1" } : undefined,
        json: { error: { code: lookupFailure.code } },
      });
    if (failure === "lost404")
      return r.fulfill({ status: 404, json: { error: { code: "NOT_FOUND" } } });
    return r.fulfill({ json: { statusCode: 201, appointmentId: "ref-123" } });
  });
  await page.clock.setFixedTime(new Date("2030-10-10T08:30:00+05:30"));
  await signIn(page, "RECEPTION", mode, 2);
  const book = page.getByRole("button", { name: /Book with Dr Mira/ });
  await expect(
    page.getByRole("button", { name: /Book with Dr Anil/ }),
  ).toBeDisabled();
  await book.press("Enter");
  const field = page.getByRole("searchbox");
  await expect(field).toBeFocused();
  await field.fill("9000001234");
  await field.press("Enter");
  const first = page.getByRole("button", { name: /Maya Das/ });
  await expect(first).toBeFocused();
  await expect(page.getByRole("button", { name: /Mira Das/ })).toBeVisible();
  await first.press("Enter");
  const times = page.locator(".book-times button");
  const confirm = page.getByRole("button", { name: "Confirm booking" });
  if (mode === "SLOT") {
    await expect(confirm).toBeDisabled();
    await expect(times.first()).toBeFocused();
    await times.first().press("Enter");
  }
  await expect(confirm).toBeFocused();
  expect(posts).toHaveLength(0);
  return { book, confirm, times, posts, lookups: () => lookups };
}
for (const width of [390, 768, 1440]) {
  test("B02 A16 keyboard booking " + width, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 844 });
    await page.emulateMedia({ colorScheme: width === 768 ? "dark" : "light" });
    const { book, confirm, posts } = await desk(page);
    await page.evaluate(() => document.fonts.ready);
    expect(
      await page
        .locator("dialog")
        .evaluate(
          (d) =>
            d.scrollWidth <= d.clientWidth &&
            d.getBoundingClientRect().right <= innerWidth,
        ),
    ).toBe(true);
    await page.screenshot({ path: info.outputPath("review.png") });
    await page.keyboard.press("Enter");
    await expect(page.getByText("ref-123")).toBeVisible();
    expect(posts).toHaveLength(1);
    expect(posts[0].body).toEqual({
      sessionId: "1",
      patientId: "0",
      slotStart: slot,
      expectedFeePaise: 45000,
      source: "WALK_IN",
    });
    await expect(confirm).toHaveCount(0);
    await page.getByRole("button", { name: "Done" }).press("Enter");
    await expect(book).toBeFocused();
  });
}
for (const code of ["SLOT_TAKEN", "FEE_CHANGED"]) {
  test("B03 " + code + " requires fresh review", async ({ page }) => {
    const { confirm, times, posts } = await desk(page, "SLOT", code);
    await confirm.click();
    await expect(page.getByText(/just booked|fee changed/)).toBeVisible();
    await expect(confirm).toBeDisabled();
    await expect(times).toHaveCount(1);
    await times.first().click();
    await confirm.click();
    await expect(page.getByText("ref-123")).toBeVisible();
    expect(posts[0].key).not.toBe(posts[1].key);
    expect(posts[1].body).toMatchObject({
      slotStart: next,
      patientId: "0",
      expectedFeePaise: code === "FEE_CHANGED" ? 50000 : 45000,
    });
  });
}
for (const code of ["lost", "lost404"]) {
  test("B04 T07 recover " + code, async ({ page }) => {
    const { confirm, posts, lookups } = await desk(page, "TOKEN", code);
    await confirm.click();
    if (code === "lost404") {
      const retry = page.getByText("Check and retry same booking");
      await expect(retry).toBeVisible();
      await page.keyboard.press("Escape");
      expect(posts).toHaveLength(1);
      await retry.click();
    }
    await expect(page.getByText("Token 4")).toBeVisible();
    expect(lookups()).toBe(code === "lost" ? 1 : 2);
    expect(posts).toHaveLength(2);
    expect(posts[1]).toEqual(posts[0]);
  });
}
test("B03 offline and revoked access", async ({ page }) => {
  const { confirm, posts } = await desk(page, "TOKEN", "DENIED");
  await page.context().setOffline(true);
  await expect(confirm).toBeDisabled();
  expect(posts).toHaveLength(0);
  await page.context().setOffline(false);
  await page.route("**/api/v1/context", (r) =>
    r.fulfill({ status: 401, json: {} }),
  );
  await confirm.click();
  await expect(page.getByText("Maya Das")).toHaveCount(0);
  await expect(page.locator("dialog")).toHaveCount(0);
});
test("B01 doctor cannot book", async ({ page }) => {
  await signIn(page, "DOCTOR");
  await expect(page.getByText("Dr Mira Sen")).toBeVisible();
  await expect(page.getByRole("button", { name: /Book with/ })).toHaveCount(0);
});

test("B04 reload while unresolved blocks fresh bookings without storing the intent", async ({
  page,
}) => {
  const { confirm, posts, book } = await desk(page, "TOKEN", "lost404");
  await confirm.click();
  await expect(page.getByText("Check and retry same booking")).toBeVisible();
  const stored = await page.evaluate(() =>
    JSON.stringify({ ...sessionStorage, ...localStorage }),
  );
  expect(stored).toContain("clinic-appointment-unresolved");
  for (const value of [posts[0].key, "9000001234", "Maya Das", "PT-1010"])
    expect(stored).not.toContain(value);
  await page.reload();
  await book.click();
  await expect(page.getByText(/An earlier booking/)).toBeVisible();
  await expect(page.getByRole("searchbox")).toHaveCount(0);
  expect(posts).toHaveLength(1);
});
test("B01 full session cannot start a draft", async ({ page }) => {
  await signIn(page, "OWNER", "TOKEN", 0);
  await expect(
    page.getByRole("button", { name: /Book with Dr Mira/ }),
  ).toBeDisabled();
});

test("B08 busy create and lookup preserve key", async ({ page }) => {
  const { confirm, posts, lookups } = await desk(
    page,
    "TOKEN",
    "RESOURCE_BUSY",
    {
      lookupFailures: [
        { status: 503, code: "RESOURCE_BUSY" },
        { status: 404, code: "NOT_FOUND" },
      ],
    },
  );
  await confirm.click();
  const retry = page.getByRole("button", {
    name: "Check and retry same booking",
  });
  await expect(retry).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.locator("dialog")).toBeVisible();
  expect(lookups()).toBe(1);
  expect(posts).toHaveLength(1);
  await retry.click();
  await expect(page.getByText("Token 4")).toBeVisible();
  await expect(page.getByText("ref-123")).toBeVisible();
  expect(lookups()).toBe(2);
  expect(posts).toHaveLength(2);
  expect(posts[1]).toEqual(posts[0]);
});

test("B08 in-progress lookup preserves key until replay", async ({ page }) => {
  const { confirm, posts, lookups } = await desk(page, "TOKEN", "IN_PROGRESS", {
    lookupFailures: [{ status: 409, code: "IN_PROGRESS" }],
  });
  await confirm.click();
  const retry = page.getByRole("button", {
    name: "Check and retry same booking",
  });
  await expect(retry).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.locator("dialog")).toBeVisible();
  expect(lookups()).toBe(1);
  expect(posts).toHaveLength(1);
  await retry.click();
  await expect(page.getByText("Token 4")).toBeVisible();
  await expect(page.getByText("ref-123")).toBeVisible();
  expect(lookups()).toBe(2);
  expect(posts).toHaveLength(2);
  expect(posts[1]).toEqual(posts[0]);
});

test("B08 expired key escalates without new write", async ({ page }) => {
  const { confirm, posts, lookups } = await desk(page, "TOKEN", "lost", {
    lookupFailures: [{ status: 409, code: "KEY_EXPIRED" }],
  });
  await confirm.click();
  await expect(
    page.getByText(
      "Booking could not be verified. Ask a supervisor to reconcile it.",
    ),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Check and retry same booking" }),
  ).toHaveCount(0);
  await expect(confirm).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(page.locator("dialog")).toBeVisible();
  expect(lookups()).toBe(1);
  expect(posts).toHaveLength(1);
  await page
    .getByRole("button", { name: "Supervisor reconciliation complete" })
    .click();
  await expect(page.locator("dialog")).toHaveCount(0);
  expect(posts).toHaveLength(1);
});

test("B08 scope lock while pending clears panel and ignores stale result", async ({
  page,
}) => {
  let release!: () => void;
  const holdFirstPost = new Promise<void>((resolve) => {
    release = resolve;
  });
  let logouts = 0;
  await page.route("**/api/v1/auth/logout", (r) => {
    logouts++;
    expect(r.request().headers()["x-csrf-token"]).toBe("scope");
    return r.fulfill({ status: 204 });
  });
  const { confirm, posts } = await desk(page, "TOKEN", "", {
    holdFirstPost,
  });
  await confirm.click();
  await expect(page.getByText("Confirming booking…")).toBeVisible();
  await expect(page.getByRole("button", { name: "Close booking" })).toHaveCount(
    0,
  );
  const lockButton = page
    .locator("dialog")
    .getByRole("button", { name: "Lock desk" });
  await expect(lockButton).toBeVisible();
  await lockButton.click();
  await expect(
    page.getByRole("heading", { name: "Desk locked" }),
  ).toBeVisible();
  await expect(page.locator("dialog")).toHaveCount(0);
  await expect(page.getByText("Maya Das")).toHaveCount(0);
  await expect.poll(() => logouts).toBe(1);
  release();
  await expect(page.getByText("ref-123")).toHaveCount(0);
  await expect(page.getByText("Token 4")).toHaveCount(0);
  const stored = await page.evaluate(() =>
    JSON.stringify({ ...sessionStorage, ...localStorage }),
  );
  expect(stored).toContain("clinic-appointment-unresolved");
  for (const value of [posts[0].key, "9000001234", "Maya Das", "PT-1010"])
    expect(stored).not.toContain(value);
});

test("B07 cancelled replay shows cancelled state without token", async ({
  page,
}) => {
  const { confirm, posts, lookups } = await desk(page, "TOKEN", "lost", {
    appointmentStatus: "CANCELLED",
  });
  await confirm.click();
  await expect(page.getByText("Booking cancelled")).toBeVisible();
  await expect(page.getByText("Booking confirmed")).toHaveCount(0);
  await expect(page.getByText("ref-123")).toBeVisible();
  await expect(page.getByText("Token 4")).toHaveCount(0);
  await expect(confirm).toHaveCount(0);
  expect(lookups()).toBe(1);
  expect(posts).toHaveLength(2);
  expect(posts[1]).toEqual(posts[0]);
});

for (const appointmentStatus of [null, "UNKNOWN"]) {
  test(
    "B07 " +
      (appointmentStatus ?? "missing") +
      " appointment status requires reconciliation",
    async ({ page }) => {
      const { confirm, posts } = await desk(page, "TOKEN", "", {
        appointmentStatus,
      });
      await confirm.click();
      await expect(page.getByText("Booking status unverified")).toBeVisible();
      await expect(page.getByText("Booking confirmed")).toHaveCount(0);
      await expect(page.getByText("Token 4")).toHaveCount(0);
      await expect(confirm).toHaveCount(0);
      await expect(
        page.getByRole("button", { name: "Check and retry same booking" }),
      ).toHaveCount(0);
      await page.keyboard.press("Escape");
      await expect(page.locator("dialog")).toBeVisible();
      await page
        .getByRole("button", { name: "Supervisor reconciliation complete" })
        .click();
      await expect(page.locator("dialog")).toHaveCount(0);
      expect(posts).toHaveLength(1);
    },
  );
}

test("B08 stale scope during same-key replay keeps unresolved marker", async ({
  page,
}) => {
  const { confirm, posts, book } = await desk(page, "TOKEN", "lost404");
  await confirm.click();
  const retry = page.getByRole("button", {
    name: "Check and retry same booking",
  });
  await expect(retry).toBeVisible();
  await page.route("**/appointments", (r) => {
    expect(r.request().headers()["idempotency-key"]).toBe(posts[0].key);
    return r.fulfill({ status: 404, json: { error: { code: "NOT_FOUND" } } });
  });
  await retry.click();
  await expect(page.locator("dialog")).toHaveCount(0);
  await expect(page.getByText("Maya Das")).toHaveCount(0);
  await book.click();
  await expect(page.getByText(/An earlier booking/)).toBeVisible();
  await expect(page.getByRole("searchbox")).toHaveCount(0);
});

for (const width of [390, 1280]) test("U1 register a new patient without leaving the appointment " + width, async ({
  page,
}, info) => {
  await page.setViewportSize({ width, height: width === 390 ? 844 : 800 });
  const { posts, times, confirm } = await desk(page);
  await page.getByRole("button", { name: "Change patient" }).click();
  await page.route("**/patients/search", (r) =>
    r.fulfill({ json: { candidates: [] } }),
  );
  let registrations = 0;
  await page.route("**/patients", (r) => {
    expect(r.request().headers()["idempotency-key"]).toBeTruthy();
    registrations++;
    return r.fulfill({
      status: 201,
      json: {
        patientId: "new-1",
        displayName: "Lina Shah",
        phoneMasked: "••••••1234",
        birthYear: null,
        localRef: "PT-374",
        version: 1,
      },
    });
  });
  await page.getByRole("searchbox").fill("9000001234");
  await page.keyboard.press("Enter");
  await expect(
    page.locator("summary").filter({ hasText: "Register a new patient" }),
  ).toBeFocused();
  await page.keyboard.press("Enter");
  await page.getByLabel("Full name").fill("Lina Shah");
  const phone = page.getByLabel("Phone", { exact: true });
  const reuse = page.getByRole("button", { name: "Use 9000001234" });
  await expect(phone).toHaveValue("");
  await expect(reuse).toBeVisible();
  const save = page.getByRole("button", { name: "Save patient and continue" });
  await page.screenshot({ path: info.outputPath("register.png") });
  await expect(save).toBeInViewport({ ratio: 1 });
  await save.click();
  await expect(page.getByRole("dialog").getByRole("alert")).toContainText(
    "phone number",
  );
  await phone.fill("999");
  await expect(reuse).toBeHidden();
  await phone.clear();
  await reuse.press("Enter");
  await expect(phone).toHaveValue("9000001234");
  await page.getByRole("button", { name: "Save patient and continue" }).click();
  await expect(times.first()).toBeFocused();
  await expect(page.getByText("Lina Shah", { exact: true })).toBeVisible();
  expect(registrations).toBe(1);
  expect(posts).toHaveLength(0);
  await times.first().press("Enter");
  await confirm.press("Enter");
  await expect.poll(() => posts.length).toBe(1);
  expect(posts[0].body).toMatchObject({ patientId: "new-1", sessionId: "1" });
});

test("U1 unknown registration keeps details across search and retries the original key", async ({
  page,
}) => {
  const { posts, times } = await desk(page);
  await page.getByRole("button", { name: "Change patient" }).click();
  await page.route("**/patients/search", (r) =>
    r.fulfill({ json: { candidates: [] } }),
  );
  const keys: string[] = [];
  await page.route("**/operations/lookup", (r) =>
    r.fulfill({ status: 404, json: { error: { code: "NOT_FOUND" } } }),
  );
  await page.route("**/patients", (r) => {
    keys.push(r.request().headers()["idempotency-key"]);
    if (keys.length === 1) return r.abort();
    return r.fulfill({
      status: 201,
      json: {
        patientId: "new-2",
        displayName: "Lina Shah",
        phoneMasked: null,
        birthYear: null,
        localRef: "PT-375",
        version: 1,
      },
    });
  });
  const field = page.getByRole("searchbox");
  await field.fill("Lina Shah");
  await field.press("Enter");
  await page.getByText("Register a new patient").click();
  await page.getByLabel("Full name").fill("Lina Shah");
  await page.getByLabel("If no phone").fill("No phone");
  await page.getByRole("button", { name: "Save patient and continue" }).click();
  await expect(page.getByRole("dialog").getByRole("alert")).toContainText(
    "Registration unconfirmed",
  );
  await field.press("Enter");
  await expect(page.getByText(/No match found/)).toBeVisible();
  await expect(page.getByLabel("Full name")).toHaveValue("Lina Shah");
  await page
    .getByRole("button", { name: "Check and retry registration" })
    .click();
  await expect(times.first()).toBeFocused();
  expect(keys).toHaveLength(2);
  expect(keys[0]).toBeTruthy();
  expect(keys[0]).toBe(keys[1]);
  expect(posts).toHaveLength(0);
});


test("U4 reception sees today's appointments before scrolling", async ({ page }, info) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.clock.setFixedTime(new Date("2030-10-10T08:30:00+05:30"));
  await signIn(page, "RECEPTION", "SLOT", 2);
  const today = page.getByRole("heading", { name: /Today.*Thursday.*10 October 2030/ });
  await expect(today).toBeVisible();
  await expect(page.getByText("Appointments · 2 of 10 left")).toBeVisible();
  await page.screenshot({ path: info.outputPath("schedule.png") });
  await expect(page.getByRole("button", {name: /Book with Dr Mira/})).toBeInViewport({ratio: 1});
  await page.getByRole("button", { name: "Next day" }).click();
  await expect(today).toHaveCount(0);
  await expect(page.getByRole("heading", { name: /Friday.*11 October 2030/ })).toBeVisible();
  await page.getByRole("button", {name: "Today", exact: true}).click();
  await expect(today).toBeVisible();
});
