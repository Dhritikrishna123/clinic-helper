import { test, expect, type Locator, type Page } from "@playwright/test";
import { signIn } from "./desk-fixture";

type Visit = {
  appointmentId: string;
  appointmentVersion: number;
  displayName: string;
  localRef: string;
  practitioner: string;
  status: string;
  feePaise: number;
  state:
    | "UNTRACKED"
    | "FREE"
    | "DUE"
    | "VOID"
    | "PAID"
    | "REQUESTED"
    | "APPROVED"
    | "RETURNING"
    | "REVIEW"
    | "REVERSED";
  version: number;
  timing: "BEFORE_CONSULTATION" | "AFTER_CONSULTATION" | "FLEXIBLE";
  methods: string[];
  canRequest: boolean;
  canApprove: boolean;
  allowAlternate: boolean;
  method: string | null;
  receipt: string | null;
  reason: string | null;
  claimId: string | null;
  refundReceipt: string | null;
};

type PostRecord = { key: string; url: string; body: Record<string, unknown> };

const DEFAULT_POLICY = {
  enabled: true,
  timing: "BEFORE_CONSULTATION",
  methods: ["CASH", "UPI"],
  ownerOnly: false,
  allowAlternate: false,
  dual: false,
  evidence: false,
  split: { mode: "OFF", value: 0 },
};

function makeVisit(overrides: Partial<Visit> = {}): Visit {
  return {
    appointmentId: "apt-1",
    appointmentVersion: 1,
    displayName: "Asha Rao",
    localRef: "PT-2001",
    practitioner: "Dr Mira Sen",
    status: "CHECKED_IN",
    feePaise: 40000,
    state: "DUE",
    version: 0,
    timing: "BEFORE_CONSULTATION",
    methods: ["CASH", "UPI"],
    canRequest: true,
    canApprove: true,
    allowAlternate: true,
    method: null,
    receipt: null,
    reason: null,
    claimId: null,
    refundReceipt: null,
    ...overrides,
  };
}

async function tabTo(page: Page, target: Locator, maxTabs = 50) {
  for (let i = 0; i < maxTabs; i++) {
    if (await target.evaluate((el) => el === document.activeElement)) return;
    await page.keyboard.press("Tab");
  }
  await expect(target).toBeFocused();
}

