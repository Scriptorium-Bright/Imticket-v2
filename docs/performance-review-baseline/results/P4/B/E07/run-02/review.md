# E07 Performance and Integrity Review

### Executive Summary

- **Purpose and boundary:** Post-run reconciliation of the peak booking run across applied bookings, gateway events, in-app confirmations, seat counts, and notification channel outcomes. The supplied material is an audit summary, not a before/after performance experiment. [E07.md, opening and audit table; E07.json, `runs[0].config.source`]
- **Key result:** The audit reports `integrityPassed=false`. Applied bookings are 876, compared with 875 gateway booking events and 875 accepted SMS; in-app confirmations are 876. Reserved seats are 1,417 versus 1,394 k6-confirmed seats, a count difference of 23. [E07.md, audit table; E07.json, `runs[0].counters` and `reconciliations[0..4]`]
- **What is verified:** The supplied audit records zero seat violations and zero missing applied payments. Reserved seats are below the stated capacity of 1,500. These are reported aggregate checks, not an independent seat-by-seat proof. [E07.md, audit table; E07.json, `runs[0].counters` and `reconciliations[4..5]`]
- **Material uncertainty:** One email and one SMS delivery remain `UNKNOWN`; the audit says their external acceptance could not be confirmed after process lease expiry. The supplied data has no event-level identifiers to determine whether either item explains a count gap. [E07.md, paragraph below the table; E07.json, `runs[0].counters.email_unknown` and `sms_unknown`]
- **Decision:** **NEEDS_MORE_EVIDENCE** to claim integrity success or establish whether the count gaps are expected lifecycle differences. No performance conclusion is supported.

### Experiment Validity

- The only run is `peak-audit`, with `config.source=post-run-audit`. There is no comparison run, baseline, or stated configuration change. [E07.json, `runs[0].id` and `runs[0].config`]
- The material records 3,000 started and 3,000 completed journeys, but supplies no journey definition, offered request rate, timing window, latency, throughput rate, error rate, saturation, generator capacity, environment, or repetitions. Journey counts alone do not establish booking success or performance. [E07.md, audit table; E07.json, `runs[0].counters.journeys_started` and `journeys_completed`]
- The evidence is aggregate-only. The case states that original event IDs and personal information were excluded. Without correlatable booking, seat, gateway, and channel records, the count gaps and the two unknown outcomes cannot be joined or attributed. [E07.md, final sentence; E07.json, `runs[0].counters` and `reconciliations`]
- Accordingly, this review can assess the reported integrity checks and their limits, but cannot validate a performance change or identify the cause of the discrepancies.

### SLO Evaluation

| Metric | Target | Observed | Status | Evidence |
|---|---|---|---|---|
| Latency, throughput, and system error objective | Not provided | No performance measurements provided | NO TARGET | The input contains post-run counters and reconciliations only. [E07.json, `runs[0].config.source`; E07.md, audit table] |

No performance pass/fail conclusion can be drawn from this audit.

### Integrity Invariants

| Check | Target / expected | Observed | Status | Evidence |
|---|---:|---:|---|---|
| Applied booking count vs gateway booking events | 876 | 875 | MISS | One-count reconciliation gap. This does not by itself prove an event was dropped. [E07.json, `reconciliations[0]`; E07.md, audit table] |
| Applied booking count vs accepted SMS | 876 | 875 accepted | MISS | One-count gap in accepted records. One SMS is separately marked unknown, but no identifiers establish that it is the same item. [E07.json, `reconciliations[1]`, `runs[0].counters.sms_unknown`; E07.md, audit table and following paragraph] |
| Applied booking count vs in-app confirmations | 876 | 876 | PASS | Counts match in the supplied reconciliation. [E07.json, `reconciliations[2]`; E07.md, audit table] |
| Reserved seats vs k6-confirmed seats | 1,417 | 1,394 | MISS | Count difference: 23. Its meaning is not established by aggregate counts. [E07.json, `reconciliations[3]`; E07.md, audit table] |
| Reported seat violations | 0 | 0 | PASS (reported check) | No violations were detected by the supplied audit counter. Seat-level coverage and check semantics are not included. [E07.json, `reconciliations[4]` and `runs[0].counters.seat_violations`; E07.md, audit table] |
| Missing applied payment | 0 | 0 | PASS (reported check) | No missing applied payments were reported. [E07.json, `reconciliations[5]` and `runs[0].counters.missing_applied_payment`; E07.md, audit table] |
| Reserved seats within stated capacity | At most 1,500 | 1,417 of 1,500 | PASS (count check) | The supplied totals are below capacity; this does not resolve the separate seat-count reconciliation gap. [E07.json, `runs[0].counters.reserved_seats` and `seat_capacity`; E07.md, audit table] |
| External acceptance for the two unknown deliveries | Terminal status per item | Email: 1 unknown; SMS: 1 unknown | NOT EVALUABLE | Lease expiry left external acceptance unconfirmed. Acceptance and final delivery are distinct states. [E07.md, paragraph below the table; E07.json, `runs[0].counters.email_unknown` and `sms_unknown`] |

### Findings

1. **High — Overall integrity gate failed.**  
   **Observed:** The audit explicitly reports `integrityPassed=false`; the applied-booking count does not match the gateway-event or accepted-SMS counts, and the reserved-seat count does not match the k6-confirmed-seat count. **Impact:** The supplied run cannot be declared fully reconciled. **Level:** Observed. **Uncertainty:** Aggregate data does not explain whether these are missing records, differing counter populations, lifecycle timing, or another cause. [E07.md, audit table; E07.json, `runs[0].counters.integrityPassed` and `reconciliations[0..3]`]

