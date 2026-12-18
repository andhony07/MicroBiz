import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const SCREENSHOT_DIR =
  process.env.STAGE5_SCREENSHOT_DIR ||
  "C:/Users/dell5420/.gemini/antigravity/brain/a1ce0d18-3a6e-4865-91c6-a83624751eea/scratch/stage5_screenshots";

test("stage 5 csv-first pilot controls on reconciliation, integrations, store profile & qr studio", async ({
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

  // 1. Login
  await page.goto("/login");
  await page.getByLabel("Email Address").fill("owner@paytrack.in");
  await page.getByLabel("Password").fill("ChangeMe!PayTrack2026");
  await page.getByRole("button", { name: "Sign in to PayTrack" }).click();
  await expect(page.getByText("Financial Overview")).toBeVisible({ timeout: 15_000 });

  // 2. Store Profile & QR Studio operational consent prerequisite
  await openMenuIfMobile();
  await page.getByRole("link", { name: "Store Profile" }).click();
  await expect(page.getByText(/Operational Prerequisite:/)).toBeVisible();

  await openMenuIfMobile();
  await page.getByRole("link", { name: "QR Studio" }).click();
  await expect(page.getByText(/Generating a QR displays payment instructions only/)).toBeVisible();

  // 3. Payment Integration Settings CSV-first primary workflow & gated Bank API form
  await openMenuIfMobile();
  await page.getByRole("link", { name: "Integrations" }).click();
  await expect(
    page.getByText("Active Primary Workflow: Bank Statement CSV Verification (Free-First)")
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Save Encrypted Credentials" })).toBeDisabled();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, `${tag}-01-integrations-csv-first.png`) });

  // 4. Bank Reconciliation Stage 5 enhancements: account selector, date format, balance consistency, match_reason, Reject button
  await openMenuIfMobile();
  await page.getByRole("link", { name: "Reconciliation" }).click();
  await expect(page.getByLabel("Receiving Bank Account")).toBeVisible();
  await expect(page.getByLabel("Statement Date Format")).toBeVisible();

  const uniq = `${tag === "mobile" ? "6" : "5"}${Math.floor(1000000 + Math.random() * 8999999)}`;
  const csvContent = [
    "\ufeffOpening Balance;4000.00",
    "Txn Date;Value Date;Description;Credit;Debit;Balance;UTR",
    `05/06/2026;05/06/2026;"UPI/CR/5342${uniq}/Grocery Bill";350.00;;4350.00;5342${uniq}`,
    "Closing Balance;4350.00",
  ].join("\n");

  await page.locator('input[type="file"]').setInputFiles({
    name: `stage5_${uniq}.csv`,
    mimeType: "text/csv",
    buffer: Buffer.from(csvContent, "utf-8"),
  });

  await page.getByRole("button", { name: "Preview CSV" }).click();
  await expect(page.getByText(/Preview: 1 valid row/)).toBeVisible({ timeout: 10_000 });
  await expect(page.getByText("Balance Consistent")).toBeVisible();
  await expect(page.getByText(/day and month are both ≤ 12/)).toBeVisible();

  await page.getByRole("button", { name: "Upload & Reconcile CSV" }).click();
  await expect(page.getByText(/Opening\/Closing balance verified/)).toBeVisible({ timeout: 10_000 });
  await expect(page.getByText(/Unmatched incoming bank credit/).first()).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, `${tag}-02-reconciliation-stage5.png`) });

  expect(consoleErrors).toEqual([]);
  expect(pageErrors).toEqual([]);
  expect(failed5xx).toEqual([]);
});
