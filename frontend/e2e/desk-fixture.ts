import type { Page } from "@playwright/test";
const branch = {
  orgId: "east",
  branchId: "one",
  displayName: "Lakeview Clinic",
};
export async function signIn(
  page: Page,
  role: string,
  mode = "SLOT",
  remainingCapacity = 7,
) {
  const context = {
    activeBranchId: role === "OPERATOR" ? null : "one",
    accountId: "synthetic-account",
    platformCapabilities:
      role === "OPERATOR"
        ? ["audit.read", "clinics.manage", "sessions.revoke"]
        : [],
    activeOrgId: "east",
    availableBranches: role === "OPERATOR" ? [] : [{ ...branch, role }],
    realm: role === "OPERATOR" ? "platform" : "clinic",
    scopeVersion: 2,
    csrfToken: "scope",
  };
  await page.route("**/api/v1/context/activity", r => r.fulfill({status:204}));
  await page.route("**/api/v1/context", (r) => r.fulfill({ json: context }));
  await page.route("**/engagements", (r) =>
    r.fulfill({
      json: [
        {
          engagementId: "e",
          practitionerId: "p",
          displayName: "Dr Mira Sen",
          defaultMode: "SLOT",
          feePaise: 40000,
        },
      ],
    }),
  );
  await page.route("**/desk?day=*", (r) =>
    r.fulfill({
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
            status: "OPEN",
          },
          {
            sessionId: "2",
            practitioner: "Dr Anil Das",
            startsAt: "2030-10-10T15:30:00+05:30",
            endsAt: "2030-10-10T17:30:00+05:30",
            mode: "TOKEN",
            capacity: 18,
            remainingCapacity: 0,
            status: "PAUSED",
          },
        ].slice(0, role === "DOCTOR" ? 1 : 2),
      },
    }),
  );
  await page.route("**/team", (r) =>
    r.fulfill({ json: { members: [{}, {}], invitations: [] } }),
  );
  await page.goto(role === "OPERATOR" ? "/en/admin" : "/en");
}
