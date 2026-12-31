# Test log: Docker sandbox cookbooks

## 28 December 2026 · Offline checks

**Status:** PASS (offline)

**Description:** Checked `agentos.py`, `cancel_turn.py`, `checkpoint_cache.py`, `checkpoint_files.py`, `claude_runtime.py`, `docker_execution.py`, `native_recovery.py`, `open_checkpoint.py`, `replace_computer.py`, `resume_after_disconnect.py`, `runtime_journal.py`, `runtime_resilience.py`, `runtime_transport_load.py`, `sandbox_attachments.py`, `sandbox_claude.py`, `sandbox_claude_agentos.py`, `sandbox_postgres_checkpoints.py`, `sandbox_s3_checkpoints.py`, `session_computer.py`, `warm_reuse.py`.

**Result:** Ran the local file checkpoint example and checked fixture server routes. Replayed the other examples with simulated infrastructure, except cancel_turn.py, open_checkpoint.py, runtime_journal.py and runtime_resilience.py, which passed import checks only.

---

## Offline verification · 2026-12-24

Used the development and demo environments with temporary files, scripted runtime responses and isolated service substitutes. Imports produced no filesystem changes. Docker, database connections, AWS, model calls and native SDK processes were disabled. These results cover offline behavior only.

### checkpoint_cache.py

**Status:** PASS (offline)

**Description:** Exercised `cookbook/06_coding_agents/06_sandbox/docker/checkpoint_cache.py` with simulated compute.

**Result:** The real local cache read a temporary archive from an in-memory S3 substitute. Five opens and a second store shared one simulated download. No delete call occurred. Missing setup and failed turns were covered.

### claude_runtime.py

**Status:** PASS (offline)

**Description:** Exercised `cookbook/06_coding_agents/06_sandbox/docker/claude_runtime.py` with simulated compute.

**Result:** Scripted journal events exercised Write and Read configuration, pause, resume and the expected native session ID. Missing credentials and a failed turn stopped execution.

### docker_execution.py

**Status:** PASS (offline)

**Description:** Exercised `cookbook/06_coding_agents/06_sandbox/docker/docker_execution.py` with simulated compute.

**Result:** Recorded the write, reopen and read on one simulated container and checked that a failed write still released it.

### native_recovery.py

**Status:** PASS (offline)

**Description:** Exercised `cookbook/06_coding_agents/06_sandbox/docker/native_recovery.py` with simulated compute.

**Result:** Scripted five computer generations, two restores and one deliberate missing-native-state refusal. Verified no tools were enabled. Checked missing setup and first-turn failure.

### replace_computer.py

**Status:** PASS (offline)

**Description:** Exercised `cookbook/06_coding_agents/06_sandbox/docker/replace_computer.py` with simulated compute.

**Result:** Compiled the in-container setup and calculator sources, captured the proposed Git and doctest commands, and restored a real temporary archive after two simulated generations. A failed first command stopped before capture and released its handle.

### resume_after_disconnect.py

**Status:** PASS (offline)

**Description:** Exercised `cookbook/06_coding_agents/06_sandbox/docker/resume_after_disconnect.py` with simulated compute.

**Result:** Simulated a caller cancellation and an early completion. Both reopened the same ID and showed one occurrence in a real temporary checkpoint. The failure path also requested retirement.

### runtime_transport_load.py

**Status:** PASS (offline)

**Description:** Exercised `cookbook/06_coding_agents/06_sandbox/docker/runtime_transport_load.py` with simulated compute.

**Result:** Exercised three transport configurations through the runtime client with scripted protocol replies. Confirmed two requests per turn in the synthetic case. Checked invalid counts, incomplete turns and cleanup after partial creation. No performance measurements were made.

### sandbox_attachments.py

**Status:** PASS (offline)

**Description:** Exercised `cookbook/06_coding_agents/06_sandbox/docker/sandbox_attachments.py` with simulated compute.

**Result:** Checked the supplied attachment bytes, Read-only tool selection, a follow-up with no new media and the retirement requests. Checked missing setup and first-turn failure.

### sandbox_claude_agentos.py

**Status:** PASS (offline)

**Description:** Exercised `cookbook/06_coding_agents/06_sandbox/docker/sandbox_claude_agentos.py` with simulated compute.

**Result:** Built the loopback app with a single-host store and with shared S3 plus Redis settings. Checked credential and tool restrictions and missing setup. No server or worker started.

### sandbox_claude.py

**Status:** PASS (offline)

**Description:** Exercised `cookbook/06_coding_agents/06_sandbox/docker/sandbox_claude.py` with simulated compute.

**Result:** Checked the Read and Write configuration, Docker network, two prompts and session-scoped retirement on both success and failure. Missing credentials stopped the example before setup.

### sandbox_postgres_checkpoints.py

**Status:** PASS (offline)

**Description:** Exercised `cookbook/06_coding_agents/06_sandbox/docker/sandbox_postgres_checkpoints.py` with simulated compute.

**Result:** Compiled the checkpoint row count query against a stand-in connection. Restored a real temporary archive, inspected two fixture run IDs and checked retirement on both success and failure.

### sandbox_s3_checkpoints.py

**Status:** PASS (offline)

**Description:** Exercised `cookbook/06_coding_agents/06_sandbox/docker/sandbox_s3_checkpoints.py` with simulated compute.

**Result:** Captured the listing under a unique bucket prefix and two simulated turns separated by session retirement. The script stopped on a missing key, missing bucket and failed turn. It issued no Docker CLI removal or S3 deletion.

### session_computer.py

**Status:** PASS (offline)

**Description:** Exercised `cookbook/06_coding_agents/06_sandbox/docker/session_computer.py` with simulated compute.

**Result:** Recorded the first turn, second turn, same-ID retry and third turn after retirement. Observed three entries in the restored file and a generation change. Checked the failed turn path.

### warm_reuse.py

**Status:** PASS (offline)

**Description:** Exercised `cookbook/06_coding_agents/06_sandbox/docker/warm_reuse.py` with simulated compute.

**Result:** Compiled the counter source without executing it. Simulated a paused computer, rejected commands, resume and a fresh generation. Checked cleanup after startup failure.

---

### checkpoint_files.py · 2026-12-24

**PASS local** — Ran `python cookbook/06_coding_agents/06_sandbox/docker/checkpoint_files.py` twice in each environment. A new store instance restored a real archive after the original temporary folder closed. The ignored file, transcript and metadata survived. The placeholder credential stayed excluded.

### runtime_resilience.py · 2026-12-24

**PASS simulated** — Exercised the entry point for `python cookbook/06_coding_agents/06_sandbox/docker/runtime_resilience.py` with stand-ins for Docker, the runtime client and HTTP in both environments. Repeated a failed poll and recovery, checked the missing runtime key and vanished container paths and verified the polling deadline. No subprocess or network was allowed. Real container restart and cleanup remain untested in this pass.

### docker_execution.py

**Status:** PASS

**Description:** Real Docker: create, workspace write/read, reuse, deletion. Credential-free local infrastructure only.

