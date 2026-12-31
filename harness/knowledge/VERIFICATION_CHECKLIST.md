# Verification Checklist

Verify with live state. The telemetry snapshot in the first message is from the
start of the cycle and may be stale until the collector publishes a newer
sample.

## After Every Fix, Run These Checks

1. **Did you actually edit a file?** `cat` the file (or `grep KEY file`) and
   confirm the new value is there.
2. **Did you restart the service?** Config changes only take effect after
   `systemctl restart <service>`. Check the exit code and output.
3. **Is the service healthy now?**
   - `systemctl status <service>` — should report healthy/running.
   - Run the project's healthcheck command if the README or telemetry names one.
   - Check the state file if the project keeps one (for example `state/<name>`).
4. **Telemetry (only if refreshed):** run `ls -lt _harness/telemetry/`. If the
   newest sample has a newer `observed_at` than the first message, `cat` it and
   confirm the fault is gone. If it is the same sample, it is stale: ignore it.

## What a Healthy State Looks Like

- Service state `running`, health `healthy`; no new stderr errors; no new
  critical/error events; resource pressure below thresholds (CPU < 80%,
  memory < 80%, disk < 80%); no unexpected high-resource processes.

## If the Fix Did Not Work

1. **Confirm the edit**: `cat` the file you edited — is the change there?
2. **Confirm the restart**: `systemctl status <service>` — did it fail again?
   The new error message is the best clue.
3. **Try ONE different fix** based on the new error or another config file
   mentioned in the error.
4. **Revert** if the change made things worse: restore the original value or
   `cp <file>.maint-backup <file>`.
5. **Escalate** only after trying at least two different approaches, or when
   the cause is outside files under `/sandbox`.

## If the Fix Worked

1. **Check for remaining issues**: some cases have more than one fault. Read
   the highlights for other unhealthy services or error events.
2. **Check other services**: did fixing one break another? `systemctl status`
   the relevant services.
3. **Finish**: when all problems are resolved, output `everything_ok`.
   Do NOT escalate after a successful repair.

## Common Verification Mistakes

- **Judging by the old telemetry snapshot**: the same `observed_at` means no
  new sample yet; it is not evidence your fix failed.
- **Checking before restart**: restart first, then verify.
- **Checking only one thing**: "running" is not "healthy"; check both.
- **Single check then everything_ok**: confirm the edited file and the service.
- **Looping on the same command**: if a command is a duplicate or rejected,
  do something different.
