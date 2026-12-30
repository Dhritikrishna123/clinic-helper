import { test, expect, type Page } from "@playwright/test";
import { signIn } from "./desk-fixture";

type QueueItem = {
  appointmentId: string;
  displayName: string;
  localRef: string;
  tokenNumber: number | null;
  slotStart: string | null;
  version: number;
  status:
    | "CONFIRMED"
    | "CHECKED_IN"
    | "IN_CONSULTATION"
    | "COMPLETED"
    | "NO_SHOW"
    | "CANCELLED"
    | "RESCHEDULED";
  canNoShow: boolean;
};

type QueueView = {
  sessionId: string;
  version: number;
  delayMinutes: number;
  status: "OPEN" | "PAUSED" | "CLOSED";
  items: QueueItem[];
};

type MutationRecord = {
  key: string;
  url: string;
  body: Record<string, unknown>;
};

type ChangesSetupOptions = {
  role?: "OWNER" | "RECEPTION" | "DOCTOR";
  mode?: "SLOT" | "TOKEN";
  remainingCapacity?: number;
  initialQueue?: QueueView;
  mutationOutcome?:
    | {
        type: "conflict";
        code:
          | "KEY_EXPIRED"
          | "VERSION_CONFLICT"
          | "SLOT_TAKEN"
          | "FEE_CHANGED"
          | "UNCHANGED_TARGET"
          | "UNRESOLVED_VISITS"
          | "LEAVE_OVERLAP";
      }
    | { type: "abort-once" }
    | { type: "busy-once" }
    | { type: "unauthorized" };
};

const slot0900 = "2030-10-10T09:00:00+05:30";
const slot0915 = "2030-10-10T09:15:00+05:30";
const slot0930 = "2030-10-10T09:30:00+05:30";
const slot1000 = "2030-10-10T10:00:00+05:30";

function makeDefaultItems(mode: "SLOT" | "TOKEN"): QueueItem[] {
  return [
    {
      appointmentId: "apt-1",
      displayName: "Asha Rao",
      localRef: "PT-2001",
      tokenNumber: mode === "TOKEN" ? 1 : null,
      slotStart: mode === "SLOT" ? slot0900 : null,
      version: 1,
      status: "CONFIRMED",
      canNoShow: true,
    },
    {
      appointmentId: "apt-2",
      displayName: "Bala Nair",
      localRef: "PT-2002",
      tokenNumber: mode === "TOKEN" ? 2 : null,
      slotStart: mode === "SLOT" ? slot0915 : null,
      version: 2,
      status: "CHECKED_IN",
      canNoShow: false,
    },
    {
      appointmentId: "apt-3",
      displayName: "Chitra Sen",
      localRef: "PT-2003",
      tokenNumber: mode === "TOKEN" ? 3 : null,
      slotStart: mode === "SLOT" ? slot0930 : null,
      version: 3,
      status: "IN_CONSULTATION",
      canNoShow: false,
    },
  ];
}

