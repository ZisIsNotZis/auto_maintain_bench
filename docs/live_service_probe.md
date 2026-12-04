# Scripted live HTTP configuration probe

This is a scripted loopback HTTP service restart example, not an autonomous
maintenance benchmark run.

From the repository root, with Python 3.10+ (standard library only):

```sh
python -X utf8 scripts/probe_live_service.py
python -B -m unittest discover -s tests -p test_live_service_probe.py
```

The probe starts temporary HTTP child processes on OS-assigned loopback ports.
It expects `/health` to return **503 before the repair, 200 after backing up
and editing the configuration and starting a new process, and 200 again
on a further restart**. After both later starts, it parses the backup and checks that its
`health_mode` is `degraded`. It also checks that the child processes are alive
during the requests. Exit 0
and `passed: true` mean the scripted checks passed. Child processes and their
temporary files are cleaned up; no host service or configuration is changed.

The earlier Windows readiness-file approach sometimes timed out and also
produced a file permission error. The version here reports readiness over a
pipe after binding the socket. Prior project validation observed the expected
sequence on Windows and in a CPU-only Linux Python 3.12.16 guest. The guest
probe source matched SHA-256
`e892631e24dd327fa6faa146ac10ef4ff49aa8135758be98808ae390de025a0c`.
These are prior observations, not a fresh run of this proposed release slice.

This probe demonstrates that a simple scripted configuration repair survives
a **service process** restart; it does not validate the benchmark scorer,
Docker isolation, systemd, host reboot, or autonomous model maintenance.
This version does not offer a no-restart negative-control mode.
