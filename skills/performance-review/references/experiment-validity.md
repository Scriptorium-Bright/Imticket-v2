# Experiment validity and comparability

Before comparing results, make an evidence table for each run. Record versions and deployment image; CPU, memory, disk, network, and host limits; load-generator location and utilization; VUs/arrival rate and achieved starts/completions; data volume and distribution; warm-up/cache state; duration; external provider/gateway; connection pools and worker counts; timestamps and measurement boundaries; repetitions; dropped work; and excluded runs with the predeclared exclusion reason.

A single changed variable supports a cleaner attribution than several simultaneous changes, but repeated controlled runs and direct mechanism evidence are still needed. If environment, workload, input data, test path, or measurement endpoint differs, describe observed differences without attributing the delta to one change. Do not erase failed or interrupted runs. Keep them in a separate validity record and state why they are not comparable to the valid cohort.

Compare offered load with achieved load. For a k6 constant/arrival-rate scenario, record dropped iterations and generator resource limits. For a closed VU workload, VUs alone do not prove the offered request rate because response time can reduce iteration rate.

Record model/tool/evaluation conditions for AI-assisted comparisons as well: same model version where available, prompt, tool permissions, fresh session, input hash, Skill/script versions, execution order, and measured token/time telemetry. Mark unavailable metadata as `Not measured` rather than guessing.

Primary references: [k6 running large tests](https://grafana.com/docs/k6/latest/testing-guides/running-large-tests/), [k6 arrival-rate VU allocation](https://grafana.com/docs/k6/latest/using-k6/scenarios/concepts/arrival-rate-vu-allocation/).
