import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";

test.beforeEach(async ({ context }) => {
  const headers = readFileSync("dist-demo/_headers", "utf8");
  const policy = headers.match(/^\s*Content-Security-Policy: (.+)$/m)?.[1].trim();
  expect(policy).toContain("connect-src 'none'");
  const unexpected: string[] = [];
  await context.route("**/*", async route => {
    const url = new URL(route.request().url());
    if (url.origin !== "http://127.0.0.1:4178" || url.pathname.startsWith("/api/") ||
        ["fetch", "xhr"].includes(route.request().resourceType())) {
      unexpected.push(url.href);
      return route.abort();
    }
    if (route.request().isNavigationRequest()) {
      const response = await route.fetch();
      return route.fulfill({ response, headers: { ...response.headers(), "content-security-policy": policy! } });
    }
    return route.continue();
  });
  context.on("close", () => expect(unexpected).toEqual([]));
});

test("visitor can investigate, refund, reload and reset without network APIs", async ({ page, browser }) => {
  await page.goto("/?order=ORD-10482");
  await expect(page.getByText("Public simulation", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: /GitHub/i })).toHaveAttribute("href", /github\.com\/ilyashussaini\/Resolve/i);
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page.locator('input[type="password"]')).toHaveCount(0);
  await page.getByLabel("Review reason").fill("Two full captures for one checkout");
  await page.getByRole("button", { name: "Confirm approval" }).click();
  await expect(page.getByRole("tabpanel")).toContainText("Two full captures");
  await page.reload();
  await expect(page.getByRole("heading", { name: "Simulated refund executed" })).toBeVisible();
  const visitor = await browser.newContext();
  try {
    const other = await visitor.newPage();
    await other.goto("http://127.0.0.1:4178/?order=ORD-10482");
    await expect(other.getByRole("button", { name: "Approve", exact: true })).toBeVisible();
  } finally { await visitor.close(); }
  page.once("dialog", dialog => dialog.accept());
  await page.getByRole("button", { name: "Reset demo" }).click();
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toBeVisible();

});

test("phone visitor can inspect a reserved refund and record a simulated check", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/?order=ORD-10487");
  await page.getByRole("tab", { name: /Source records/ }).click();
  await expect(page.locator("details.record").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Check provider evidence" }).click();
  await page.getByLabel("Investigation notes").fill("Checked the disputed receipt");
  await page.getByRole("button", { name: "Record evidence check" }).click();
  await expect(page.getByRole("tabpanel")).toContainText("Checked the disputed receipt");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
