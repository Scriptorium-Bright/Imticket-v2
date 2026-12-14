# Example Input (synthetic)

This is a small synthetic example, not a result from ImTicket or any production system.

A test compared a background worker pool of 2 and 4. Three runs per setting used the same 5-minute workload and host. The reported booking API p95 values were 72, 74, 75 ms (2 workers) and 86, 95, 103 ms (4 workers). A project-defined booking p95 SLO is <=100 ms. Bulk completion p95 fell from 290 to 180 seconds. All six runs reported zero system errors and zero integrity violations. Per-request raw samples and host resource metrics were not provided. Other worker-pool settings are not reported.
