# Main server logon startup, including reviewed TBM integration

WBS 22/82/90: preserve current services and make their approved startup repeatable.
This is **Windows user logon startup**, not a service before login and not an
actual OS reboot test. No PC restart, logout, model replacement, frontend rebuild,
schema mutation or Tailscale permission change is performed by installation.

`scripts.start_team_store` remains backwards compatible without `tbm_integration`.
When that optional object is configured in private runtime-paths.json, it checks
the clean reviewed TBM checkout commit and existing private config/key paths,
resumes the dedicated loopback 8054 model if absent, then selects run-integrated.py
instead of the legacy gateway when 8040 is absent. Already running processes are
never killed or replaced. An existing incompatible gateway/model fails validation.
This protects the /tbm mount from disappearing after a normal main startup.

The optional object follows `scripts.tbm_startup.IntegrationConfig`: checkout_path,
checkout_commit, private_config_file, model_key_file, model_executable, complete
ordered model_files [{path, sha256}], model_alias, model_context_size,
model_threads, model_jinja, expected_education_prompt and expected_intake_prompt.
All GGUF shards must exist. Before starting a model, verify every shard checksum.
Only the local approved llama-server.exe and fixed loopback 8054 are used. There
are no download commands, shell-expanded arguments or public model listeners.
The default main model/8054 TBM model are separate. Updating the TBM checkout
requires reviewing and updating its pinned commit.

The separate optional :8443/8051 TBM instance is not started by this extension;
it keeps its existing launcher. Main /tbm uses the same existing TBM database and
8054 model. Do not claim this task starts every auxiliary experiment service.

After backup, configure the private paths and test the starter while existing
services are live. Then run from this backend:

```powershell
./scripts/install_logon_startup.ps1 -RuntimeDirectory <existing-private-runtime> -CheckOnly
./scripts/install_logon_startup.ps1 -RuntimeDirectory <existing-private-runtime>
```

The dedicated `SafeMate Main Server` task runs the existing interpreter's
pythonw.exe in the configured backend directory, with `-X utf8`, `--log` and the
runtime path. It uses the current user's interactive logon and limited privilege;
no password is stored in task arguments. Concurrent triggers are ignored. Failed
startup can retry three times, one minute apart. Existing unrelated tasks are not
overwritten. A matching task is privately backed up before updating it.
ExecutionTimeLimit is PT0S (no scheduled runtime limit), so this server startup
task does not impose a 30-minute lifetime on long-running child services.
The probes inside the launcher still have their own bounded timeouts.
Reference: [Microsoft TaskSettings.ExecutionTimeLimit](https://learn.microsoft.com/en-us/windows/win32/taskschd/tasksettings-executiontimelimit).

To verify: start this task manually once, inspect its LastTaskResult, then verify
API/gateway/model process IDs remained stable, the served backend commit and
frontend fingerprint, main HTTPS readiness and /tbm/api/status. A successful warm
run proves repeatability and task execution, not a cold restart. Actual reboot
and login should be scheduled with the user; leave that WBS condition incomplete.
Keep startup.log/private config/backups outside Git.

## Existing MySQL after a cold start

An already running DB can hide an incomplete installation configuration. If
MySQL is stopped, `runtime-paths.json` must provide `mysql_executable` and
`mysql_defaults_file`, both existing files. The operator-owned defaults file must
point to the **existing** basedir/data directory and configured MySQL port.
The launcher binds loopback and disables MySQL X; it never initializes a DB.
Missing paths now fail immediately before waiting for dependencies or launching
other services. With a live MySQL listener, the existing warm-start behavior is
unchanged. Do not initialize a replacement directory to silence this error.

On 2026-11-18 the current PC had no MySQL listener and neither path configured.
The scheduled starter timed out on DB/model readiness. The existing installed
DB was resumed without initialization, the private configuration was backed up
and pointed at that same installation, and the existing startup task recovered
API, integrated TBM gateway and model. This manual recovery after a failed start
does not prove that a subsequent unattended OS reboot will succeed. Retain that
WBS acceptance condition until it is actually observed.