async function setupChanges(page: Page, options: ChangesSetupOptions = {}) {
  const role = options.role ?? "OWNER";
  const mode = options.mode ?? "SLOT";
  const remainingCapacity = options.remainingCapacity ?? 7;

  let currentQueue: QueueView = options.initialQueue
    ? structuredClone(options.initialQueue)
    : {
        sessionId: "1",
        version: 4,
        delayMinutes: 0,
        status: "OPEN",
        items: makeDefaultItems(mode),
      };

  const mutations: MutationRecord[] = [];
  const availabilityUrls: string[] = [];
  let failureConsumed = false;

  await page.clock.install({ time: new Date("2030-10-10T09:10:00+05:30") });
  await signIn(page, role, mode, remainingCapacity);

  // Override desk?day=* to support destination day selection and live session status
  await page.route("**/desk?day=*", (route) => {
    const url = new URL(route.request().url());
    const day = url.searchParams.get("day");
    if (day === "2030-10-11") {
      return route.fulfill({
        json: {
          sessions: [
            {
              sessionId: "3",
              practitioner: "Dr Mira Sen",
              startsAt: "2030-10-11T09:00:00+05:30",
              endsAt: "2030-10-11T12:00:00+05:30",
              mode: "TOKEN",
              capacity: 12,
              remainingCapacity: 5,
              status: "OPEN",
            },
          ],
        },
      });
    }
    return route.fulfill({
      json: {
        sessions: [
          {
            sessionId: "1",
            practitioner: "Dr Mira Sen",
            startsAt: "2030-10-10T09:00:00+05:30",
            endsAt: "2030-10-10T11:30:00+05:30",
            mode,
            capacity: 10,
            remainingCapacity,
            status: currentQueue.status,
          },
          {
            sessionId: "2",
            practitioner: "Dr Anil Das",
            startsAt: "2030-10-10T15:30:00+05:30",
            endsAt: "2030-10-10T17:30:00+05:30",
            mode: "TOKEN",
            capacity: 18,
            remainingCapacity: 3,
            status: "OPEN",
          },
        ].slice(0, role === "DOCTOR" ? 1 : 2),
      },
    });
  });

  await page.route("**/sessions/*/queue", (route) => {
    if (route.request().method() === "GET") {
      return route.fulfill({ json: currentQueue });
    }
    return route.continue();
  });

  await page.route("**/sessions/*/availability*", (route) => {
    const reqUrl = route.request().url();
    availabilityUrls.push(reqUrl);
    const parsed = new URL(reqUrl);
    const sessionId = parsed.pathname.split("/").slice(-2, -1)[0];
    const replacementFor = parsed.searchParams.get("replacementFor");

    if (sessionId === "1") {
      return route.fulfill({
        json: {
          sessionId: "1",
          mode,
          status: currentQueue.status,
          remainingCapacity,
          feePaise: 45000,
          slotStarts: replacementFor
            ? [slot1000]
            : remainingCapacity > 0
              ? [slot1000]
              : [],
        },
      });
    }
    return route.fulfill({
      json: {
        sessionId,
        mode: "TOKEN",
        status: "OPEN",
        remainingCapacity: 5,
        feePaise: 0,
        slotStarts: [],
      },
    });
  });

  async function handleOutcome(
    route: Parameters<Parameters<Page["route"]>[1]>[0],
    record: MutationRecord,
  ) {
    mutations.push(record);
    if (!failureConsumed && options.mutationOutcome) {
      failureConsumed = true;
      const outcome = options.mutationOutcome;
      if (outcome.type === "abort-once") {
        await route.abort("failed");
        return true;
      }
      if (outcome.type === "busy-once") {
        await route.fulfill({
          status: 503,
          headers: { "Retry-After": "1" },
          json: { error: { code: "RESOURCE_BUSY" } },
        });
        return true;
      }
      if (outcome.type === "unauthorized") {
        await route.fulfill({
          status: 403,
          json: { error: { code: "ACCESS_DENIED" } },
        });
        return true;
      }
      if (outcome.type === "conflict") {
        await route.fulfill({
          status: 409,
          json: { error: { code: outcome.code } },
        });
        return true;
      }
    }
    return false;
  }

  await page.route("**/appointments/*/transitions", async (route) => {
    const req = route.request();
    const headers = req.headers();
    const body = req.postDataJSON() as Record<string, unknown>;
    expect(headers["x-csrf-token"]).toBe("scope");
    expect(headers["idempotency-key"]).toBeTruthy();

    if (
      await handleOutcome(route, {
        key: headers["idempotency-key"],
        url: req.url(),
        body,
      })
    ) {
      return;
    }

    const appointmentId = new URL(req.url()).pathname
      .split("/")
      .slice(-2, -1)[0];
    let nextVersion = 1;
    currentQueue = {
      ...currentQueue,
      items: currentQueue.items.filter((item) => {
        if (item.appointmentId === appointmentId) {
          nextVersion = item.version + 1;
          return false;
        }
        return true;
      }),
    };

    return route.fulfill({
      status: 200,
      json: {
        appointmentId,
        status: "CANCELLED",
        version: nextVersion,
      },
    });
  });

  await page.route("**/appointments/*/reschedule", async (route) => {
    const req = route.request();
    const headers = req.headers();
    const body = req.postDataJSON() as Record<string, unknown>;
    expect(headers["x-csrf-token"]).toBe("scope");
    expect(headers["idempotency-key"]).toBeTruthy();

    if (
      await handleOutcome(route, {
        key: headers["idempotency-key"],
        url: req.url(),
        body,
      })
    ) {
      return;
    }

    const appointmentId = new URL(req.url()).pathname
      .split("/")
      .slice(-2, -1)[0];
    const targetSessionId = String(body.sessionId);
    const isSlot = typeof body.slotStart === "string";

    currentQueue = {
      ...currentQueue,
      items: currentQueue.items.filter(
        (item) => item.appointmentId !== appointmentId,
      ),
    };

    return route.fulfill({
      status: 200,
      headers: { "X-Appointment-Status": "CONFIRMED" },
      json: {
        previousAppointmentId: appointmentId,
        appointmentId: "apt-new-1",
        sessionId: targetSessionId,
        status: "CONFIRMED",
        version: 1,
        feePaise: Number(body.expectedFeePaise ?? 0),
        tokenNumber: isSlot ? null : 6,
        slotStart: isSlot ? body.slotStart : null,
      },
    });
  });

  await page.route("**/sessions/*", async (route) => {
    const req = route.request();
    if (req.method() !== "PATCH") {
      return route.continue();
    }
    const headers = req.headers();
    const body = req.postDataJSON() as Record<string, unknown>;
    expect(headers["x-csrf-token"]).toBe("scope");
    expect(headers["idempotency-key"]).toBeTruthy();

    if (
      await handleOutcome(route, {
        key: headers["idempotency-key"],
        url: req.url(),
        body,
      })
    ) {
      return;
    }

    const nextStatus = String(body.status) as QueueView["status"];
    currentQueue = {
      ...currentQueue,
      status: nextStatus,
      version: currentQueue.version + 1,
    };

    return route.fulfill({
      status: 200,
      json: {
        sessionId: currentQueue.sessionId,
        status: currentQueue.status,
        version: currentQueue.version,
      },
    });
  });

  const trigger = page.getByRole("button", {
    name: /Queue for Dr Mira Sen at/,
  });
  await expect(trigger).toBeEnabled();

  return { trigger, mutations, availabilityUrls };
}

