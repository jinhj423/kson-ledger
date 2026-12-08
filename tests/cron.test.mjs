// Cloudflare 예약 → GitHub Actions 깨우기 (GitHub 자체 schedule은 11-28부터 안 돎)
import test from 'node:test';
import assert from 'node:assert/strict';
import { check, jobsFor, wake } from '../src/cron.js';

const at = (iso) => Date.parse(iso);

test('jobsFor wakes collect every tick and events only on the 07:00·17:00 KST ticks', () => {
  assert.deepEqual(jobsFor(at('2026-12-08T15:20:00Z')), ['collect.yml']);
  assert.deepEqual(jobsFor(at('2026-12-08T22:00:00Z')), ['collect.yml', 'events.yml']);
  assert.deepEqual(jobsFor(at('2026-12-08T08:00:30Z')), ['collect.yml', 'events.yml']);
  assert.deepEqual(jobsFor(at('2026-12-08T22:10:00Z')), ['collect.yml']);
});

function fakeGitHub(lastStatus) {
  const calls = [];
  const f = async (url, init = {}) => {
    calls.push({ url, method: init.method || 'GET', headers: init.headers || {}, body: init.body });
    if (url.includes('/runs?')) {
      return new Response(JSON.stringify({ workflow_runs: lastStatus ? [{ status: lastStatus }] : [] }), { status: 200 });
    }
    return new Response(null, { status: 204 });
  };
  return { f, calls };
}

test('wake does nothing without a token', async () => {
  const { f, calls } = fakeGitHub('completed');
  assert.deepEqual(await wake({}, at('2026-12-08T15:20:00Z'), f), [{ job: '*', status: 'no token' }]);
  assert.equal(calls.length, 0);
});

test('wake dispatches collect on main with the token when the last run is finished', async () => {
  const { f, calls } = fakeGitHub('completed');
  const out = await wake({ GH_TOKEN: 't0k' }, at('2026-12-08T15:20:00Z'), f);
  assert.deepEqual(out, [{ job: 'collect.yml', status: 204 }]);
  const post = calls.find((c) => c.method === 'POST');
  assert.equal(post.url, 'https://api.github.com/repos/jinhj423/kson-ledger/actions/workflows/collect.yml/dispatches');
  assert.equal(post.headers.authorization, 'Bearer t0k');
  assert.ok(post.headers['user-agent'], 'GitHub API needs a User-Agent');
  assert.deepEqual(JSON.parse(post.body), { ref: 'main' });
});

test('wake skips a workflow whose last run is still queued or running', async () => {
  for (const s of ['queued', 'in_progress']) {
    const { f, calls } = fakeGitHub(s);
    assert.deepEqual(await wake({ GH_TOKEN: 't' }, at('2026-12-08T15:20:00Z'), f), [{ job: 'collect.yml', status: 'busy' }]);
    assert.equal(calls.filter((c) => c.method === 'POST').length, 0);
  }
});

test('check reports whether the token works without showing it', async () => {
  assert.deepEqual(await check({}), { hasToken: false });
  const { f } = fakeGitHub('completed');
  const r = await check({ GH_TOKEN: 'secret' }, async (url, init) => (await f(url, init), new Response('{}', { status: 401 })));
  assert.deepEqual(r, { hasToken: true, github: 401 });
  assert.ok(!JSON.stringify(r).includes('secret'));
});
