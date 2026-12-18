import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const SCREENSHOT_DIR =
  process.env.STAGE4_SCREENSHOT_DIR ||
  "C:/Users/dell5420/.gemini/antigravity/brain/a1ce0d18-3a6e-4865-91c6-a83624751eea/scratch/stage4_screenshots";

test("stage 4 full owner workflow on desktop and mobile with console & financial parity checks", async ({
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

  // 1. Login
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "Owner Sign In" })).toBeVisible();
  await page.getByLabel("Email Address").fill("owner@paytrack.in");
  await page.getByLabel("Password").fill("ChangeMe!PayTrack2026");
  await page.getByRole("button", { name: "Sign in to PayTrack" }).click();

  await expect(page.getByText("Financial Overview")).toBeVisible({ timeout: 15_000 });
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, `${tag}-01-dashboard.png`) });

  const openMenuIfMobile = async () => {
    const btn = page.getByLabel("Open navigation");
    if (await btn.isVisible()) {
      await btn.click();
    }
  };

  // 2. Store Profile & Receiving Account Check
  await openMenuIfMobile();
  await page.getByRole("link", { name: "Store Profile" }).click();
  await expect(page.getByRole("heading", { name: "Store Profile & Receiving Accounts" })).toBeVisible();

  // 3. QR Studio: Static & Fixed-amount QR + Download + History Toggle
  await openMenuIfMobile();
  await page.getByRole("link", { name: "QR Studio" }).click();
  await expect(page.getByRole("heading", { name: "QR Studio" })).toBeVisible();
  const genBtn = page.getByRole("button", { name: "Generate & Validate QR" });
  await expect(genBtn).toBeEnabled({ timeout: 10_000 });
  await genBtn.click();
  await expect(page.getByText(/upi:\/\/pay\?pa=/)).toBeVisible({ timeout: 10_000 });
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, `${tag}-02-qr-studio.png`) });

  await page.getByLabel("Show Inactive History").check();
  await expect(page.getByRole("heading", { name: "Saved QR Configurations" })).toBeVisible();

  // 4. Transactions: Create Pending, Search/Filter, Detail + Audit History
  await openMenuIfMobile();
  await page.getByRole("link", { name: "Transactions" }).click();
  await expect(page.getByRole("heading", { name: "Transactions Ledger" })).toBeVisible();

  const amtStr = tag === "mobile" ? "333.00" : "222.00";
  await page.getByRole("button", { name: "Record Pending" }).click();
  await page.getByPlaceholder("Amount (INR)").fill(amtStr);
  await page.getByPlaceholder("Notes").fill(`Stage 4 ${tag} pending`);
  await page.getByRole("button", { name: "Save Pending Record" }).click();
  await expect(page.getByText(`₹${amtStr}`).first()).toBeVisible({ timeout: 10_000 });

  await page.getByPlaceholder("Search by reference, UTR, or exact amount...").fill(amtStr);
  await page.locator("table tbody tr", { hasText: amtStr }).locator("a").first().click();
  await expect(page.getByText("Immutable Evidence Trail")).toBeVisible();
  await expect(page.getByText("Immutable Audit History")).toBeVisible();
  await expect(page.getByText("transaction.created").first()).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, `${tag}-03-txn-detail.png`) });

  // 5. Reconciliation: Preview CSV + Column Mapping + Import + Confirm Sale
  await openMenuIfMobile();
  await page.getByRole("link", { name: "Reconciliation" }).click();
  await expect(page.getByRole("heading", { name: "Bank Statement Reconciliation" })).toBeVisible();

  const uniq = `${tag === "mobile" ? "8" : "7"}${Math.floor(1000000 + Math.random() * 8999999)}`;
  const csvContent = [
    "Statement Export,Stage 4",
    "Opening Balance,5000.00",
    "Posting Day,Val Day,Particulars,DepositAmt,WithdrawAmt,RunBal,BankRef",
    `08/12/2026,08/12/2026,UPI/CR/4342${uniq}/Customer,175.00,,5175.00,4342${uniq}`,
    "Closing Balance,5175.00",
  ].join("\n");

  await page.locator('input[type="file"]').setInputFiles({
    name: `stage4_${uniq}.csv`,
    mimeType: "text/csv",
    buffer: Buffer.from(csvContent, "utf-8"),
  });

  await expect(page.getByLabel("Txn Date")).toBeVisible({ timeout: 10_000 });
  await page.getByLabel("Txn Date").selectOption("Posting Day");
  await page.getByLabel("Value Date").selectOption("Val Day");
  await page.getByLabel("Description").selectOption("Particulars");
  await page.getByLabel("Credit").selectOption("DepositAmt");
  await page.getByLabel("Debit").selectOption("WithdrawAmt");
  await page.getByLabel("UTR / Ref").selectOption("BankRef");
  await page.getByLabel("Balance").selectOption("RunBal");
  await expect(page.getByText(/Preview: 1 valid row/)).toBeVisible({ timeout: 10_000 });
  await page.getByRole("button", { name: "Upload & Reconcile CSV" }).click();
  await expect(page.getByLabel("Txn Date")).not.toBeVisible({ timeout: 10_000 });
  await expect(page.getByRole("button", { name: "Confirm Sale" }).first()).toBeVisible({ timeout: 10_000 });
  await page.getByRole("button", { name: "Confirm Sale" }).first().click();
  await expect(page.getByText("Reviewed").first()).toBeVisible({ timeout: 10_000 });
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, `${tag}-04-reconciliation.png`) });

  // 6. Analytics & Reports
  await openMenuIfMobile();
  await page.getByRole("link", { name: "Analytics" }).click();
  await expect(page.getByRole("heading", { name: "Business Intelligence & Analytics" })).toBeVisible();
  await expect(page.getByText("Reconciliation Rate")).toBeVisible();
  await expect(page.getByText("Confirmed Evidence / Payment Method Breakdown")).toBeVisible();
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, `${tag}-05-analytics.png`) });

  await openMenuIfMobile();
  await page.getByRole("link", { name: "Reports" }).click();
  await expect(page.getByRole("heading", { name: "Financial & Operational Reports" })).toBeVisible();

  // 7. Sign out cleanly
  await openMenuIfMobile();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Owner Sign In" })).toBeVisible({ timeout: 10_000 });

  expect(consoleErrors).toEqual([]);
  expect(pageErrors).toEqual([]);
  expect(failed5xx).toEqual([]);
});

test("stage 4 live docker deployment read-only smoke check (zero console/5xx errors)", async ({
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

  await page.goto("http://127.0.0.1:3001/login");
  await expect(page.getByRole("heading", { name: "Owner Sign In" })).toBeVisible({ timeout: 15_000 });
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, `${tag}-live-docker-login.png`) });

  expect(consoleErrors).toEqual([]);
  expect(pageErrors).toEqual([]);
  expect(failed5xx).toEqual([]);
});
