# TBM continuity recovery — 2026-11-20

## Verified defects and changes

- A failed status lookup on legacy worker 8040 previously skipped lookup on 8041. Each lookup now fails independently. Invalid JSON and malformed token values cannot prevent a valid 8041 token from routing to its worker. Unknown tokens still go to the configured current worker; upstream authentication remains responsible for authorization.
- The 8047/8046 supervisor previously recreated only the current TBM worker and router. A missing 8041 worker could leave readiness waiting indefinitely. Optional `legacy_tbm` configuration now allows recovery of that worker using explicitly reviewed legacy paths.
- Recovery never terminates a worker, replaces a listening port, or duplicates a child process that is still starting. It waits for the existing 8040 dependency. No request replay or authentication bypass was introduced.

## Configuration contract (not installed)

The existing supervisor configuration can optionally contain `legacy_tbm` with five nonempty string paths: `backend`, `tbm`, `team_config`, `private_config`, and `model_key_file`. These must identify the intended legacy version and its private configuration, not silently inherit paths for the current worker. The option is supported only with `tbm_port=8047` and `router_port=8046`; the legacy port is fixed at 8041. No secrets belong in the repository.

No production configuration was changed. No deployment, restart, reboot, production DB write, or production generation request was performed for this change, following the user's deployment hold.

## Verification and remaining acceptance

`pytest tests/test_team_continuity.py tests/test_continuity_legacy_recovery.py -q`: **33 passed**. Coverage includes failed/malformed legacy status, token routing, in-flight request continuity, frontend routing, authentication forwarding, disabled recovery, occupied ports, starting/exited child processes, dependency unavailability, explicit legacy arguments, and invalid recovery configuration.

These are isolated tests using mock HTTP and process boundaries. They do not prove an actual Windows reboot restores every production service. Production configuration review, controlled application and a subsequent reboot acceptance test remain pending; do not mark the WBS reboot task complete from this result alone.

### Supervisor integration regression

An additional two-cycle supervisor test verifies that legacy 8041, current 8047 and the continuity router are launched once each when absent, and are not launched again while their child processes are still starting. Status remains `preparing` until actual readiness; it does not falsely claim service availability.

The combined continuity, legacy recovery, private tracing, public demo startup and TBM startup selection passed **51 tests**, with no skips or failures. This includes the earlier 33 tests rather than adding 51 to them. JUnit evidence is kept locally at `output/continuity-recovery-regression-1120.xml`. No production process, runtime configuration or DB was used or changed.
