import { test, expect, type Locator, type Page } from "@playwright/test";
import { signIn } from "./desk-fixture";

type QueueItem = {
  appointmentId: string;
  displayName: string;
  localRef: string;
  tokenNumber: number | null;
  slotStart: string | null;
  version: number;
  status:
    "CONFIRMED" | "CHECKED_IN" | "IN_CONSULTATION" | "COMPLETED" | "NO_SHOW";
  canNoShow: boolean;
};

type QueueView = {
  sessionId: string;
  version: number;
  delayMinutes: number;
  status: "OPEN" | "PAUSED" | "CLOSED";
  items: QueueItem[];
};

type QueuePostRecord = {
  key: string;
  csrf: string | undefined;
  body: Record<string, unknown>;
};

type QueueSetupOptions = {
  role?: "OWNER" | "RECEPTION" | "DOCTOR";
  mode?: "SLOT" | "TOKEN";
  remainingCapacity?: number;
  initialQueue?: QueueView;
  postOutcome?:
    | {
        type: "conflict";
        code: "QUEUE_CHANGED" | "CONSULTATION_ACTIVE" | "STALE_VERSION";
        nextQueue?: QueueView;
      }
    | { type: "abort-once" }
    | { type: "busy-once" }
    | { type: "unauthorized" };
};

function makeDefaultItems(mode: "SLOT" | "TOKEN"): QueueItem[] {
  return [
    {
      appointmentId: "apt-1",
      displayName: "Asha Rao",
      localRef: "PT-2001",
      tokenNumber: mode === "TOKEN" ? 1 : null,
      slotStart: mode === "SLOT" ? "2030-10-10T09:00:00+05:30" : null,
      version: 1,
      status: "CONFIRMED",
      canNoShow: true,
    },
    {
      appointmentId: "apt-2",
      displayName: "Bala Nair",
      localRef: "PT-2002",
      tokenNumber: mode === "TOKEN" ? 2 : null,
      slotStart: mode === "SLOT" ? "2030-10-10T09:15:00+05:30" : null,
      version: 2,
      status: "CHECKED_IN",
      canNoShow: false,
    },
    {
      appointmentId: "apt-3",
      displayName: "Chitra Sen",
      localRef: "PT-2003",
      tokenNumber: mode === "TOKEN" ? 3 : null,
      slotStart: mode === "SLOT" ? "2030-10-10T09:30:00+05:30" : null,
      version: 3,
      status: "IN_CONSULTATION",
      canNoShow: false,
    },
  ];
}

