/**
 * `test` for browser tests that must talk to the API under test.
 *
 * apps/demo calls https://api.realworld.io directly, a host that no longer exists.
 * Every such request is sent to API_URL instead, so the browser tests exercise the
 * frontend and the API of the same commit. Only the host changes: the method, the
 * headers, the body and the API's own answer are passed through untouched.
 */
import { test as base, expect } from '@playwright/test';

const API_URL = process.env.API_URL || 'http://localhost:3000';

export const test = base.extend({
  page: async ({ page }, use) => {
    await page.route('https://api.realworld.io/**', async route => {
      const { pathname, search } = new URL(route.request().url());
      const response = await route.fetch({ url: `${API_URL}${pathname}${search}` });
      await route.fulfill({ response });
    });
    await use(page);
  },
});

export { expect };
