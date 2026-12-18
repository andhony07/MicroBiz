import { expect, test } from "@playwright/test";

const TEST_OWNER_EMAIL = "e2e_owner@example.com";
const TEST_OWNER_PASS = "E2ETestPassword!2026";

test.describe("MicroBiz Stage 4 - Cash Closing, Categories & Suppliers E2E", () => {
  test("owner can manage categories, close cash day, record supplier bill & partial payment, and see dashboard", async ({
    page,
    request,
  }) => {
    const loginRes = await request.post("/api/v1/auth/login", {
      data: { email: TEST_OWNER_EMAIL, password: TEST_OWNER_PASS },
    });
    expect(loginRes.status()).toBe(200);
    const { access_token } = await loginRes.json();
    const headers = { Authorization: `Bearer ${access_token}` };

    await request.post("/api/v1/stores/current", {
      headers,
      data: { name: "Stage 4 E2E Store", business_type: "Grocery Store", demo_mode_enabled: false },
    });

    await page.goto("/login");
    await page.getByLabel(/Email Address/i).fill(TEST_OWNER_EMAIL);
    await page.getByLabel(/Password/i).fill(TEST_OWNER_PASS);
    await page.getByRole("button", { name: /Sign in/i }).click();
    await expect(page).toHaveURL("/");

    const nav = page.getByRole("navigation", { name: "Main navigation" });

    // 1. Suppliers & Dues: add supplier, record 1000 bill, pay 400 cash
    await nav.getByRole("link", { name: "Suppliers & Dues" }).click();
    await expect(page.getByRole("heading", { name: "Suppliers & Outstanding Dues" })).toBeVisible();

    await page.getByLabel("Supplier name").fill("Nandini Dairy");
    await page.getByRole("button", { name: "Add Supplier" }).click();
    await expect(page.locator("text=Nandini Dairy >> visible=true").first()).toBeVisible();

    await page.getByLabel("Bill supplier").selectOption({ label: "Nandini Dairy" });
    await page.getByLabel("Total bill amount").fill("1000.00");
    await page.getByRole("button", { name: "Record Bill" }).click();
    await expect(page.getByText("₹1,000.00").first()).toBeVisible();

    await page
      .locator("tr", { hasText: "Nandini Dairy" })
      .filter({ hasText: "₹1,000.00" })
      .first()
      .getByRole("button", { name: "Record Payment" })
      .click();
    await page.getByLabel("Payment amount").fill("400.00");
    await page.getByRole("button", { name: "Confirm Payment" }).click();
    await expect(page.getByText("₹600.00").first()).toBeVisible();

    // 2. Cash & Categories: add custom category, close business day
    await nav.getByRole("link", { name: "Cash & Categories" }).click();
    await expect(
      page.getByRole("heading", { name: /Daily Cash Closing & Expense Categories/i })
    ).toBeVisible();

    await page.getByPlaceholder(/New category name/i).fill("Cold Storage");
    await page.getByRole("button", { name: "Add Category" }).click();
    await expect(page.getByText("Cold Storage")).toBeVisible();

    await page.getByLabel("Opening Cash Balance").fill("500.00");
    await page.getByLabel("Actual Counted Cash").fill("100.00");
    await page.getByRole("button", { name: "Submit Daily Cash Closing" }).click();
    await expect(page.getByText("closed").first()).toBeVisible();

    // 3. Dashboard reflects both Supplier Dues (₹600.00) and Cash Closing
    await nav.getByRole("link", { name: "Dashboard" }).click();
    await expect(page.getByText("Outstanding Supplier Dues (Liabilities)")).toBeVisible();
    await expect(page.getByText("₹600.00").first()).toBeVisible();
    await expect(page.getByText("Latest Daily Cash Closing")).toBeVisible();
  });

  test("Stage 4.2 UX hardening: openingCash preserved, reversed category can_delete=false, payment idempotency_key, inline errors", async ({
    page,
    request,
  }) => {
    const loginRes = await request.post("/api/v1/auth/login", {
      data: { email: TEST_OWNER_EMAIL, password: TEST_OWNER_PASS },
    });
    expect(loginRes.status()).toBe(200);
    const { access_token } = await loginRes.json();
    const headers = { Authorization: `Bearer ${access_token}` };

    await request.post("/api/v1/stores/current", {
      headers,
      data: { name: "Stage 4.2 E2E Store", business_type: "Grocery Store", demo_mode_enabled: false },
    });

    // Create a custom category, attach an expense entry, and reverse it
    const catName = `Reversed History Cat ${Date.now()}`;
    const catRes = await request.post("/api/v1/expense-categories", {
      headers,
      data: { name: catName, description: "Audit check" },
    });
    expect(catRes.status()).toBe(201);
    const catSlug = (await catRes.json()).slug;

    const entryRes = await request.post("/api/v1/ledger", {
      headers,
      data: {
        entry_type: "expense",
        payment_method: "cash",
        amount: "50.00",
        entry_date: new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" }),
        category: catSlug,
        description: "Temp expense",
      },
    });
    expect(entryRes.status()).toBe(201);
    const entryId = (await entryRes.json()).id;

    const revRes = await request.post(`/api/v1/ledger/${entryId}/reverse`, {
      headers,
      data: { reason: "Testing reversed category check" },
    });
    expect(revRes.status()).toBe(200);

    await page.goto("/login");
    await page.getByLabel(/Email Address/i).fill(TEST_OWNER_EMAIL);
    await page.getByLabel(/Password/i).fill(TEST_OWNER_PASS);
    await page.getByRole("button", { name: /Sign in/i }).click();
    await expect(page).toHaveURL("/");

    const nav = page.getByRole("navigation", { name: "Main navigation" });
    await nav.getByRole("link", { name: "Cash & Categories" }).click();
    await expect(page.getByText(catName)).toBeVisible();

    // 1. Reversed-history category must NOT show Delete button
    await expect(page.getByRole("button", { name: `Delete ${catName}` })).toHaveCount(0);

    // 2. Intentional openingCash input survives preview refetch
    const openingInput = page.getByLabel("Opening Cash Balance");
    await openingInput.fill("777.00");
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await page.waitForTimeout(300);
    await expect(openingInput).toHaveValue("777.00");

    // 3. Supplier payment request sends non-empty idempotency_key
    const idemSupName = `Idem Supplier ${Date.now()}`;
    await nav.getByRole("link", { name: "Suppliers & Dues" }).click();
    await page.getByLabel("Supplier name").fill(idemSupName);
    await page.getByRole("button", { name: "Add Supplier" }).click();
    await expect(page.locator(`text=${idemSupName} >> visible=true`).first()).toBeVisible();

    await page.getByLabel("Bill supplier").selectOption({ label: idemSupName });
    await page.getByLabel("Total bill amount").fill("300.00");
    await page.getByRole("button", { name: "Record Bill" }).click();
    await expect(page.getByText("₹300.00").first()).toBeVisible();

    let capturedBody: Record<string, unknown> | null = null;
    await page.route("**/api/v1/suppliers/payments", async (route) => {
      if (route.request().method() === "POST") {
        capturedBody = route.request().postDataJSON() as Record<string, unknown>;
      }
      await route.continue();
    });

    await page.locator("tr", { hasText: idemSupName }).getByRole("button", { name: "Record Payment" }).click();
    await page.getByLabel("Payment amount").fill("100.00");
    await page.getByRole("button", { name: "Confirm Payment" }).click();
    await expect(page.getByText("₹200.00").first()).toBeVisible();
    expect(typeof capturedBody?.idempotency_key).toBe("string");
    expect((capturedBody?.idempotency_key as string).length).toBeGreaterThan(5);

    // 4. Inline error state on SuppliersPage when suppliers query fails
    await page.route("**/api/v1/suppliers", async (route) => {
      if (route.request().method() === "GET") {
        await route.fulfill({
          status: 500,
          contentType: "application/json",
          body: JSON.stringify({ detail: "Simulated suppliers failure" }),
        });
        return;
      }
      await route.continue();
    });
    await page.reload();
    await expect(page.getByRole("alert").first()).toContainText(/Failed to load suppliers/i);

    // 5. Inline error state on CashOperationsPage when cash-closings query fails
    await page.route("**/api/v1/cash-closings", async (route) => {
      if (route.request().method() === "GET") {
        await route.fulfill({
          status: 500,
          contentType: "application/json",
          body: JSON.stringify({ detail: "Simulated closings failure" }),
        });
        return;
      }
      await route.continue();
    });
    await nav.getByRole("link", { name: "Cash & Categories" }).click();
    await expect(page.getByRole("alert").first()).toContainText(/Failed to load cash closing history/i);
  });
});
