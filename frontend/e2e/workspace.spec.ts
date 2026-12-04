import { expect, test } from "@playwright/test";

async function exerciseWorkspace(
  page: import("@playwright/test").Page,
  initialTime: string,
) {
  await page.clock.install({ time: new Date(initialTime) });
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Market Data" }),
  ).toBeVisible();
  await expect(page.getByText("API connected")).toBeVisible();

  await page.getByLabel("Symbol", { exact: true }).fill("E2E");
  await page.getByRole("button", { name: "Import history" }).click();
  await expect(
    page.getByText("Choose a start and end date.", { exact: true }).first(),
  ).toBeVisible();

  const chooseDate = async (label: string, ariaName: RegExp) => {
    await page.getByRole("button", { name: label, exact: true }).click();
    const targetMonth = ariaName.source.includes("January")
      ? "January 2026"
      : "March 2026";
    const targetTime = Date.parse(`${targetMonth} 1`);
    while (true) {
      const calendar = page.getByRole("grid");
      const displayedMonth = await calendar.getAttribute("aria-label");
      if (!displayedMonth) throw new Error("Calendar month label is missing.");
      const displayedTime = Date.parse(`${displayedMonth} 1`);
      if (displayedTime === targetTime) break;

      const direction = displayedTime < targetTime ? "Next" : "Previous";
      await page
        .getByRole("button", { name: `Go to the ${direction} Month` })
        .click();
    }
    await expect(page.getByRole("grid", { name: targetMonth })).toBeVisible();
    await page.getByRole("button", { name: ariaName }).click();
  };
  await chooseDate("Start date", /Thursday, January 1st?, 2026/);
  await chooseDate("End date", /Sunday, March 1st?, 2026/);
  await page.getByRole("button", { name: "Import history" }).click();
  await expect(page.getByText(/candles received ·/)).toBeVisible();
  await expect(
    page
      .getByRole("region", { name: "Dataset coverage" })
      .getByRole("cell", { name: "E2E Stock" }),
  ).toBeVisible();
  await expect(
    page
      .getByRole("region", { name: "Daily candle history" })
      .getByText("e2e-stub")
      .first(),
  ).toBeVisible();

  await page.getByRole("button", { name: "Market Scanner" }).click();
  await expect(
    page.getByRole("heading", { name: "Market Scanner" }),
  ).toBeVisible();
  const instrument = page.getByRole("combobox", { name: "Instrument" });
  await instrument.fill("E2");
  await page.getByRole("option", { name: /E2E/ }).click();
  await expect(
    page.getByRole("region", { name: "Indicator results" }),
  ).toBeVisible();
  await expect(page.getByText("Page 1 of 2")).toBeVisible();
  await page.getByRole("button", { name: "Next" }).click();
  await expect(page.getByText("Page 2 of 2")).toBeVisible();
  await page.getByRole("button", { name: "Market Data" }).click();
  await expect(
    page.getByRole("heading", { name: "Market Data" }),
  ).toBeVisible();
}

for (const initialTime of ["2026-01-15T12:00:00", "2025-08-15T12:00:00"]) {
  test(`imports and scans data when the calendar starts at ${initialTime.slice(0, 7)}`, async ({
    page,
  }) => {
    await exerciseWorkspace(page, initialTime);
  });
}

test("creates and revises a strategy in Strategy Lab", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Strategy Lab" }).click();
  await expect(
    page.getByRole("heading", { name: "Strategy Lab" }),
  ).toBeVisible();
  await page.getByLabel("Name", { exact: true }).fill("E2E strategy");
  await page.getByRole("button", { name: "Create strategy" }).click();
  await expect(page.getByText("E2E strategy").first()).toBeVisible();
  await expect(page.getByText("Revision 1")).toBeVisible();
  await page.getByLabel("Name", { exact: true }).fill("E2E strategy revised");
  await page.getByRole("button", { name: "Save revision" }).click();
  await expect(page.getByText("Revision 2")).toBeVisible();
});
