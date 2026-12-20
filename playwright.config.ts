/**
 * Playwright config for the QA agent (copied from templates/playwright.config.ts).
 *
 * Used by .github/workflows/qa-gate.yml (npx playwright test tests/).
 * Expected layout:
 *   tests/e2e/*.spec.ts   browser tests  (from templates/playwright/)
 *   tests/api/*.spec.ts   API tests      (from templates/api/)
 *
 * Environment variables (same names as .github/workflows/qa-gate.yml):
 *   BASE_URL   Conduit frontend for e2e tests. Unset: e2e tests are skipped (NOT_RUN).
 *   API_URL    RealWorld API for api tests (default http://localhost:3000, which the
 *              QA gate starts from apps/api when the API_URL repo variable is unset)
 *   The workflow passes unset repo variables as empty strings, so || (not ??) is used.
 *
 * Rules from qa/AGENT_QA.md built in here:
 *   - forbidOnly on CI: a committed test.only fails the run.
 *   - retries: 0, so a flaky test shows up as FAIL instead of passing on retry.
 *     Raising retries or timeouts to get green counts as weakening tests.
 */
import { defineConfig, devices } from '@playwright/test';

const isCI = !!process.env.CI;

export default defineConfig({
  testDir: './tests',
  fullyParallel: true,
  forbidOnly: isCI,
  retries: 0,
  workers: isCI ? 2 : undefined,
  timeout: 30_000,
  expect: { timeout: 5_000 },

  // CI passes --reporter on the command line, which overrides this.
  // The JSON file is what .github/scripts/qa_summary.py reads.
  reporter: [['list'], ['html', { open: 'never' }], ['json', { outputFile: 'qa-results.json' }]],

  use: {
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
  },

  projects: [
    {
      name: 'e2e',
      testDir: './tests/e2e',
      use: {
        ...devices['Desktop Chrome'],
        baseURL: process.env.BASE_URL || 'http://localhost:4200',
      },
    },
    {
      // API tests use APIRequestContext only; no browser is launched.
      name: 'api',
      testDir: './tests/api',
      use: {
        baseURL: process.env.API_URL || 'http://localhost:3000',
      },
    },
  ],
});
