import { test, expect } from "@playwright/test";

test("overview queue stays responsive with single in-flight request + trailing refresh under SSE bursts", async ({
  browser,
}) => {
  const base = "http://127.0.0.1:" + (process.env.DRISHYA_PORT || "3000");
  const context = await browser.newContext({
    viewport: { width: 1280, height: 800 },
  });
  const page = await context.newPage();

  let overviewCalls = 0;
  let activeOverview = 0;
  let maxConcurrentOverview = 0;
  let badActorCalls = 0;
  let releaseFirstOverview;
  const firstOverviewGate = new Promise((resolve) => {
    releaseFirstOverview = resolve;
  });
  let releaseBadActors;
  const badActorsGate = new Promise((resolve) => {
    releaseBadActors = resolve;
  });

  await page.route("**/api/v1/metrics/overview*", async (route) => {
    overviewCalls += 1;
    activeOverview += 1;
    maxConcurrentOverview = Math.max(maxConcurrentOverview, activeOverview);
    try {
      if (overviewCalls === 1) {
        await firstOverviewGate;
      }
      await route.continue();
    } finally {
      activeOverview -= 1;
    }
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

  await expect.poll(() => overviewCalls).toBe(1);

  // Fire alarm-update events across multiple coalescing windows while the
  // healthy first overview request is still in flight.
  await page.evaluate(async () => {
    for (let burst = 0; burst < 3; burst += 1) {
      window.dispatchEvent(new Event("alarm-update"));
      window.dispatchEvent(new Event("alarm-update"));
      await new Promise((r) => setTimeout(r, 120));
    }
  });

  // Must NEVER abort or launch a second concurrent same-scope overview request
  expect(overviewCalls).toBe(1);
  expect(maxConcurrentOverview).toBe(1);

  // Release first overview -> it must render immediately and drain exactly ONE trailing refresh
  releaseFirstOverview();
  await expect(page.getByText("Operations overview")).toBeVisible();
  await expect
    .poll(() => overviewCalls, { timeout: 5000 })
    .toBe(2);
  expect(maxConcurrentOverview).toBe(1);
  // Slow bad-actors panel must still be pending and NOT re-triggered by SSE bursts
  expect(
    await page.getByText(/Loading recurring alarm contributors/i).isVisible(),
  ).toBe(true);
  expect(badActorCalls).toBe(1);

  releaseBadActors();
  await expect(
    page.getByText(/Loading recurring alarm contributors/i),
  ).toBeHidden({ timeout: 10000 });
  await context.close();
});
