import { expect, test, type Page } from "@playwright/test";
import { join } from "node:path";

const screenshots = process.env.RESOLVE_SCREENSHOTS;

async function capture(page: Page, name: string) {
  if (!screenshots) return;
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: join(screenshots, `${name}.png`), fullPage: true });
}

test("searches, inspects the duplicate charge, and approves exactly one refund", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/");
  const queue = page.getByRole("complementary", { name: "Investigation queue" });
  const search = queue.getByRole("searchbox", { name: "Search investigations" });
  await search.fill("ord-10482");
  await expect(queue.getByRole("button", { name: /ORD-10482.*Maya Chen/ })).toBeVisible();
  await expect(queue.getByRole("button", { name: /ORD-10483/ })).toHaveCount(0);
  await search.press("Enter");
  await expect(page.getByRole("heading", { name: "Maya Chen" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Duplicate charge confirmed" })).toBeVisible();
  await search.clear();
  await expect(queue.getByRole("button", { name: /ORD-10486/ })).toBeVisible();
  await search.blur();
  await queue.getByRole("button", { name: /ORD-10485/ }).click();
  await expect(page.getByRole("heading", { name: "Sam Rivera" })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Maya Chen" })).toBeVisible();
  await page.goForward();
  await expect(page.getByRole("heading", { name: "Sam Rivera" })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Maya Chen" })).toBeVisible();
  await capture(page, "investigation");

  const duplicate = page.getByRole("listitem").filter({ hasText: /09:22.*Charge completed/ });
  await page.setViewportSize({ width: 390, height: 844 });
  const shortcut = page.getByRole("link", { name: "Jump to findings & resolution" });
  await shortcut.click();
  await expect(page.getByRole("heading", { name: "Findings & resolution" })).toBeFocused();
  await duplicate.getByRole("button", { name: "Inspect Charge completed from Payments" }).focus();
  await page.keyboard.press("Tab");
  await expect(page.locator("summary").filter({ hasText: "Supporting records" })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toBeFocused();
  await page.setViewportSize({ width: 1440, height: 960 });

  await duplicate.getByRole("button", { name: "Inspect Charge completed from Payments" }).click();
  await expect(page.getByRole("tab", { name: "Source records" })).toHaveAttribute("aria-selected", "true");
  const source = page.locator("details[open]").filter({ has: page.locator("summary", { hasText: "PAY-89204" }) });
  await expect(source).toContainText('"value_minor": 12900');

  await page.getByRole("tab", { name: "Timeline" }).click();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Source records" })).toBeFocused();
  await page.getByRole("tab", { name: "Timeline" }).click();
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Approve resolution" });
  await expect(dialog).toContainText("$129.00");
  await dialog.getByRole("textbox", { name: "Review reason" }).fill("Both captures settled. Refund the later charge.");
  await dialog.getByLabel("Reviewer password").fill("incorrect-demo-password");
  const denied = page.waitForResponse(response => response.request().method() === "PUT" && response.url().includes("/reviews/"));
  await dialog.getByRole("button", { name: "Confirm approval" }).click();
  expect((await denied).status()).toBe(401);
  await expect(dialog.getByRole("alert")).toBeVisible();
  await dialog.getByLabel("Reviewer password").fill("demo");
  await dialog.getByRole("button", { name: "Confirm approval" }).click();
  await expect(page.getByRole("tabpanel").getByRole("heading", { name: "Simulated refund executed" })).toBeVisible();
  await expect(page.getByRole("tabpanel")).toContainText("Both captures settled.");
  await expect(page.getByRole("tabpanel")).toContainText(/REF-[0-9a-f]{24}/);
  await capture(page, "refund-audit");

  await page.reload();
  await expect(page.getByText("Refund completed", { exact: true })).toHaveCount(1);
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("stale evidence requires a refresh and a new review", async ({ page, request }) => {
  const source = await request.get("/api/cases/ORD-10482");
  const current = await source.json();
  // Use the recorded pre-refund proposal if an earlier test has already resolved the case.
  const finding = current.audit[0]?.finding ?? current.findings[0];
  const original = { ...current, findings: [finding], audit: [], status: "Needs review", payment_source: "stripe_test", demo_login: false };
  let changed = false;
  let submissions = 0;
  await page.route("**/api/cases/ORD-10482", route => route.fulfill({ json: changed
    ? { ...original, findings: [], status: "Healthy" } : original }));
  await page.route("**/api/cases/ORD-10482/reviews/*", route => {
    changed = true;
    submissions++;
    return route.fulfill({ status: 409, json: { detail: "Source evidence changed. Review the refreshed case." } });
  });
  await page.goto("/?order=ORD-10482");
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("Stripe test mode");
  await expect(dialog.getByLabel("Reviewer username")).toHaveValue("");
  await expect(dialog.getByLabel("Reviewer password")).toHaveValue("");
  await dialog.getByLabel("Reviewer username").fill("test-reviewer");
  await dialog.getByLabel("Reviewer password").fill("test-placeholder");
  await dialog.getByLabel("Review reason").fill("Compare both captures.");
  await dialog.getByRole("button", { name: "Confirm approval" }).click();
  await expect(dialog.getByRole("alert")).toContainText("Source evidence changed");
  await expect(dialog.getByRole("button", { name: "Confirm approval" })).toHaveCount(0);
  await dialog.getByRole("button", { name: "Refresh case evidence" }).click();
  await expect(page.getByRole("heading", { name: "No discrepancies" })).toBeVisible();
  expect(submissions).toBe(1);
});

test("records a manual approval, rejects uncertain delivery, and shows healthy controls", async ({ page }) => {
  await page.goto("/?order=ORD-10483");
  await expect(page.getByRole("heading", { name: "Paid order missing fulfillment" })).toBeVisible();
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await page.getByRole("textbox", { name: "Review reason" }).fill("Payment settled before the fulfillment deadline.");
  await page.getByRole("button", { name: "Confirm approval" }).click();
  await expect(page.getByRole("tabpanel").getByRole("heading", { name: "Approval recorded" })).toBeVisible();

  await page.getByRole("button", { name: /ORD-10484.*Alex Morgan/ }).click();
  await expect(page.getByRole("heading", { name: "Delivery status conflicts" })).toBeVisible();
  await expect(page.getByText("Uncertain evidence", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Reject", exact: true }).click();
  await page.getByRole("textbox", { name: "Review reason" }).fill("Review with the carrier lead before opening a trace.");
  await page.getByRole("button", { name: "Confirm rejection" }).click();
  await expect(page.getByRole("tabpanel").getByRole("heading", { name: "Proposal rejected" })).toBeVisible();

  await page.getByRole("button", { name: /ORD-10485.*Sam Rivera/ }).click();
  await expect(page.getByRole("heading", { name: "No discrepancies" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toHaveCount(0);
});

test("renders the complete case and source navigation on a phone viewport", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/?order=ORD-10486");
  await expect(page.getByRole("heading", { name: "Riley Brooks" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "No discrepancies" })).toBeVisible();
  await expect(page.getByText("Refund completed", { exact: true })).toBeVisible();
  const widths = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
  expect(widths[0]).toBeLessThanOrEqual(widths[1]);
  await expect(page.getByRole("button", { name: /ORD-10486.*Riley Brooks/ })).toBeInViewport({ ratio: 0.99 });
  await capture(page, "mobile");
  await page.getByRole("button", { name: "Inspect Refund completed from Payments" }).click();
  await expect(page.locator("details[open]").filter({ hasText: "REF-491" })).toBeVisible();
});

test("pending Stripe approval reconciles through the existing audit entry", async ({ page, request }) => {
  const current = await (await request.get("/api/cases/ORD-10482")).json();
  const finding = current.audit[0]?.finding ?? current.findings[0];
  const review = { at: "2025-03-12T10:00:00Z", actor: "Test reviewer", reason: "Both charges captured",
    decision: "approve", finding, outcome: "pending", receipt: "", evidence_snapshot: {} };
  await page.route("**/api/cases/ORD-10482", route => route.fulfill({ json: {
    ...current, payment_source: "stripe_test", demo_login: false, audit: [review], findings: [finding],
  } }));
  let calls = 0;
  await page.route("**/reviews/*/reconcile", route => {
    expect(route.request().method()).toBe("POST");
    expect(Boolean(route.request().headers().authorization)).toBe(true);
    calls++;
    review.outcome = "stripe_refunded";
    review.receipt = "re_browser_fixture";
    return route.fulfill({ json: review });
  });
  await page.goto("/?order=ORD-10482");
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Reconcile refund" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Reviewer username").fill("test-reviewer");
  await dialog.getByLabel("Reviewer password").fill("test-placeholder");
  await dialog.getByRole("button", { name: "Reconcile refund" }).click();
  await expect(page.getByRole("tabpanel")).toContainText("Stripe test refund confirmed");
  await expect(page.getByRole("tabpanel")).toContainText("re_browser_fixture");
  await expect(page.getByRole("button", { name: "Reconcile refund" })).toHaveCount(0);
  expect(calls).toBe(1);
});

test("operator records a read-only evidence check while replacement refunds stay blocked", async ({ page, request }) => {
  const current = await (await request.get("/api/cases/ORD-10482")).json();
  const finding = current.audit[0]?.finding ?? current.findings[0];
  const review = { at: "2025-03-12T10:00:00Z", actor: "Reviewer", reason: "Two captures",
    decision: "approve", finding, outcome: "operator_investigation", receipt: null, evidence_snapshot: {},
    investigation_reason: "Conflicting provider receipt", reconciliation_checks: [] as object[] };
  const changed = { ...finding, proposal: { ...finding.proposal, id: "f".repeat(24) } };
  await page.route("**/api/cases/ORD-10482", route => route.fulfill({ json: {
    ...current, payment_source: "stripe_test", demo_login: false, audit: [review], findings: [changed],
  } }));
  await page.route("**/reviews/*/reconcile", route => {
    const { reason } = route.request().postDataJSON();
    expect(reason).toBe("Receipt amount differs");
    expect(Boolean(route.request().headers().authorization)).toBe(true);
    review.reconciliation_checks.push({ at: review.at, actor: "Investigator", reason, outcome: review.outcome });
    return route.fulfill({ json: review });
  });
  await page.goto("/?order=ORD-10482");
  await expect(page.getByText("Conflicting provider receipt")).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Check provider evidence" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Reviewer username").fill("investigator");
  await dialog.getByLabel("Reviewer password").fill("fixture");
  await dialog.getByLabel("Investigation notes").fill("Receipt amount differs");
  await dialog.getByRole("button", { name: "Record evidence check" }).click();
  await expect(page.getByRole("tabpanel")).toContainText("Receipt amount differs");
});
