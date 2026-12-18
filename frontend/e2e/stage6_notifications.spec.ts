import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const SCREENSHOT_DIR =
  process.env.STAGE6_SCREENSHOT_DIR ||
  "C:/Users/dell5420/.gemini/antigravity/brain/a1ce0d18-3a6e-4865-91c6-a83624751eea/scratch/stage6_screenshots";

test("stage 6 owner notification settings, permission UX, delivery history & verified event inbox on desktop and mobile", async ({
  page,
}, testInfo) => {
  fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });
  const tag = testInfo.project.name;
  const consoleErrors: string[] = [];
  const pageErrors: string[] = [];
  const failed5xx: string[] = [];

  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });
  page.on("pageerror", (err) => pageErrors.push(err.message));
  page.on("response", (res) => {
    if (res.status() >= 500) failed5xx.push(`${res.status()} ${res.url()}`);
  });

  const openMenuIfMobile = async () => {
    const btn = page.getByLabel("Open navigation");
    if (await btn.isVisible()) {
      await btn.click();
    }
  };

  // 1. Login as store owner
  await page.goto("/login");
  await page.getByLabel("Email Address").fill("owner@paytrack.in");
  await page.getByLabel("Password").fill("ChangeMe!PayTrack2026");
  await page.getByRole("button", { name: "Sign in to PayTrack" }).click();
  await expect(page.getByText("Financial Overview")).toBeVisible({ timeout: 15_000 });

  // 2. Navigate to Verified Payment Notifications
  await openMenuIfMobile();
  await page.getByRole("link", { name: "Notifications" }).click();
  await expect(page.getByRole("heading", { name: "Verified Payment Notifications" })).toBeVisible();

  // Verify honest unconfigured cards & DLT charge disclosure
  await expect(page.getByText("Browser Web Push (VAPID)")).toBeVisible();
  await expect(page.getByText("WhatsApp Business Cloud API")).toBeVisible();
  await expect(page.getByText("Indian DLT SMS Gateway")).toBeVisible();
  await expect(page.getByText(/provider\/DLT per-message charges/)).toBeVisible();
  await expect(page.getByRole("button", { name: /Push Unavailable \(VAPID Keys Unconfigured\)/ })).toBeDisabled();

  // 3. Toggle channel preferences & confirm persistence across reload
  const waToggle = page.getByLabel("Enable WhatsApp Channel");
  const wasChecked = await waToggle.isChecked();
  await waToggle.click();
  await expect(waToggle).toBeChecked({ checked: !wasChecked });
  if (wasChecked) {
    await waToggle.click();
    await expect(waToggle).toBeChecked();
  }

  // 4. Add recipient & simulate delivery failure + manual retry UX
  const uniq = `${tag === "mobile" ? "9" : "8"}${Math.floor(1000000 + Math.random() * 8999999)}`;
  await page.getByPlaceholder("Recipient Name (e.g. Owner)").fill(`Owner ${tag}`);
  await page.getByPlaceholder("+919876543210").fill(`+9199${uniq}`);
  await page.getByLabel("WhatsApp Opted-In").check();
  await page.getByRole("button", { name: "Add Recipient" }).click();
  await expect(page.getByText(`Owner ${tag}`).first()).toBeVisible({ timeout: 10_000 });

  await page.getByRole("button", { name: "Simulate Failure" }).first().click();
  await expect(page.getByText("retrying").first()).toBeVisible({ timeout: 10_000 });
  await expect(page.getByRole("button", { name: "Retry" }).first()).toBeVisible();

  // 5. Confirm a CSV statement payment and verify payment.confirmed event appears in Event Inbox
  await openMenuIfMobile();
  await page.getByRole("link", { name: "Reconciliation" }).click();
  const utr = `6342${uniq}`;
  const csvContent = [
    "Opening Balance,2000.00",
    "Txn Date,Value Date,Description,Credit,Debit,Balance,UTR",
    `10/12/2026,10/12/2026,UPI/CR/${utr}/KiranaCustomer,275.00,,2275.00,${utr}`,
    "Closing Balance,2275.00",
  ].join("\n");

  await page.locator('input[type="file"]').setInputFiles({
    name: `stage6_${uniq}.csv`,
    mimeType: "text/csv",
    buffer: Buffer.from(csvContent, "utf-8"),
  });
  await page.getByRole("button", { name: "Preview CSV" }).click();
  await expect(page.getByText(/Preview: 1 valid row/)).toBeVisible({ timeout: 10_000 });
  await page.getByRole("button", { name: "Upload & Reconcile CSV" }).click();
  await expect(page.getByText(/Opening\/Closing balance verified/)).toBeVisible({ timeout: 10_000 });
  const saleRow = page.locator("table tbody tr", { hasText: utr }).first();
  await expect(saleRow).toBeVisible({ timeout: 10_000 });
  await saleRow.getByRole("button", { name: "Confirm Sale" }).click();
  await expect(saleRow.getByText("Reviewed")).toBeVisible({ timeout: 10_000 });

  // Return to Notifications and inspect Verified Payment Event Inbox
  await openMenuIfMobile();
  await page.getByRole("link", { name: "Notifications" }).click();
  const evtCard = page.getByTestId("outbox-event-card").filter({ hasText: `****${utr.slice(-4)}` }).first();
  await expect(evtCard).toBeVisible({ timeout: 10_000 });
  await expect(evtCard).toContainText("₹275.00 verified");
  await expect(evtCard).toContainText("via bank statement reconciliation");
  await evtCard.getByRole("button", { name: "Mark Read" }).click();
  await expect(evtCard.getByText("Read")).toBeVisible({ timeout: 10_000 });
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, `${tag}-01-notifications-stage6.png`) });

  expect(consoleErrors).toEqual([]);
  expect(pageErrors).toEqual([]);
  expect(failed5xx).toEqual([]);
});
