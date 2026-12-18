import { test, expect } from "@playwright/test";

const launchOptions = {
  channel: process.env.DRISHYA_BROWSER || undefined,
  headless: true,
};

test("overview queue stays responsive while bad-actors is slow and SSE bursts fire", async ({
  browser,
}) => {
  const base = "http://127.0.0.1:" + (process.env.DRISHYA_PORT || "3000");
  const context = await browser.newContext({
    viewport: { width: 1280, height: 800 },
  });
  const page = await context.newPage();

  let overviewCalls = 0;
  let badActorCalls = 0;
  let releaseBadActors;
  const badActorsGate = new Promise((resolve) => {
    releaseBadActors = resolve;
  });

  await page.route("**/api/v1/metrics/overview*", async (route) => {
    overviewCalls += 1;
    await route.continue();
  });
  await page.route("**/api/v1/metrics/bad-actors*", async (route) => {
    badActorCalls += 1;
    if (badActorCalls === 1) {
      await badActorsGate;
    }
    await route.continue();
  });

  await page.goto(base + "/");
  await page.getByLabel("Username").fill("admin");
  await page.getByLabel("Password").fill(process.env.DRISHYA_DEMO_PASSWORD || "");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page.getByText("Operations overview")).toBeVisible();
  expect(overviewCalls).toBeGreaterThanOrEqual(1);
  // While the first slow bad-actors request is still pending, overview MUST already render!
  const beforeBurst = overviewCalls;
  expect(
    await page.getByText(/Loading recurring alarm contributors/i).isVisible(),
  ).toBe(true);

  // Fire a burst of 6 SSE alarm-update events in rapid succession
  await page.evaluate(() => {
    for (let i = 0; i < 6; i += 1) {
      window.dispatchEvent(new Event("alarm-update"));
    }
  });
  await page.waitForTimeout(500);
  // Burst coalescing must keep overview refresh bounded (<= 2 extra calls, not 6!)
  expect(overviewCalls - beforeBurst).toBeGreaterThanOrEqual(1);
  expect(overviewCalls - beforeBurst).toBeLessThanOrEqual(2);
  // Slow bad-actors must NOT have been re-triggered by live SSE bursts
  expect(badActorCalls).toBe(1);

  releaseBadActors();
  await expect(
    page.getByText(/Loading recurring alarm contributors/i),
  ).toBeHidden({ timeout: 10000 });
  await context.close();
});
