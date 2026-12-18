import { expect, test } from "@playwright/test";

test("stage 3 workflow: transaction filters, audit trail, csv preview & reconciliation, analytics parity", async ({
  page,
}, testInfo) => {
  await page.goto("/login");
  await page.getByLabel("Email Address").fill("owner@paytrack.in");
  await page.getByLabel("Password").fill("ChangeMe!PayTrack2026");
  await page.getByRole("button", { name: "Sign in to PayTrack" }).click();

  await expect(page.getByText("Financial Overview")).toBeVisible({ timeout: 15_000 });

  const openMenuIfMobile = async () => {
    const btn = page.getByLabel("Open navigation");
    if (await btn.isVisible()) {
      await btn.click();
    }
  };

  // 1. Navigate to Transactions, record pending txn, inspect Detail + Audit History
  await openMenuIfMobile();
  await page.getByRole("link", { name: "Transactions" }).click();
  await expect(page.getByRole("heading", { name: "Transactions Ledger" })).toBeVisible();

  await page.getByRole("button", { name: "Record Pending" }).click();
  await page.getByPlaceholder("Amount (INR)").fill("145");
  await page.getByPlaceholder("Notes").fill("Stage 3 UI test");
  await page.getByRole("button", { name: "Save Pending Record" }).click();
  await expect(page.getByText("₹145.00").first()).toBeVisible({ timeout: 10_000 });

  await expect(page.getByLabel("Filter by status")).toBeVisible();
  await expect(page.getByLabel("Filter by reconciliation status")).toBeVisible();
  await expect(page.locator("#txn-date-from")).toBeVisible();

  await page.getByPlaceholder("Search by reference, UTR, or exact amount...").fill("145.00");
  await page.locator("table tbody tr", { hasText: "145.00" }).locator("a").first().click();
  await expect(page.getByText("Immutable Evidence Trail")).toBeVisible();
  await expect(page.getByText("Immutable Audit History")).toBeVisible();
  await expect(page.getByText("transaction.created").first()).toBeVisible();

  // 2. Navigate to Reconciliation: upload & preview CSV, confirm an unmatched credit
  await openMenuIfMobile();
  await page.getByRole("link", { name: "Reconciliation" }).click();
  await expect(page.getByRole("heading", { name: "Bank Statement Reconciliation" })).toBeVisible();

  const uniqueSuffix = `${testInfo.project.name === "mobile" ? "9" : "1"}${Math.floor(1000000 + Math.random() * 8999999)}`;
  const csvBody = [
    "Txn Date,Value Date,Narration,Credit,Debit,Balance,Ref No",
    `07/12/2026,07/12/2026,UPI/CR/4342${uniqueSuffix}/Customer,${(199 + Math.floor(Math.random() * 50)).toFixed(2)},,10500.00,4342${uniqueSuffix}`,
  ].join("\n");
  await page.locator('input[type="file"]').setInputFiles({
    name: `stage3_${uniqueSuffix}.csv`,
    mimeType: "text/csv",
    buffer: Buffer.from(csvBody, "utf-8"),
  });

  await page.getByRole("button", { name: "Preview CSV" }).click();
  await expect(page.getByText(/Preview: 1 valid row/)).toBeVisible({ timeout: 10_000 });

  await page.getByRole("button", { name: "Upload & Reconcile CSV" }).click();
  await expect(page.getByRole("button", { name: "Confirm Sale" }).first()).toBeVisible({ timeout: 10_000 });
  await page.getByRole("button", { name: "Confirm Sale" }).first().click();
  await expect(page.getByText("Reviewed").first()).toBeVisible({ timeout: 10_000 });

  // 3. Navigate to Analytics and verify new Stage 3 KPIs & breakdown render
  await openMenuIfMobile();
  await page.getByRole("link", { name: "Analytics" }).click();
  await expect(page.getByRole("heading", { name: "Business Intelligence & Analytics" })).toBeVisible();
  await expect(page.getByText("Reconciliation Rate")).toBeVisible();
  await expect(page.getByText("Unmatched Credits")).toBeVisible();
  await expect(page.getByText("Confirmed Evidence / Payment Method Breakdown")).toBeVisible();
});
