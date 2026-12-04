import { expect, test } from "@playwright/test";

test("imports deterministic local data and scans it through the workspace", async ({
  page,
}) => {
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
    const month = ariaName.source.includes("January")
      ? "January 2026"
      : "March 2026";
    const monthsBack = ariaName.source.includes("January") ? 11 : 9;
    for (let index = 0; index < monthsBack; index += 1) {
      await page
        .getByRole("button", { name: "Go to the Previous Month" })
        .click();
    }
    await expect(page.getByRole("grid", { name: month })).toBeVisible();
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
});