**Result:** Passed on 11 October 2026 with `python:3.12-slim`, resolved digest `python@sha256:05cda9777409a9c3ffddd94a4c476b79f0769a0b4857f0c7ed9226b6800b0d6f`. Used the established `.venvs/claude-dx-validation` environment. No model calls, hosted-provider calls or clean-wheel install performed.

---

### sandbox regression tests

**Status:** PASS

**Description:** `libs/agno/tests/unit/sandbox`: 17 tests covering input validation, explicit environment, deterministic identity, lost creation response, ownership, command limits, failure cleanup and sync wrappers. `libs/agno/tests/integration/sandbox/test_docker.py`: 5 tests using real local containers, including non-root/read-only/no-mount/network configuration, file reuse, exit codes, timeout, output limits, cancellation, concurrent creation/deletion.

**Result:** 17 unit tests and 5 real-container tests passed. Initial real deletion race failed when Docker returned “removal already in progress”; fixed by bounded reconciliation, then the complete suite passed. Required formatting and validation passed. This evidence establishes sandbox primitives, not durable AgentOS session recovery or live SDK compatibility.

---

### warm_reuse.py and pause/resume regressions

**Status:** PASS

**Description:** `pause`/`resume` added to the `Sandbox` contract and `DockerSandbox`. `create` refuses a paused generation, because only the caller that paused it knows its files are whole; `resume` is the explicit way back. Unit cases cover pause then create refused and resume returning the same container, resume only from paused, stop and destroy still taking the cold path from paused, and the not-implemented default for providers without a native pause. One real Docker case writes a file, pauses, confirms exec and create are refused, resumes with the file intact, then stops from paused and confirms the generation cannot restart.

**Result:** 36 sandbox unit tests and 7 real Docker cases with `python:3.12-slim` passed. The cookbook passed: the background counter advanced from 7 to 13 across pause and resume, exec and create were refused while paused, create after stop was refused, and generation 2 started empty. `docker_execution.py` passed. `test_command_runner_retains_exit_status_and_bounds_output` failed once with an unrelated intermittent error and passed on five reruns.

---

### checkpoint_files.py and checkpoint regressions

**Status:** PASS

**Description:** Capture conversation metadata, native files and ignored/untracked workspace bytes; upload to an immutable object directory; delete source roots; restore through another store instance. 54 checkpoint tests cover checksums, corruption, missing objects, concurrent upload, partial cleanup, limits, path traversal, hardlink/device rejection, composed symlink escape/cycles, oversized PAX metadata, cancellation draining, credential exclusion through a hardlink and through a root-escaping exclusion, restored timestamps, and cleanup after a failed rename that neither follows a link out of the staged tree nor hides the cause.

**Result:** The cookbook and all 54 checkpoint tests passed on Python 3.9 through 3.14. This layer's files are format- and lint-clean, and type checking reports no new findings. Actual filesystem operations were exercised; no Docker-to-checkpoint transport, live SDK, production shared filesystem or host-loss guarantee was tested by this layer.

---

### checkpoint store protocol, compression and limit symmetry

**Status:** PASS

**Description:** `CheckpointStore` with `FileCheckpointStore` as its first implementation, managed read access through `open_archive`, and gzip-compressed archives by default. 106 checkpoint tests cover the earlier surface and, beyond it: both stored representations round-tripping, and either one read back whatever the reader's own setting is; stored bytes that do not record when a capture ran; two captures of one tree deduplicating to a single object; malformed and hostile compressed archives; expansion stopping at the limit before a whole archive is written; overlapping durable roots refused before anything is written; an absent object raising `CheckpointObjectNotFound` through every sync and async access, while permission, checksum, size and limit failures keep their own types; idempotent deletion; independent lifetimes for repeated and concurrent access, released after a consumer exception and under cancellation; a capture refused when its expanded archive would exceed the limit restore applies to it; an archive whose expanded stream exactly fits still captured and still restored; and an opened object staying readable while retention deletes it.

**Result:** The cookbook and all 106 checkpoint tests passed on Python 3.9, 3.10, 3.11, 3.12, 3.13 and 3.14, with 36 provider tests alongside them. A capture of one unchanged tree produces identical object bytes in both representations on every one of those interpreters, but those bytes differ between 3.9 and 3.12 and later, so objects deduplicate within an interpreter version rather than across a mixed fleet. This layer's files are format- and lint-clean, and type checking reports no new findings. Actual filesystem operations were exercised; no Docker-to-checkpoint transport, live SDK, production shared filesystem or host-loss guarantee was tested by this layer.

---

### runtime_journal.py and runtime protocol acceptance

**Status:** PASS

**Description:** 19 new runtime/client tests cover duplicate dispatch, one-writer locking, event replay, dead-worker uncertainty, incomplete frames, execution timeout, protocol/identity validation, sync/async clients, poll cancellation and a final-event/completion race. All 64 sandbox unit tests passed on Python 3.12 and Python 3.9. Real Docker: 11 combined provider/runtime cases plus one SDK-construction case passed; the reconnect cookbook passed. The construction check instantiates both adapters without authenticating or calling models.

**Result:** Runtime image `sha256:616c3e78f2e95c6e81eda400222ec142ebfffa2383412fcede3a97f966b42317`, Claude SDK 0.2.165, Codex SDK 0.162.1, SQLAlchemy 2.0.52. Required scripts passed in the established validation environment. The initial image build hit an HTTP Debian mirror checksum mismatch; switching the official mirror to HTTPS resolved it with verification retained. The initial SDK-construction assertion inspected a nullable configuration field instead of the engine; corrected the assertion and reran successfully. No live model calls, hosted provider calls or full AgentOS sandbox durability acceptance.

---

### warm_reuse.py and pause/resume regressions

**Status:** PASS

**Description:** `pause`/`resume` added to the provider contract and `DockerSandbox`; `create` refuses a paused generation so only its owner resumes it. Four unit cases cover pause then create refused and resume returning the same container, resume only from paused, stop and destroy still taking the cold path from paused, and the not-implemented default for providers without a native pause. One real Docker case writes a file, pauses, confirms exec and create are refused while paused, resumes with the file intact, then stops from paused and confirms the generation cannot restart. The cookbook adds a background counter to show the frozen process continuing after resume.

**Result:** 100 sandbox unit tests passed on Python 3.12; 7 real Docker provider cases and 7 real runtime cases passed with `python:3.12-slim` and the rebuilt runtime image. The cookbook passed: counter advanced from 6 to 11 across pause and resume, exec while paused refused with the provider's message, create after stop refused, generation 2 started empty. Docker daemon probe confirmed `stop` succeeds on a paused container. No model calls. The coordinator still destroys after every turn; wiring the warm path there is tracked separately.

---

### claude_runtime.py: live two-turn Claude session with a pause

**Status:** PASS