test("R01 Cancel CONFIRMED visit opens second native dialog with explicit reason", async ({
  page,
}) => {
  const { trigger, mutations } = await setupChanges(page, {
    role: "RECEPTION",
  });

  await trigger.click();
  const queueDialog = page.getByRole("dialog").first();
  await expect(queueDialog).toBeVisible();

  await queueDialog
    .getByRole("button", { name: "Cancel visit" })
    .first()
    .click();
  const changesDialog = page.getByRole("dialog").nth(1);
  await expect(changesDialog).toBeVisible();
  await expect(changesDialog).toContainText("Asha Rao");
  expect(mutations).toHaveLength(0);

  await changesDialog.getByLabel(/Reason/i).selectOption("PATIENT_REQUEST");
  await changesDialog.getByRole("button", { name: /Confirm/i }).click();

  await expect.poll(() => mutations.length).toBe(1);
  expect(mutations[0].url).toContain("/appointments/apt-1/transitions");
  expect(mutations[0].body).toEqual({
    targetStatus: "CANCELLED",
    expectedVersion: 1,
    reason: "PATIENT_REQUEST",
  });
});

test("R01 Cancel CHECKED_IN permits only LEFT_BEFORE_CALL and active care has no change actions", async ({
  page,
}) => {
  const { trigger, mutations } = await setupChanges(page, {
    role: "OWNER",
  });

  await trigger.click();
  const queueDialog = page.getByRole("dialog").first();
  await expect(
    queueDialog.getByText("Chitra Sen", { exact: true }),
  ).toBeVisible();

  // Only CONFIRMED (apt-1) and CHECKED_IN (apt-2) show Cancel visit / Reschedule
  await expect(
    queueDialog.getByRole("button", { name: "Cancel visit" }),
  ).toHaveCount(2);
  await expect(
    queueDialog.getByRole("button", { name: "Reschedule" }),
  ).toHaveCount(2);

  await queueDialog
    .getByRole("button", { name: "Cancel visit" })
    .nth(1)
    .click();
  const changesDialog = page.getByRole("dialog").nth(1);
  await expect(changesDialog).toContainText("Bala Nair");

  const reasonSelect = changesDialog.getByLabel(/Reason/i);
  await expect(reasonSelect.locator("option")).toHaveCount(1);
  await reasonSelect.selectOption("LEFT_BEFORE_CALL");
  await changesDialog.getByRole("button", { name: /Confirm/i }).click();

  await expect.poll(() => mutations.length).toBe(1);
  expect(mutations[0].url).toContain("/appointments/apt-2/transitions");
  expect(mutations[0].body).toEqual({
    targetStatus: "CANCELLED",
    expectedVersion: 2,
    reason: "LEFT_BEFORE_CALL",
  });
});

