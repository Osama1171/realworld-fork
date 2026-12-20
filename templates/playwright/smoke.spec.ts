/**
 * Smoke test template (Playwright).
 *
 * Copy to tests/e2e/smoke.spec.ts and adjust selectors and routes to your app.
 * Set BASE_URL, QA_USER and QA_PASSWORD as environment variables.
 * Never weaken assertions to make a failing test pass (see qa/AGENT_QA.md).
 */
import { test, expect } from '@playwright/test';

const BASE_URL = process.env.BASE_URL ?? 'http://localhost:3000';
const QA_USER = process.env.QA_USER ?? '';
const QA_PASSWORD = process.env.QA_PASSWORD ?? '';

test.describe('Smoke', () => {
  test('home page loads without console errors', async ({ page }) => {
    const errors: string[] = [];
    page.on('console', (msg) => {
      if (msg.type() === 'error') errors.push(msg.text());
    });
    page.on('pageerror', (err) => errors.push(err.message));

    const response = await page.goto(BASE_URL);
    expect(response, 'no response from BASE_URL').not.toBeNull();
    expect(response!.status()).toBeLessThan(400);
    await expect(page.locator('body')).toBeVisible();
    expect(errors, `console errors:\n${errors.join('\n')}`).toEqual([]);
  });

  test('login with valid credentials', async ({ page }) => {
    test.skip(!QA_USER || !QA_PASSWORD, 'NOT_RUN: QA_USER / QA_PASSWORD not set');

    await page.goto(`${BASE_URL}/login`);
    await page.getByLabel(/email|البريد/i).fill(QA_USER);
    await page.getByLabel(/password|كلمة المرور/i).fill(QA_PASSWORD);
    await page.getByRole('button', { name: /log ?in|sign ?in|دخول/i }).click();

    await expect(page).not.toHaveURL(/\/login/);
  });

  test('login with wrong password shows an error', async ({ page }) => {
    test.skip(!QA_USER, 'NOT_RUN: QA_USER not set');

    await page.goto(`${BASE_URL}/login`);
    await page.getByLabel(/email|البريد/i).fill(QA_USER);
    await page.getByLabel(/password|كلمة المرور/i).fill('wrong-password-qa');
    await page.getByRole('button', { name: /log ?in|sign ?in|دخول/i }).click();

    await expect(page).toHaveURL(/\/login/);
    await expect(page.getByRole('alert')).toBeVisible();
  });

  test('unknown route shows a not-found page', async ({ page }) => {
    const response = await page.goto(`${BASE_URL}/__qa_does_not_exist__`);
    expect(response!.status()).toBe(404);
  });
});