**Description:** Container from `agno-sandbox:local` on `bridge` networking with only `CLAUDE_CODE_OAUTH_TOKEN` forwarded. Turn 1 through `SandboxRuntimeClient` with `sdk="claude"`, `claude-sonnet-4-6`, `bypassPermissions`, tools Read/Write/Bash: Claude wrote `hello.py`, ran it and answered `hello`; Write and Bash tool events and the content arrived through the poll cursor. `/runtime/native` held `.claude`, `.claude.json` and `history.db` after the turn. The container was paused, resumed explicitly, and turn 2 asked without tools what the previous turn did.

**Result:** Turn 1 COMPLETED with content `hello`. Turn 2 COMPLETED with "I created `/workspace/hello.py`, which printed `hello`." and the same Claude session id `a4dd9994-...` on the local session row, so the native session resumed rather than restarting. Two live model calls. The container was destroyed at the end; no credential left the host except into that container's environment.

---

### create no longer resumes a paused generation

**Status:** PASS

**Description:** Reviewed the restore sequence in the checkpoint transfer and the coordinator's provisioning order: a container is bound to the session lease only after restore completes, so a restore that died halfway leaves an unbound paused container. A `create` that revived any paused container would hand such a container back as healthy. `create` now raises "paused; resume it or destroy it" and `resume` is the only way back to running. Reproduced the hazard on a real container before the change: paused, half-copied, then `create` returned it running with incomplete roots.

**Result:** Unit and real Docker cases updated for the explicit resume; both Claude cookbooks and the warm-reuse cookbook call `resume`. 100 sandbox unit tests and 7 real Docker provider cases passed after the change; the warm-reuse cookbook passed with the refused `create` printed. The warm Claude cookbook was re-run live and passed with the explicit resume (same native session id across turns); the cold Claude cookbook does not pause and was re-linted only.

---

### Runtime served over HTTP, long-poll, and the transport load comparison

**Status:** PASS

**Description:** The runtime gains a `serve` operation, a stdlib threaded HTTP server run as the container entrypoint with `POST /start`, `POST /poll` and `GET /health` over the same JSON and journal, plus a `wait` long-poll on both transports. `DockerSandbox(runtime_port=...)` publishes the port on the host loopback, waits for `/health` on create, and routes `rpc` over a pooled `httpx` client with no daemon call per request; without a port, `rpc` falls back to spawning the runtime over exec. `SandboxHandle` carries `runtime_url`. The client goes through `rpc` and long-polls by default (10 s, cap 30 s). Two fixes found while measuring: the stdlib server's reverse DNS lookup on bind stalled five seconds per server (skipped), and headers and body written as two segments hit the delayed-ACK stall (TCP_NODELAY set).

**Result:** 110 sandbox unit tests passed in 3 s, including an in-process runtime server (health, idempotent start, conflict, long-poll returning on journal growth, malformed and oversized requests), stdin long-poll, the Docker HTTP path over a mock transport (publish args, serve entrypoint, label, readiness, failures leaving compute alone, zero daemon calls per request, exec fallback) and configuration validation. Runtime integration cases run over both transports: 15 passed, 1 skipped (exec-only skip of the long-poll case). Docker provider cases: 7 passed. `runtime_journal.py`, `warm_reuse.py` and the live `claude_runtime.py` over HTTP passed. `runtime_transport_load.py` with 8 concurrent 3 s fixture turns on Docker Desktop for Mac:

| transport | requests/turn | daemon calls/turn | idle poll p50 |
|---|---|---|---|
| exec, poll loop (previous behaviour) | 9.0 | 18.0 | 151 ms |
| exec, long-poll | 2.0 | 4.0 | 138 ms |
| http, long-poll | 2.0 | 0.0 | 1.7 ms |

No model calls in the load run. Requests and daemon calls per turn are what scale with concurrent users; at 1,000 concurrent turns the poll loop would put thousands of exec spawns per second through one dockerd, while HTTP keeps the daemon off the hot path entirely.

---

### Runtime server token and advertised host

**Status:** PASS

**Description:** The HTTP transport assumed the daemon and the replica share a machine: the port was published and advertised on `127.0.0.1`, so a replica on another host sharing a remote daemon would never reach it and `create` would fail waiting for health. `DockerSandbox` gains `runtime_host` (published on and advertised as that address, part of the config digest) and every container a per-container bearer token: generated at create, passed through the private env file, read back from the container environment onto `SandboxHandle.runtime_token` (kept out of repr), sent on every request including the readiness check, and required by the server for every path. A user env entry with the token name is refused.

**Result:** Unit cases cover token generation and read-back, requests carrying the header and a stale token refused, the server returning 401 without or with a wrong token and 200 with the right one, `runtime_host` publishing and advertising the daemon host's address, validation of bad hosts, and the three configurations yielding distinct digests. Integration: an anonymous request to a live container's server is refused with 401 and the owner's request answers 200; all runtime cases pass over both transports. No change to the load numbers.

---


### Token scope, server supervisor, and the no-stop exec fallback

**Status:** PASS

**Description:** Three updates from the review of #11034. The control token used to sit in the container environment, where every worker and therefore every tool the agent runs inherited it; the server now reads it once and removes it from its own environment, and workers are spawned without it. The HTTP server used to be the container's main process, so a server crash would have stopped the container mid-turn; the main process is now `python -m agno.sandbox.runtime supervise`, which runs the server as a child, restarts it with backoff, and stops on `SIGTERM` while workers run detached. The exec fallback for `rpc` used to go through plain `aexec`, which stops the container on a timed-out or lost reply; it now runs the fixed runtime argv through the shared executor with stopping disabled, so a lost control reply leaves compute alone on both transports, while arbitrary `exec` keeps the stop rule. README documents the token's real scope (same-UID caveat, separate UID as follow-up), the supervisor, the fallback rule, and that `runtime_port`/`runtime_host` are in the config digest, so flipping a default is a migration.

**Result:** Unit: the worker is spawned with an env lacking the token and keeping everything else; `_take_token` returns the token, removes it, and warns when absent; the supervisor restarts a crashed child once with a 0.4 s backoff and terminates the running child on `SIGTERM`; the Docker entrypoint is `supervise`; the fallback passes `stop_on_failure=False`; a timeout or `SandboxError` on an exec-path `rpc` never calls `stop`, while the same failure on `exec` does. 118 sandbox unit tests pass. Integration against the rebuilt `agno-sandbox:local`: the fixture writes the `AGNO_SANDBOX*` names it sees into the workspace and the token is absent on both transports; killing the server process mid-turn with `SIGKILL` leaves the turn running, the supervisor brings the server back, and the turn finishes exactly once (HTTP transport; skipped on exec). 19 passed, 3 skipped.

---

### runtime_resilience.py

**Status:** PASS

**Description:** Live demonstration of the three boundaries above on `agno-sandbox:local`, printing each event with its cursor and elapsed time. A fixture turn reports the `AGNO_SANDBOX*` variables it can see; a turn streaming eight events over four seconds (the fixture now takes a `steps` option) has the runtime server killed with `SIGKILL` after its second event; a control request on the exec transport is forced to time out. Failure messages that used to end in an empty string now name the cause (`Server disconnected`, `ConnectError`, `timed out`).

