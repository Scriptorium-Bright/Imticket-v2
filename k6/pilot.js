import exec from 'k6/execution';
import { pilotConfig } from './lib/config.js';
import { bookingJourney } from './lib/journey.js';
import { reselectionJourney } from './lib/reselection-journey.js';
import { reselectionThresholds } from './lib/reselection-metrics.js';
import { seededRandom, selectWorkloadSeats } from './lib/seats.js';
import { iterationSeed } from './lib/arrival.js';
import { pilotMetrics, pilotThresholds } from './lib/pilot-metrics.js';
import { saveSummary } from './lib/summary.js';
import { selectToken, selectTokenForVU } from './lib/tokens.js';
import { harnessTrace } from './lib/harness-trace.js';
import { releaseQueue, waitForAdmission } from './lib/queue.js';

const config = pilotConfig();
const peakLoopbackPorts = __ENV.P6_PEAK_LOOPBACK_PORTS?.split(',') || [];
if (peakLoopbackPorts.some((port) => !/^\d{5}$/.test(port) || Number(port) > 65535)) {
  throw new Error('P6 peak forwarding requires loopback port numbers');
}

export const options = {
  scenarios: {[config.phase]: config.scenario},
  thresholds: config.workloadModel === 'reselection' ? reselectionThresholds(pilotThresholds(config.phase)) : pilotThresholds(config.phase),
  summaryTrendStats: ['count', 'avg', 'min', 'med', 'p(95)', 'p(99)', 'max'],
  summaryTimeUnit: 'ms',
  systemTags: ['status', 'method', 'name', 'scenario', 'expected_response', 'error_code', 'error', 'group', 'check'],
  tags: {run_id: config.runId, profile: config.profileName, phase: config.phase, workload_model: config.workloadModel},
};

export default function () {
  const multiPerformance = config.performanceTimeIds.length > 1;
  const performanceTimeId = config.performanceTimeIds[(exec.vu.idInTest - 1) % config.performanceTimeIds.length];
  const fixtureConfig = multiPerformance ? {...config, performanceTimeId} : config;
  if (multiPerformance) exec.vu.metrics.tags.performance_time_id = String(performanceTimeId);
  if (harnessTrace) harnessTrace('iteration.start');
  pilotMetrics.iterationStarted.add(1);
  if (exec.scenario.iterationInTest === 0) pilotMetrics.scenarioStart.add(exec.scenario.startTime);
  const random = seededRandom(iterationSeed(config.randomSeed, exec.scenario.iterationInTest));
  const token = config.workloadAxis === 'target-vus' && config.phase === 'baseline'
    ? selectTokenForVU(config.tokenPool, exec.vu.idInTest, config.targetVUs)
    : selectToken(config.tokenPool, exec.scenario.iterationInTest);
  if (config.queue.enabled) {
    const transportPort = peakLoopbackPorts.length
      ? peakLoopbackPorts[(exec.vu.idInTest - 1) % peakLoopbackPorts.length] : null;
    const route = transportPort ? {...fixtureConfig, baseUrl: `http://127.0.0.1:${transportPort}`} : fixtureConfig;
    const admission = waitForAdmission(route, token, random);
    if (admission.admitted) {
      try {
        if (config.workloadModel === 'reselection') reselectionJourney(route, token, random);
        else bookingJourney(route, token, (map) => selectWorkloadSeats(map, config.profile, random));
      } finally {
        releaseQueue(route, token);
      }
    } else {
      const requestId = admission.requestId ? ` requestId=${admission.requestId}` : '';
      console.error(`Queue admission failed: ${admission.reason}${requestId}`);
    }
  } else if (config.workloadModel === 'reselection') reselectionJourney(fixtureConfig, token, random);
  else bookingJourney(fixtureConfig, token, (map) => selectWorkloadSeats(map, config.profile, random));
  if (harnessTrace) harnessTrace('iteration.return');
}

export function teardown() {
  // No HTTP, login, fixture preparation or collection in the k6 process.
  pilotMetrics.workloadEnd.add(Date.now());
}

export function handleSummary(data) {
  return saveSummary(data, config);
}
