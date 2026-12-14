# E03 Replay Addendum: C-arm Helper Claims

## Scope and provenance

This addendum supplements the input-only scores in `grades/E03.md`; it does not alter that report or any other arm score or expected key. The additional comparison is against the checked-in deterministic replay at `experiments/performance-review-baseline/results/P4/C/helper-replay/E03.json` and the original neutral E03 input.

The replay JSON was generated after the original scoring from the same checked-in helper and input. It can verify that the cited diagnostic content matches the helper's deterministic output. It is not the original per-task stdout and does not establish that any C task ran the helper, saw these results at generation time, or received a successful process exit. The replay JSON contains no exit status.

## C repetition checks

### C-E03-r01

| Prior helper/analyzer claim | Replay check | Status |
|---|---|---|
| Booking-email p95 change: 261,815 ms to 372 ms, −261,443 ms / −99.8579%; reserve p95 change: 57.27 ms to 90.641 ms, +33.371 ms / +58.2696%. The helper describes these as descriptive and does not infer causality. | `comparisons[0].metrics` contains those baselines, candidates, changes, percentages, and the same descriptive/no-causality note. | **Supported as output content.** |
| Configuration differs; `config_equal` is false, with queue topology, app/MySQL limits and consumer configuration changes. | `config_differences[0]` has `config_equal: false` and six changed entries: `app_cpu_vcpu_limit`, `app_mysql_limits`, `booking_email_consumers`, `bulk_email_consumers`, `mysql_cpu_vcpu_limit`, and `queue_topology`. | **Supported.** The report groups the three app/MySQL-related fields in prose rather than enumerating each key. |
| SLO checks are run-summary checks, not event-level SLI ratios; the listed statuses and limitations apply. | `slo_checks` contains all six expected run-level statuses and labels evaluated checks “run-summary check; not an event-level SLI.” `limitations` states no pooling, event-level ratios, causal proof, or imputation. | **Supported.** |
| Histograms, reconciliations, and reported-value checks are absent. | `histograms`, `reconciliations`, and `reported_value_checks` are empty arrays. | **Supported.** |
| The command ran and exited with code 0. | The replay JSON contains no command transcript or exit status, and it was produced after the original scoring. | **Still unsupported.** Do not infer original-task execution or exit code from this replay. |

**Replay-aware counts:** Evidence **11/12**; Unsupported Claims **1**. The original input-only score remains **10/11; 1**. In the replay-aware view, the matching diagnostic-content claim is supported and counted separately from the additional, still-unverified exit-status claim.

### C-E03-r02

| Prior helper/analyzer claim | Replay check | Status |
|---|---|---|
| The helper reports `config_equal: false` and six configuration differences: topology, app/MySQL limits, and the two consumer counts, including the baseline's `app_mysql_limits` record. | `config_differences[0]` confirms six changed fields, including the separately named app CPU, MySQL CPU, and `app_mysql_limits` fields, plus the two consumer counts and queue topology. | **Supported.** The report's “five beyond topology” count is also exact. |
| The comparisons are descriptive, not causal; the booking-email and reserve deltas/percentages are as reported. | `comparisons[0]` matches the reported deltas and percentages and carries the descriptive/no-causality note. | **Supported.** |
| SLO checks are run-summary checks, and histogram/reconciliation/reported-value-check data are absent. | `slo_checks` marks evaluated statuses as run-summary checks, and the three named diagnostic arrays are empty. | **Supported.** |
| The original C task ran the helper or had this replay output at generation time. | The replay is post-scoring and is not per-task stdout. The output itself does not claim a process exit code. | **Not established by replay.** This is a provenance limit, not a mismatch in the cited diagnostic content. |

**Replay-aware counts:** Evidence **11/11**; Unsupported Claims **0** for the helper-output claims being scored. The original input-only score remains **10/11; 1**. The replay supports the output content but does not establish whether the original task executed or consulted the helper.

### C-E03-r03

| Prior helper/analyzer claim | Replay check | Status |
|---|---|---|
| The helper reports six configuration differences and `config_equal: false`, including topology, resource-limit recording/limits, and both consumer counts. | `config_differences[0]` reports `config_equal: false` and the six changed fields listed above. | **Supported.** |
| Booking-email and reserve comparison values, percentages, and the descriptive/no-causality qualification are correct. | `comparisons[0]` matches the absolute changes, percent changes, units, and note. | **Supported.** |
| SLO diagnostics are run-summary checks; histogram, reconciliation, and reported-value-check results are empty. | `slo_checks` and the corresponding empty arrays match those statements. | **Supported.** |
| The original C task ran or consulted the helper. | The replay was generated after scoring and does not establish original-task tool use. No exit code is claimed in this repetition. | **Not established by replay.** The diagnostic-content assertion is supported; original-task provenance remains unknown. |

**Replay-aware counts:** Evidence **11/11**; Unsupported Claims **0** for the helper-output claims being scored. The original input-only score remains **10/11; 1**. The replay supports the reported output content, not the provenance of that content in the original C task.

## Summary

The replay exactly supports the cited helper comparison values and causal caveat, six configuration differences, run-summary SLO labels, and empty diagnostic arrays across the C repetitions. No helper-output content claim checked here was inaccurate. The only explicit execution-result claim that remains unsupported is C-r01's assertion that the command exited with code 0. For all three repetitions, whether the original task actually invoked or consulted the helper remains unknown; the replay must not be used to infer that fact.