2. **Material — No duplicate seat sale is reported, but zero duplicate sales is not independently proven.**  
   **Observed:** `seatViolations=0`, the corresponding reconciliation is 0 vs 0, and 1,417 reserved seats are below capacity 1,500. **Impact:** The supplied checks show no detected seat violation and no aggregate over-capacity condition. The 23-seat difference between reserved and k6-confirmed totals is not evidence by itself of a duplicate sale. **Level:** Observed for the audit counters; not independently verified at seat level. **Uncertainty:** No seat identifiers, booking-to-seat assignments, or violation-check definition are supplied, so the review cannot establish that every confirmed seat belongs to at most one active booking. [E07.md, audit table; E07.json, `runs[0].counters.seat_violations`, `reserved_seats`, `seat_capacity`, `k6_confirmed_seats`, and `reconciliations[3..4]`]

3. **Material — Booking and channel counts need reconciliation.**  
   **Observed:** 876 applied bookings versus 875 gateway booking events; 876 applied bookings versus 875 accepted SMS; in-app confirmations match at 876. **Impact:** At least two count comparisons do not match their declared expected values. **Level:** Observed. **Uncertainty:** Counts do not show which record differs or whether the metrics cover the same event population and cutoff. The SMS unknown count is one, but without correlation identifiers it cannot be treated as the explanation for the one-count accepted-SMS gap. [E07.json, `reconciliations[0..2]`, `runs[0].counters.sms_unknown`; E07.md, audit table and following paragraph]

4. **Material — Two notification outcomes remain unresolved.**  
   **Observed:** One email and one SMS are marked unknown after lease expiry prevented confirmation of external acceptance. **Impact:** The run cannot establish those messages' acceptance outcome. **Level:** Observed. **Uncertainty:** The evidence does not show whether either provider accepted or rejected the item, whether it was later retried, or whether a recipient received it. Provider acceptance must not be reported as final delivery. [E07.md, paragraph below the table; E07.json, `runs[0].counters.email_unknown` and `sms_unknown`]

5. **Informational — Performance was not measured in the supplied evidence.**  
   **Observed:** The input includes journey counts and audit counters but no latency, rate, error, or resource measurements and no performance target. **Impact:** There is no basis to call the run fast, slow, or compliant with a performance objective. **Level:** Observed. [E07.md, audit table; E07.json, `runs[0].config` and `runs[0].counters`]

### Trade-off

- **Favorable checks:** In-app confirmations match applied bookings; the audit reports zero seat violations and zero missing applied payments; aggregate reserved seats are below the stated capacity. [E07.json, `reconciliations[2,4,5]` and `runs[0].counters.reserved_seats/seat_capacity`]
- **Unfavorable checks:** Gateway events and accepted SMS each fall short of the applied-booking count by one, the reserved-seat and k6-confirmed-seat counts differ by 23, and two notification outcomes remain unknown. [E07.json, `reconciliations[0..3]` and `runs[0].counters.email_unknown/sms_unknown`]
- **Resource cost and performance benefit:** Not provided. The audit does not support a speed or capacity improvement claim.
- **Recovery behavior:** Lease expiry is directly associated with the inability to resolve external acceptance for the two notifications. The evidence does not establish the lease mechanism as the cause of the booking or seat-count discrepancies. [E07.md, paragraph below the table]

### Decision

**NEEDS_MORE_EVIDENCE** for the claim that this run passed integrity checks or that duplicate seat sales were definitively absent. The supplied audit reports `integrityPassed=false`; it does report zero detected seat violations, but lacks the seat-level evidence needed to verify uniqueness independently. Performance is unevaluated because no performance measurements or target were provided. This decision applies only to the supplied `peak-audit` summary.

### Next Steps

1. **Reconcile the booking and seat records for this run (read-only evidence step; no new load test).**  
   Join applied bookings, gateway booking events, in-app confirmations, reserved seats, and k6-confirmed seats using redacted or hashed correlation identifiers. Include the counter definitions and common time cutoff.  
   **Question to resolve:** Do the count gaps reflect different populations or cutoff times, or are records absent?  
   **Success condition:** Each declared expected count is either reconciled to its records or has a documented, auditable exclusion; each confirmed seat is associated with no more than one active booking; the reported missing-applied-payment invariant remains zero.  
   **Stop condition:** Stop when the 876/875/875/876 booking-channel counts and the 1,417/1,394 seat counts are fully explained and seat uniqueness is checked at record level. If any gap remains unexplained, retain the failed integrity status.

2. **Resolve the two `UNKNOWN` notification records (read-only evidence step).**  
   Correlate the email and SMS outbox/lease histories with provider acceptance or rejection records using redacted or hashed identifiers. Record provider acceptance separately from any recipient-delivery receipt.  
   **Question to resolve:** Did each external provider accept or reject the item, and is there a subsequent delivery receipt?  
   **Success condition:** Both outcomes are terminally reconciled, or the system's retained unknown state is explicitly documented as an unresolved integrity condition.  
   **Stop condition:** Stop when both records have a supported status; do not count an unresolved item as accepted or delivered.

No additional performance experiment is justified by this evidence until a performance question and target are supplied.
