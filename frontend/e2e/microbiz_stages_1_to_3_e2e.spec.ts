import { expect, test } from "@playwright/test";

const TEST_OWNER_EMAIL = "e2e_owner@example.com";
const TEST_OWNER_PASS = "E2ETestPassword!2026";
const OTHER_OWNER_EMAIL = "e2e_other@example.com";
const OTHER_OWNER_PASS = "OtherE2EPassword!2026";

test.describe("MicroBiz Stages 1-3 - Authenticated E2E Verification", () => {
  test("full authenticated workflow: auth, store isolation, ledger, reconciliation, and dashboard", async ({
    page,
    request,
  }) => {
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

    // 0. Unauthenticated API requests must be rejected (401)
    expect((await request.get("/api/v1/ledger")).status()).toBe(401);
    expect((await request.get("/api/v1/analytics/microbiz-dashboard")).status()).toBe(401);

    // Ensure test store exists for e2e_owner@microbiz.test
    const loginRes = await request.post("/api/v1/auth/login", {
      data: { email: TEST_OWNER_EMAIL, password: TEST_OWNER_PASS },
    });
    expect(loginRes.status()).toBe(200);
    const { access_token: ownerToken } = await loginRes.json();
    const ownerHeaders = { Authorization: `Bearer ${ownerToken}` };

    const storeRes = await request.post("/api/v1/stores/current", {
      headers: ownerHeaders,
      data: {
        name: "MicroBiz E2E Kirana Store",
        business_type: "Grocery Store",
        demo_mode_enabled: false,
      },
    });
    expect([200, 201]).toContain(storeRes.status());

    // 1. Login via UI and verify empty Dashboard state
    await page.goto("/login");
    await page.getByLabel(/Email Address/i).fill(TEST_OWNER_EMAIL);
    await page.getByLabel(/Password/i).fill(TEST_OWNER_PASS);
    await page.getByRole("button", { name: /Sign in/i }).click();

    await expect(page).toHaveURL("/");
    await expect(page.getByRole("heading", { name: "MicroBiz Financial Overview" })).toBeVisible();
    await expect(page.getByText("Insufficient data for insights")).toBeVisible();

    const emptyDashRes = await request.get("/api/v1/analytics/microbiz-dashboard?preset=30d", {
      headers: ownerHeaders,
    });
    expect(emptyDashRes.status()).toBe(200);
    const emptyDash = await emptyDashRes.json();
    expect(emptyDash.kpis.total_recorded_income).toBe("0.00");
    expect(emptyDash.kpis.income_change_pct).toBeNull();

    // 2. Stage 1 — Financial Ledger: create, edit, reverse, and verify store isolation
    const nav = page.getByRole("navigation", { name: "Main navigation" });
    await nav.getByRole("link", { name: "Financial Ledger" }).click();
    await expect(page.getByRole("heading", { name: "Financial Ledger" })).toBeVisible();

    // Create cash income: 1500.00
    await page.getByRole("button", { name: "Add Income" }).first().click();
    await page.getByPlaceholder("e.g. 1250.00").fill("1500.00");
    await page.getByPlaceholder(/Morning counter cash sales/i).fill("E2E Cash Sale");
    await page.getByRole("button", { name: "Record Entry" }).click();
    await expect(page.getByText("E2E Cash Sale")).toBeVisible();

    // Edit cash income: 1500.00 -> 2000.00
    await page.getByRole("button", { name: "Edit E2E Cash Sale" }).click();
    await page.getByPlaceholder("e.g. 1250.00").fill("2000.00");
    await page.getByRole("button", { name: "Save Changes" }).click();
    await expect(page.getByText("+₹2,000.00")).toBeVisible();

    // Create cash expense: 300.00 (rent)
    await page.getByRole("button", { name: "Add Expense" }).click();
    await page.getByLabel("Category", { exact: true }).selectOption("rent");
    await page.getByPlaceholder("e.g. 1250.00").fill("300.00");
    await page.getByPlaceholder(/Morning counter cash sales/i).fill("E2E Shop Rent");
    await page.getByRole("button", { name: "Record Entry" }).click();
    await expect(page.getByText("E2E Shop Rent")).toBeVisible();

    // Create & reverse a temporary expense: 250.00
    await page.getByRole("button", { name: "Add Expense" }).click();
    await page.getByLabel("Category", { exact: true }).selectOption("utilities");
    await page.getByPlaceholder("e.g. 1250.00").fill("250.00");
    await page.getByPlaceholder(/Morning counter cash sales/i).fill("E2E Temp Utility");
    await page.getByRole("button", { name: "Record Entry" }).click();
    await expect(page.getByText("E2E Temp Utility")).toBeVisible();

    await page.getByRole("button", { name: "Reverse E2E Temp Utility" }).click();
    await page.getByRole("button", { name: "Confirm Reversal" }).click();
    await expect(page.getByText("E2E Temp Utility")).not.toBeVisible();

    // Verify store isolation using second test user
    const ledgerListRes = await request.get("/api/v1/ledger", { headers: ownerHeaders });
    const ledgerList = await ledgerListRes.json();
    const firstEntryId = ledgerList.items[0].id;

    const otherLoginRes = await request.post("/api/v1/auth/login", {
      data: { email: OTHER_OWNER_EMAIL, password: OTHER_OWNER_PASS },
    });
    const { access_token: otherToken } = await otherLoginRes.json();
    const otherHeaders = { Authorization: `Bearer ${otherToken}` };

    expect((await request.get(`/api/v1/ledger/${firstEntryId}`, { headers: otherHeaders })).status()).toBe(404);
    const otherDash = await (
      await request.get("/api/v1/analytics/microbiz-dashboard?preset=30d", { headers: otherHeaders })
    ).json();
    expect(otherDash.kpis.total_recorded_income).toBe("0.00");

    // 3. Stage 2 — Reconciliation & Ledger Integration
    // Also seed 1 pending UPI Transaction (600.00) to verify UPI match + no double-counting
    const pendingUpiRes = await request.post("/api/v1/transactions", {
      headers: ownerHeaders,
      data: {
        amount: "600.00",
        external_utr: "UTR999911112222",
        status: "pending",
        evidence_source: "qr_intent",
        notes: "E2E Pending UPI",
      },
    });
    expect(pendingUpiRes.status()).toBe(201);

    await nav.getByRole("link", { name: "Reconciliation" }).click();
    await expect(page.getByRole("heading", { name: "Bank Statement Reconciliation" })).toBeVisible();

    const todayStr = new Date().toLocaleDateString("en-GB", { timeZone: "Asia/Kolkata" });
    const csvBody = [
      "Date,Description,Debit,Credit,UTR",
      `${todayStr},METRO WHOLESALE SUPPLIER,800.00,,UTR222233334444`,
      `${todayStr},NEFT INTEREST CREDIT,,400.00,UTR555566667777`,
      `${todayStr},PERSONAL ATM WITHDRAWAL,150.00,,UTR888899990000`,
      `${todayStr},DUPLICATE METRO SUPPLIER,800.00,,UTR222233334444`,
      `${todayStr},UPI CUSTOMER PAYMENT,,600.00,UTR999911112222`,
    ].join("\n");

    await page.locator('input[type="file"]').setInputFiles({
      name: `e2e_stmt_${Date.now()}.csv`,
      mimeType: "text/csv",
      buffer: Buffer.from(csvBody, "utf-8"),
    });

    await page.getByRole("button", { name: "Upload & Reconcile CSV" }).click();
    await expect(page.getByText("METRO WHOLESALE SUPPLIER")).toBeVisible({ timeout: 10_000 });

    // Confirm UPI match on row 5 (600.00)
    const upiRow = page.locator("tbody tr", { hasText: "METRO WHOLESALE SUPPLIER" });
    await upiRow.getByRole("button", { name: "Classify Expense" }).click();
    await page.getByLabel("Ledger Category").selectOption("supplier_payment");
    await page.getByRole("button", { name: "Confirm & Record in Ledger" }).click();
    await expect(upiRow.getByText("classified")).toBeVisible();

    // Classify unmatched credit (400.00) as income
    const creditRow = page.locator("tbody tr", { hasText: "NEFT INTEREST CREDIT" });
    await creditRow.getByRole("button", { name: "Classify Income" }).click();
    await page.getByLabel("Ledger Category").selectOption("other_income");
    await page.getByRole("button", { name: "Confirm & Record in Ledger" }).click();
    await expect(creditRow.getByText("classified")).toBeVisible();

    // Exclude personal withdrawal (150.00)
    const personalRow = page.locator("tbody tr", { hasText: "PERSONAL ATM WITHDRAWAL" });
    await personalRow.getByRole("button", { name: "Exclude" }).click();
    await page.getByRole("button", { name: "Confirm Action" }).click();
    await expect(personalRow.getByText("excluded")).toBeVisible();

    // Resolve duplicate row
    const dupRow = page.locator("tbody tr", { hasText: "DUPLICATE METRO SUPPLIER" });
    await dupRow.getByRole("button", { name: "Resolve Duplicate" }).click();
    await page.getByRole("button", { name: "Confirm Action" }).click();
    await expect(dupRow.getByText("excluded")).toBeVisible();

    // Confirm UPI match on 600.00 row
    const matchedUpiRow = page.locator("tbody tr", { hasText: "UPI CUSTOMER PAYMENT" });
    await matchedUpiRow.getByRole("button", { name: "Confirm Match" }).click();
    await expect(matchedUpiRow.getByText("upi matched")).toBeVisible();

    // Verify API blocks duplicate classification (409)
    const batches = await (await request.get("/api/v1/reconciliation/batches", { headers: ownerHeaders })).json();
    const batchId = batches[0].id;
    const recs = await (
      await request.get(`/api/v1/reconciliation/batches/${batchId}/records`, { headers: ownerHeaders })
    ).json();
    expect(
      (
        await request.post(
          `/api/v1/reconciliation/batches/${batchId}/records/${recs[0].id}/classify-ledger`,
          { headers: ownerHeaders, data: { decision: "approve_expense", category: "supplier_payment" } }
        )
      ).status()
    ).toBe(409);
    expect(
      (
        await request.post(
          `/api/v1/reconciliation/batches/${batchId}/records/${recs[4].id}/classify-ledger`,
          { headers: ownerHeaders, data: { decision: "approve_income", category: "digital_sales" } }
        )
      ).status()
    ).toBe(409);

    // 4. Stage 3 — Financial Dashboard & Deterministic Financial Assertions
    await nav.getByRole("link", { name: "Dashboard" }).click();
    await expect(page.getByRole("heading", { name: "MicroBiz Financial Overview" })).toBeVisible();

    // Verify deterministic backend KPIs:
    // Income: 2000.00 (cash) + 400.00 (digital ledger) + 600.00 (UPI) = 3000.00
    // Expenses: 300.00 (cash) + 800.00 (digital) = 1100.00
    // Net Cash Movement: 3000.00 - 1100.00 = 1900.00
    const finalDashRes = await request.get("/api/v1/analytics/microbiz-dashboard?preset=30d", {
      headers: ownerHeaders,
    });
    expect(finalDashRes.status()).toBe(200);
    const finalDash = await finalDashRes.json();
    expect(finalDash.kpis.total_recorded_income).toBe("3000.00");
    expect(finalDash.kpis.total_recorded_expenses).toBe("1100.00");
    expect(finalDash.kpis.net_cash_movement).toBe("1900.00");
    expect(finalDash.kpis.cash_income).toBe("2000.00");
    expect(finalDash.kpis.digital_income).toBe("1000.00");
    expect(finalDash.kpis.cash_expenses).toBe("300.00");
    expect(finalDash.kpis.digital_expenses).toBe("800.00");

    // Verify UI displays the exact calculated totals & trend controls
    await expect(page.getByText("₹3,000.00")).toBeVisible();
    await expect(page.getByText("₹1,100.00")).toBeVisible();
    await expect(page.getByText("₹1,900.00")).toBeVisible();

    await page.getByLabel("Date range").selectOption("7d");
    await page.getByRole("button", { name: "weekly" }).click();
    await page.getByRole("button", { name: "monthly" }).click();
    await page.getByRole("button", { name: "daily" }).click();

    expect(consoleErrors).toEqual([]);
    expect(pageErrors).toEqual([]);
    expect(failed5xx).toEqual([]);
  });
});
