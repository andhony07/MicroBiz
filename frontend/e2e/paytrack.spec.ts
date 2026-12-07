import { expect, test } from "@playwright/test";

test("critical merchant workflow: login, inline edit receiving account in QR Studio, refresh QR, record pending txn", async ({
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

  // 1. Ensure at least one receiving account exists in Store Profile
  await openMenuIfMobile();
  await page.getByRole("link", { name: "Store Profile" }).click();
  await expect(page.getByRole("heading", { name: "Store Profile & Receiving Accounts" })).toBeVisible();

  if (!(await page.getByText(/okaxis|okicici/).first().isVisible())) {
    await page.getByPlaceholder("Verified Beneficiary Name").fill("Lakshmi Devi");
    await page.getByPlaceholder("UPI ID (e.g. name@okaxis)").fill("lakshmidevi@okaxis");
    await page.getByPlaceholder("Bank Name").fill("Axis Bank");
    await page.getByPlaceholder("Last 4 Digits").fill("4321");
    await page.getByRole("button", { name: "Add Receiving Account" }).click();
    await expect(page.getByText("lakshmidevi@okaxis").first()).toBeVisible({ timeout: 10_000 });
  }

  // 2. QR Studio: generate QR, then inline Edit Account (Cancel + Validation + Save + Auto QR Refresh)
  await openMenuIfMobile();
  await page.getByRole("link", { name: "QR Studio" }).click();
  await expect(page.getByRole("heading", { name: "QR Studio" })).toBeVisible();
  await page.getByRole("button", { name: "Generate & Validate QR" }).click();
  await expect(page.getByText(/upi:\/\/pay\?pa=/)).toBeVisible({ timeout: 10_000 });

  // Open Edit Account inline panel and verify Cancel discards changes
  await page.getByRole("button", { name: "Edit Account" }).click();
  await expect(page.getByRole("heading", { name: "Edit Receiving Account" })).toBeVisible();
  const originalUpi = await page.getByLabel("UPI ID (VPA)").inputValue();
  await page.getByLabel("UPI ID (VPA)").fill("discarded@okaxis");
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("heading", { name: "Edit Receiving Account" })).not.toBeVisible();

  // Re-open, verify original value preserved, test validation error, then save valid updated UPI
  await page.getByRole("button", { name: "Edit Account" }).click();
  await expect(page.getByLabel("UPI ID (VPA)")).toHaveValue(originalUpi);

  await page.getByLabel("UPI ID (VPA)").fill("bad-upi");
  await page.getByRole("button", { name: "Save Changes" }).click();
  await expect(page.getByText(/Invalid UPI ID format/)).toBeVisible();

  const updatedUpi =
    originalUpi === "lakshmi.store@okicici" ? "lakshmi.mobile@okicici" : "lakshmi.store@okicici";
  await page.getByLabel("UPI ID (VPA)").fill(updatedUpi);
  await page.getByRole("button", { name: "Save Changes" }).click();

  // QR preview & payload must automatically refresh with updated UPI ID
  const expectedEncoded = updatedUpi.replace("@", "%40");
  await expect(page.getByText(new RegExp(`upi://pay\\?pa=${expectedEncoded}`))).toBeVisible({
    timeout: 10_000,
  });

  // 3. Transactions: record a manual pending transaction
  await openMenuIfMobile();
  await page.getByRole("link", { name: "Transactions" }).click();
  await expect(page.getByRole("heading", { name: "Transactions Ledger" })).toBeVisible();
  await page.getByRole("button", { name: "Record Pending" }).click();
  await page.getByPlaceholder("Amount (INR)").fill("125.50");
  await page.getByRole("button", { name: "Save Pending Record" }).click();
  await expect(page.getByText("Pending transaction recorded.")).toBeVisible({ timeout: 10_000 });

  // 4. Analytics
  await openMenuIfMobile();
  await page.getByRole("link", { name: "Analytics" }).click();
  await expect(page.getByRole("heading", { name: "Business Intelligence & Analytics" })).toBeVisible();
});