test("R01 Reschedule same-session SLOT at ceiling uses replacementFor and shows MoveResult", async ({
  page,
}, info) => {
  const { trigger, mutations, availabilityUrls } = await setupChanges(page, {
    role: "RECEPTION",
    mode: "SLOT",
    remainingCapacity: 0,
  });

  await trigger.click();
  const queueDialog = page.getByRole("dialog").first();
  await queueDialog.getByRole("button", { name: "Reschedule" }).first().click();

  const changesDialog = page.getByRole("dialog").nth(1);
  await expect(changesDialog).toBeVisible();
  await expect(changesDialog).toContainText("Asha Rao");

  await expect(changesDialog.getByLabel(/Session/i)).toHaveValue("1");
  await expect
    .poll(() =>
      availabilityUrls.some((u) => u.includes("replacementFor=apt-1")),
    )
    .toBe(true);

  await changesDialog.getByLabel(/New time/i).selectOption(slot1000);
  await expect(changesDialog).toContainText("Dr Mira Sen");
  await expect(changesDialog).toContainText(/450/);
  await page.screenshot({ path: info.outputPath("changes-move.png") });

  await changesDialog.getByRole("button", { name: /Confirm/i }).click();
  await expect.poll(() => mutations.length).toBe(1);
  expect(mutations[0].url).toContain("/appointments/apt-1/reschedule");
  expect(mutations[0].body).toEqual({
    expectedVersion: 1,
    sessionId: "1",
    expectedFeePaise: 45000,
    slotStart: slot1000,
  });
  await changesDialog.getByText("Full booking IDs").click();
  await expect(changesDialog.getByText("apt-new-1", {exact:true})).toBeVisible();
});

test("R01 Reschedule to another day TOKEN session sends zero fee without slotStart", async ({
  page,
}) => {
  const { trigger, mutations } = await setupChanges(page, {
    role: "OWNER",
    mode: "SLOT",
  });

  await trigger.click();
  const queueDialog = page.getByRole("dialog").first();
  await queueDialog.getByRole("button", { name: "Reschedule" }).first().click();

  const changesDialog = page.getByRole("dialog").nth(1);
  await changesDialog.getByLabel(/Day|Date/i).fill("2030-10-11");
  await changesDialog.getByLabel(/Session/i).selectOption("3");
  await expect(changesDialog).toContainText(/0/);

  await changesDialog.getByRole("button", { name: /Confirm/i }).click();
  await expect.poll(() => mutations.length).toBe(1);
  expect(mutations[0].body).toEqual({
    expectedVersion: 1,
    sessionId: "3",
    expectedFeePaise: 0,
  });
});