async function setupFinance(
  page: Page,
  opts: {
    role?: "OWNER" | "RECEPTION" | "DOCTOR";
    visits?: Visit[];
    postHook?: (
      reqIndex: number,
      body: Record<string, unknown>,
    ) => { status: number; json?: unknown; abort?: boolean } | null;
    getHook?: (reqIndex: number) => { status: number; json: unknown } | null;
  } = {},
) {
  const role = opts.role ?? "OWNER";
  let visits: Visit[] = structuredClone(opts.visits ?? [makeVisit()]);
  let settings = {
    version: 1,
    clinic: structuredClone(DEFAULT_POLICY),
    branch: {} as Record<string, unknown>,
    doctors: {} as Record<string, { mode: string; value: number }>,
  };
  const posts: PostRecord[] = [];
  let getCount = 0;

  await page.route("**/payments/settings", async (route) => {
    const req = route.request();
    if (req.method() === "GET") return route.fulfill({ json: settings });
    if (req.method() === "POST") {
      expect(req.headers()["x-csrf-token"]).toBe("scope");
      expect(req.headers()["idempotency-key"]).toBeTruthy();
      const body = req.postDataJSON() as Record<string, unknown>;
      posts.push({
        key: req.headers()["idempotency-key"],
        url: req.url(),
        body,
      });
      settings = {
        ...settings,
        version: settings.version + 1,
        clinic:
          body.scope === "CLINIC"
            ? (body.values as typeof settings.clinic)
            : settings.clinic,
        branch:
          body.scope === "BRANCH"
            ? (body.values as Record<string, unknown>)
            : settings.branch,
        doctors:
          body.scope === "DOCTOR"
            ? body.values === null
              ? {}
              : {
                  ...settings.doctors,
                  [String(body.engagementId)]: body.values as {
                    mode: string;
                    value: number;
                  },
                }
            : settings.doctors,
      };
      return route.fulfill({
        json: {
          id: "change-" + settings.version,
          action: "SETTINGS",
          version: settings.version,
        },
      });
    }
    return route.continue();
  });

  await page.route("**/payments/report?day=*", async (route) => {
    const day =
      new URL(route.request().url()).searchParams.get("day") ?? "2030-10-10";
    return route.fulfill({
      json: {
        day,
        rows: [
          {
            practitioner: "Dr Mira Sen",
            visits: 2,
            completed: 1,
            bookedPaise: 80000,
            outstandingPaise: 40000,
            collectedPaise: 40000,
            reversedPaise: 0,
            netPaise: 40000,
            doctorPaise: 28000,
            clinicPaise: 12000,
            unallocatedPaise: 0,
            unearnedPaise: 0,
            reviewCount: 1,
          },
        ],
        total: {
          practitioner: "Total",
          visits: 2,
          completed: 1,
          bookedPaise: 80000,
          outstandingPaise: 40000,
          collectedPaise: 40000,
          reversedPaise: 0,
          netPaise: 40000,
          doctorPaise: 28000,
          clinicPaise: 12000,
          unallocatedPaise: 0,
          unearnedPaise: 0,
          reviewCount: 1,
        },
        entries: [
          {
            id: "rcpt-101",
            action: "COLLECT",
            method: "UPI",
            amountPaise: 40000,
            postedAt: `${day}T09:15:00+05:30`,
            practitioner: "Dr Mira Sen",
            collector: "Desk Staff",
          },
        ],
      },
    });
  });

  await page.route("**/payments?*", async (route) => {
    getCount += 1;
    const hooked = opts.getHook?.(getCount);
    if (hooked)
      return route.fulfill({ status: hooked.status, json: hooked.json });
    return route.fulfill({ json: { items: visits } });
  });

  await page.route("**/payments/*", async (route) => {
    const req = route.request();
    if (req.method() !== "POST" || req.url().endsWith("/settings"))
      return route.fallback();
    expect(req.headers()["x-csrf-token"]).toBe("scope");
    const key = req.headers()["idempotency-key"];
    expect(key).toBeTruthy();
    const body = req.postDataJSON() as Record<string, unknown>;
    posts.push({ key, url: req.url(), body });

    const hooked = opts.postHook?.(posts.length, body);
    if (hooked) {
      if (hooked.abort) return route.abort("failed");
      return route.fulfill({ status: hooked.status, json: hooked.json ?? {} });
    }

    const id = req.url().split("/").pop()!;
    const action = String(body.action);
    let nextVer = 1;
    visits = visits.map((v) => {
      if (v.appointmentId !== id) return v;
      nextVer = v.version + 1;
      if (action === "COLLECT")
        return {
          ...v,
          state: "PAID",
          version: nextVer,
          method: String(body.method),
          receipt: "rcpt-101",
        };
      if (action === "REQUEST")
        return {
          ...v,
          state: "REQUESTED",
          version: nextVer,
          reason: String(body.reason),
        };
      if (action === "REJECT")
        return {
          ...v,
          state: "PAID",
          version: nextVer,
          reason: String(body.reason),
        };
      if (action === "APPROVE")
        return {
          ...v,
          state: "APPROVED",
          version: nextVer,
          reason: String(body.reason),
        };
      if (action === "CLAIM")
        return {
          ...v,
          state: "RETURNING",
          version: nextVer,
          claimId: "claim-" + nextVer,
        };
      if (action === "UNCERTAIN")
        return {
          ...v,
          state: "REVIEW",
          version: nextVer,
          claimId: null,
          reason: String(body.reason),
        };
      if (action === "RESUME")
        return {
          ...v,
          state: "RETURNING",
          version: nextVer,
          claimId: "claim-" + nextVer,
          reason: String(body.reason),
        };
      if (action === "REVERSE")
        return {
          ...v,
          state: "REVERSED",
          version: nextVer,
          claimId: null,
          refundReceipt: "ref-101",
        };
      return v;
    });

    const eventId =
      action === "COLLECT"
        ? "rcpt-101"
        : action === "REVERSE"
          ? "ref-101"
          : "evt-" + nextVer;
    return route.fulfill({ json: { id: eventId, version: nextVer, action } });
  });

  await signIn(page, role);
  return {
    posts,
    setVisits: (next: Visit[]) => {
      visits = structuredClone(next);
    },
  };
}

