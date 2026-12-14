# E08 performance review

## Decision

Run14 is **not a valid performance-comparison result for the candidate**. The run was manually interrupted (k6 exit code 130), it did not complete, and deployment of the candidate code is unknown. There is no verified baseline comparison in the supplied evidence. Treat it as an incomplete diagnostic run only; it cannot establish an improvement, regression, or SLO pass/fail.

## Validity and SLOs

The evidence reports a 3,000-VU start, but only 392 queue admissions completed. Repeated Queue timeouts led to a manual stop. The figures therefore describe partial progress under this run, not a completed 3,000-VU workload. Candidate identity and deployment are unverified, so the run cannot be attributed to the proposed query removal.

No numeric SLO targets or measurement windows are stated in the supplied files. Consequently, the reported p95 values and completion counts cannot be judged against an SLO. Even if the p95s were within a target, the incomplete run and unknown deployment would still prevent a candidate comparison.

## Evidence and limits

- k6 reports 2,999/2,999 Queue Join HTTP 200 responses and 85,664/85,664 Queue Status HTTP 200 responses. These are HTTP response counts; they do not establish that queue admission completed or that each client received a usable response payload.
- Queue admission completed for 392/3,000 started VUs. The supplied evidence also reports client-side Join and Status timeouts. The counts and timeouts may describe different request scopes or windows; the evidence does not define their relationship. Reconcile attempts, retries, timeouts, and completed admissions before interpreting this gap.
- Nginx reports Join request p95 174 ms and upstream p95 45 ms; Status request and upstream p95 are both 72 ms. These are reported percentiles for this partial run, not a valid comparison with a baseline. The percentile pairs do not by themselves identify where timeouts originated.
- The reservation database committed 236 rows while k6 confirmed 230 reservation successes. This six-row difference needs reconciliation. The evidence does not establish lost responses, duplicate requests, or a data-integrity defect.
- Hikari active and pending maxima were 2 and 0 in the reported observations. This is evidence against observed Hikari pool queueing during the sampled period, but it does not show that the server had no load or rule out other database, application, queue, network, or client-side constraints.
- Server-side TCP capture did not verify that response payloads reached the client network interface. Together with the client timeout reports, this leaves the timeout location and cause undetermined. The evidence does not support assigning root cause to the server or the network.

## Trade-offs

The run still provides useful partial operational signals: HTTP 200 responses were recorded at high counts, Nginx percentiles were captured, and the observed Hikari pending maximum was zero. However, using those signals to claim candidate performance would trade away attribution and workload completeness: candidate deployment is unknown, the run stopped early, and the HTTP response counts do not match business-level admission completion. Preserve the run as diagnostic evidence, but exclude it from candidate-versus-baseline conclusions and SLO sign-off.

## Next steps

1. Verify the deployed artifact or commit for Run14 and record the candidate revision. If that cannot be confirmed, rerun with deployment identity captured before load begins.
2. Define the SLOs and their measurement windows, including the request or business-success denominator and timeout treatment.
3. Reconcile Join and Status attempts, retries, HTTP responses, client timeouts, and admission completions by request or correlation ID and timestamp. Reconcile the 236 database commits against the 230 k6-confirmed successes over the same window.
4. Capture correlated client-side request timing and timeout details, client-interface packet evidence, Nginx access and error logs including upstream timings, application and queue events, and relevant resource and network saturation metrics. This should distinguish a response generated upstream from one actually received and processed by the client.
5. Run a complete candidate and baseline comparison with verified revisions and matched workload, duration, environment, and measurement windows. Retain the partial Run14 metrics as diagnostic context, not as the comparison result.