**Result:** The turn saw `AGNO_SANDBOX_TEST_RUNTIME` only, no token. After the kill, four polls failed over about 0.4 s while the supervisor restarted the server, then events 3 through 8 arrived from cursor 270 onward; all eight arrived exactly once and the effects file lists each run once. The timed-out control request raised `SandboxError`, the container stayed `running`, and the same turn then streamed its event and finished.

---

### Isolated network per namespace

**Status:** PASS

**Description:** `network="isolated"` makes the provider create and own one bridge per namespace, `agno-<namespace>`, with `com.docker.network.bridge.enable_icc=false`, labelled with the namespace. Containers join it; `destroy` leaves it; `remove_network` deletes it; a same-named network without the label is refused; a creation race resolves on the name. The harness cookbooks and the HTTP-transport live fixture moved from Docker's default `bridge` to it. README documents the host-services and address-pool caveats.

**Result:** Unit: network created once per namespace and joined by the container, kept on destroy, creation race treated as success, foreign network refused for create and remove, remove touches only the namespace bridge, `isolated` and `bridge` yield distinct digests, unsafe namespaces hash the network name. 122 sandbox unit tests pass. Integration on `agno-sandbox:local`: all runtime cases pass over HTTP on the isolated network; two sandboxes in one namespace cannot open each other's runtime port on `isolated` while the same connection succeeds on `bridge`, and the host still reaches both through loopback. 21 passed, 3 skipped. `runtime_resilience.py` runs end to end on the isolated network and removes it.

---

### Token exposure inside the container, re-measured

**Status:** PASS

**Description:** Review of #11040 pointed out that popping the token in the server and withholding it from workers still left it readable: `docker exec` inherits the container environment, the supervisor and PID 1 keep it, and `/proc/<pid>/environ` shows a process's exec-time environment regardless of later `os.environ` changes. Measured live before the change: present in a host-run shell, in PID 1, in the supervisor, and in the serving process's environ. Changes: the supervisor pops the token and hands it to the server on stdin with `--token-stdin`, spawning it with an environment that lacks the variable; every `docker exec` from the host passes `--env AGNO_SANDBOX_RUNTIME_TOKEN=` so host-run commands see it blank. README now states exactly where the token remains: PID 1 and the supervisor's exec-time environment, same-UID readable, closed only by a separate UID for the server.

**Result:** Measured after the change, per process in a served container: PID 1 token, supervisor token, server clean, host-run shell sees the variable empty. Unit: the server reads the token from stdin; the supervisor spawns the server with the token on stdin and not in its env and drops its own copy; `exec` blanks the variable only when a server is configured. Integration on the rebuilt image: a host-run shell sees the variable absent, the serving process's environ is clean, and the token still authorises a turn. 125 unit, 22 integration passed, 4 skipped.

---

### Isolated network reworked: one per host, pinned subnet

**Status:** PASS

**Description:** Review of the per-namespace network pointed out that unpinned bridges draw from Docker's default address pools, which run out at a few dozen networks per host, and that with inter-container traffic off a shared network isolates just as well. The provider now creates one network per host, `agno-sandbox`, labelled as Agno-managed, with `--subnet` pinned to `DockerSandbox(subnet=...)`, default `172.30.0.0/22`. A subnet overlap from the daemon, a subnet different from the existing network's, and a same-named network without the label each raise a `SandboxError` naming the fix. `remove_network` returns whether it removed the network and leaves it when sandboxes are attached. A container create that fails because the network was removed behind the provider recreates it and retries once. Cookbooks no longer remove the network, since it is host infrastructure shared with anything else running sandboxes.

**Result:** Unit: one network created and shared by two namespaces with the subnet, ICC option and label on the create call and no namespace label; creation race resolved on the name; foreign network refused for create and remove; subnet mismatch and overlap raise clear errors; a network removed behind the provider is recreated with one retry; removal returns False when in use or absent and True when removed; subnet validation rejects non-CIDR, host bits set, IPv6 and smaller than /30. 127 sandbox unit tests pass. Live on this host, which already has twelve default-pool networks: a subnet inside docker0's range is refused with the overlap message; two namespaces attach to the one `agno-sandbox` network at `172.30.0.0/22` with ICC off; removal while in use returns False; a provider configured for `10.77.0.0/22` is refused with the mismatch message; removal when empty returns True and leaves nothing. Integration: 22 passed, 4 skipped, with sandbox addresses asserted to come from the pinned subnet and the sandbox-to-sandbox block still holding.

---

### runtime_journal.py and runtime protocol acceptance

**Status:** PASS

**Description:** 19 new runtime/client tests cover duplicate dispatch, one-writer locking, event replay, dead-worker uncertainty, incomplete frames, execution timeout, protocol/identity validation, sync/async clients, poll cancellation and a final-event/completion race. All 64 sandbox unit tests passed on Python 3.12 and Python 3.9. Real Docker: 11 combined provider/runtime cases plus one SDK-construction case passed; the reconnect cookbook passed. The construction check instantiates both adapters without authenticating or calling models.

**Result:** Runtime image `sha256:616c3e78f2e95c6e81eda400222ec142ebfffa2383412fcede3a97f966b42317`, Claude SDK 0.2.165, Codex SDK 0.162.1, SQLAlchemy 2.0.52. Required scripts passed in the established validation environment. The initial image build hit an HTTP Debian mirror checksum mismatch; switching the official mirror to HTTPS resolved it with verification retained. The initial SDK-construction assertion inspected a nullable configuration field instead of the engine; corrected the assertion and reran successfully. No live model calls, hosted provider calls or full AgentOS sandbox durability acceptance.

---

### replace_computer.py and checkpoint transfer

**Status:** PASS

**Description:** The cookbook clones a local Git fixture, edits code, runs tests, captures ignored/untracked files and native-state fixtures, destroys compute, restores generation 2, reruns tests, and retrieves an artifact after all compute is gone. 71 sandbox unit tests passed on Python 3.12 and 3.9. The combined 16 real Docker tests cover provider/runtime behavior plus replacement recovery, failure cleanup, stopping a partial restore and a 40 MiB archive beyond the command-output limit.

**Result:** Both required scripts and the cookbook passed. Two real probes established that ordinary container tmpfs produces an empty successful daemon copy, while Docker-managed bounded tmpfs volumes preserve data. The provider now uses the latter and the transport rejects the former. A first restore failed against the read-only container root; restore now targets the writable volumes directly. A synthetic tar fixture initially gave directories non-traversable permissions; corrected the fixture. No live SDK conversation, paid provider, host-loss shared-storage deployment or atomic AgentOS terminal commit was certified.

---

### runtime control transport recovery

**Status:** PASS

**Description:** Runtime start/poll now use a restricted provider RPC operation. A lost control response leaves the session computer available to its current coordinator; arbitrary shell commands retain stop-on-failure behavior. A real-container regression discards a poll response, reconnects through another client and verifies exactly one fixture effect.

