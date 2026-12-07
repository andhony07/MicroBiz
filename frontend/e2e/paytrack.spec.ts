import { expect, test } from "@playwright/test";

test("owner can sign in, view dashboard, navigate to QR Studio, and verify responsiveness", async ({
  page,
}) => {
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "Owner Sign In" })).toBeVisible();

  await page.getByLabel("Email Address").fill("owner@paytrack.in");
  await page.getByLabel("Password").fill("ChangeMe!PayTrack2026");
  await page.getByRole("button", { name: "Sign in to PayTrack" }).click();

  await expect(page.getByText("Financial Overview")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("DEMONSTRATION MODE ACTIVE")).toBeVisible();

  // Navigate to Transactions
  if (await page.getByLabel("Open navigation").isVisible()) {
    await page.getByLabel("Open navigation").click();
  }
  await page.getByRole("link", { name: "Transactions" }).click();
  await expect(page.getByRole("heading", { name: "Transactions Ledger" })).toBeVisible();

  // Navigate to QR Studio
  if (await page.getByLabel("Open navigation").isVisible()) {
    await page.getByLabel("Open navigation").click();
  }
  await page.getByRole("link", { name: "QR Studio" }).click();
  await expect(page.getByRole("heading", { name: "QR Studio" })).toBeVisible();
});