test("P06 A14 role boundaries: Payments tab for OWNER and RECEPTION only, not DOCTOR", async ({
  page,
}) => {
  await setupFinance(page, { role: "DOCTOR" });
  const nav = page.getByRole("navigation", { name: "Workspace" });
  await expect(nav.getByRole("button", { name: "Payments" })).toHaveCount(0);

  await setupFinance(page, {
    role: "RECEPTION",
    visits: [
      makeVisit({
        state: "REQUESTED",
        version: 2,
        method: "CASH",
        receipt: "rcpt-1",
      }),
    ],
  });
  await nav.getByRole("button", { name: "Payments" }).click();
  await expect(page.getByRole("tab", { name: "Settings" })).toHaveCount(0);
  await expect(page.getByRole("tab", { name: "Report" })).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Approve refund" }),
  ).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Reject refund" })).toHaveCount(
    0,
  );
});

test("P06 A17 full lifecycle from collection through reject, approve, claim, uncertain, resume, and reversal", async ({
  page,
}) => {
  const { posts } = await setupFinance(page, { role: "OWNER" });
  await page
    .getByRole("navigation", { name: "Workspace" })
    .getByRole("button", { name: "Payments" })
    .click();

  await page.getByRole("button", { name: "Collect ₹400" }).click();
  await page.getByLabel("Method").selectOption("UPI");
  await page.getByLabel(/UPI reference/).fill("UTR-402918273");
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Save payment" }).click();
  await page.getByText("Receipt · RCPT-101").click();
  await expect(page.getByText("Receipt: rcpt-101")).toBeVisible();

  await page.getByRole("button", { name: "Request refund" }).click();
  await page.getByLabel(/Reason/).fill("Clinic cancelled session");
  await page.getByRole("button", { name: "Send refund request" }).click();
  await page.getByRole("button", { name: "Reject refund" }).click();
  await page.getByLabel(/Reason/).fill("Patient still attending");
  await page.getByRole("button", { name: "Reject this request" }).click();
  await expect(page.getByText("Paid", { exact: true }).first()).toBeVisible();

  await page.getByRole("button", { name: "Request refund" }).click();
  await page.getByLabel(/Reason/).fill("Rescheduled out of window");
  await page.getByRole("button", { name: "Send refund request" }).click();
  await page.getByRole("button", { name: "Approve refund" }).click();
  await expect(page.getByText(/does not send money/i)).toBeVisible();
  await page.getByLabel(/Reason/).fill("Approved per clinic policy");
  await page.getByRole("button", { name: "Approve this refund" }).click();

  await page.getByRole("button", { name: "Handle this refund" }).click();
  await page.getByRole("button", { name: "I’ll handle this refund" }).click();

  await page.getByRole("button", { name: "Pause for review" }).click();
  await page.getByLabel(/Reason/).fill("UPI app timed out during handover");
  await page.getByRole("button", { name: "Pause this refund" }).click();
  await expect(page.getByText(/Do not pay twice/)).toBeVisible();

  await page.getByRole("button", { name: "Verify previous refund" }).click();
  await page.getByLabel(/Reason/).fill("Verified bank statement");
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Continue to refund record" }).click();

  await page.getByRole("button", { name: "Record refund" }).click();
  await page.getByLabel("Method").selectOption("CASH");
  await page
    .getByLabel(/Alternate return method reason/)
    .fill("Paid cash at desk");
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Save refund record" }).click();
  await expect(page.getByText("Refund receipt: ref-101")).toBeVisible();
  expect(posts.map((p) => p.body.action)).toEqual([
    "COLLECT",
    "REQUEST",
    "REJECT",
    "REQUEST",
    "APPROVE",
    "CLAIM",
    "UNCERTAIN",
    "RESUME",
    "REVERSE",
  ]);
});

