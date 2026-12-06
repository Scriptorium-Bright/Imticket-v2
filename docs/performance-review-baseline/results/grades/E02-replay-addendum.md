# E02 C-arm Replay Addendum

This is a separate replay-based addendum to [E02.md](/private/tmp/performance-review-evaluation/grades/E02.md). The original table remains the input-only scoring; no scores, keys, or table entries there were changed.

The deterministic replay at `experiments/performance-review-baseline/results/P4/C/helper-replay/E02.json` was generated after the original scoring from the same checked-in helper and neutral E02 input. It can confirm what that helper produces for this input. It is not original per-task stdout and does not establish that the original C task invoked the helper.

For this corrected evidence view, the four core finding keys remain four units. Exact helper/analyzer assertions are split into the auxiliary claim groups listed below; repeated statements are deduplicated.

| C repetition | Prior helper/analyzer claims now supported by replay | Inaccurate or still unsupported | Replay-corrected evidence | Unsupported claims |
|---|---|---|---:|---:|
| C-E02-r01 | (1) `config_differences` lists only `hikari_max_pool` for valid pool-30 comparisons. (2) `histograms`, `slo_checks`, `reported_value_checks`, and `reconciliations` are empty. (3) The three pool-30-to-60 deltas match replay (`lock_to_commit_p95` +61.2 ms/+43.808%, `transaction_p95` +76.5 ms/+43.565%, `reserve_api_p95` −207 ms/−17.953%); the descriptive/no-causality note and limits on pooled p95 and event-level SLI also match. | None of the helper/analyzer assertions checked here. Replay does not prove the original task ran the helper. | 7/7 (4 core + 3 auxiliary groups) | 0 |
| C-E02-r02 | (1) `comparisons[0].metrics` contains the reported pool-30-to-60 comparison values. (2) `config_differences` shows only `hikari_max_pool` changes for the valid 30/45/60 comparisons. (3) `limitations`, the empty `histograms`/`slo_checks`, and `comparisons[0].note` support the claims that p95s are not pooled, event-level SLI ratios are unavailable, and causality is not inferred. | None of the helper/analyzer assertions checked here. Replay does not prove the original task ran the helper. | 7/7 (4 core + 3 auxiliary groups) | 0 |
| C-E02-r03 | (1) `config_differences` supports the stated valid-run configuration difference. (2) `limitations` supports the non-pooled percentile and missing event-level SLI claims. (3) `slo_checks` is empty. (4) Comparison deltas and descriptive/no-causality note match. (5) `run_summaries` contains the four supplied runs and reported metrics. (6) `histograms`, `reconciliations`, and `reported_value_checks` are empty. | “필수 스크립트는 정상 종료했다” remains unsupported: the replay JSON has no process exit status. A generated JSON artifact alone does not prove the original task’s process exited normally. Replay also does not prove the original task ran the helper. | 10/11 (4 core + 6 supported auxiliary groups of 7) | 1 |

## Corrected interpretation

The prior C-arm note in the original report conservatively counted one grouped auxiliary evidence claim as unverified for each repetition. The replay confirms those helper output details for C-E02-r01 and C-E02-r02, so their separate replay-corrected evidence scores are 7/7 with zero unsupported claims. For C-E02-r03, replay confirms the diagnostic payload except for the explicit normal-exit assertion; its finer-grained corrected evidence score is 10/11 with one unsupported claim.

These corrections apply only to the replay-based evidence view. They do not establish original-run provenance, change the input-only scores or expected findings in the main report, or add raw request data, run-level samples, or event-level SLI evidence.
