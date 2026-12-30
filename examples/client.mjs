// Node.js 20+. Run from a terminal while server.py is running.
import { readFile } from 'node:fs/promises';
const batch = JSON.parse(await readFile(new URL('./batch.json', import.meta.url), 'utf8'));
async function call(path, body, key) {
  const headers = { 'Content-Type': 'application/json' };
  if (key) headers['Idempotency-Key'] = key;
  const response = await fetch('http://127.0.0.1:18787/v1/' + path, {
    method: body ? 'POST' : 'GET', headers, body: JSON.stringify(body),
    signal: AbortSignal.timeout(5000), redirect: 'error'
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}
console.log(await call('quote', { units: 10000, channels: 100 }));
for (const { body } of batch) await call('jobs/validate', body);
const jobs = await Promise.all(batch.map(({ key, body }) => call('jobs', body, key)));
for (const [i, job] of jobs.entries()) {
  const path = 'jobs/' + job.id;
  if (job.status === 'scheduled') {
    await call(path + '/simulate', { status: ['published', 'failed', 'uncertain'][i] });
  }
  console.log(job.channel_id, (await call(path)).status);
}
console.log('Partial', await call('balance'));
const last = 'jobs/' + jobs.at(-1).id;
if ((await call(last)).status === 'uncertain') await call(last + '/simulate', { status: 'published' });
console.log('Final', await call('balance'));
