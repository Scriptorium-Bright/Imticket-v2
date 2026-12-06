import http from 'k6/http';
import { Counter, Trend } from 'k6/metrics';
import { check, sleep } from 'k6';

export const queueMetrics = {
  joins: new Counter('queue_join_requests'),
  statusPolls: new Counter('queue_status_polls'),
  admissions: new Counter('queue_admissions'),
  releases: new Counter('queue_releases'),
  failures: new Counter('queue_system_failures'),
  waitDuration: new Trend('queue_wait_duration', true),
  position: new Trend('queue_position'),
};

function headers(token, performanceTimeId, requestId) {
  return {
    Authorization: `Bearer ${token}`,
    'X-Queue-Performance-Time': String(performanceTimeId),
    'X-Request-ID': requestId,
  };
}

function queueRequestId(stage, sequence = 0) {
  return `k6-${__VU}-${__ITER}-${stage}-${sequence}`;
}

function parseStatus(response) {
  try {
    return response.json();
  } catch (_) {
    return null;
  }
}

export function waitForAdmission(config, token, random) {
  const startJitter = config.queue.joinStartJitterSeconds || 0;
  if (startJitter > 0) sleep(random() * startJitter);
  const started = Date.now();
  const path = `/queue/${config.performanceTimeId}`;
  queueMetrics.joins.add(1);
  const joinRequestId = queueRequestId('join');
  const joined = http.post(`${config.baseUrl}${path}/join`, null, {
    headers: headers(token, config.performanceTimeId, joinRequestId),
    tags: {api: 'queue-join', name: 'POST queue-join'},
    timeout: config.requestTimeout,
  });
  if (!check(joined, {'queue join accepted': (r) => r.status === 200})) {
    queueMetrics.failures.add(1, {stage: 'join', status: String(joined.status)});
    return {admitted: false, reason: `join-http-${joined.status}`, requestId: joinRequestId};
  }

  let pollSequence = 0;
  while ((Date.now() - started) / 1000 < config.queue.maxWaitSeconds) {
    const jitter = random() * config.queue.pollJitterSeconds;
    sleep(config.queue.pollIntervalSeconds + jitter);
    queueMetrics.statusPolls.add(1);
    const statusRequestId = queueRequestId('status', ++pollSequence);
    const response = http.get(`${config.baseUrl}${path}/status`, {
      headers: headers(token, config.performanceTimeId, statusRequestId),
      tags: {api: 'queue-status', name: 'GET queue-status'},
      timeout: config.requestTimeout,
    });
    if (!check(response, {'queue status readable': (r) => r.status === 200})) {
      queueMetrics.failures.add(1, {stage: 'status', status: String(response.status)});
      return {admitted: false, reason: `status-http-${response.status}`, requestId: statusRequestId};
    }
    const status = parseStatus(response);
    if (!status || !['waiting', 'admitted'].includes(status.state)) {
      queueMetrics.failures.add(1, {stage: 'status-contract', status: 'invalid'});
      return {admitted: false, reason: 'invalid-queue-status', requestId: statusRequestId};
    }
    queueMetrics.position.add(status.position || 0);
    if (status.state === 'admitted') {
      queueMetrics.admissions.add(1);
      queueMetrics.waitDuration.add(Date.now() - started);
      return {admitted: true, waitMs: Date.now() - started};
    }
  }

  queueMetrics.failures.add(1, {stage: 'wait-timeout'});
  return {admitted: false, reason: 'queue-wait-timeout'};
}

export function releaseQueue(config, token) {
  const path = `/queue/${config.performanceTimeId}/leave`;
  const requestId = queueRequestId('leave');
  const response = http.post(`${config.baseUrl}${path}`, null, {
    headers: headers(token, config.performanceTimeId, requestId),
    tags: {api: 'queue-release', name: 'POST queue-release'},
    timeout: config.requestTimeout,
  });
  if (check(response, {'queue permit released': (r) => r.status === 200})) queueMetrics.releases.add(1);
  else {
    queueMetrics.failures.add(1, {stage: 'release', status: String(response.status)});
    console.error(`Queue release failed: status=${response.status} requestId=${requestId}`);
  }
}