async function setupQueue(page: Page, options: QueueSetupOptions = {}) {
  const role = options.role ?? "RECEPTION";
  const mode = options.mode ?? "SLOT";
  const remainingCapacity = options.remainingCapacity ?? 7;

  let currentQueue: QueueView = options.initialQueue
    ? structuredClone(options.initialQueue)
    : {
        sessionId: "1",
        version: 4,
        delayMinutes: 0,
        status: "OPEN",
        items:
          remainingCapacity === 0
            ? makeDefaultItems(mode)
            : makeDefaultItems(mode).slice(0, 2),
      };

  let getCount = 0;
  const posts: QueuePostRecord[] = [];
  let failureConsumed = false;

  await page.route("**/sessions/1/queue", async (route) => {
    const req = route.request();
    if (req.method() === "GET") {
      getCount += 1;
      return route.fulfill({ json: currentQueue });
    }

    if (req.method() === "POST") {
      const headers = req.headers();
      const body = req.postDataJSON() as Record<string, unknown>;
      expect(headers["x-csrf-token"]).toBe("scope");
      expect(headers["idempotency-key"]).toBeTruthy();

      posts.push({
        key: headers["idempotency-key"],
        csrf: headers["x-csrf-token"],
        body,
      });

      if (!failureConsumed && options.postOutcome) {
        failureConsumed = true;
        if (options.postOutcome.type === "abort-once") {
          return route.abort("failed");
        }
        if (options.postOutcome.type === "busy-once") {
          return route.fulfill({
            status: 503,
            headers: { "Retry-After": "1" },
            json: { error: { code: "RESOURCE_BUSY" } },
          });
        }
        if (options.postOutcome.type === "unauthorized") {
          return route.fulfill({
            status: 403,
            json: { error: { code: "ACCESS_DENIED" } },
          });
        }
        if (options.postOutcome.type === "conflict") {
          if (options.postOutcome.nextQueue) {
            currentQueue = structuredClone(options.postOutcome.nextQueue);
          }
          return route.fulfill({
            status: 409,
            json: { error: { code: options.postOutcome.code } },
          });
        }
      }

      const action = String(body.action);
      if (action === "DELAY") {
        currentQueue = {
          ...currentQueue,
          version: currentQueue.version + 1,
          delayMinutes: Number(body.delayMinutes),
        };
        return route.fulfill({
          status: 200,
          json: {
            action: "DELAY",
            version: currentQueue.version,
            status: currentQueue.status,
          },
        });
      }

      const targetId = String(body.appointmentId);
      const nextStatusMap: Record<string, QueueItem["status"]> = {
        CHECK_IN: "CHECKED_IN",
        NO_SHOW: "NO_SHOW",
        CALL_NEXT: "IN_CONSULTATION",
        COMPLETE: "COMPLETED",
      };
      const nextStatus = nextStatusMap[action];
      let updatedVersion = 1;
      currentQueue = {
        ...currentQueue,
        items: currentQueue.items.map((item) => {
          if (item.appointmentId !== targetId) return item;
          updatedVersion = item.version + 1;
          return {
            ...item,
            version: updatedVersion,
            status: nextStatus,
            canNoShow: false,
          };
        }),
      };

      return route.fulfill({
        status: 200,
        json: {
          action,
          version: updatedVersion,
          status: nextStatus,
        },
      });
    }

    return route.continue();
  });

  await page.clock.install({ time: new Date("2030-10-10T09:10:00+05:30") });
  await signIn(page, role, mode, remainingCapacity);

  const trigger = page.getByRole("button", {
    name: /Queue for Dr Mira Sen at/,
  });
  await expect(trigger).toBeEnabled();

  return {
    trigger,
    posts,
    getCount: () => getCount,
    setQueue: (next: QueueView) => {
      currentQueue = structuredClone(next);
    },
  };
}

async function tabTo(page: Page, target: Locator, maxTabs = 40) {
  for (let i = 0; i < maxTabs; i++) {
    if (await target.evaluate((el) => el === document.activeElement)) {
      return;
    }
    await page.keyboard.press("Tab");
  }
  await expect(target).toBeFocused();
}

test("Q05 schedule offers Queue on full sessions and displays ordered items without sensitive data or storage", async ({
  page,
}) => {
  const { trigger, getCount } = await setupQueue(page, {
    role: "OWNER",
    mode: "TOKEN",
    remainingCapacity: 0,
  });

  await trigger.click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog.getByText("Asha Rao", { exact: true })).toBeVisible();
  await expect(dialog.getByText("Bala Nair", { exact: true })).toBeVisible();
  await expect(dialog.getByText("Chitra Sen", { exact: true })).toBeVisible();
  await expect(dialog.getByText(/PT-2001/).first()).toBeVisible();
  expect(getCount()).toBeGreaterThanOrEqual(1);

  // Verify no phone, payment, or other branch details are leaked in the queue view
  const dialogText = await dialog.innerText();
  expect(dialogText).not.toMatch(/paise|₹|9\d{9}|Dr Anil/i);

  // Verify no queue/patient data is persisted to localStorage or sessionStorage
  const stored = await page.evaluate(() =>
    JSON.stringify({ ...sessionStorage, ...localStorage }),
  );
  for (const sensitive of ["Asha Rao", "Bala Nair", "PT-2001", "apt-1"]) {
    expect(stored).not.toContain(sensitive);
  }
});

