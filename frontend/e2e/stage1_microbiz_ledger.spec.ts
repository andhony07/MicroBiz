import { test, expect } from "@playwright/test";

test.describe("MicroBiz Stages 1-3 - Live Docker Frontend & Auth Gate", () => {
  test("live app serves login, enforces auth redirects on /ledger and /reconciliation, and has zero 5xx/console errors", async ({
    page,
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

    await page.goto("/login");
    await expect(page.getByRole("heading", { name: "Owner Sign In" })).toBeVisible();

    // Protected MicroBiz routes must redirect unauthenticated users to /login
    await page.goto("/ledger");
    await expect(page).toHaveURL(/\/login/);

    await page.goto("/reconciliation");
    await expect(page).toHaveURL(/\/login/);

    expect(consoleErrors).toEqual([]);
    expect(pageErrors).toEqual([]);
    expect(failed5xx).toEqual([]);
  });
});
