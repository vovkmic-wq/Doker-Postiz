'use strict';

const fs = require('node:fs');
const { performance } = require('node:perf_hooks');

async function main() {
  const instance = process.env.EDITORIAL_INSTANCE_ID;
  if (!/^e3-(news|recipes|finance|trend-media)$/.test(instance)) {
    throw new Error('Expected a VM113 fixture instance');
  }
  const origin = 'http://127.0.0.1:14007';
  const login = await fetch(origin + '/api/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: fs.readFileSync(0),
    redirect: 'error',
    signal: AbortSignal.timeout(10000),
  });
  if (!login.ok) throw new Error('Login failed: ' + login.status);
  const cookie = login.headers.getSetCookie().map(value => value.split(';')[0]).join('; ');
  if (!cookie) throw new Error('Missing fixture session');
  const samples = [];
  let revision;
  for (let i = 0; i <= 32; i++) {
    const start = performance.now();
    const response = await fetch(origin + '/api/editorial/profile-instances/' + instance, {
      headers: { cookie, Origin: origin },
      redirect: 'error',
      signal: AbortSignal.timeout(10000),
    });
    if (!response.ok) throw new Error('Read failed: ' + response.status);
    const profile = await response.json();
    if (profile.instance_id !== instance || profile.config?.state !== 'paused' ||
        !/^sha256:[a-f0-9]{64}$/.test(profile.revision) ||
        (revision && revision !== profile.revision)) {
      throw new Error('Unexpected profile, state or revision');
    }
    revision = profile.revision;
    if (i > 0) samples.push(performance.now() - start);
  }
  samples.sort((a, b) => a - b);
  const p95 = samples[Math.ceil(samples.length * 0.95) - 1];
  console.log(JSON.stringify({ instance, samples: samples.length, p95_ms: +p95.toFixed(2),
    max_ms: +samples.at(-1).toFixed(2), threshold_ms: 2000 }));
  if (p95 > 2000) process.exitCode = 1;
}

main().catch(error => { console.error(error.message); process.exitCode = 1; });