test("Q06 Q07 Check in, No-show, Call next, Complete, and Update delay require review then confirm", async ({
  page,
}) => {
  const { trigger, posts } = await setupQueue(page, {
    role: "RECEPTION",
    mode: "SLOT",
  });

  await trigger.click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();

  // 1. Check in CONFIRMED patient (review -> confirm)
  await dialog.getByRole("button", { name: "Check in" }).first().click();
  expect(posts).toHaveLength(0);
  await expect(
    dialog.getByRole("region", { name: /Confirm arrival/i }),
  ).toContainText("Asha Rao");
  await dialog.getByRole("button", { name: /Confirm/i }).click();
  await expect.poll(() => posts.length).toBe(1);
  expect(posts[0].body).toEqual({
    action: "CHECK_IN",
    expectedVersion: 1,
    appointmentId: "apt-1",
  });

  // 2. Call next CHECKED_IN patient (explicit review of named patient & desk confirmation -> confirm)
  await dialog.getByRole("button", { name: "Call next", exact: true }).click();
  await expect(
    dialog.getByRole("button", { name: /Confirm next patient/i }),
  ).toBeDisabled();
  await dialog.getByRole("checkbox").check();
  await expect.poll(() => posts.length).toBe(1);
  await expect(
    dialog.getByRole("region", { name: /Confirm next patient/i }),
  ).toContainText("Asha Rao");
  await dialog.getByRole("button", { name: /Confirm/i }).click();
  await expect.poll(() => posts.length).toBe(2);
  expect(posts[1].body).toEqual({
    action: "CALL_NEXT",
    expectedVersion: 2,
    appointmentId: "apt-1",
  });

  // 3. Complete IN_CONSULTATION patient (review -> confirm)
  await dialog.getByRole("button", { name: "Complete" }).first().click();
  await expect.poll(() => posts.length).toBe(2);
  await dialog.getByRole("button", { name: /Confirm/i }).click();
  await expect.poll(() => posts.length).toBe(3);
  expect(posts[2].body).toEqual({
    action: "COMPLETE",
    expectedVersion: 3,
    appointmentId: "apt-1",
  });

  // 4. Update delay with session version and integer 0..1440 (review -> confirm)
  await dialog.getByLabel(/Delay/i).fill("15");
  await dialog.getByRole("button", { name: "Update delay" }).click();
  await expect.poll(() => posts.length).toBe(3);
  await dialog.getByRole("button", { name: /Confirm/i }).click();
  await expect.poll(() => posts.length).toBe(4);
  expect(posts[3].body).toEqual({
    action: "DELAY",
    expectedVersion: 4,
    delayMinutes: 15,
  });
  // Delayed estimate is shown alongside original slot/schedule
  await expect(dialog.getByText(/Delayed by 15 min/)).toBeVisible();
});

test("Q07 No-show review then confirm sends NO_SHOW with appointment version", async ({
  page,
}) => {
  const { trigger, posts } = await setupQueue(page, {
    role: "RECEPTION",
    mode: "SLOT",
  });

  await trigger.click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "No-show" }).first().click();
  expect(posts).toHaveLength(0);
  await dialog.getByRole("button", { name: /Confirm/i }).click();
  await expect.poll(() => posts.length).toBe(1);
  expect(posts[0].body).toEqual({
    action: "NO_SHOW",
    expectedVersion: 1,
    appointmentId: "apt-1",
  });
});

