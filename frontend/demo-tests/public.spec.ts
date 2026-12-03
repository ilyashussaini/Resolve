import { expect, test as base } from "@playwright/test";
import { readFileSync } from "node:fs";

const origin = "http://127.0.0.1:4178";
const test = base.extend<{ networkGuard: void }>({
  networkGuard: [async ({ context }, use) => {
    const headers = readFileSync("dist-demo/_headers", "utf8");
    const policy = headers.match(/^\s*Content-Security-Policy: (.+)$/m)?.[1].trim();
    expect(policy).toContain("connect-src 'none'");
    const unexpected: string[] = [];
    await context.exposeBinding("reportDemoPolicyViolation", (_source, directive: string) => {
      unexpected.push(`CSP violation: ${directive}`);
    });
    await context.addInitScript(() => {
      window.addEventListener("securitypolicyviolation", event => {
        (window as Window & { reportDemoPolicyViolation?: (directive: string) => void })
          .reportDemoPolicyViolation?.(event.effectiveDirective);
      });
    });
    await context.route("**/*", async route => {
      const request = route.request();
      const url = new URL(request.url());
      if (url.origin !== origin || url.pathname.startsWith("/api/") ||
          ["fetch", "xhr"].includes(request.resourceType())) {
        unexpected.push(url.href);
        return route.abort();
      }
      if (request.isNavigationRequest()) {
        const response = await route.fetch();
        return route.fulfill({ response, headers: { ...response.headers(), "content-security-policy": policy! } });
      }
      return route.continue();
    });
    await use();
    expect(unexpected).toEqual([]);
  }, { auto: true }],
});

test("visitor can investigate, refund, reload and reset without network APIs", async ({ page, browser }) => {
  await page.goto("/?order=ORD-10482");
  await expect(page.getByText("Public simulation", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: /GitHub/i })).toHaveAttribute("href", /github\.com\/ilyashussaini\/Resolve/i);
  await page.getByRole("button", { name: "Inspect Charge completed from Payments" }).last().click();
  await expect(page.locator("details.record[open]")).toContainText("PAY-89204");
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page.locator('input[type="password"]')).toHaveCount(0);
  await page.getByLabel("Review reason").fill("Two full captures for one checkout");
  await page.getByRole("button", { name: "Confirm approval" }).click();
  await expect(page.getByRole("tabpanel")).toContainText("Two full captures");
  await expect(page.locator(".money-strip")).toContainText("$0.00");
  await expect(page.getByRole("tabpanel")).toContainText("Receipt REF-");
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
  await page.getByRole("button", { name: "Record simulated evidence check" }).click();
  await page.getByLabel("Investigation notes").fill("No matching refund receipt is available");
  await page.getByRole("button", { name: "Record evidence check" }).click();
  await expect(page.getByRole("tabpanel")).toContainText("No matching refund receipt is available");
  await expect(page.getByRole("tabpanel")).toContainText("Simulated evidence check recorded");
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});


test("queue includes fulfillment, conflicting shipment and healthy controls", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /ORD-10483/ }).click();
  await expect(page.getByRole("heading", { name: "Paid order missing fulfillment" })).toBeVisible();
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await page.getByLabel("Review reason").fill("Stock is reserved and no shipment was recorded.");
  await page.getByRole("button", { name: "Confirm approval" }).click();
  await expect(page.getByRole("tabpanel")).toContainText("Approval recorded");
  await page.getByRole("button", { name: /ORD-10484/ }).click();
  await expect(page.getByRole("heading", { name: "Delivery status conflicts" })).toBeVisible();
  await page.getByRole("button", { name: "Reject", exact: true }).click();
  await page.getByLabel("Review reason").fill("Carrier evidence needs independent confirmation.");
  await page.getByRole("button", { name: "Confirm rejection" }).click();
  await expect(page.getByRole("tabpanel")).toContainText("Proposal rejected");
  await page.getByRole("button", { name: /ORD-10485/ }).click();
  await expect(page.getByRole("heading", { name: "No discrepancies" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toHaveCount(0);
});

test("a denied storage policy still allows a page-local review", async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, "sessionStorage", {
      get() { throw new DOMException("Storage is disabled", "SecurityError"); },
    });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await page.getByLabel("Review reason").fill("Duplicate checkout payment");
  await page.getByRole("button", { name: "Confirm approval" }).click();
  await expect(page.getByRole("tabpanel")).toContainText("Simulated refund executed");
  page.once("dialog", dialog => dialog.accept());
  await page.getByRole("button", { name: "Reset demo" }).click();
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toBeVisible();
});
