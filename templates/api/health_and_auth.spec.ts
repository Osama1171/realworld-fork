/**
 * API health and auth template (Playwright APIRequestContext).
 *
 * Copy to tests/api/health_and_auth.spec.ts and adjust the endpoints.
 * Environment variables:
 *   API_URL            base URL of the API (default http://localhost:3000)
 *   QA_TOKEN           valid token for a normal user
 *   QA_LIMITED_TOKEN   valid token for a user WITHOUT admin rights (for 403)
 *   QA_500_PATH        optional path that should return 500 in a test env
 * Checks: 200 health, 401 no/invalid token, 403 insufficient role, 404 unknown
 * route, and that 500 responses do not leak stack traces.
 */
import { test, expect, APIRequestContext } from '@playwright/test';

const API_URL = process.env.API_URL ?? 'http://localhost:3000';
const QA_TOKEN = process.env.QA_TOKEN ?? '';
const QA_LIMITED_TOKEN = process.env.QA_LIMITED_TOKEN ?? '';
const QA_500_PATH = process.env.QA_500_PATH ?? '';

// Adjust these to your API.
const HEALTH_PATH = '/api/health';
const PROTECTED_PATH = '/api/me';
const ADMIN_PATH = '/api/admin/users';

const auth = (token: string) => ({ Authorization: `Bearer ${token}` });

let api: APIRequestContext;

test.beforeAll(async ({ playwright }) => {
  api = await playwright.request.newContext({ baseURL: API_URL });
});

test.afterAll(async () => {
  await api.dispose();
});

test.describe('Health', () => {
  test('health endpoint returns 200', async () => {
    const res = await api.get(HEALTH_PATH);
    expect(res.status()).toBe(200);
  });
});

test.describe('401 Unauthorized', () => {
  test('protected endpoint without token returns 401', async () => {
    const res = await api.get(PROTECTED_PATH);
    expect(res.status()).toBe(401);
  });

  test('protected endpoint with invalid token returns 401', async () => {
    const res = await api.get(PROTECTED_PATH, { headers: auth('invalid.qa.token') });
    expect(res.status()).toBe(401);
  });

  test('protected endpoint with valid token returns 200', async () => {
    test.skip(!QA_TOKEN, 'NOT_RUN: QA_TOKEN not set');
    const res = await api.get(PROTECTED_PATH, { headers: auth(QA_TOKEN) });
    expect(res.status()).toBe(200);
  });
});

test.describe('403 Forbidden', () => {
  test('admin endpoint with non-admin token returns 403', async () => {
    test.skip(!QA_LIMITED_TOKEN, 'NOT_RUN: QA_LIMITED_TOKEN not set');
    const res = await api.get(ADMIN_PATH, { headers: auth(QA_LIMITED_TOKEN) });
    expect(res.status()).toBe(403);
  });
});

test.describe('404 Not Found', () => {
  test('unknown endpoint returns 404', async () => {
    const res = await api.get('/api/__qa_does_not_exist__');
    expect(res.status()).toBe(404);
  });
});

test.describe('500 Internal Server Error', () => {
  test('500 response does not leak internals', async () => {
    test.skip(!QA_500_PATH, 'NOT_RUN: QA_500_PATH not set');
    const res = await api.get(QA_500_PATH);
    expect(res.status()).toBe(500);
    const body = await res.text();
    expect(body).not.toMatch(/at\s+\S+\s+\(.*:\d+:\d+\)/); // stack frames
    expect(body).not.toMatch(/node_modules|Traceback|SQLSTATE/i);
  });
});
