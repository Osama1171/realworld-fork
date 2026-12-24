/**
 * Browser smoke test for the Conduit frontend (see qa/golden_flows.md 1.6 and 2.5).
 *
 * Based on templates/playwright/smoke.spec.ts, adapted to Conduit's markup
 * (placeholders "Email" / "Password", "Sign in" heading and button).
 * Runs against BASE_URL (qa/app/start.sh serves apps/demo there), with API calls sent to
 * API_URL by ./local-api. When BASE_URL is not set the tests are skipped as NOT_RUN.
 * Read-only: it creates no data.
 */
import { test, expect } from './local-api';

test.describe('Smoke', () => {
  test.skip(!process.env.BASE_URL, 'NOT_RUN: BASE_URL not set (no reachable Conduit frontend)');

  test('home page loads @GF-02', async ({ page }) => {
    const errors: string[] = [];
    page.on('pageerror', err => errors.push(err.message));

    const response = await page.goto('/');
    expect(response, 'no response from BASE_URL').not.toBeNull();
    expect(response!.status()).toBeLessThan(400);
    await expect(page.getByRole('heading', { name: /conduit/i }).first()).toBeVisible();
    await expect(page.getByRole('link', { name: /sign in/i }).first()).toBeVisible();
    expect(errors, `JavaScript errors:\n${errors.join('\n')}`).toEqual([]);
  });

  test('wrong credentials show an error @GF-01', async ({ page }) => {
    await page.goto('/');
    await page
      .getByRole('link', { name: /sign in/i })
      .first()
      .click();
    await expect(page.getByRole('heading', { name: /sign in/i })).toBeVisible();

    await page.getByPlaceholder(/email/i).fill(`qa-nobody-${Date.now()}@example.com`);
    await page.getByPlaceholder(/password/i).fill('wrong-password-qa');
    await page.getByRole('button', { name: /sign in/i }).click();

    await expect(page.getByText(/email or password.*invalid/i)).toBeVisible();
    await expect(page.getByRole('heading', { name: /sign in/i })).toBeVisible();
  });
});
