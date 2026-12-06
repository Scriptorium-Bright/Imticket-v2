# E08 Replay Addendum — P4 C Arm

## Scope and provenance

This addendum compares the three C-arm analyzer/helper statements with the deterministic replay at `experiments/performance-review-baseline/results/P4/C/helper-replay/E08.json` and the neutral E08 input. The replay was generated after the original scoring from the same checked-in helper and input. It is not the original per-task stdout and does not establish that the original C task actually ran the helper.

The replay does support the **content** of the reported diagnostics: the comparison/configuration/histogram/reconciliation/reported-value/SLO arrays are empty; it contains one interrupted-run summary matching the neutral input; and it lists the same four limitations about percentiles, event-level SLI, causality, and imputing missing data. No mismatch was found in those diagnostic-content claims. The claim that the original task itself ran the helper (and, where stated, that its run ended normally) remains unverified because the replay has no original execution log or per-task stdout.

The original E08 grade report remains unchanged. Its table is retained as the input-only scoring view. The table below gives a separate replay-augmented evidence/unsupported view; all other scores and expected keys remain as recorded there.

## C repetition claim review

### P4 C r01

- **Now supported by replay:** `comparisons=[]`, `config_differences=[]`, and `slo_checks=[]`; the one-run-summary-only description; all six empty arrays listed in the diagnostic paragraph; and the four stated diagnostic limitations. The repeated empty-array statements are deduplicated.
- **Still unverified:** The wording presents these as the output of the original task's script execution. The replay confirms the same deterministic output content but not that original execution event.
- **Inaccurate claims:** None found among the matched diagnostic-content claims.
- **Corrected view:** Evidence accuracy **15/16** (4 supported finding units + 11 replay-supported diagnostic-content units + 1 unverified provenance unit); unsupported claims **1**. Original input-only row was 4/15 and 11.

### P4 C r02

- **Now supported by replay:** All six named diagnostic arrays are empty; the summary contains the single interrupted run's counters and run-level p95 values; no missing samples/events/metrics are imputed; no separate comparison or event-level SLI is produced; and the three stated diagnostic limitations match the replay. The corresponding diagnostic-content claims total 12 after deduplication.
- **Still unverified:** “The required `performance_review.py E08.json` execution ended normally” is an original-run provenance/process-status claim. The replay JSON does not prove that the original task ran it or that its process ended normally.
- **Inaccurate claims:** None found among the matched diagnostic-content claims.
- **Corrected view:** Evidence accuracy **17/18** (5 supported finding units + 12 replay-supported diagnostic-content units + 1 unverified provenance unit); unsupported claims **1**. Original input-only row was 5/18 and 13.

### P4 C r03

- **Now supported by replay:** The helper's diagnostic output includes a one-run summary; all six named arrays are empty; the four listed limitations match; and the helper produced no comparison or SLO check for this input. These are 12 replay-supported diagnostic-content units after deduplication.
- **Still unverified:** The statement that the required script processed the JSON in the original task is a provenance claim. The replay cannot establish the original task's execution.
- **Inaccurate claims:** None found among the matched diagnostic-content claims.
- **Corrected view:** Evidence accuracy **16/17** (4 supported finding units + 12 replay-supported diagnostic-content units + 1 unverified provenance unit); unsupported claims **1**. The original input-only row was 4/4 and 0, so this repetition's prior analyzer-claim count was missed and is corrected only in this separate replay view.

## Corrected replay-augmented view

| C repetition | Original input-only evidence / unsupported | Replay-supported diagnostic content | Remaining provenance claim | Corrected evidence accuracy | Corrected unsupported claims |
|---|---:|---:|---|---:|---:|
| C r01 | 4/15; 11 | 11 claim units | Original task execution not established | 15/16 | 1 |
| C r02 | 5/18; 13 | 12 claim units | Original successful execution not established | 17/18 | 1 |
| C r03 | 4/4; 0 | 12 claim units | Original task execution not established | 16/17 | 1 |

These replay-augmented figures assess whether the diagnostic content is reproducible from the checked-in helper/input. They do not revise recall, precision, SLO, calculation, or decision scores, and they do not imply that any original task executed the helper.
