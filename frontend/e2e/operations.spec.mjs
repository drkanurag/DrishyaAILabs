import { test, expect } from "@playwright/test";
test("simulation operations and review", async ({ page }) => {
  const base = "http://127.0.0.1:3000";
  page.on("pageerror", (error) =>
    console.error("Browser rendering error", error.message),
  );
  page.on("response", (response) => {
    if (response.status() >= 400)
      console.log(
        "Request failed",
        response.status(),
        new URL(response.url()).pathname,
      );
  });
  const capture = async (name) => {
    await expect(page.locator("main").getByRole("alert")).toHaveCount(0);
    await expect(page.locator("main")).toHaveCSS("opacity", "1");
    await page.screenshot({
      path: "screens/" + name + ".png",
      animations: "disabled",
      fullPage: true,
    });
  };
  const open = async (path) => {
    await page.goto(base + "/" + path, { waitUntil: "domcontentloaded" });
    await expect(page.locator("main h1").first()).toBeVisible();
    await expect(page.locator("main").getByRole("alert")).toHaveCount(0);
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
  await Promise.all([
    page.waitForResponse((r) => r.url().includes("search=PI-204A") && r.ok()),
    page.getByPlaceholder(/Search tag/).fill("PI-204A"),
  ]);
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
    ["floods", "CONSOLE-EVAP"],
    ["bad-actors", "PI-204A"],
    ["asset-graph", "Centrifugal Pump"],
    ["reports", "PI-204A"],
    ["replay", "Simulate Before vs. After Impact"],
    ["predictions", "Check observed chattering"],
    ["twin", "Centrifugal Pump"],
    ["handover", "Prepare handover"],
    ["models", "chattering_early_warning"],
    ["settings", "PROPOSE_RATIONALIZATION"],
    ["notifications", "Review requested"],
  ]) {
    await open(path);
    await expect(
      page.getByText(new RegExp(ready)).filter({ visible: true }).first(),
    ).toBeVisible();
    if (path === "replay") {
      await page
        .getByRole("button", { name: "Simulate Before vs. After Impact" })
        .click();
      await expect(page.getByText(/Baseline Events/)).toBeVisible();
    }
    if (path === "predictions") {
      await page.getByPlaceholder("Tag Name", { exact: true }).fill("PI-204A");
      await page.getByPlaceholder("Asset ID", { exact: true }).fill("P-204");
      await page.getByText("Check observed chattering").click();
      await expect(page.getByText("CHATTERING_OBSERVED")).toBeVisible();
      await expect(page.getByText(/current activations/).first()).toBeVisible();
    }
    if (path === "handover") {
      await page.getByText("Prepare handover").click();
      await expect(page.getByText("Awaiting independent review")).toBeVisible();
    }
    await capture(path);
  }
  await open("settings");
  const plant = page.getByLabel("Plant", { exact: true });
  const original = await plant.inputValue();
  await page.getByText("Add plant", { exact: true }).click();
  await page.getByPlaceholder("Site code").fill("QA-EMPTY");
  await page.getByPlaceholder("Plant name").fill("QA empty site");
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByText("Create plant", { exact: true }).click();
  await expect(plant.locator('option[value="QA-EMPTY"]')).toHaveCount(1);
  await plant.selectOption("QA-EMPTY");
  await expect(plant).toHaveValue("QA-EMPTY");
  await expect(page.getByText("PROPOSE_RATIONALIZATION")).toHaveCount(0);
  await plant.selectOption(original);
  await expect(page.getByText("PROPOSE_RATIONALIZATION").first()).toBeVisible();
  await page.route(
    "**/api/v1/metrics/overview**",
    (route) => route.fulfill({ status: 503, json: { detail: "Test outage" } }),
    { times: 1 },
  );
  await page.goto(base, { waitUntil: "domcontentloaded" });
  await expect(page.getByText("Test outage")).toBeVisible();
  await page.getByRole("button", { name: "Retry", exact: true }).click();
  await expect(page.getByText("Active Alarms", { exact: true })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByLabel("Open menu").click();
  await expect(page.getByLabel("Close navigation")).toBeVisible();
  await page.getByLabel("Close navigation").click();
  await capture("mobile-overview");
  await page.getByText("Sign out", { exact: true }).click();
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
});