test("Q06 Q07 Q09 conflict QUEUE_CHANGED refreshes queue for deliberate review with new key", async ({
  page,
}) => {
  const refreshedQueue: QueueView = {
    sessionId: "1",
    version: 5,
    delayMinutes: 0,
    status: "OPEN",
    items: [
      {
        appointmentId: "apt-0",
        displayName: "Devika Menon",
        localRef: "PT-2000",
        tokenNumber: 1,
        slotStart: null,
        version: 4,
        status: "CHECKED_IN",
        canNoShow: false,
      },
      {
        appointmentId: "apt-2",
        displayName: "Bala Nair",
        localRef: "PT-2002",
        tokenNumber: 2,
        slotStart: null,
        version: 2,
        status: "CHECKED_IN",
        canNoShow: false,
      },
    ],
  };

  const { trigger, posts } = await setupQueue(page, {
    role: "RECEPTION",
    mode: "TOKEN",
    postOutcome: {
      type: "conflict",
      code: "QUEUE_CHANGED",
      nextQueue: refreshedQueue,
    },
  });

  await trigger.click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Call next", exact: true }).click();
  await expect(
    dialog.getByRole("button", { name: /Confirm next patient/i }),
  ).toBeDisabled();
  await dialog.getByRole("checkbox").check();
  await dialog.getByRole("button", { name: /Confirm/i }).click();

  await expect(dialog.getByText(/next waiting patient changed/i)).toBeVisible();
  await expect(dialog.getByText("Devika Menon", { exact: true })).toBeVisible();
  await expect.poll(() => posts.length).toBe(1);

  // Deliberate re-review and confirm uses refreshed head and a new Idempotency-Key
  await dialog.getByRole("button", { name: "Call next", exact: true }).click();
  await expect(
    dialog.getByRole("button", { name: /Confirm next patient/i }),
  ).toBeDisabled();
  await dialog.getByRole("checkbox").check();
  await dialog.getByRole("button", { name: /Confirm/i }).click();
  await expect.poll(() => posts.length).toBe(2);
  expect(posts[1].key).not.toBe(posts[0].key);
  expect(posts[1].body).toEqual({
    action: "CALL_NEXT",
    expectedVersion: 4,
    appointmentId: "apt-0",
  });
});

test("Q07 CONSULTATION_ACTIVE conflict shows error without leaking other branch details", async ({
  page,
}) => {
  const { trigger, posts } = await setupQueue(page, {
    role: "RECEPTION",
    mode: "TOKEN",
    postOutcome: {
      type: "conflict",
      code: "CONSULTATION_ACTIVE",
    },
  });

  await trigger.click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Call next", exact: true }).click();
  await expect(
    dialog.getByRole("button", { name: /Confirm next patient/i }),
  ).toBeDisabled();
  await dialog.getByRole("checkbox").check();
  await dialog.getByRole("button", { name: /Confirm/i }).click();

  await expect.poll(() => posts.length).toBe(1);
  await expect(
    dialog.getByText(/active consultation|CONSULTATION_ACTIVE/i),
  ).toBeVisible();
  expect(await dialog.innerText()).not.toMatch(/branch|Dr Anil/i);
});

for (const outcome of ["abort-once", "busy-once"] as const) {
  test(
    "Q06 T15 same-key recovery on " + outcome + " without fresh intent",
    async ({ page }) => {
      const { trigger, posts } = await setupQueue(page, {
        role: "RECEPTION",
        mode: "TOKEN",
        postOutcome: { type: outcome },
      });

      await trigger.click();
      const dialog = page.getByRole("dialog");
      await dialog.getByRole("button", { name: "Check in" }).first().click();
      await dialog.getByRole("button", { name: /Confirm/i }).click();

      await expect.poll(() => posts.length).toBe(1);
      const retry = dialog.getByRole("button", { name: /Retry|Confirm/i });
      await expect(retry).toBeVisible();

      // No automatic fresh intent should fire on its own
      await page.clock.runFor(2000);
      await expect.poll(() => posts.length).toBe(1);

      // Explicit same-key retry preserves Idempotency-Key and payload
      await retry.click();
      await expect.poll(() => posts.length).toBe(2);
      expect(posts[1].key).toBe(posts[0].key);
      expect(posts[1].body).toEqual(posts[0].body);
    },
  );
}

