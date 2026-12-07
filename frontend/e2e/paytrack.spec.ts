import { expect, test } from "@playwright/test";

test("critical merchant workflow: login, configure receiving account, generate fixed QR, record pending txn", async ({
  page,
}) => {
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "Owner Sign In" })).toBeVisible();

  await page.getByLabel("Email Address").fill("owner@paytrack.in");
  await page.getByLabel("Password").fill("ChangeMe!PayTrack2026");
  await page.getByRole("button", { name: "Sign in to PayTrack" }).click();

  await expect(page.getByText("Financial Overview")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("DEMONSTRATION MODE ACTIVE")).toBeVisible();

  const openMenuIfMobile = async () => {
    const btn = page.getByLabel("Open navigation");
    if (await btn.isVisible()) {
      await btn.click();
    }
  };

  // 1. Store Profile: add receiving account if none exists
  await openMenuIfMobile();
  await page.getByRole("link", { name: "Store Profile" }).click();
  await expect(page.getByRole("heading", { name: "Store Profile & Receiving Accounts" })).toBeVisible();

  if (!(await page.getByText("lakshmidevi@okaxis").first().isVisible())) {
    await page.getByPlaceholder("Verified Beneficiary Name").fill("Lakshmi Devi");
    await page.getByPlaceholder("UPI ID (e.g. name@okaxis)").fill("lakshmidevi@okaxis");
    await page.getByPlaceholder("Bank Name").fill("Axis Bank");
    await page.getByPlaceholder("Last 4 Digits").fill("4321");
    await page.getByRole("button", { name: "Add Receiving Account" }).click();
    await expect(page.getByText("lakshmidevi@okaxis").first()).toBeVisible({ timeout: 10_000 });
  }

  // 2. QR Studio: generate fixed-amount QR and verify UPI URI payload
  await openMenuIfMobile();
  await page.getByRole("link", { name: "QR Studio" }).click();
  await expect(page.getByRole("heading", { name: "QR Studio" })).toBeVisible();
  await page.getByRole("button", { name: "Generate & Validate QR" }).click();
  await expect(page.getByText(/upi:\/\/pay\?pa=lakshmidevi%40okaxis/)).toBeVisible({ timeout: 10_000 });

  // 3. Transactions: record a manual pending transaction
  await openMenuIfMobile();
  await page.getByRole("link", { name: "Transactions" }).click();
  await expect(page.getByRole("heading", { name: "Transactions Ledger" })).toBeVisible();
  await page.getByRole("button", { name: "Record Pending" }).click();
  await page.getByPlaceholder("Amount (INR)").fill("125.50");
  await page.getByRole("button", { name: "Save Pending Record" }).click();
  await expect(page.getByText("Pending transaction recorded.")).toBeVisible({ timeout: 10_000 });

  // 4. Analytics & Reports
  await openMenuIfMobile();
  await page.getByRole("link", { name: "Analytics" }).click();
  await expect(page.getByRole("heading", { name: "Business Intelligence & Analytics" })).toBeVisible();
});
