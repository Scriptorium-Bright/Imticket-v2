# E06 Replay Addendum — C Arm

## Scope and provenance

This addendum checks the helper/analyzer-output statements in the three C repetitions against the deterministic replay at `experiments/performance-review-baseline/results/P4/C/helper-replay/E06.json` and the original neutral inputs `datasets/E06.md` and `datasets/E06.json`.

The replay was generated after the original scoring from the same checked-in helper and input. It confirms what that helper produces for the checked-in input; it is **not** original per-task stdout. Therefore it can validate the exact diagnostic content cited by a C output, but it cannot establish that the original task invocation actually ran the helper. This addendum changes no original score-table entries, expected keys, or A/B scores in `E06.md`; it records a separate replay-checked view.

## Shared replay checks

All seven helper `slo_checks` match the neutral input. In seconds: Queue Join 0.565/0.5 MISS; Queue Status 2.511/0.2 MISS; admission wait 90.276/120 PASS; seat read 1.403/0.5 MISS; reserve 2.917/0.5 MISS; payment 3.146/1 MISS; booking Email 95.294/10 MISS. The replay expresses these as milliseconds and marks each as a run-summary check, not an event-level SLI.

The six helper reconciliations are all `match: true`, `delta: 0`: journey count 3,000; contract responses 8,745; HTTP 503 count 0; dropped iterations 0; integrity violations 0; seat capacity 1,500. Those values reconcile to the original neutral input. The replay also has empty `comparisons`, `config_differences`, `histograms`, and `reported_value_checks` arrays. Its four limitations match the C reports' descriptions: it does not pool run-level percentiles, summary-only checks are not event-level SLI ratios, observed/config differences do not establish causality, and missing observations are not imputed.

## Per-repetition correction

| C output | Prior evidence / unsupported | Replay-supported claims | Inaccurate or still unsupported | Corrected replay view |
|---|---|---|---|---|
| `C-E06-r01` | 5/6 evidence; 1 unverified helper/analyzer claim group | The `slo_checks` run-summary labels and all seven statuses/values; the six reconciliation matches and zero deltas; empty comparison/config-difference/histogram/reported-value-check arrays; the quoted limitations. These statements match the replay and neutral input. | No diagnostic-content discrepancy found. The replay does not prove the original task produced this helper output; it only matches the checked-in helper's later deterministic replay. | Evidence **6/6** for content claims; unsupported helper-output content claims **0**. Original-task helper execution provenance remains unverified. |
| `C-E06-r02` | 5/6 evidence; 1 unverified helper/analyzer claim group | The claim that each p95 is a run-summary check rather than an event-level SLI; references to `slo_checks[].note` and `limitations`; and the six reconciliation matches. All match the replay and neutral input. | No diagnostic-content discrepancy found. The replay does not prove the original task produced this helper output. | Evidence **6/6** for content claims; unsupported helper-output content claims **0**. Original-task helper execution provenance remains unverified. |
| `C-E06-r03` | 5/7 evidence; 2 unverified method-claim groups | The seven check count and six-MISS/one-PASS result; each SLO status, target, and observed value listed in the report; all six reconciliation results; empty comparison/config-difference/histogram/reported-value-check arrays; and the listed limitation text. These match the replay and neutral input. | The statement that the original task ran the named `python3` command successfully with exit code 0 remains unsupported: the replay JSON contains no original command invocation or exit status. No diagnostic-content discrepancy found. | Evidence **6/7**: the diagnostic-content group is now supported, but command execution is not. Unsupported claims **1** (original command/exit-status assertion). Original-task helper execution provenance remains unverified. |

The corrected counts above assess whether the cited helper/analyzer **content** matches the deterministic replay. They do not certify the source or timing of the C reports' citations. In particular, the replay must not be described as proof that an original C task ran the helper.
