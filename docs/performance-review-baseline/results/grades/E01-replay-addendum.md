# E01 Replay Addendum — C-arm Claims

## Scope and provenance

This addendum is separate from [E01.md](/private/tmp/performance-review-evaluation/grades/E01.md). The original score tables and their input-only basis remain unchanged. This re-check compares the three C reports with the neutral E01 input and the deterministic replay at `SkillKit/experiments/performance-review-baseline/results/P4/C/helper-replay/E01.json`.

Per the task context, the replay was generated after scoring from the same checked-in helper and input. It is evidence for what that helper produces deterministically from E01; it is **not original per-task stdout** and does not establish that a C task executed the helper or had this output available when it wrote its report. The neutral E01 input itself contains the configuration, six p95 values, and the A/B comparison scope, but no helper invocation record or helper diagnostics.

## Replay results checked

The replay matches the C reports' helper-result content:

- `comparisons.metrics` contains the six A→B deltas and percentages. Rounded to the reports' displayed precision: Join −21,210 ms (−98.50%), Status −7,533 ms (−86.98%), queue wait −79,791 ms (−51.82%), seat read −2,740 ms (−45.58%), seat reserve −5,195 ms (−53.92%), and payment −6,071 ms (−56.86%). These values also recalculate from neutral E01.
- `comparisons.note` says the change is descriptive and does not infer direction or causality.
- `config_differences` reports `config_equal: false` and the three changed fields: admission 25→300/s, app CPU 2→null, and MySQL CPU 1.25→null.
- `histograms` and `slo_checks` are empty; both `run_summaries` have empty `counters`; `reconciliations` and `reported_value_checks` are empty.
- The four `limitations` statements match the reports' paraphrases: run-level percentiles are not pooled; summary-only SLO checks do not provide event-level SLI ratios; observed differences and config changes do not prove causality; and missing samples/events/metrics are not imputed.

No helper-result content claim in the C reports was contradicted by this replay. The unresolved item is historical provenance: the replay does not show that the original C task ran the helper or consulted its output. C-r03's literal script path is also not encoded in the replay JSON; the replay corroborates the result fields, not the original report's path/invocation history.

## Per-repetition re-check and corrected view

Counts below consolidate repeated references to the same helper-result assertion. The **content** count is scored against the deterministic replay. The separate provenance count preserves the limit above and must not be read as proof that the original run occurred.

| C repetition | Prior helper claims now supported by replay | Inaccurate or unsupported after replay | Replay-aware evidence | Corrected unsupported count |
|---|---|---|---|---|
| C-r01 | **5/5 content groups matched:** comparison values/note; config differences; empty run counters; empty diagnostic arrays; stated limitations. | No helper-content error. **1 provenance group remains unverified:** that this helper output was the source available to the original C task. | **4/4** content/source groups when the post-score replay is cited. Original-task provenance: **0/1 established**. | **0** content claims; **1** unresolved original-task provenance group. |
| C-r02 | **5/5 content groups matched:** comparison percentages/deltas; config differences; empty `slo_checks`/`histograms`; empty counters/reconciliation checks; stated limitations. | No helper-content error. **1 provenance group remains unverified:** that the original C task ran or saw this output. | **4/4** content/source groups when the post-score replay is cited. Original-task provenance: **0/1 established**. | **0** content claims; **1** unresolved original-task provenance group. |
| C-r03 | **3/3 content groups matched:** comparison metrics and config changes; `config_equal=false` plus empty diagnostic fields/counters; stated limitations. | No helper-content error. **1 provenance group remains unverified:** original-task execution/availability; the literal source path is not shown in the replay JSON. | **4/4** content/source groups when the post-score replay is cited. Original-task provenance: **0/1 established**. | **0** content claims; **1** unresolved original-task provenance group. |

The four replay-aware evidence groups are: (1) configuration/common conditions, (2) observed p95 values and calculations, (3) SLO/missing-data scope, and (4) helper diagnostics. Thus each C report's earlier input-only **Evidence 3/4** becomes **4/4 for replay-corroborated content**. This does not revise the original input-only table; it adds a separately scoped view. The earlier unsupported counts of 5, 5, and 3 refer to helper-output content that was outside the original neutral-input evidence set. On the replay-aware content check those counts become zero; each report retains one unresolved provenance group if its helper reference is read as a claim about what the original task actually executed or saw.

## Decision and expected keys

No expected finding key, SLO treatment, calculation result, or decision score changes. The replay adds corroboration for the C reports' helper-derived descriptive diagnostics; it does not alter the neutral-input conclusion that three settings changed together, all six reported p95s were lower in B, and no specific setting's independent causal effect or SLO pass can be concluded.
