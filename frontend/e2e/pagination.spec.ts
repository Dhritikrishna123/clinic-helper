import { test, expect } from "@playwright/test";
import { signIn } from "./desk-fixture";

test("B06 patient search pagination, back without refetch, query reset and selection", async ({
  page,
}) => {
  const searches: Array<{ query: string; cursor?: string | null }> = [];
  await page.route("**/sessions/1/availability", (r) =>
    r.fulfill({
      json: {
        sessionId: "1",
        mode: "TOKEN",
        status: "OPEN",
        remainingCapacity: 5,
        feePaise: 45000,
        slotStarts: [],
      },
    }),
  );
  await page.route("**/patients/search", (r) => {
    const body = r.request().postDataJSON() as {
      query: string;
      cursor?: string | null;
    };
    searches.push(body);
    if (body.cursor === "page-2") {
      return r.fulfill({
        json: {
          candidates: [
            {
              displayName: "Nita Roy",
              patientId: "p-2",
              localRef: "PT-1020",
              phoneMasked: "••••••5678",
              birthYear: 1988,
            },
            {
              displayName: "Nikhil Sen",
              patientId: "p-3",
              localRef: "PT-1021",
              phoneMasked: "••••••9012",
              birthYear: 1985,
            },
          ],
          nextCursor: null,
          truncated: false,
        },
      });
    }
    return r.fulfill({
      json: {
        candidates: [
          {
            displayName: "Maya Das",
            patientId: "p-0",
            localRef: "PT-1010",
            phoneMasked: "••••••1234",
            birthYear: 1990,
          },
          {
            displayName: "Mira Das",
            patientId: "p-1",
            localRef: "PT-1011",
            phoneMasked: "••••••1234",
            birthYear: 1991,
          },
        ],
        nextCursor: "page-2",
        truncated: true,
      },
    });
  });

  await signIn(page, "RECEPTION", "TOKEN", 5);
  await page.getByRole("button", { name: /Book with Dr Mira/ }).click();

  const field = page.getByRole("searchbox");
  await expect(field).toBeFocused();
  await field.fill("Das");
  await field.press("Enter");

  const maya = page.getByRole("button", { name: /Maya Das/ });
  const prevBtn = page.getByRole("button", { name: "Previous matches" });
  const moreBtn = page.getByRole("button", { name: "More matches" });

  await expect(maya).toBeFocused();
  await expect(moreBtn).toBeVisible();
  await expect(prevBtn).toHaveCount(0);
  expect(searches).toHaveLength(1);
  expect(searches[0].cursor ?? null).toBeNull();

  await moreBtn.click();
  const nita = page.getByRole("button", { name: /Nita Roy/ });
  await expect(nita).toBeFocused();
  await expect(maya).toHaveCount(0);
  await expect(prevBtn).toBeVisible();
  await expect(moreBtn).toHaveCount(0);
  expect(searches).toHaveLength(2);
  expect(searches[1]).toEqual({ query: "Das", cursor: "page-2" });

  await prevBtn.click();
  await expect(maya).toBeFocused();
  await expect(nita).toHaveCount(0);
  await expect(moreBtn).toBeVisible();
  await expect(prevBtn).toHaveCount(0);
  expect(searches).toHaveLength(2);

  await moreBtn.click();
  await expect(nita).toBeFocused();
  expect(searches).toHaveLength(3);

  await field.fill("Roy");
  await expect(prevBtn).toHaveCount(0);
  await expect(moreBtn).toHaveCount(0);
  await expect(nita).toHaveCount(0);

  await field.press("Enter");
  await expect(maya).toBeFocused();
  await expect(prevBtn).toHaveCount(0);
  await expect(moreBtn).toBeVisible();
  expect(searches).toHaveLength(4);
  expect(searches[3].query).toBe("Roy");
  expect(searches[3].cursor ?? null).toBeNull();

  await moreBtn.click();
  await expect(nita).toBeFocused();
  await nita.click();

  await expect(page.getByText("Nita Roy")).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Confirm booking" }),
  ).toBeEnabled();

  const stored = await page.evaluate(() =>
    JSON.stringify({ ...sessionStorage, ...localStorage }),
  );
  for (const secret of ["Maya Das", "Nita Roy", "PT-1010", "page-2"]) {
    expect(stored).not.toContain(secret);
  }
});