test("Q05 Q07 doctor scope can update delay but cannot check in or mark no-show", async ({
  page,
}) => {
  const { trigger, posts } = await setupQueue(page, {
    role: "DOCTOR",
    mode: "SLOT",
  });

  await trigger.click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("Asha Rao", { exact: true })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Check in" })).toHaveCount(0);
  await expect(dialog.getByRole("button", { name: "No-show" })).toHaveCount(0);

  await dialog.getByLabel(/Delay/i).fill("10");
  await dialog.getByRole("button", { name: "Update delay" }).click();
  await dialog.getByRole("button", { name: /Confirm/i }).click();
  await expect.poll(() => posts.length).toBe(1);
  expect(posts[0].body).toEqual({
    action: "DELAY",
    expectedVersion: 4,
    delayMinutes: 10,
  });
});

test("Q05 polling every 10s while visible and clearing on access loss or lock", async ({
  page,
}) => {
  const { trigger, getCount } = await setupQueue(page, {
    role: "RECEPTION",
    mode: "SLOT",
  });

  await trigger.click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("Asha Rao", { exact: true })).toBeVisible();
  const initialGets = getCount();

  await page.clock.runFor(10_500);
  await expect.poll(getCount).toBeGreaterThan(initialGets);

  // Access loss / lock desk clears queue view immediately
  await page.route("**/auth/logout", (r) =>
    r.fulfill({ json: { loggedOut: true } }),
  );
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Lock desk" }).click();
  await expect(page.getByText("Desk locked")).toBeVisible();
  await expect(page.getByText("Asha Rao")).toHaveCount(0);
});

test("W01 W03 reception keyboard-only check-in, role exclusions, and Escape focus return", async ({
  page,
}) => {
  const { trigger, posts } = await setupQueue(page, {
    role: "RECEPTION",
    mode: "SLOT",
  });

  await expect(
    page.getByRole("button", { name: "Patients", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Doctors", exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Team", exact: true }),
  ).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Add session" })).toHaveCount(
    0,
  );

  await tabTo(page, trigger);
  await page.keyboard.press("Enter");

  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(
    dialog.getByRole("button", { name: "Close queue" }),
  ).toBeFocused();
  await expect(dialog.getByText(/Desk view/)).toBeVisible();
  await expect(
    dialog.getByRole("button", { name: "Pause session" }),
  ).toHaveCount(0);
  await expect(
    dialog.getByRole("button", { name: "Resume session" }),
  ).toHaveCount(0);
  await expect(
    dialog.getByRole("button", { name: "Close session" }),
  ).toHaveCount(0);

  const checkIn = dialog.getByRole("button", { name: "Check in" }).first();
  await expect(checkIn).toBeEnabled();
  await tabTo(page, checkIn);
  await page.keyboard.press("Enter");
  expect(posts).toHaveLength(0);

  await page.keyboard.press("Escape");
  await expect(
    dialog.getByRole("region", { name: /Confirm arrival/i }),
  ).toHaveCount(0);
  expect(posts).toHaveLength(0);
  await expect(checkIn).toBeFocused();

  await tabTo(page, checkIn);
  await page.keyboard.press("Enter");
  const confirm = dialog.getByRole("button", { name: /Confirm arrival/i });
  await expect(confirm).toBeEnabled();
  await tabTo(page, confirm);
  await page.keyboard.press("Enter");
  await expect.poll(() => posts.length).toBe(1);
  expect(posts[0].body).toEqual({
    action: "CHECK_IN",
    expectedVersion: 1,
    appointmentId: "apt-1",
  });

  await expect(dialog.getByRole("listitem").first()).toContainText(
    "Checked in",
  );
  await page.keyboard.press("Escape"); // after the committed queue refresh
  await expect(dialog).toHaveCount(0);
  await expect(trigger).toBeFocused();
});

