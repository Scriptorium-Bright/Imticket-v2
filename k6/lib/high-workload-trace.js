import exec from 'k6/execution';

// Explicitly enabled diagnostic campaign only; never records credentials/body/URLs.
export const highTraceEnabled = __ENV.HIGH_WORKLOAD_TRACE === '1';
let requestNumber = 0;
export function beginHighRequest(config, api) {
  if (!highTraceEnabled) return null;
  return {request_id: `${config.runId}-${exec.vu.idInTest}-${++requestNumber}`,
    api, vu: exec.vu.idInTest, iteration: exec.scenario.iterationInTest,
    start_epoch_ms: Date.now()};
}
export function finishHighRequest(trace, response, result) {
  if (!trace) return;
  const end = Date.now();
  console.log('HIGH_REQUEST ' + JSON.stringify({...trace, end_epoch_ms: end,
    status: response ? response.status : 0, error_code: response ? response.error_code || 0 : -1,
    error: response ? response.error || '' : 'request-exception',
    outcome: result.outcome, reason: result.reason, timings: response ? response.timings : null,
    request_id_echoed: response ? response.headers['X-Diagnostic-Request-Id'] === trace.request_id : false,
    content_encoding: response ? response.headers['Content-Encoding'] || '' : '',
    body_characters: response && typeof response.body === 'string' ? response.body.length : null}));
}
