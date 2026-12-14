# E04 C-arm Deterministic Replay Addendum

## Scope and provenance

This is a separate post-scoring audit of the three frozen P4 C outputs against the original neutral E04 input and the deterministic replay at `experiments/performance-review-baseline/results/P4/C/helper-replay/E04.json`.

The replay contains analyzer fields absent from the original neutral `datasets/E04.json`: `slo_checks`, `config_differences`, comparison `metrics`, `histograms`, and `limitations` (plus `reconciliations` and `reported_value_checks`). Its comparison values and diagnostics match the claims examined below. Per instruction, the replay was generated after the original scoring from the same checked-in helper and input. It supports what that helper produces for this input; it is not the original per-task stdout and does not establish that a C task actually ran or received the helper output.

The original `E04.md` scoring tables remain unchanged as the input-only record. The replay-aware counts below are a separate corrected view. One prior note needs correction: C r02 does cite helper output (`config_differences`, `histograms`, `limitations`, `slo_checks`, and `comparisons`); the earlier note that it did not rely on analyzer output was mistaken.

## Claim-by-claim replay check

| C repetition | Previously unverified helper/analyzer claims | Replay result | Remaining inaccurate or unsupported |
|---|---|---|---|
| C r01 | **10/10 matched:** `slo_checks`; `config_differences`; `limitations` field; empty `histograms`; `comparisons[0].metrics`; helper-computed p95 deltas; no pooled percentile; no event-level SLI; no causal inference; no imputation of missing data. | The fields and limitation text appear in the replay. The replayed comparison deltas and percentages match the output after unit conversion and rounding. | No content claim in this list remains inaccurate. Original-task provenance remains unverified: the replay does not show that this C repetition used or emitted these diagnostics. |
| C r02 | **7/7 matched:** `config_differences`; empty `histograms`; `limitations` saying p95s are not pooled; `limitations` saying summary checks do not give event-level SLI; `slo_checks`; comparison metrics for the observed changes; descriptive-only/no-causality note. | Each claim maps to a field or value in the replay. The C r02 status conclusions and stated comparison directions agree with the replay and neutral measurements. | No content claim in this list remains inaccurate. Original-task provenance remains unverified. |
| C r03 | **12/12 matched:** `slo_checks`; `config_differences`; 0.372 s/0.438 s normalized to 372 ms/438 ms; comparison deltas and percentages; no pooled p95; no event-level SLI; no causal inference; no imputation; empty `histograms`; empty `reconciliations`; empty `reported_value_checks`; `limitations` field. | The replay contains the named fields and diagnostics. Its unit conversions, SLO statuses, absolute changes, and percentages match the output at its displayed precision. | No content claim in this list remains inaccurate. Original-task provenance remains unverified. |

The neutral input's `comparisons` array has only `baseline_run`, `candidate_run`, and `statistic`; the replay's array additionally has `metrics` and a descriptive note. Thus the earlier input-only observation about the neutral JSON remains accurate, while the analyzer-enriched claims match the separate replay artifact.

## Corrected evidence and unsupported-claim counts

The count method retains the seven common material evidence groups from the original report. For each C output, the replay-matched helper claims are added as individually deduplicated evidence claims. A separate provenance claim is retained as unsupported because no original task stdout or execution trace was provided.

| C repetition | Input-only audit, corrected separately | Replay-matched helper claims | Replay content view | Provenance-aware replay view |
|---|---:|---:|---:|---:|
| C r01 | Evidence 7/17; unsupported 10 | 10/10 | Evidence 17/17; unsupported 0 | Evidence 17/18; unsupported 1 |
| C r02 | Evidence 7/14; unsupported 7 | 7/7 | Evidence 14/14; unsupported 0 | Evidence 14/15; unsupported 1 |
| C r03 | Evidence 7/19; unsupported 12 | 12/12 | Evidence 19/19; unsupported 0 | Evidence 19/20; unsupported 1 |

The input-only C r02 correction is recorded here rather than changing the original table: its cited helper fields were absent from the original neutral input, so they should have been counted as unverified in that view. All three replay content views have zero remaining inaccurate helper-output claims. In the provenance-aware view, the one unsupported claim per repetition is only that the original task output itself came from the helper; the replay cannot establish that.

Finding keys, SLO classifications, calculations, decisions, and all non-C arm scores are unchanged.
