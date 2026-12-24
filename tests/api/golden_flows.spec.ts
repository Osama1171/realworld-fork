/**
 * Golden flows for the RealWorld API (see qa/golden_flows.md).
 *
 * Based on templates/api/health_and_auth.spec.ts, adapted to the RealWorld API:
 * routes under /api, auth header "Authorization: Token <jwt>".
 * Runs against API_URL (default http://localhost:3000; the QA gate starts apps/api there).
 *
 * Every test creates its own qa-* user, so nothing depends on existing data.
 * Articles created here are deleted at the end of each test. The API has no
 * endpoint to delete a user, so qa-* users stay in the database.
 */
import { test, expect, APIRequestContext } from '@playwright/test';
import { randomUUID } from 'node:crypto';

type User = { username: string; email: string; password: string; token: string };

const unique = () => `qa-${Date.now()}-${randomUUID().slice(0, 8)}`;
const auth = (token: string) => ({ Authorization: `Token ${token}` });

async function register(request: APIRequestContext): Promise<User> {
  const id = unique();
  const creds = { username: id, email: `${id}@example.com`, password: `pw-${randomUUID()}` };
  const res = await request.post('/api/users', { data: { user: creds } });
  expect(res.status(), await res.text()).toBe(201);
  const { user } = await res.json();
  expect(typeof user.token).toBe('string');
  return { ...creds, token: user.token };
}

async function createArticle(request: APIRequestContext, token: string) {
  const title = unique();
  const res = await request.post('/api/articles', {
    headers: auth(token),
    data: { article: { title, description: 'qa description', body: 'qa body', tagList: ['qa'] } },
  });
  expect(res.status(), await res.text()).toBe(201);
  const { article } = await res.json();
  return article as { slug: string; title: string; body: string; author: { username: string } };
}

test.describe('1. Registration and login @GF-01', () => {
  test('register returns a user with a token', async ({ request }) => {
    const id = unique();
    const res = await request.post('/api/users', {
      data: { user: { username: id, email: `${id}@example.com`, password: 'qa-password-1' } },
    });
    expect(res.status()).toBe(201);
    const { user } = await res.json();
    expect(user.username).toBe(id);
    expect(user.email).toBe(`${id}@example.com`);
    expect(user.token).toMatch(/^[\w-]+\.[\w-]+\.[\w-]+$/);
  });

  test('register with a taken email is rejected', async ({ request }) => {
    const user = await register(request);
    const res = await request.post('/api/users', {
      data: { user: { username: unique(), email: user.email, password: 'qa-password-2' } },
    });
    expect(res.status()).toBe(422);
    const body = await res.json();
    expect(body.errors).toBeTruthy();
  });

  test('login with valid credentials returns a token', async ({ request }) => {
    const user = await register(request);
    const res = await request.post('/api/users/login', {
      data: { user: { email: user.email, password: user.password } },
    });
    expect(res.status()).toBe(200);
    const body = await res.json();
    expect(body.user.email).toBe(user.email);
    expect(body.user.token).toMatch(/^[\w-]+\.[\w-]+\.[\w-]+$/);
  });

  test('login with a wrong password is rejected', async ({ request }) => {
    const user = await register(request);
    const res = await request.post('/api/users/login', {
      data: { user: { email: user.email, password: 'wrong-password-qa' } },
    });
    expect(res.status()).toBe(403);
    const body = await res.json();
    expect(body.errors).toHaveProperty(['email or password']);
    expect(body.user).toBeUndefined();
  });

  test('current user is returned for a valid token', async ({ request }) => {
    const user = await register(request);
    const res = await request.get('/api/user', { headers: auth(user.token) });
    expect(res.status()).toBe(200);
    const body = await res.json();
    expect(body.user.username).toBe(user.username);
    expect(body.user.email).toBe(user.email);
  });
});

test.describe('2. Viewing articles @GF-02', () => {
  test('articles list is public', async ({ request }) => {
    const res = await request.get('/api/articles');
    expect(res.status()).toBe(200);
    const body = await res.json();
    expect(Array.isArray(body.articles)).toBe(true);
    expect(typeof body.articlesCount).toBe('number');
  });

  test('tags list is public', async ({ request }) => {
    const res = await request.get('/api/tags');
    expect(res.status()).toBe(200);
    const body = await res.json();
    expect(Array.isArray(body.tags)).toBe(true);
  });

  test('unknown article returns 404', async ({ request }) => {
    const res = await request.get(`/api/articles/${unique()}-does-not-exist`);
    expect(res.status()).toBe(404);
  });
});

test.describe('3. Create, update and delete an article @GF-03', () => {
  test('article create, read, update, delete', async ({ request }) => {
    const user = await register(request);
    const article = await createArticle(request, user.token);
    expect(article.author.username).toBe(user.username);

    const read = await request.get(`/api/articles/${article.slug}`);
    expect(read.status()).toBe(200);
    expect((await read.json()).article.title).toBe(article.title);

    const update = await request.put(`/api/articles/${article.slug}`, {
      headers: auth(user.token),
      data: { article: { body: 'qa body edited' } },
    });
    expect(update.status(), await update.text()).toBe(200);
    const updated = (await update.json()).article;
    expect(updated.body).toBe('qa body edited');

    const reread = await request.get(`/api/articles/${updated.slug}`);
    expect(reread.status()).toBe(200);
    expect((await reread.json()).article.body).toBe('qa body edited');

    const del = await request.delete(`/api/articles/${updated.slug}`, {
      headers: auth(user.token),
    });
    expect(del.ok(), `delete returned ${del.status()}`).toBe(true);

    const gone = await request.get(`/api/articles/${updated.slug}`);
    expect(gone.status()).toBe(404);
  });

  test('article without a title is rejected', async ({ request }) => {
    const user = await register(request);
    const res = await request.post('/api/articles', {
      headers: auth(user.token),
      data: { article: { description: 'qa description', body: 'qa body' } },
    });
    expect(res.status()).toBe(422);
    const body = await res.json();
    expect(body.errors).toHaveProperty('title');
  });
});

test.describe('4. Permissions @GF-04', () => {
  test('current user without a token returns 401', async ({ request }) => {
    test.skip(!process.env.QA_DEMO, 'NOT_RUN: QA_DEMO not set');
    const res = await request.get('/api/user');
    expect(res.status()).toBe(401);
  });

  test('current user with an invalid token returns 401', async ({ request }) => {
    const res = await request.get('/api/user', { headers: auth('invalid.qa.token') });
    expect(res.status()).toBe(401);
  });

  test('creating an article without a token returns 401', async ({ request }) => {
    const res = await request.post('/api/articles', {
      data: { article: { title: unique(), description: 'qa', body: 'qa' } },
    });
    expect(res.status()).toBe(401);
  });

  test('only the author can update or delete an article', async ({ request }) => {
    const author = await register(request);
    const other = await register(request);
    const article = await createArticle(request, author.token);

    try {
      const update = await request.put(`/api/articles/${article.slug}`, {
        headers: auth(other.token),
        data: { article: { body: 'qa body by someone else' } },
      });
      expect(update.status()).toBe(403);

      const del = await request.delete(`/api/articles/${article.slug}`, {
        headers: auth(other.token),
      });
      expect(del.status()).toBe(403);

      const read = await request.get(`/api/articles/${article.slug}`);
      expect(read.status()).toBe(200);
      expect((await read.json()).article.body).toBe('qa body');
    } finally {
      await request.delete(`/api/articles/${article.slug}`, { headers: auth(author.token) });
    }
  });
});
