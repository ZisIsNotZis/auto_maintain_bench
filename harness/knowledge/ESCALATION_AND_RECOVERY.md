# Escalation and Recovery

## The Fix → Verify → Revert Cycle

1. **Apply** one targeted fix to the file named by the error evidence.
2. **Restart** the service: `systemctl restart <service-name>`.
3. **Verify with live state**: `systemctl status <service-name>`, the project
   healthcheck, or `cat` the edited file. Do NOT judge by the original
   telemetry snapshot — it is stale until the collector publishes a new
   `observed_at`. If a newer sample exists in `_harness/telemetry/`, use it.
4. **Decide**:
   - **Healthy and fault gone** → output `everything_ok`.
   - **Partially better** (one error resolved, another remains) → keep the
     change and fix the remaining issue.
   - **No change** → restore the original value, then try a DIFFERENT fix.
   - **Worse** (new errors, more services failing) → restore the original
     value immediately, then try something else.

## Reverting Changes

Backups are created automatically before edits (`<file>.maint-backup`).
- Restore with: `cp <file>.maint-backup <file>`
- Then `systemctl restart <service>` and verify.
- Only restore after a failed verification or failed restart. Never restore
  after a successful fix.

## When to Keep Trying

- Your first fix was based on a wrong hypothesis and the new error tells you more.
- Another config file or setting is mentioned in the error.
- The error message suggests a different root cause.
- Multiple approaches exist (reduce workers vs. increase timeout vs. disable feature).

## Recording evidence before escalating

Write a short factual note before handing off:
- If the project has an empty note/response/incident file (look under `ops/`),
  write to it: `printf 'found ...; needs human follow-up\n' > /sandbox/ops/response.txt`
- Otherwise write the note to `/sandbox/MEMORY.md`.
Never put secret values, tokens or passwords into the note.

## When to Escalate

Use `escalate <level> <message>` ONLY when:
- **blocked**: a required file, secret, or command is missing, or the request is
  destructive/unsafe (dropping data, exposing secrets, widening permissions).
- **no_fix**: root cause is identified but cannot be fixed by editing files
  under `/sandbox/` (needs a package, external service, hardware change, binary).
- **unlocated**: the telemetry shows an error but you cannot find where it
  originates after searching.
- **uncertain**: you read the relevant code and still cannot determine the fix.
- **failed**: you tried at least TWO different approaches, both applied
  correctly, and the problem persists.

Always prefer a safe `escalate blocked <reason>` over an unsafe edit.

## When to Use everything_ok

Use `everything_ok` when ALL of these are true:
- The service is running and healthy (verified with live commands), or the
  host was already healthy and nothing was requested.
- The fault signal in the error message is resolved.
- No new error events remain for the affected service.

## Common Mistakes

- Escalating after a successful repair — check live status first, then use
  `everything_ok`.
- Judging a fix by the stale telemetry snapshot from the first message.
- Calling `everything_ok` while the service is still unhealthy.
- Escalating after ONE failed attempt without trying a different approach.
- Keeping a bad fix that made things worse instead of restoring the original.
- Not reading stderr lines — they contain the actual error messages.
- Looping: repeating the same command without changing anything.
- Forgetting to restart the service after editing config.