test("W02 W03 doctor keyboard-only call next and complete, role exclusions, and Escape focus return", async ({ page }, info) => {
  const { trigger, posts } = await setupQueue(page, {
    role: "DOCTOR",
    mode: "SLOT",
  });

  await expect(
    page.getByRole("button", { name: "Schedule", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Account", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Patients", exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Doctors", exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Team", exact: true }),
  ).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Add session" })).toHaveCount(
    0,
  );
  await expect(page.getByRole("button", { name: /Book with/ })).toHaveCount(0);

  await tabTo(page, trigger);
  await page.keyboard.press("Enter");

  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(
    dialog.getByRole("button", { name: "Close queue" }),
  ).toBeFocused();
  await expect(dialog.getByText(/Doctor view/)).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Check in" })).toHaveCount(0);
  await expect(dialog.getByRole("button", { name: "No-show" })).toHaveCount(0);
  await expect(dialog.getByRole("button", { name: "Reschedule" })).toHaveCount(
    0,
  );
  await expect(
    dialog.getByRole("button", { name: "Cancel visit" }),
  ).toHaveCount(0);
  await expect(
    dialog.getByRole("button", { name: "Pause session" }),
  ).toHaveCount(0);
  await expect(
    dialog.getByRole("button", { name: "Resume session" }),
  ).toHaveCount(0);
  await expect(
    dialog.getByRole("button", { name: "Close session" }),
  ).toHaveCount(0);

  const callNext = dialog.getByRole("button", {
    name: "Call next",
    exact: true,
  });
  await expect(callNext).toBeEnabled();
  await tabTo(page, callNext);
  await page.keyboard.press("Enter");
  await expect(dialog.getByRole("checkbox")).toHaveCount(0);
  expect(posts).toHaveLength(0);

  const confirmCall = dialog.getByRole("button", {
    name: /Confirm next patient/i,
  });
  await expect(confirmCall).toBeEnabled();
  await tabTo(page, confirmCall);
  await page.keyboard.press("Enter");
  await expect.poll(() => posts.length).toBe(1);
  expect(posts[0].body).toEqual({
    action: "CALL_NEXT",
    expectedVersion: 2,
    appointmentId: "apt-2",
  });

  const complete = dialog.getByRole("button", { name: "Complete" }).first();
  await expect(complete).toBeEnabled();
  await expect(complete).toBeFocused();
  await page.screenshot({path: info.outputPath("doctor-active.png")});
  await tabTo(page, complete);
  await page.keyboard.press("Enter");

  const confirmComplete = dialog.getByRole("button", {
    name: /Confirm visit finished/i,
  });
  await expect(confirmComplete).toBeEnabled();
  await tabTo(page, confirmComplete);
  await page.keyboard.press("Enter");
  await expect.poll(() => posts.length).toBe(2);
  expect(posts[1].body).toEqual({
    action: "COMPLETE",
    expectedVersion: 3,
    appointmentId: "apt-2",
  });

  await expect(
    dialog.getByRole("listitem").filter({ hasText: "Bala Nair" }),
  ).toContainText("Completed");
  await page.keyboard.press("Escape"); // after the committed queue refresh
  await expect(dialog).toHaveCount(0);
  await expect(trigger).toBeFocused();
});

