# Inconclusive F05 harness attempt

This run is excluded from the qualified matrix. The disposable booking fixture staged successfully, but MySQL rejected trigger creation before the worker was re-enabled. The lab account does not have `SUPER` while binary logging is enabled.

Observed error from the OCI run:

```text
ERROR 1419 (HY000): You do not have the SUPER privilege and binary logging is enabled
```

The failure trigger was not installed, so no rollback result was measured. The incomplete fixture was removed by its exact fixture manifest and trigger absence was checked. The harness was updated to execute only the scoped trigger DDL inside the dedicated MySQL container as its root account; a new run directory will contain any qualified repeats.
