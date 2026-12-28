import { test, expect } from "@playwright/test";

test("twin schematic fallback, selection, and zero 3D/WASM on core routes", async ({
  page,
}) => {
  const base = "http://127.0.0.1:" + (process.env.DRISHYA_PORT || "3000");
  const heavyRequests = [];
  page.on("request", (req) => {
    const url = req.url();
    if (/dotlottie|player-.*\.wasm|\.glb(\?|$)|three/i.test(url)) {
      heavyRequests.push(url);
    }
  });

  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(base + "/");
  await expect(page.getByRole("button", { name: "Sign in" })).toBeEnabled();
  await page.getByLabel("Username").fill("admin");
  await page.getByLabel("Password").fill(process.env.DRISHYA_DEMO_PASSWORD || "");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Operations overview")).toBeVisible();

  await page.goto(base + "/alarms", { waitUntil: "domcontentloaded" });
  await expect(page.locator("main h1").first()).toBeVisible();
  expect(heavyRequests, "Core routes must not load 3D/GLB/Lottie WASM").toEqual([]);

  await page.goto(base + "/twin", { waitUntil: "domcontentloaded" });
  await expect(
    page.getByRole("heading", { name: "Equipment Digital Twin" }),
  ).toBeVisible();
  await expect(
    page.getByText("Registry schematic · Read-only · Not an as-built plant model"),
  ).toBeVisible();
  await expect(
    page.getByRole("table", { name: "Equipment registry" }),
  ).toBeVisible();
  const list = page.getByRole("region", { name: "Equipment list" });
  await list.getByRole("row").nth(1).getByRole("button").click();
  await expect(
    page.getByRole("region", { name: "Selected equipment inspector" }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: /3D schematic/ }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Open 2D asset graph" }),
  ).toBeVisible();
});
