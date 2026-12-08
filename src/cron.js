// GitHub Actions 자체 예약(schedule)은 몇 시간씩 밀리다 2026-11-28부터 아예 돌지 않음.
// Cloudflare 예약이 10분마다 워크플로를 깨운다(세계 이슈 지도와 같은 방식).
// 비밀값 GH_TOKEN: GitHub fine-grained token, kson-ledger 저장소 Actions: Read and write.
const API = 'https://api.github.com/repos/jinhj423/kson-ledger/actions/workflows';
const EVENTS_HOURS = [22, 8]; // UTC = 07시·17시 KST, 금리 이벤트(events.yml) 하루 두 번
const BUSY = new Set(['queued', 'in_progress', 'waiting', 'pending', 'requested']);

export function jobsFor(ms) {
  const d = new Date(ms);
  const jobs = ['collect.yml'];
  if (EVENTS_HOURS.includes(d.getUTCHours()) && d.getUTCMinutes() < 10) jobs.push('events.yml');
  return jobs;
}

const headers = (token) => ({
  authorization: `Bearer ${token}`,
  accept: 'application/vnd.github+json',
  'x-github-api-version': '2022-11-28',
  'user-agent': 'kson-ledger-cron',
});

export async function wake(env, ms, f = fetch) {
  if (!env.GH_TOKEN) return [{ job: '*', status: 'no token' }];
  const h = headers(env.GH_TOKEN);
  const out = [];
  for (const job of jobsFor(ms)) {
    const last = await f(`${API}/${job}/runs?per_page=1`, { headers: h });
    const run = last.ok ? (await last.json()).workflow_runs?.[0] : null;
    if (run && BUSY.has(run.status)) {
      out.push({ job, status: 'busy' });
      continue;
    }
    const r = await f(`${API}/${job}/dispatches`, {
      method: 'POST',
      headers: { ...h, 'content-type': 'application/json' },
      body: JSON.stringify({ ref: 'main' }),
    });
    out.push({ job, status: r.status });
  }
  return out;
}

// /api/cron-check: 토큰이 있고 GitHub가 받아 주는지(200 정상, 401 만료·오타, 404 저장소 권한 없음)
export async function check(env, f = fetch) {
  if (!env.GH_TOKEN) return { hasToken: false };
  const r = await f(`${API}/collect.yml`, { headers: headers(env.GH_TOKEN) });
  return { hasToken: true, github: r.status };
}
