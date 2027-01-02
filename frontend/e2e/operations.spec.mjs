import { test, expect } from "@playwright/test";

test.use({
  channel: process.env.DRISHYA_BROWSER || undefined,
  reducedMotion: "reduce",
  viewport: { width: 1440, height: 900 },
});

test("simplified SAGD alarm intelligence and Drishya AI Assistant", async ({
  page,
}) => {
  const base = "http://127.0.0.1:" + (process.env.DRISHYA_PORT || "3000");
  const screenDir = process.env.DRISHYA_E2E_SCREEN_DIR || "screens";
  const pageErrors = [];
  page.on("pageerror", (error) => {
    pageErrors.push(error.message);
    console.error("Browser rendering error", error.message);
  });

  const capture = async (name) => {
    await page.evaluate(() => window.scrollTo(0, 0));
    await expect(page.locator("main")).toHaveCSS("opacity", "1");
    await page.waitForTimeout(300);
    await page.screenshot({
      path: `${screenDir}/${name}.png`,
      animations: "disabled",
      fullPage: true,
    });
  };

  test.setTimeout(180000);
  await page.goto(base, { waitUntil: "domcontentloaded" });
  await expect(page.getByRole("button", { name: "Sign in" })).toBeEnabled();
  await capture("01-login");

  await page.getByLabel("Username").fill(process.env.DRISHYA_E2E_USER || "admin");
  await page.getByLabel("Password").fill(process.env.DRISHYA_DEMO_PASSWORD || "");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(
    page.getByRole("heading", { name: "SAGD Alarm Intelligence Overview" }),
  ).toBeVisible();
  const primaryNav = page.getByRole("navigation", { name: "Primary navigation" });
  await expect(primaryNav.getByRole("link")).toHaveCount(6);
  await expect(page.getByText("27,329")).toBeVisible({ timeout: 30000 });
  await expect(page.getByText("1,149").or(page.getByText("48")).first()).toBeVisible({
    timeout: 30000,
  });
  await expect(page.locator(".recharts-responsive-container").first()).toBeVisible({
    timeout: 15000,
  });
  await page.waitForLoadState("networkidle");
  await capture("02-overview-dark");

  // Light theme check
  await page.getByLabel("Color theme").selectOption("light");
  await capture("03-overview-light");
  await page.getByLabel("Color theme").selectOption("dark");

  // Historical Alarm Analysis
  await page.goto(`${base}/historical`, { waitUntil: "domcontentloaded" });
  await expect(
    page.getByRole("heading", { name: /Historical Alarm Analysis/i }),
  ).toBeVisible();
  await expect(page.getByText("85,397").first()).toBeVisible({ timeout: 30000 });
  await page.getByRole("button", { name: "Load flood analysis" }).click();
  await expect(page.getByText("1,149")).toBeVisible({ timeout: 30000 });
  await page.waitForLoadState("networkidle");
  await capture("04-historical");

  // Chattering Analysis
  await page.goto(`${base}/chattering`, { waitUntil: "domcontentloaded" });
  await expect(
    page.getByRole("heading", { name: /Chattering Analysis/i }),
  ).toBeVisible();
  await expect(page.getByText(/173 tags meeting/i)).toBeVisible({ timeout: 30000 });
  await page.waitForLoadState("networkidle");
  await capture("05-chattering");

  // Next Alarm Prediction
  await page.goto(`${base}/predictions`, { waitUntil: "domcontentloaded" });
  await expect(
    page.getByRole("heading", { name: /Next Alarm Category Prediction/i }),
  ).toBeVisible();
  await expect(page.getByText("56,273")).toBeVisible({ timeout: 30000 });
  await page.waitForLoadState("networkidle");
  await capture("06-predictions");

  // Model Evaluation (3 tabs)
  await page.goto(`${base}/models`, { waitUntil: "domcontentloaded" });
  await expect(
    page.getByRole("heading", { name: /Model Evaluation/i }),
  ).toBeVisible();
  await expect(page.getByText("Logistic Regression")).toBeVisible({ timeout: 15000 });
  await expect(page.getByText("TP = 87")).toBeVisible();
  await page.waitForLoadState("networkidle");
  await capture("07-models");

  // Drishya AI Assistant (local evidence + guardrail checks)
  await page.goto(`${base}/copilot`, { waitUntil: "domcontentloaded" });
  await expect(
    page.getByRole("heading", { name: /Drishya AI Assistant/i }),
  ).toBeVisible();
  await page
    .getByLabel("Ask Drishya AI Assistant")
    .fill("What is alarm chattering?");
  await page.getByRole("button", { name: /^Send$/i }).click();
  await expect(page.getByText(/Verified Sources/i)).toBeVisible({ timeout: 30000 });
  await page.waitForLoadState("networkidle");
  await capture("08-assistant");

  // Mobile overflow check across all 6 core sections (after data loads!)
  await page.setViewportSize({ width: 390, height: 844 });
  for (const path of ["", "historical", "chattering", "predictions", "models", "copilot"]) {
    await page.goto(`${base}/${path}`, { waitUntil: "networkidle" });
    await expect(page.locator("main h1").first()).toBeVisible();
    await expect
      .poll(
        async () =>
          page.evaluate(
            () =>
              document.documentElement.scrollWidth <=
              document.documentElement.clientWidth,
          ),
        { message: `route /${path} must not overflow at 390px` },
      )
      .toBe(true);
  }
  await page.goto(base, { waitUntil: "networkidle" });
  await expect(page.getByText("27,329")).toBeVisible({ timeout: 30000 });
  await capture("09-mobile-overview");

  // Confirm removed route returns 404
  const removedRes = await page.goto(`${base}/twin`, {
    waitUntil: "domcontentloaded",
  });
  expect(removedRes?.status()).toBe(404);

  expect(pageErrors).toEqual([]);
});
