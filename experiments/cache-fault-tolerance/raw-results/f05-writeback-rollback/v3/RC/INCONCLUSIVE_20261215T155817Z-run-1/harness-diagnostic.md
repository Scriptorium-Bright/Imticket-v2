# Inconclusive F05 harness attempt

This run is excluded from the qualified matrix. The fixture staged successfully, but the rollback trigger was not created. The helper's `execute_sql` requires a completion marker, which the first `DROP TRIGGER IF EXISTS` statement did not emit. The runner exited before enabling the worker or injecting the fault.

Observed error from the OCI run:

```text
ValueError: Fixture database command failed: missing completion marker
```

The incomplete fixture was removed by its recorded fixture manifest after the trigger cleanup was confirmed. No rollback result was measured. The helper was corrected to emit markers after DDL and the qualified repeats use a new run directory.