**Result:** 74 sandbox unit tests passed on Python 3.12 and 3.9; all 17 real Docker provider/runtime/transfer cases passed. Required scripts passed. This fixes an integration risk where a stale polling request could stop compute during another coordinator's checkpoint. No live model or hosted-provider calls.

---

### warm_reuse.py and pause/resume regressions

**Status:** PASS

**Description:** `pause`/`resume` added to the provider contract and `DockerSandbox`; `create` refuses a paused generation so only its owner resumes it. Four unit cases cover pause then create refused and resume returning the same container, resume only from paused, stop and destroy still taking the cold path from paused, and the not-implemented default for providers without a native pause. One real Docker case writes a file, pauses, confirms exec and create are refused while paused, resumes with the file intact, then stops from paused and confirms the generation cannot restart. The cookbook adds a background counter to show the frozen process continuing after resume.

**Result:** 100 sandbox unit tests passed on Python 3.12; 7 real Docker provider cases and 7 real runtime cases passed with `python:3.12-slim` and the rebuilt runtime image. The cookbook passed: counter advanced from 6 to 11 across pause and resume, exec while paused refused with the provider's message, create after stop refused, generation 2 started empty. Docker daemon probe confirmed `stop` succeeds on a paused container. No model calls. The coordinator still destroys after every turn; wiring the warm path there is tracked separately.

---

### claude_runtime.py: live two-turn Claude session with a pause

**Status:** PASS

**Description:** Container from `agno-sandbox:local` on `bridge` networking with only `CLAUDE_CODE_OAUTH_TOKEN` forwarded. Turn 1 through `SandboxRuntimeClient` with `sdk="claude"`, `claude-sonnet-4-6`, `bypassPermissions`, tools Read/Write/Bash: Claude wrote `hello.py`, ran it and answered `hello`; Write and Bash tool events and the content arrived through the poll cursor. `/runtime/native` held `.claude`, `.claude.json` and `history.db` after the turn. The container was paused, resumed explicitly, and turn 2 asked without tools what the previous turn did.

**Result:** Turn 1 COMPLETED with content `hello`. Turn 2 COMPLETED with "I created `/workspace/hello.py`, which printed `hello`." and the same Claude session id `a4dd9994-...` on the local session row, so the native session resumed rather than restarting. Two live model calls. The container was destroyed at the end; no credential left the host except into that container's environment.

---

### create no longer resumes a paused generation

**Status:** PASS

**Description:** Reviewed the restore sequence in the checkpoint transfer and the coordinator's provisioning order: a container is bound to the session lease only after restore completes, so a restore that died halfway leaves an unbound paused container. A `create` that revived any paused container would hand such a container back as healthy. `create` now raises "paused; resume it or destroy it" and `resume` is the only way back to running. Reproduced the hazard on a real container before the change: paused, half-copied, then `create` returned it running with incomplete roots.

**Result:** Unit and real Docker cases updated for the explicit resume; both Claude cookbooks and the warm-reuse cookbook call `resume`. 100 sandbox unit tests and 7 real Docker provider cases passed after the change; the warm-reuse cookbook passed with the refused `create` printed. The warm Claude cookbook was re-run live and passed with the explicit resume (same native session id across turns); the cold Claude cookbook does not pause and was re-linted only.

---


### Strict native recovery and local persistence

**Status:** PASS

**Description:** Missing Claude/Codex native state fails without starting another conversation; new sessions still start normally. Failed local writes cannot emit terminal success. Runtime readback checks include a real SQLite round trip, with empty-event normalization handled by the RunOutput serializer.

**Result:** 575 combined external-agent/sandbox unit cases passed on Python 3.12; 8 real Docker runtime cases passed with the rebuilt image, including installed SDK construction with both strict flags. No authenticated model calls. The combined suite emitted an aiosqlite background-thread teardown warning from an existing async test environment; the focused runtime tests passed without it. Required scripts passed.

---

### native_recovery.py and the expectation check

**Status:** PASS

**Description:** The strict native recovery change ported onto the base branch, plus the missing guard: `native_session_id` on `start`, checked by the runtime against the local database before the model runs and reported as `execution_error` with reason `native_state_missing`. Without it a lost local database was indistinguishable from a new session and produced a completed turn on a fresh conversation, measured live earlier with both SDKs.

**Result:** Unit: agent and sandbox suites 795 passed, including the expectation matrix (match runs, null runs, missing or different native id refused without a model call), the worker's reason field, and request validation. Live on the branch image with real Claude: continuity with the expectation set; a wrong expectation refused in 0.4 s; the database deleted then refused in 0.4 s with the committed id; a fresh turn without an expectation allowed; a read-only database refused before the model. Real Codex: thread files deleted with the database kept ends the run with status ERROR and the stored thread id intact; the database deleted with the committed id is refused with `native_state_missing`. `native_recovery.py` walks five generations of one session: checkpoint and destroy, a restore that lands and recalls the word, a skipped restore answering NONE as COMPLETED without an expectation, the same skipped restore refused with `native_state_missing` when the committed id is passed, and the retry that restores the same checkpoint into a fresh generation and recalls the word again. 21 s end to end with real Claude.

---

### Review fixes: restore race and one fewer call per command

**Status:** PASS

**Description:** Two findings from reviewing the whole PR. A restore set its importing flag after releasing the lifecycle lock. A repeated create arriving in that gap took the restoring marker for an interrupted restore and marked the computer failed. The restore then completed, but every later turn was refused. The flag is now set under the same lock. Separately, `aexec` looked the computer up with `describe` before staging its input. Staging already names the handle's incarnation and the server refuses a mismatch, so that lookup cost one invocation per command for nothing. It is gone.

**Result:** 307 sandbox unit tests pass. A new test runs a repeated claim at the moment the import releases the lock, and fails when the flag is set after the lock again. Twenty-one mutations that invert the provider's and server's safety checks all fail at least one test. On staging the hardening checks passed, and `agentcore_session.py --replace` recalled the codeword with Codex and Claude and passed with the fixture harness.

---

### session_computer.py

**Status:** PASS

**Description:** Three runs on one session through the public coordinator API, real Docker and local Postgres 18, fixture runtime. After each turn the example reads back, with public calls only, the run row (`db.get_run`), the session (`db.get_session`) and the checkpoint opened from the checkpoint store.