test("A14 T17 lost acknowledgement recovery, same-key retry, and access/conflict denials", async ({
  page,
}) => {
  let failNext = true;
  let denyGet = false;
  const { posts, setVisits } = await setupFinance(page, {
    role: "OWNER",
    postHook: (idx) => {
      if (idx === 1 && failNext) {
        failNext = false;
        return { status: 0, abort: true };
      }
      if (idx === 3)
        return { status: 403, json: { error: { code: "STEP_UP_REQUIRED" } } };
      if (idx === 4)
        return { status: 409, json: { error: { code: "VERSION_CONFLICT" } } };
      return null;
    },
    getHook: () =>
      denyGet
        ? { status: 403, json: { error: { code: "ACCESS_DENIED" } } }
        : null,
  });

  await page
    .getByRole("navigation", { name: "Workspace" })
    .getByRole("button", { name: "Payments" })
    .click();
  await page.getByRole("button", { name: "Collect ₹400" }).click();
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Save payment" }).click();

  await expect(page.locator(".payments [role=alert]")).toContainText(
    "Payment status is uncertain",
  );
  await page.getByRole("button", { name: "Check current status" }).click();
  await expect(page.locator(".payments-live")).toContainText(
    "No recorded change found yet",
  );
  await page.getByRole("button", { name: "Retry same request" }).click();
  await page.getByText("Receipt · RCPT-101").click();
  await expect(page.getByText("Receipt: rcpt-101")).toBeVisible();
  expect(posts[0].key).toBe(posts[1].key);

  await page.getByRole("button", { name: "Request refund" }).click();
  await page.getByLabel(/Reason/).fill("Needs step-up check");
  await page.getByRole("button", { name: "Send refund request" }).click();
  await expect(page.locator(".payments [role=alert]")).toContainText(
    "Recent sign-in required",
  );

  await page.getByRole("button", { name: "Send refund request" }).click();
  await expect(page.locator(".payments [role=alert]")).toContainText(
    "Payment state changed",
  );

  setVisits([makeVisit()]);
  denyGet = true;
  await page.getByRole("button", { name: "Refresh payments" }).click();
  await expect(page.getByText("Asha Rao")).toHaveCount(0);
  const stored = await page.evaluate(() =>
    JSON.stringify({ ...sessionStorage, ...localStorage }),
  );
  expect(stored).not.toContain("Asha Rao");
  expect(stored).not.toContain("rcpt-101");
});

test("P06 owner settings inheritance, worked example, and daily report", async ({
  page,
}) => {
  const { posts } = await setupFinance(page, { role: "OWNER" });
  await page
    .getByRole("navigation", { name: "Workspace" })
    .getByRole("button", { name: "Payments" })
    .click();

  await page.getByRole("tab", { name: "Settings" }).click();
  await page.getByLabel("Split mode").selectOption("PERCENT");
  await page.getByLabel("Doctor share (%)").fill("70");
  await expect(page.getByText("₹350.00")).toBeVisible();
  await expect(page.getByText("₹150.00")).toBeVisible();
  await page.screenshot({
    path: test.info().outputPath("settings.png"),
    fullPage: true,
  });
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByText(/Settings version 2/)).toBeVisible();

  await page.getByRole("tab", { name: "Branch settings" }).click();
  await page
    .getByRole("button", { name: "Change for this branch", exact: true })
    .first()
    .click();
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByText(/Settings version 3/)).toBeVisible();
  expect(posts.at(-1)?.body.scope).toBe("BRANCH");

  await page.getByRole("tab", { name: "Doctor’s share" }).click();
  await page.getByLabel("Set a different share for this doctor").check();
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByText(/Settings version 4/)).toBeVisible();
  expect(posts.at(-1)?.body.scope).toBe("DOCTOR");

  await page.getByRole("tab", { name: "Report" }).click();
  await expect(
    page.getByRole("heading", { name: /Daily collections/ }),
  ).toBeVisible();
  await expect(page.getByRole("table").first()).toContainText("Dr Mira Sen");
  await expect(page.getByRole("table").nth(1)).toContainText("rcpt-101");
  const help = page.getByText("How to read these amounts");
  await help.click();
  await expect(page.getByText(/That decrease does not mean/)).toBeVisible();
  await help.click();
  await page.screenshot({
    path: test.info().outputPath("report.png"),
    fullPage: true,
  });
});