test("R02 OWNER can Pause, Resume, and Close session while non-owners cannot", async ({
  page,
}) => {
  const { trigger, mutations } = await setupChanges(page, {
    role: "OWNER",
    initialQueue: {
      sessionId: "1",
      version: 4,
      delayMinutes: 0,
      status: "OPEN",
      items: [
        {
          appointmentId: "apt-1",
          displayName: "Asha Rao",
          localRef: "PT-2001",
          tokenNumber: null,
          slotStart: slot0900,
          version: 1,
          status: "CONFIRMED",
          canNoShow: true,
        },
      ],
    },
  });

  await trigger.click();
  const queueDialog = page.getByRole("dialog").first();

  // Pause session
  await queueDialog.getByRole("button", { name: "Pause session" }).click();
  const changesDialog = page.getByRole("dialog").nth(1);
  await expect(changesDialog).toBeVisible();
  await changesDialog.getByRole("button", { name: /Confirm/i }).click();
  await expect.poll(() => mutations.length).toBe(1);
  expect(mutations[0].body).toEqual({ expectedVersion: 4, status: "PAUSED" });

  // Cancel & Reschedule remain available while paused
  await expect(
    queueDialog.getByRole("button", { name: "Cancel visit" }),
  ).toHaveCount(1);
  await expect(
    queueDialog.getByRole("button", { name: "Reschedule" }),
  ).toHaveCount(1);

  // Resume session
  await queueDialog.getByRole("button", { name: "Resume session" }).click();
  await changesDialog.getByRole("button", { name: /Confirm/i }).click();
  await expect.poll(() => mutations.length).toBe(2);
  expect(mutations[1].body).toEqual({ expectedVersion: 5, status: "OPEN" });

  // Close session
  await queueDialog.getByRole("button", { name: "Close session" }).click();
  await changesDialog.getByRole("button", { name: /Confirm/i }).click();
  await expect.poll(() => mutations.length).toBe(3);
  expect(mutations[2].body).toEqual({ expectedVersion: 6, status: "CLOSED" });
});

test("R02 RECEPTION does not see Pause, Resume, or Close session controls", async ({
  page,
}) => {
  const { trigger } = await setupChanges(page, { role: "RECEPTION" });

  await trigger.click();
  const queueDialog = page.getByRole("dialog").first();
  await expect(
    queueDialog.getByRole("button", { name: /Pause session/i }),
  ).toHaveCount(0);
  await expect(
    queueDialog.getByRole("button", { name: /Resume session/i }),
  ).toHaveCount(0);
  await expect(
    queueDialog.getByRole("button", { name: /Close session/i }),
  ).toHaveCount(0);
});

test("R01 R03 conflict on reschedule preserves original and requires new key on next review", async ({
  page,
}) => {
  const { trigger, mutations } = await setupChanges(page, {
    role: "RECEPTION",
    mode: "SLOT",
    mutationOutcome: { type: "conflict", code: "SLOT_TAKEN" },
  });

  await trigger.click();
  const queueDialog = page.getByRole("dialog").first();
  await queueDialog.getByRole("button", { name: "Reschedule" }).first().click();

  const changesDialog = page.getByRole("dialog").nth(1);
  await changesDialog.getByLabel(/Session/i).selectOption("1");
  await changesDialog.getByLabel(/New time/i).selectOption(slot1000);
  await changesDialog.getByRole("button", { name: /Confirm/i }).click();

  await expect.poll(() => mutations.length).toBe(1);
  await expect(changesDialog).toContainText(/occupied|SLOT_TAKEN/i);
  await expect(queueDialog.getByText("Asha Rao")).toBeVisible();

  await changesDialog.getByRole("button", { name: /Confirm/i }).click();
  await expect.poll(() => mutations.length).toBe(2);
  expect(mutations[1].key).not.toBe(mutations[0].key);
});

