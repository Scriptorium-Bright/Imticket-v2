# E10 Replay Addendum — C Arm

## Scope and provenance

This addendum checks only the three C-arm outputs against the original neutral E10 input and the deterministic replay at `experiments/performance-review-baseline/results/P4/C/helper-replay/E10.json`. The original grade report at `grades/E10.md` is unchanged: its tables remain the input-only scores. The replay-aware results below are separate.

The replay was generated after scoring from the same checked-in helper and input. It supports what that helper emits when replayed, but it is not the original per-task stdout. The replay JSON contains no invocation command/path or process exit status. Therefore, it does not establish that the original task ran the helper, nor does it independently verify the original task's claimed exit code.

## Replay matches

The replay contains a `reported_value_checks[0]` entry with `reported: 114.854`, `measured: 95.294`, `difference: 19.560000000000002`, `tolerance: 0.0005`, and `match: false`. This exactly supports the C outputs' reported-value check. It also contains empty `slo_checks`, `comparisons`, `config_differences`, `histograms`, and `reconciliations` arrays; `run_summaries[0].config` and `.counters` are empty objects; and all four summary metrics are normalized to milliseconds.

The replay's `limitations` array supports these statements: run-level percentiles are not pooled across runs; summary-only SLO checks do not produce event-level SLI ratios; observed differences/config changes do not prove causality; and missing samples, events, or metrics are not imputed. It does not separately state that p95 values are added or averaged, or record an exit code.

## Per-repetition re-check

| C output | Prior input-only Evidence / unsupported count | Supported by replay | Still inaccurate or unsupported | Replay-aware Evidence / unsupported count |
|---|---:|---|---|---:|
| C r01 | 6/10; 4 | Exact `reported_value_checks[0]`; the cited diagnostic arrays are empty; summary metrics use ms; the listed no-pooling, no-event-ratio, no-causality, and no-imputation limitations match. | The claimed original invocation at the stated path and exit code 1 are not in the replay. The replay says “not pooled,” but does not separately state “not added.” | 13/15; 2 |
| C r02 | 6/12; 6 | Exact check values; `config`/`counters` are empty in the replay's run summary; the cited diagnostic arrays are empty; summary metrics use ms; the no-pooling, no-event-ratio, no-causality, and no-imputation limitations match. | Calling the helper “required” is not established by the replay or neutral input, and the replay does not prove original-task invocation. “Not added” is more specific than the replay's “not pooled.” The `config`/`counters` statement is accurate for the replay summary; the original neutral E10.json itself has neither field. | 14/16; 2 |
| C r03 | 6/10; 4 | Exact check values; the normalized ms summary; empty `slo_checks`; and the no-pooling, no-event-ratio, and no-imputation limitations match. | The claimed original exit code 1 is not in the replay. The replay does not separately state that p95s are “not added” or “not averaged”; it states only that run-level percentiles are not pooled. | 12/15; 3 |

Replay-aware Evidence counts retain the original report's six supported core claim groups, then score each distinct helper-output assertion separately. Bundled limitation lists are split into the individual behaviors they claim. Unsupported counts are the remaining unsupported assertions in those groups. This finer-grained denominator is reported separately and does not replace the original table's counts.

## Decision and key findings

The replay confirms the helper's diagnostic comparison, but it does not alter the E10 finding: 114.854 s is the arithmetic sum of independently calculated segment p95s, while 95.294 s is the separately reported event-to-ACCEPTED E2E p95. It does not add evidence for an SLO target or stage-level causal attribution. The original task's helper-execution provenance remains unverified in all three repetitions.
