import http from 'k6/http';
import { Counter, Trend } from 'k6/metrics';
import { check, sleep } from 'k6';
import { SharedArray } from 'k6/data';

const vus = Number(__ENV.VUS || 3000);
const tokenFile = __ENV.TOKEN_FILE;
const targetUrls = __ENV.BASE_URL
  ? [__ENV.BASE_URL]
  : Array.from(
      { length: Number(__ENV.TUNNEL_COUNT || 0) },
      (_, index) => `http://127.0.0.1:${Number(__ENV.TUNNEL_PORT_START) + index}`,
    );
const performanceTimeId = __ENV.PERFORMANCE_TIME_ID;
const joinJitterSeconds = Number(__ENV.JOIN_JITTER_SECONDS || 30);
const pollSeconds = Number(__ENV.POLL_SECONDS || 2);
const pollJitterSeconds = Number(__ENV.POLL_JITTER_SECONDS || 0.5);
const maxPolls = Number(__ENV.MAX_POLLS || 90);
const postAdmissionHoldSeconds = Number(__ENV.POST_ADMISSION_HOLD_SECONDS || 1);

if (!tokenFile || targetUrls.length === 0 || !performanceTimeId) {
  throw new Error('TOKEN_FILE, BASE_URL or TUNNEL_PORT_START/TUNNEL_COUNT, and PERFORMANCE_TIME_ID are required');
}

const tokens = new SharedArray('queue-probe-tokens', () => JSON.parse(open(tokenFile)));
const failures = new Counter('queue_probe_failures');
const admissions = new Counter('queue_probe_admissions');
const releases = new Counter('queue_probe_releases');
const waitDuration = new Trend('queue_probe_wait_ms', true);

export const options = {
  scenarios: {
    queue_probe: {
      executor: 'per-vu-iterations',
      vus,
      iterations: 1,
      maxDuration: '5m',
      gracefulStop: '30s',
    },
  },
  discardResponseBodies: false,
  thresholds: {
    queue_probe_failures: ['count==0'],
    queue_probe_admissions: [`count==${vus}`],
    queue_probe_releases: [`count==${vus}`],
  },
};

function headers(token, stage) {
  return {
    Authorization: `Bearer ${token}`,
    'X-Queue-Performance-Time': String(performanceTimeId),
    'X-Request-ID': `async-v1-${__VU}-${stage}`,
  };
}

function release(token, targetUrl) {
  const response = http.post(`${targetUrl}/queue/${performanceTimeId}/leave`, null, {
    headers: headers(token, 'leave'),
    tags: { api: 'queue-probe-leave' },
    timeout: '30s',
  });
  if (check(response, { 'queue leave accepted': (r) => r.status === 200 })) {
    releases.add(1);
    return true;
  }
  failures.add(1);
  return false;
}

export default function () {
  const token = tokens[__VU - 1];
  const targetUrl = targetUrls[(__VU - 1) % targetUrls.length];
  if (!token) {
    failures.add(1);
    return;
  }

  // Stable 0..30 second arrival spread matching the Run37 queue profile.
  sleep((( __VU - 1) * joinJitterSeconds) / vus);
  const waitStarted = Date.now();
  const join = http.post(`${targetUrl}/queue/${performanceTimeId}/join`, null, {
    headers: headers(token, 'join'),
    tags: { api: 'queue-probe-join' },
    timeout: '30s',
  });
  if (!check(join, { 'queue join accepted': (r) => r.status === 200 })) {
    failures.add(1);
    return;
  }

  for (let poll = 1; poll <= maxPolls; poll += 1) {
    const jitter = (((__VU * 17 + poll * 31) % 1001) / 1000) * pollJitterSeconds;
    sleep(pollSeconds + jitter);
    const status = http.get(`${targetUrl}/queue/${performanceTimeId}/status`, {
      headers: headers(token, `status-${poll}`),
      tags: { api: 'queue-probe-status' },
      timeout: '30s',
    });
    if (!check(status, { 'queue status returned': (r) => r.status === 200 })) {
      failures.add(1);
      release(token, targetUrl);
      return;
    }

    let body;
    try {
      body = status.json();
    } catch (_) {
      failures.add(1);
      release(token, targetUrl);
      return;
    }
    if (body.state === 'admitted') {
      admissions.add(1);
      waitDuration.add(Date.now() - waitStarted);
      sleep(postAdmissionHoldSeconds);
      release(token, targetUrl);
      return;
    }
    if (body.state !== 'waiting') {
      failures.add(1);
      release(token, targetUrl);
      return;
    }
  }

  failures.add(1);
  release(token, targetUrl);
}
