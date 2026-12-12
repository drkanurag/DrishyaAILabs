import { test, expect } from "@playwright/test";
test("simulation operations and review", async ({ page }) => {
  const base = "http://127.0.0.1:3000";
  const capture = async (name) =>
    page.screenshot({
      path: "screens/" + name + ".png",
      animations: "disabled",
      fullPage: true,
    });
  const open = async (path) => {
    await page.goto(base + "/" + path);
    await expect(page.locator("main h1").first()).toBeVisible();
    await expect(page.getByRole("alert")).toHaveCount(0);
  };
  test.setTimeout(120000);
  await page.goto(base);
  await expect(page.getByRole("button", { name: "Sign in" })).toBeEnabled();
  await capture("login");
  await page.getByLabel("Username").fill("admin");
  await page.getByLabel("Password").fill(process.env.DRISHYA_DEMO_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Operations overview")).toBeVisible();
  await page.getByLabel("Plant", { exact: true }).selectOption({ index: 0 });
  await expect(page.getByText("Active Alarms", { exact: true })).toBeVisible();
  await capture("overview");
  await open("alarms");
  await page.getByPlaceholder(/Search tag/).fill("PI-204A");
  await expect(page.locator("tbody tr").first()).toContainText("PI-204A");
  await capture("alarms");
  await page.getByText("Inspect", { exact: true }).first().click();
  await page.getByText("Acknowledge Alarm", { exact: true }).click();
  await expect(
    page.getByText("Acknowledge Alarm", { exact: true }),
  ).toHaveCount(0);
  await page.getByText("Create incident", { exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "PI-204A alarm", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Investigate", exact: true })
    .first()
    .click();
  await expect(page.getByText(/Evidence review/)).toBeVisible();
  await capture("incidents");
  await open("copilot");
  await expect(page.getByText(/Cited Source Records/)).toBeVisible();
  await capture("copilot");
  await open("rationalization");
  await page.getByLabel("Alarm tag").fill("PI-204A");
  await page
    .getByPlaceholder(/Document root/)
    .fill("Evaluate repeated pressure notifications");
  await page
    .getByPlaceholder(/Impact and supporting/)
    .fill("Compare the recorded shift before any change");
  await page.getByText("Submit for Review").click();
  await expect(
    page.getByText("Evaluate repeated pressure notifications"),
  ).toBeVisible();
  for (const [path, ready] of [
    ["floods", "Console Workload Assessment"],
    ["predictions", "Check observed chattering"],
    ["twin", "Centrifugal Pump"],
    ["handover", "Prepare handover"],
    ["models", "chattering_early_warning"],
    ["settings", "PROPOSE_RATIONALIZATION"],
    ["notifications", "Review requested"],
  ]) {
    await open(path);
    await expect(page.getByText(new RegExp(ready)).first()).toBeVisible();
    if (path === "handover") {
      await page.getByText("Prepare handover").click();
      await expect(page.getByText("Awaiting independent review")).toBeVisible();
    }
    await capture(path);
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByLabel("Open menu").click();
  await expect(page.getByLabel("Close navigation")).toBeVisible();
  await page.getByLabel("Close navigation").click();
  await page.getByText("Sign out", { exact: true }).click();
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
});
