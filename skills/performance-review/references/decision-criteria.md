# Decision and stopping criteria

Use one status, scoped to the tested condition:

- **ADOPT:** the change meets the stated user/business objective, comparison is credible enough for the claim, important trade-offs and integrity conditions are acceptable, and failure/recovery behavior is understood for the scope.
- **REJECT:** the change misses the requirement, worsens a more important user outcome, or adds cost/complexity without evidence of a compensating benefit.
- **NEEDS_MORE_EVIDENCE:** results are confounded, contradictory, too sparse for the claim, or missing a decisive measurement. Name the smallest discriminating test.
- **KEEP_CURRENT:** current behavior meets stated objectives and integrity constraints, and no concrete user/business need justifies further optimization. This is scoped to the evaluated workload and environment.

Show both target and side effects: user-facing latency/throughput, errors, data correctness, resource use, operating complexity, and recovery. Do not rank internal resource metrics above user outcomes unless the resource has an explicit safety/capacity requirement.

A project-defined SLO is not an official universal threshold. Google SRE recommends setting objectives from user needs and explicitly defining indicators/windows; Nielsen's 0.1/1/10s guidance describes broad human response-time perception and is not a backend API target. Do not substitute it for an application SLO.

Stop additional optimization when all required objectives and invariants are met for the intended workload, remaining risk is documented, and there is no agreed requirement or material user benefit that justifies more cost. If the result is only a local or synthetic test, scope the stop decision accordingly.

The final architecture decision remains with the developer. See [Google SRE: SLOs](https://sre.google/sre-book/service-level-objectives/) and [SRE Workbook: Implementing SLOs](https://sre.google/workbook/implementing-slos/).