**Result:** Passed. Turn 1 ran on generation N with a checkpoint whose workspace held turn 1; turn 2 ran on generation N+1, restored it, passed the native conversation check, and its checkpoint held turns 1 and 2. Retrying turn 2 returned the stored result, and the session still pointed at the same checkpoint. Store and coordinator integration suites: 96 passed, 2 skipped (cancellation tests that apply to PostgresDb only). These runs used a local-only workaround for Docker 27.4, where restoring with `docker cp --archive` fails with `getent unable to find entry "1000:1000"` (as does `feat/sandbox`'s own `test_transfer.py`): a passwd entry for uid 1000 in the image and a numeric `--user`. It is not part of the change.
---

### resume_after_disconnect.py

**Status:** PASS

**Description:** A ten-second fixture turn whose caller task is cancelled after five seconds, then a second coordinator asks for the same run id and input. The example opens the committed checkpoint and counts the run id in the workspace, which the fixture appends once per execution.

**Result:** Passed: the second coordinator returned COMPLETED after 11.0s, and the committed workspace recorded the turn once, so its work ran once across both coordinators. An earlier version with a six-second turn and a three-second disconnect judged reattachment by elapsed time; that was unreliable, because a disconnect during container setup lets the second coordinator start the turn itself. Same Docker workaround as above.
---

### cancel_turn.py

**Status:** PASS

**Description:** Turn 1 completes; turn 2 (six seconds) is cancelled after three seconds with `acancel_run`; turn 3 runs on the same session. Same environment and Docker workaround as above.

**Result:** Passed: turn 2 ended CANCELLED and turn 3 completed from turn 1's checkpoint, passing the native conversation check against turn 1's id. The coordinator does not register runs with the cancellation manager, so the cancel logs "not yet registered, storing cancellation intent"; the stored intent is honored.

---

Coordinator review follow-up: native transcript-mirror warnings and lost pre-checkpoint compute cannot publish success or trigger model execution retries. Tool audit history is retained on failure. Runtime output cannot replace the original submitted input or trusted service metadata. Added 2 real mirror-warning cases and 2 metadata/input boundary cases; final store suite: 32 passed. Focused finalization/mirror cases: 4 passed. Required scripts passed again.

### agentos.py and durable API integration

**Status:** PASS

**Description:** `ClaudeAgent`/`CodexAgent(sandbox=DockerSandbox(...))` served by AgentOS with a durable Postgres queue and Redis, using the credential-free `FixtureAgent`. The agent builds its coordinator from the AgentOS `db`; no store, coordinator or setup call appears in the cookbook. Ran the cookbook server and sent a foreground turn (COMPLETED, checkpoint recorded) then a streamed second turn on the same session (RunContent, RunCompleted after restoring the first turn's checkpoint).

**Result:** `test_agentos.py` 12 passed (foreground, background, streaming, idempotency, same-session admission, retained replay, finalization-only retry, active and between-attempt cancellation, retry exhaustion, SDK background, missing queue, detached SDK cancel). `test_coordinator.py` 32 passed and `test_postgres.py` 55 passed, 1 skipped, both adapters. Docker 27.4 needed the same local-only workaround as the coordinator PR (passwd entry for uid 1000 in the image, numeric `--user`), not committed. No model calls.

---

### sandbox_claude.py

**Status:** PASS

**Description:** The smallest sandboxed agent: a ClaudeAgent with PostgresDb and sandbox=DockerSandbox(image), two turns on a new session, no AgentOS. Real Docker, local Postgres, claude-sonnet-4-6 authenticated with CLAUDE_CODE_OAUTH_TOKEN forwarded from the process environment.

**Result:** Passed. Turn 1 wrote and ran hello.py and replied "hello"; turn 2, on a fresh container restored from turn 1's checkpoint, named the file. Both runs COMPLETED. print_response on the same agent also renders both turns and their status line.

---

### sandbox_claude_agentos.py

**Status:** PASS

**Description:** The same agent served through AgentOS with a durable queue (Postgres and Redis) and an explicit checkpoint store, driven over HTTP: a background submission polled to completion, then a streamed second turn on the same session.

**Result:** Passed. The background turn COMPLETED with a checkpoint on the run row; the streamed turn returned four events ending in RunCompleted with the file name from turn 1; no containers were left running and the server log had no errors.

Re-run on 20 October 2026 with the store chosen by `AGNO_SANDBOX_CHECKPOINT_BUCKET` (unset, so the single-replica local directory), on a fresh database and a dedicated Redis. AgentOS started, and a background turn COMPLETED with a checkpoint on the run row. Then the session's warm container and its checkpoint object were removed, and a second turn ended ERROR with the missing-checkpoint message, `retryable` false, its ticket failed after one attempt, and no container left for the session. The S3 branch was not run.

---

### Warm turns: session_computer.py, cancel_turn.py, resume_after_disconnect.py

**Status:** PASS

**Description:** The coordinator now keeps a turn's computer warm after the checkpoint is captured (paused on Docker) and the next turn resumes it instead of restoring; computers that are gone, expired, cancelled or failed are replaced on a fresh generation from the checkpoint. The three coordinator cookbooks ran against real Docker and local Postgres with the fixture runtime, and each now retires its warm computer at the end.

**Result:** Passed. session_computer.py: turn 2 ran on turn 1's generation with nothing restored, its checkpoint held both turns, the retry returned the stored result, and the retire call removed the paused container. cancel_turn.py and resume_after_disconnect.py behaved as before; the cancelled turn retired its computer and turn 3 restored from turn 1's checkpoint. No containers were left behind. Coordinator integration suite: 71 passed, 1 skipped, including the new warm-path tests (resume, lost computer, expired window, cancel, retire, sweep). AgentOS, store and transfer suites: 123 passed, 14 skipped; sandbox unit suite: 357 passed.

---

### warm_turns.py

**Status:** PASS

**Description:** Four fixture turns of one session through the coordinator, on Docker and on AgentCore (the agno_sandbox_proto runtime in the staging account), counting provider creates and transfer restores per turn and reading the run's metadata.sandbox.resumed flag. The warm window is shortened before turn 3 and turn 4 runs after it ends.

**Result:** Passed on both providers. Docker: turn 1 cold 1.3s, turn 2 warm 1.2s, turn 3 warm 1.0s, turn 4 cold 1.7s with a restore and a new generation. AgentCore: turn 1 cold 8.2s, turn 2 warm 3.3s on the same microVM, turn 3 warm 3.4s, turn 4 cold 6.5s on a new microVM restored from turn 3's checkpoint. On both, turn 4's checkpoint held all four turns, and the retire call removed the computer turn 4 left warm. A direct coordinator call with the default 900s turn budget against a 900s AgentCore lifetime stays cold by design, since the lifetime guard refuses a resume that cannot fit the turn; the cookbook uses a 300s budget against an 1800s lifetime.

### sandbox_attachments.py

**Status:** PASS

**Description:** A sandboxed ClaudeAgent given a 32x32 red PNG and a text file through `run(images=..., files=...)`, then a second turn with no attachments that asks about the file from turn 1. Real Docker with a runtime image built from this branch (including the checkpoint restore fix from #11094), a throwaway Postgres, claude-sonnet-4-6 with ANTHROPIC_API_KEY. Run from a scratch copy that only adds `subnet="10.213.0.0/22"`, because another local Docker network already uses the default 172.30.0.0/22.

**Result:** Passed on 16 October 2026. Turn 1 COMPLETED: "The image is red and the release date is 2026-11-02". Turn 2 COMPLETED on a new computer restored from turn 1's checkpoint and answered "platform team". The checkpoint taken after turn 2 still holds `.agno/uploads/<turn 1 run id>/image-1.png` (96 bytes) and `release-notes.txt` (46 bytes). Before #11094, turn 2 failed on this machine with `getent unable to find entry "1000:1000"` during restore. An earlier run with a 1x1 red pixel was answered "orange", so the example uses a 32x32 image. `sandbox_claude.py` was rerun against the same image and also passed both turns ("hello", then "hello.py").

---

### Acceptance review fixes: build_image.py, the subnet override and the outdated bindings table

**Status:** PASS

**Description:** The fixes for the branch acceptance review of commit `2dfb230919`, on the same host: the default buildx builder is a `docker-container` driver and an unrelated Docker network uses 172.30.0.0/16, so the two host conditions the review hit are both present. `build_image.py --tag agno-sandbox:review-fix` with `--load`; `runtime_resilience.py` with `AGNO_SANDBOX_SUBNET=10.213.0.0/22`; `test_runtime.py` with `AGNO_TEST_SANDBOX_SUBNET=10.213.0.0/22`; the new `test_postgres.py` and `test_agentos.py` cases that create the earlier build's bindings table shape (no `run_id` foreign key) and submit on a session another owner holds; and the walkthrough moved out of `durable_completion.py`.

**Result:** `build_image.py` now ends with `Built agno-sandbox:review-fix (sha256:03733ba9...)` and the tag is in the image store, where the previous script exited 0 with no image. `runtime_resilience.py` passed all three sections on the overridden subnet. `test_runtime.py` passed 23 and skipped 5 with the override, matching the review's scratch-copy run, where the unmodified file failed every http and isolated case. AgentOS startup on the old table shape fails in the lifespan with `Sandbox table ai.<bindings> does not reference run table ai.<runs>; drop or rename that table, or pass PostgresDb(sandbox_table=...) to create a new one`; a submission on it returns 500 with the same message before any ticket exists, and a ticket enqueued past that check settles as `failed` within the 3 second lock grace instead of staying `running`. A submission with a `user_id` on a session created without one, and the two reverse cases, return 404 `Session not found` and leave no ticket and no container. `tests/unit/sandbox`: 378 passed. The full `tests/integration/sandbox` suite with the subnet override and every service variable set: 245 passed, 18 skipped (the hard-coded AsyncPostgresDb and transport skips) in 5m02s, no containers, volumes or tables left behind; the review's run of the unmodified branch had 1 failure and 13 errors, all the subnet cases.

---

### sandbox_s3_checkpoints.py (2026-10-17)

**Status:** PASS (claude-sonnet-4-6, `agno-sandbox:local`, moto server as the S3 endpoint on 127.0.0.1:9000)

**Description:** A sandboxed Claude agent with `DockerSandbox(checkpoints=S3CheckpointStore("agno-checkpoints", prefix="sandbox/checkpoints"))`, boto3 pointed at the local server through `AWS_ENDPOINT_URL_S3`. Turn 1 writes and runs `hello.py`; the cookbook lists the bucket, removes the session's container by its `io.agno.sandbox.session` label to simulate losing the host, then runs turn 2 on the same session.

**Result:** Turn 1 completed and its checkpoint appeared as one object under `sandbox/checkpoints/<sha256>.tar.gz` (75 KB). After the container was removed, turn 2 completed on a new container restored from that object, answered `hello.py`, and reported `metadata.sandbox.resumed = False`, the cold path. MinIO could not be pulled on this host (Docker Hub refused `minio/minio`, quay.io answered 401), so moto's server mode stood in as the S3-compatible endpoint; the store speaks plain S3 to either.

---

### S3CheckpointStore under the existing suites (2026-10-17)

**Status:** PASS

**Description:** `libs/agno/tests/unit/sandbox/test_s3_store.py` (moto in-process): contract round trip, a second store instance restoring what the first captured, no upload when the object exists, verify on a truncated object and on one overwritten without its digest, a forged digest caught when the bytes are read, missing-object errors through every sync and async access, delete idempotent, multipart upload with a crash after part 2 leaving no readable object and no lingering parts, the object limit applied before any upload, and constructor validation. Then the Docker transfer, coordinator and AgentOS integration suites with `AGNO_TEST_S3_BUCKET=agno-checkpoints AGNO_TEST_S3_ENDPOINT=http://127.0.0.1:9000` so every store in them is an `S3CheckpointStore`, including the warm-computer, replacement-computer and checkpoint-outage paths.

**Result:** 9 unit tests passed. `test_transfer.py` 4 passed; `test_coordinator.py` 80 passed, 26 skipped (the AsyncPostgresDb and transport skips the log already records); `test_agentos.py` 24 passed after its checkpoint-outage test was changed to restore into `tmp_path` instead of the file store's root, the one place a suite had reached into the file store; that test still passes on the file store. The whole `tests/unit/sandbox` suite: 447 passed.

---

### checkpoint_cache.py (2026-10-19)

**Status:** PASS (fixture runtime, `agno-sandbox:local`, moto server as the S3 endpoint through `AWS_ENDPOINT_URL_S3`)

**Description:** `S3CheckpointStore(cache_dir=..., cache_bytes=256 MiB)` on a sandboxed `FixtureAgent`. One turn checkpoints to the bucket; the checkpoint is then opened and restored five times, a second store instance on the same cache directory opens it once more, and the object is deleted from the bucket before a final open. A boto3 event hook on `request-created.s3.GetObject` counts the downloads.

**Result:** The first open downloaded the object (25 ms); the next four and the other store's open came from the cache (7 to 16 ms) with the download count staying at one. The cache directory held the object under its digest. After `delete`, the next open raised `CheckpointObjectNotFound` despite the cached copy, since the bucket is consulted first. Unit tests for the cache (`test_s3_store.py`): downloaded once, served to async opens, a corrupt entry fetched again, a deleted object not hidden, eviction within the budget while an open lease keeps reading, and the uncached copy landing in `scratch=` read-only. 15 tests pass.

---

### S3CheckpointStore cancelled async opens (2026-10-20)

**Status:** PASS

**Description:** `libs/agno/tests/unit/sandbox/test_s3_store.py` (moto in-process) cancels `aopen_archive` after its worker thread has finished the download, before the caller holds the copy. Uncached, the downloaded copy in `scratch=` must be removed. Cached, the `.open-*` lease must be released and the cached object kept. A third test records which thread runs the cached object's digest check on an async open.

**Result:** Against the unchanged store, the uncached test failed with a `.checkpoint-*.tar` left in scratch, and the digest-check test failed because opening the lease hashed the whole cached object on the event loop, a second time after the thread's check. The cached-lease test failed once the lease was entered in the thread without being released. All 19 store tests and the 561 `tests/unit/sandbox` tests pass with the fix.

---

### sandbox_postgres_checkpoints.py (2026-10-20)

**Status:** PASS (fixture runtime, `agno-sandbox:pgstore` built from this branch, a fresh `agno_pgstore` database on the local pgvector container)

**Description:** `PostgresCheckpointStore(db)` on the agent's own `PostgresDb`, passed as `checkpoints=` to a `DockerSandbox` running `FixtureAgent`. Turn 1 checkpoints to Postgres, the computer kept warm for the next turn is destroyed, and turn 2 on the same session runs on a new computer. Turn 2's checkpoint is opened through `agent.open_run_checkpoint` and restored to a directory.

**Result:** Turn 1 stored a 633-byte checkpoint as one header row and one chunk row. Turn 2 reported `resumed: False`, passed the fixture's native-session check (which fails the turn when native state did not come back), and its checkpoint's `fixture-effects.txt` listed both turns' run ids in order. The shared `ai` database could not be used: its `agno_sessions_sandbox_bindings` table is from an older build and the coordinator refuses it, as designed.

---

### PostgresCheckpointStore and the existing suites under it (2026-10-20)

**Status:** PASS

**Description:** `libs/agno/tests/integration/sandbox/test_postgres_checkpoints.py` against real Postgres through both `PostgresDb` and `AsyncPostgresDb` (27 cases): contract round trip across several chunks, a second store instance restoring what the first stored, no chunk writes when the object exists, four concurrent puts of the same bytes storing one object, a source that changes mid-put rolling back the header with every chunk, a tampered chunk caught on open while verify answers from the header, a truncated object and a wrong header size, missing objects through every access, delete idempotent and cascading, a reader keeping its read-only copy after the object is deleted, the object limit applied before touching the database, `STORAGE EXTERNAL` on the chunk column, sync methods refused on `AsyncPostgresDb`, constructor validation, a read issuing one query per chunk (asyncpg prefetches 50 rows from a streamed cursor, so streaming does not bound memory), and a cancelled `aopen_archive` leaving no copy behind. Each of four guards (readback digest check, source-change check, `ON CONFLICT DO NOTHING` on the header, the storage DDL) was removed in turn and its tests failed. Then the Docker transfer, coordinator, AgentOS and checkpoint-access suites with `AGNO_TEST_CHECKPOINT_DB_URL` set, so every `checkpoint_store` fixture is a `PostgresCheckpointStore`, with Redis for the AgentOS durable-queue cases.

**Result:** 27 store cases passed; the per-chunk read and the sync-store cancellation cases failed before their fix. `test_transfer.py` 4 passed; `test_coordinator.py` 84 passed, 10 skipped; `test_agentos.py` 39 passed, 1 skipped; `test_checkpoint_access.py` 8 passed, 2 skipped (that suite builds its own `FileCheckpointStore`, so it does not exercise this store). The skips are `AGNO_TEST_LIVE_REPOSITORY` cases and the sync `stream()` cases that do not apply to `AsyncPostgresDb`.

---

### agentos.py without Redis, and two replicas without Redis (2026-10-21)

**Status:** PASS

**Description:** `agentos.py` with `SANDBOX_HARNESS=fixture` and `SANDBOX_REDIS_URL` unset, on a fresh database: a background turn polled to completion, then a streamed second turn on the same session. Then two AgentOS replicas sharing Postgres, a moto S3 checkpoint bucket and one Docker daemon, with no Redis, driven over HTTP: a cancel sent to the replica not running the turn (max_attempts 1 and 2), the running replica SIGKILLed and its container removed (max_attempts 2), a streamed run submitted to one replica and executed on the other with `/resume` on both, and a restart after warm windows expired. `sandbox_claude_agentos.py` was not run (it needs model credentials); its Redis setting now follows `AGNO_SANDBOX_REDIS_URL` the same way.

**Result:** Passed. The cookbook logged `Queued-run streams are replica-local`, the background turn COMPLETED and the streamed turn returned RunContent and RunCompleted. On two replicas: each cancel settled the ticket `cancelled` at attempt 1 in about 0.4s, with no retry. Host loss recovered on attempt 2 on a new generation restored from S3, and the run went from RUNNING straight to COMPLETED. The submitter's own stream ended with `stream_expired` (RUNNING) a second after the other replica claimed the run, `/resume` there answered `replay` (RUNNING, then COMPLETED after the run) and closed, and `/resume` on the executing replica streamed every event live. The restarted worker retired the 3 paused containers whose windows had ended and kept the one still inside its window.

---

### Warm sweep scope, native approvals on a lost host, and /resume load without Redis (2026-11-03)

**Status:** PASS

**Description:** AgentOS replicas on one Postgres and one Docker daemon, with no Redis. Two sandboxed agents on different namespaces kept warm past their window, then a restart; a sandboxed agent as a team member and as a workflow step, kept warm past its window, then a restart. A native-approval turn whose container was removed while it waited. 200 queued streamed runs held open on one replica, measuring Postgres transactions per second after the first 30 seconds. `/resume` without `session_id` on the replica not executing the run, for an agent, a team and a workflow, with `gpt-5.6-luna`.

**Result:** Each worker retired only its own agents' expired computers; the other namespace's container and binding were left to its own coordinator. Team-member and workflow-step computers were retired. The native-approval turn ended ERROR, not retried, on two computers instead of completing on a third. The 200 streams cost 9.5 transactions per second, against 9.1 before the change. `/resume` answered with an error naming `session_id`, and with `session_id` replayed the run from the database.

---

## Offline verification, 2026-12-24

Tests used temporary state, a simulated provider and no Docker, S3, model or PostgreSQL service.

### checkpoint_files.py

**Status:** PASS (offline)

**Description:** Ran the local archive demo through the batch runner.

**Result:** Restored the conversation, transcript and ignored file. The credential placeholder was excluded.

---

### checkpoint_cache.py, sandbox_s3_checkpoints.py

**Status:** PASS (offline)

**Description:** Checked the missing bucket error and captured store construction twice for each example.

**Result:** All four prefixes were distinct. Missing bucket configuration stopped both scripts. No objects were written or removed.

---

### docker_execution.py, replace_computer.py

**Status:** PASS (offline)

**Description:** Simulated container operations or stopped on the first command. Compiled the embedded Python setup without executing it.

**Result:** The temporary provider received a cleanup request after success and after an injected failure.

---

### cancel_turn.py, resume_after_disconnect.py, runtime_journal.py, session_computer.py, sandbox_claude.py, open_checkpoint.py, sandbox_postgres_checkpoints.py, warm_reuse.py, native_recovery.py, claude_runtime.py

**Status:** PASS (offline)

**Description:** Imported without service configuration, then stopped setup at the Docker constructor.

**Result:** Each direct run reached the simulated provider. Both native Claude examples also stopped early when credentials were absent.

---

### runtime_resilience.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/06_coding_agents/06_sandbox/docker/runtime_resilience.py` in development and demo with real runtime clients and a simulated Docker transport.

**Result:** The second reader resumed at cursor 2. Each of eight sample events printed once. A complete first page skipped the handoff. Timeout, execution error and creation failure followed the expected cleanup paths. No container was started.

---

### runtime_journal.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/06_coding_agents/06_sandbox/docker/runtime_journal.py` in development and demo with real runtime clients and a simulated Docker transport.

**Result:** Both clients sent the same start request. The script printed the recovered reply and read one sample run ID. Timeout, execution error and creation failure followed the expected cleanup paths. No container was started.

---