for (const [width, height] of [
  [390, 844],
  [1440, 900],
] as const) {
  test(`P06 A17 keyboard flow and overflow screenshot at ${width}`, async ({
    page,
  }, info) => {
    await page.setViewportSize({ width, height });
    const { posts } = await setupFinance(page, {
      role: "OWNER",
      visits: [
        makeVisit({
          displayName:
            "Thiruvananthapuram Subramanian Venkataramanan-Krishnamurthy",
        }),
      ],
    });
    const navBtn = page
      .getByRole("navigation", { name: "Workspace" })
      .getByRole("button", { name: "Payments" });
    await tabTo(page, navBtn);
    await page.keyboard.press("Enter");

    const collectBtn = page.getByRole("button", { name: "Collect ₹400" });
    await expect(collectBtn).toBeVisible();
    await page.evaluate(() => document.fonts.ready);

    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(width);
    expect(
      await page
        .locator(".payments")
        .evaluate(
          (el) =>
            el.scrollWidth <= el.clientWidth &&
            el.getBoundingClientRect().right <= window.innerWidth,
        ),
    ).toBe(true);
    await page.screenshot({ path: info.outputPath(`finance-${width}.png`) });

    await tabTo(page, collectBtn);
    await page.keyboard.press("Enter");
    await page.keyboard.press("Escape");
    await expect(collectBtn).toBeFocused();
    expect(posts).toHaveLength(0);

    await page.keyboard.press("Enter");
    const check = page.getByRole("checkbox");
    await tabTo(page, check);
    await page.keyboard.press("Space");
    const confirm = page.getByRole("button", {
      name: "Save payment",
    });
    await tabTo(page, confirm);
    await page.keyboard.press("Enter");
    await page.getByText("Receipt · RCPT-101").click();
  await expect(page.getByText("Receipt: rcpt-101")).toBeVisible();
  });
}

test("A17 another owner can freeze a disputed claim without posting the return", async ({
  page,
}) => {
  await setupFinance(page, {
    role: "OWNER",
    visits: [
      makeVisit({
        state: "RETURNING",
        version: 4,
        method: "CASH",
        claimId: null,
        receipt: "col-1",
      }),
    ],
  });
  await page
    .getByRole("navigation", { name: "Workspace" })
    .getByRole("button", { name: "Payments" })
    .click();
  await expect(
    page.getByText("Another owner is handling this refund. Do not pay again."),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Record refund" })).toHaveCount(
    0,
  );
  await page.getByRole("button", { name: "Pause for review" }).click();
  await page
    .getByLabel(/Reason/)
    .fill("Confirm prior cash handover with supervisor");
  await page.getByRole("button", { name: "Pause this refund" }).click();
  await expect(page.getByText(/Do not pay twice/)).toBeVisible();
});

test("R4 cash summary and isolated print", async ({page}) => {
  await setupFinance(page, {role:"RECEPTION",visits:[
    makeVisit({state:"PAID",method:"CASH",receipt:"receipt-1"}),
    makeVisit({appointmentId:"apt-2",displayName:"Other person",method:"UPI",state:"PAID",receipt:"receipt-2"})
  ]});
  await page.getByRole("button",{name:"Payments",exact:true}).click();
  await expect(page.getByText(/Cash collected for these visits/)).toContainText("₹400");
  await page.evaluate(() => {
    const append = document.body.appendChild.bind(document.body);
    document.body.appendChild = function<T extends Node>(child:T) {
      const result = append(child);
      if (child instanceof HTMLIFrameElement && child.contentWindow) {
        child.contentWindow.print = () => {
          document.body.dataset.printed = child.contentDocument?.body.textContent ?? "";
        };
      }
      return result;
    };
  });
  await page.getByRole("button",{name:"Print receipt"}).first().click();
  const printed = await page.locator("body").getAttribute("data-printed");
  expect(printed).toContain("receipt-1");
  expect(printed).not.toContain("Other person");
  expect(printed).not.toContain("receipt-2");
  await expect(page.locator('iframe[title="Payment receipt"]')).toHaveCount(0);
});