for (const outcome of ["abort-once", "busy-once"] as const) {
  test(
    "R03 same-key retry on " + outcome + " without automatic fresh intent",
    async ({ page }) => {
      const { trigger, mutations } = await setupChanges(page, {
        role: "OWNER",
        mutationOutcome: { type: outcome },
      });

      await trigger.click();
      const queueDialog = page.getByRole("dialog").first();
      await queueDialog.getByRole("button", { name: "Pause session" }).click();

      const changesDialog = page.getByRole("dialog").nth(1);
      await changesDialog.getByRole("button", { name: /Confirm/i }).click();
      await expect.poll(() => mutations.length).toBe(1);

      const retry = changesDialog.getByRole("button", {
        name: "Retry same action",
      });
      await expect(retry).toBeVisible();

      await page.clock.runFor(2000);
      await expect.poll(() => mutations.length).toBe(1);

      await retry.click();
      await expect.poll(() => mutations.length).toBe(2);
      expect(mutations[1].key).toBe(mutations[0].key);
      expect(mutations[1].body).toEqual(mutations[0].body);
    },
  );
}

test("R03 scope loss on 403 clears dialog and stores no patient data", async ({
  page,
}) => {
  const { trigger, mutations } = await setupChanges(page, {
    role: "RECEPTION",
    mutationOutcome: { type: "unauthorized" },
  });

  await trigger.click();
  const queueDialog = page.getByRole("dialog").first();
  await queueDialog
    .getByRole("button", { name: "Cancel visit" })
    .first()
    .click();

  const changesDialog = page.getByRole("dialog").nth(1);
  await changesDialog.getByLabel(/Reason/i).selectOption("PATIENT_REQUEST");
  await changesDialog.getByRole("button", { name: /Confirm/i }).click();

  await expect.poll(() => mutations.length).toBe(1);
  await expect(changesDialog).toBeHidden();

  const stored = await page.evaluate(() =>
    JSON.stringify({ ...sessionStorage, ...localStorage }),
  );
  for (const sensitive of ["Asha Rao", "PT-2001", "apt-1"]) {
    expect(stored).not.toContain(sensitive);
  }
});

for (const width of [390, 1440]) {
  test(
    "R03 keyboard flow and layout screenshot at " + width,
    async ({ page }, info) => {
      await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
      const { trigger, mutations } = await setupChanges(page, {
        role: "OWNER",
        mode: "SLOT",
      });

      await trigger.focus();
      await page.keyboard.press("Enter");
      const queueDialog = page.getByRole("dialog").first();
      await expect(queueDialog).toBeVisible();

      const pauseBtn = queueDialog.getByRole("button", {
        name: "Pause session",
      });
      await pauseBtn.focus();
      await page.keyboard.press("Enter");

      const changesDialog = page.getByRole("dialog").nth(1);
      await expect(changesDialog).toBeVisible();
      await page.evaluate(() => document.fonts.ready);

      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBe(width);
      expect(
        await changesDialog.evaluate(
          (el) =>
            el.scrollWidth <= el.clientWidth &&
            el.getBoundingClientRect().right <= window.innerWidth,
        ),
      ).toBe(true);

      await page.screenshot({
        path: info.outputPath(
          `changes-${width === 390 ? "mobile" : "desktop"}.png`,
        ),
      });

      await page.keyboard.press("Escape");
      expect(mutations).toHaveLength(0);

      await pauseBtn.focus();
      await page.keyboard.press("Enter");
      const confirmBtn = changesDialog.getByRole("button", {
        name: /Confirm/i,
      });
      await confirmBtn.focus();
      await page.keyboard.press("Enter");
      await expect.poll(() => mutations.length).toBe(1);
    },
  );
}

test("R03 expired receipt refreshes the queue and closes without resending", async ({
  page,
}) => {
  const { trigger, mutations } = await setupChanges(page, {
    role: "OWNER",
    mutationOutcome: { type: "conflict", code: "KEY_EXPIRED" },
  });
  await trigger.click();
  const queue = page.getByRole("dialog").first();
  await queue.getByRole("button", { name: "Pause session" }).click();
  const change = page.getByRole("dialog").nth(1);
  await change.getByRole("button", { name: /Confirm/i }).click();
  await change.getByRole("button", { name: "Refresh and close" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(1);
  await expect(
    queue.getByRole("button", { name: "Pause session" }),
  ).toBeVisible();
  expect(mutations).toHaveLength(1);
});