for (const [width, height] of [
  [390, 844],
  [768, 1024],
  [1440, 900],
] as const) {
  test(
    "W03 Q05 Q09 responsive light/dark layout, long name, and keyboard flow at " +
      width,
    async ({ page }, info) => {
      await page.setViewportSize({ width, height });
      const longName =
        "Thiruvananthapuram Subramanian Venkataramanan-Krishnamurthy";
      const items = makeDefaultItems("SLOT").slice(0, 2);
      items[0] = { ...items[0], displayName: longName };

      const { trigger, posts } = await setupQueue(page, {
        role: "RECEPTION",
        mode: "SLOT",
        initialQueue: {
          sessionId: "1",
          version: 4,
          delayMinutes: 0,
          status: "OPEN",
          items,
        },
      });

      await tabTo(page, trigger);
      await page.keyboard.press("Enter");

      const dialog = page.getByRole("dialog");
      await expect(dialog).toBeVisible();
      await expect(dialog.getByText(longName, { exact: true })).toBeVisible();
      await page.evaluate(() => document.fonts.ready);

      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBe(width);
      expect(
        await dialog.evaluate(
          (el) =>
            el.scrollWidth <= el.clientWidth &&
            el.getBoundingClientRect().right <= window.innerWidth,
        ),
      ).toBe(true);

      await page.screenshot({
        path: info.outputPath(`queue-${width}-light.png`),
      });
      await page.emulateMedia({ colorScheme: "dark" });
      await page.screenshot({
        path: info.outputPath(`queue-${width}-dark.png`),
      });

      const checkIn = dialog.getByRole("button", { name: "Check in" }).first();
      await expect(checkIn).toBeEnabled();
      await tabTo(page, checkIn);
      await page.keyboard.press("Enter");
      expect(posts).toHaveLength(0);

      await page.keyboard.press("Escape");
      expect(posts).toHaveLength(0);

      await tabTo(page, checkIn);
      await page.keyboard.press("Enter");
      const confirm = dialog.getByRole("button", {
        name: /Confirm arrival/i,
      });
      await expect(confirm).toBeEnabled();
      await tabTo(page, confirm);
      await page.keyboard.press("Enter");
      await expect.poll(() => posts.length).toBe(1);

      await expect(dialog.getByRole("listitem").first()).toContainText(
        "Checked in",
      );
      await page.keyboard.press("Escape"); // after the committed queue refresh
      await expect(dialog).toHaveCount(0);
      await expect(trigger).toBeFocused();
    },
  );
}

test("W03 doctor polling announces a new arrival without taking focus, then clears on denial", async ({
  page,
}) => {
  const { trigger } = await setupQueue(page, { role: "DOCTOR" });
  await trigger.click();
  const dialog = page.getByRole("dialog");
  const delay = dialog.getByLabel("Session delay (minutes)");
  await expect(delay).toBeEnabled();
  await tabTo(page, delay);
  await page.route("**/sessions/1/queue", (r) =>
    r.fulfill({
      json: {
        sessionId: "1",
        version: 5,
        delayMinutes: 15,
        status: "OPEN",
        items: makeDefaultItems("SLOT")
          .slice(0, 2)
          .map((item) => ({ ...item, status: "CHECKED_IN", version: 2 })),
      },
    }),
  );
  await page.clock.runFor(10500);
  await expect(dialog.locator(".queue-live")).toContainText("Queue updated");
  await expect(delay).toBeFocused();
  await expect(delay).toHaveValue("15");
  await page.route("**/sessions/1/queue", (r) =>
    r.fulfill({ status: 403, json: { error: { code: "ACCESS_DENIED" } } }),
  );
  await page.clock.runFor(10500);
  await expect(page.getByText("Asha Rao", { exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Call next" })).toHaveCount(0);
});

test("R3 return from payments to the same queue without posting", async ({page})=>{
  const {trigger,setQueue,posts}=await setupQueue(page);
  const item = {...makeDefaultItems("SLOT")[0],paymentHint:"Payment due"};
  setQueue({sessionId:"1",version:4,delayMinutes:0,status:"OPEN",items:[item]});
  await page.route("**/payments?sessionId=1", r=>r.fulfill({json:{items:[]}}));
  await trigger.click();
  await page.getByRole("button",{name:"Collect payment"}).click();
  await expect(page.getByText("This session",{exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Back to queue"}).click();
  await expect(page.getByRole("dialog")).toContainText("Asha Rao");
  expect(posts).toHaveLength(0);
});

test("R6 future appointments omit unused live controls", async ({page})=>{
  const {trigger,setQueue}=await setupQueue(page);
  setQueue({sessionId:"1",version:4,delayMinutes:0,status:"OPEN",items:[makeDefaultItems("SLOT")[0]]});
  await page.getByRole("button",{name:"Next day"}).click();
  await expect(trigger).toHaveText("Appointments");
  await trigger.click();
  await expect(page.getByRole("dialog",{name:"Appointments"})).toContainText("Asha Rao");
  await expect(page.getByRole("button",{name:"Call next"})).toHaveCount(0);
  await expect(page.getByRole("button",{name:"Reschedule"})).toBeVisible();
});
