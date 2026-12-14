import { test, expect } from "@playwright/test";
test.use({
  channel: process.env.DRISHYA_BROWSER || undefined,
  reducedMotion: "reduce",
  viewport: { width: 1500, height: 980 },
});
test("simulation operations and review", async ({ page }) => {
  const base =
    process.env.DRISHYA_BASE ||
    "http://127.0.0.1:" + (process.env.DRISHYA_PORT || "3000");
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
    if (name !== "login") {
      await expect(page.getByTestId("connection-status")).toHaveText(/Live/);
      await expect(page.locator("main .animate-pulse")).toHaveCount(0);
      if (name.includes("overview"))
        await expect(
          page.locator(".recharts-pie-sector").first(),
        ).toBeVisible();
    }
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
  // The overview depends on a network request. Under load the page can show its
  // error card first, so retry once and give the request more time. The check
  // itself is unchanged: the KPI card must appear.
  const waitForOverview = async () => {
    const active = page.getByText("Active Alarms", { exact: true });
    const retry = page.getByRole("button", { name: "Retry", exact: true });
    for (let attempt = 0; attempt < 4; attempt += 1) {
      if (await active.isVisible().catch(() => false)) return;
      if (await retry.isVisible().catch(() => false)) {
        await retry.click().catch(() => {});
      }
      await page.waitForTimeout(1500);
    }
    try {
      await expect(active).toBeVisible({ timeout: 15000 });
    } catch (error) {
      const body = await page
        .locator("body")
        .innerText()
        .catch(() => "<unreadable>");
      throw new Error(
        `${error.message}\nURL: ${page.url()}\nBODY: ${body.slice(0, 400)}`,
      );
    }
  };
  await page.goto(base);
  await expect(page.getByRole("button", { name: "Sign in" })).toBeEnabled();
  await capture("login");
  await page.getByLabel("Username").fill("admin");
  await page.getByLabel("Password").fill(process.env.DRISHYA_DEMO_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Operations overview")).toBeVisible();
  await expect(page.getByLabel("Plant", { exact: true })).toHaveValue(
    "sagd-demo-01",
  );
  await waitForOverview();
  await expect(
    page.getByRole("heading", { name: "Needs Your Attention" }),
  ).toBeVisible();
  await capture("overview");
  await page.keyboard.press("Control+k");
  await page.getByPlaceholder(/Search modules/).fill("PI-204");
  await expect(
    page.getByRole("button", { name: /tag.*PI-204A/i }).first(),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByLabel("Toggle sidebar").click();
  await page.getByLabel("Toggle sidebar").click();
  // Add one fresh alarm so a repeated run on the same database still has an
  // open PI-204A alarm to acknowledge.
  const csrf = (await page.context().cookies()).find(
    (cookie) => cookie.name === "drishya_csrf",
  );
  const simulated = await page.request.post(
    `${base}/api/v1/events/simulate?tag_name=PI-204A&count=1`,
    {
      headers: csrf
        ? { "X-CSRF-Token": decodeURIComponent(csrf.value) }
        : {},
    },
  );
  expect(simulated.ok()).toBeTruthy();
  await open("alarms");
  await Promise.all([
    page.waitForResponse((r) => r.url().includes("search=PI-204A") && r.ok()),
    page.getByPlaceholder(/Search tag/).fill("PI-204A"),
  ]);
  await expect(page.locator("tbody tr").first()).toContainText("PI-204A");
  await capture("alarms");
  // Pick the newest row that is still open; older rows can already be
  // acknowledged when this test runs twice on the same database.
  let acknowledged = false;
  const inspect = page.getByText("Inspect", { exact: true });
  for (let index = 0; index < 5 && !acknowledged; index += 1) {
    await inspect.nth(index).click();
    // The drawer fills when the activation request returns.
    await expect(page.getByText("Activation", { exact: true })).toBeVisible();
    const button = page.getByText("Acknowledge Alarm", { exact: true });
    if (await button.count()) {
      await button.first().click();
      acknowledged = true;
      break;
    }
    await page.getByLabel("Close drawer").click();
    await expect(page.getByText("Activation", { exact: true })).toHaveCount(0);
  }
  expect(acknowledged, "no open alarm to acknowledge").toBe(true);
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
  await expect(page.getByText(/\[ALARM\]/).first()).toBeVisible();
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
    ["equipment", "Search equipment"],
    ["help", "Five common tasks"],
    ["historical", "Monthly alarm volume"],
    ["case-study", "Exhibit 1"],
    ["data-health", "Historical case data"],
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
    if (path === "twin") {
      await page
        .getByText(/Centrifugal Pump/)
        .first()
        .click();
      await expect(page.getByText("Inspect alarm history")).toBeVisible();
      await expect(page.getByText(/First activations in/)).toBeVisible();
    }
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
      await page.getByText("Predict Next-Alarm Distribution").click();
      await expect(page.getByText(/Experimental ranking/)).toBeVisible();
    }
    if (path === "models") {
      const select = page.getByLabel("Sequence version");
      for (const version of ["2.1.0", "2.0.0"]) {
        await select.selectOption(version);
        await page
          .getByPlaceholder("Reason for comparison or rollback")
          .fill("Simulation version comparison");
        page.once("dialog", (dialog) => dialog.accept());
        await page.getByText("Save experiment").click();
        await expect(
          page.getByText("Selected version " + version, { exact: false }),
        ).toBeVisible();
      }
    }
    if (path === "handover") {
      const [queued] = await Promise.all([
        page.waitForResponse(
          (response) =>
            response.request().method() === "POST" &&
            new URL(response.url()).pathname === "/api/v1/handovers/jobs",
        ),
        page.getByRole("button", { name: "Prepare handover" }).click(),
      ]);
      expect(queued.status(), "handover job should be accepted").toBe(202);
      // Compose runs a separate worker; its sweep can take up to 10 seconds to
      // start a job. Wait for the UI's terminal status, not the default 5s.
      const status = page.locator("main section").first().getByRole("status");
      await expect(status).toHaveText(
        /Handover saved|Report failed|Unable to check|Still processing/,
        { timeout: 35_000 },
      );
      expect(await status.innerText()).toBe("Handover saved.");
      await expect(
        page.getByRole("heading", { name: "Awaiting independent review" }),
      ).toBeVisible();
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
  await waitForOverview();
  // Check every supported width for horizontal overflow.
  const layout = async () =>
    page.evaluate(() => {
      const viewport = document.documentElement.clientWidth;
      const offenders = [...document.querySelectorAll("body *")]
        .map((element) => {
          const rect = element.getBoundingClientRect();
          return {
            tag: element.tagName,
            className:
              typeof element.className === "string" ? element.className : "",
            left: Math.round(rect.left),
            right: Math.round(rect.right),
            width: Math.round(rect.width),
          };
        })
        .filter(
          (element) =>
            element.right > window.innerWidth + 1 || element.left < -1,
        )
        .slice(0, 20);
      return {
        viewport,
        documentWidth: document.documentElement.scrollWidth,
        bodyWidth: document.body.scrollWidth,
        offenders,
      };
    });
  for (const width of [320, 360, 390, 430, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto(base, { waitUntil: "domcontentloaded" });
    await waitForOverview();
    // Measure repeatedly so a card that is still animating in cannot cause a
    // false failure, and keep the last measurement for the error message.
    let measured = await layout();
    for (let attempt = 0; attempt < 20; attempt += 1) {
      if (measured.documentWidth <= measured.viewport) break;
      await page.waitForTimeout(250);
      measured = await layout();
    }
    expect(
      measured.documentWidth,
      `Layout overflow at ${width}px: ` + JSON.stringify(measured, null, 2),
    ).toBeLessThanOrEqual(measured.viewport);
  }
  // The new data pages must not overflow the smallest screens either.
  for (const path of ["historical", "case-study", "data-health"]) {
    for (const width of [320, 390]) {
      await page.setViewportSize({ width, height: 900 });
      await page.goto(base + "/" + path, { waitUntil: "domcontentloaded" });
      await page.waitForTimeout(800);
      const measured = await layout();
      expect(
        measured.documentWidth,
        `${path} overflow at ${width}px: ` + JSON.stringify(measured, null, 2),
      ).toBeLessThanOrEqual(measured.viewport);
    }
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(base, { waitUntil: "domcontentloaded" });
  await waitForOverview();
  await page.getByLabel("Open menu").click();
  await expect(page.getByLabel("Close navigation")).toBeVisible();
  await page.getByLabel("Close navigation").click();
  await expect(
    page.getByRole("heading", { name: "Operations overview" }),
  ).toBeVisible();
  await capture("mobile-overview");
  await page.getByText("Sign out", { exact: true }).click();
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
});
