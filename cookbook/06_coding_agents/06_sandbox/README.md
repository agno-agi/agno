# Sandboxed agents

Run each turn of a Claude Code or Codex agent in its own computer: a Docker container on a host you operate, or an Amazon Bedrock AgentCore microVM. The agent's workspace and native conversation are checkpointed after every turn, so the next turn can run on a fresh computer anywhere, and AgentOS runs these agents behind a durable queue.

This is different from `DockerTools`, which gives an agent tools to manage containers on the host. `DockerSandbox` gives each session its own isolated container that the agent works inside.

Install the repository development environment and Docker, then run:

```bash
docker pull python:3.12-slim
.venv/bin/python cookbook/06_coding_agents/06_sandbox/docker/docker_execution.py
```

The example creates a sandbox container, writes and reads a file, reuses that container and deletes it. No model credentials are needed. Set `AGNO_SANDBOX_IMAGE` to a trusted Linux image containing `python`; pin its digest for repeatable deployments. The Docker context on the service host selects the trusted daemon and its authentication configuration.

`DockerSandbox(image=..., memory_mb=...)` holds settings shared by every session of an agent. `create(session_id, agent_id=None, generation=1, env=None)` identifies one session and returns a `SandboxHandle`; pass that handle to `exec`, `stop` and `destroy` so a stale caller can never act on a newer container that reuses the name. `namespace` (default `"default"`) separates deployments sharing a daemon. Repeating `create` with the same identity and configuration returns a handle to the same running container, including after an uncertain creation response. A stopped generation cannot be restarted through `create`: recovery must call `create` with a new `generation`. This prevents accidentally treating lost tmpfs files as retained session state.

`DockerSandbox` offers `create/get/exec/stop/destroy` and their asynchronous `acreate/aget/aexec/astop/adestroy` counterparts. Command arguments are passed as a sequence; explicitly use `sh -c` when shell syntax is intended. Nonzero command exits are returned as `ExecResult`; infrastructure failures raise `SandboxError`. Uncertain commands are never retried automatically.

The code is in `agno.sandbox`. `base.py` and `transfer.py` hold the protocols every provider implements: `Sandbox` for compute and `CheckpointTransfer` for moving checkpoints. Each provider is a package with one module per protocol:

| Package | Modules |
|---|---|
| `agno.sandbox.docker` | `sandbox.py` (`DockerSandbox`), `transfer.py` (`DockerCheckpointTransfer`) |
| `agno.sandbox.agentcore` | `sandbox.py` (`AgentCoreSandbox`), `transfer.py` (`AgentCoreCheckpointTransfer`), `server.py` (runs inside the microVM) |

Import the classes from the package, for example `from agno.sandbox.docker import DockerSandbox`. The checkpoint archive and stores in `checkpoint.py` and the runtime in `runtime.py` and `client.py` are shared by every provider.

## Layout

| Path | What it holds |
|---|---|
| `docker/` | Cookbooks for `DockerSandbox`: execution, warm reuse, the runtime transport, checkpoints, the session coordinator and AgentOS. Start with [docker/README.md](docker/README.md). |
| `agentcore/` | Deploying the runtime to Amazon Bedrock AgentCore and running the same agents there. Start with [agentcore/README.md](agentcore/README.md), which has the step-by-step setup. |
| `Dockerfile`, `build_image.py` | The one runtime image both providers use; `build_image.py --tag agno-sandbox:local` builds it from the package sources. |
| `warm_turns.py` | Provider-neutral: four coordinator turns on Docker or AgentCore showing warm reuse and the cold fallback, with create and restore counted per turn. |
| `clone_any_repository.py` | Choose a prepared workspace, an on-demand clone, a missing repository or a second turn with an edit. |

Each folder keeps its own `TEST_LOG.md`.

## Validation

```bash
.venv/bin/python -m pytest libs/agno/tests/unit/sandbox -q
AGNO_TEST_DOCKER_IMAGE=python:3.12-slim .venv/bin/python -m pytest libs/agno/tests/integration/sandbox -q
```

Integration tests use unique namespaces and remove only their own containers. See [docker/TEST_LOG.md](docker/TEST_LOG.md) and [agentcore/TEST_LOG.md](agentcore/TEST_LOG.md) for the tested environment and limits.

## Checkpoint archive and storage

```bash
.venv/bin/python cookbook/06_coding_agents/06_sandbox/docker/checkpoint_files.py
```

This credential-free example captures real filesystem roots, uploads an immutable object, deletes the original files, and restores them through another store instance. `CheckpointArchive` requires `workspace` and `native` roots and a JSON state manifest. `FileCheckpointStore` stores immutable SHA-256-addressed bytes with size/checksum verification and atomic publication, and is the first implementation of the `CheckpointStore` protocol. Reading an object that storage no longer holds raises `CheckpointObjectNotFound`, so a service can tell storage loss apart from a checkpoint it merely cannot serve. Read an object back through `open_archive`, which verifies it and then yields a path valid for the duration of the context, which retention removing the object meanwhile does not invalidate; a store whose objects are remote materializes a temporary copy there and removes it on exit, while a local object is never removed by reading it. Both classes provide sync and async operations.

Drain native SDK writes and quiesce all applications before capture. The native root must contain only restorable state; keep credentials outside it or explicitly exclude credential paths. Exclusions are exact relative paths (and their descendants), not glob expressions. The two roots must be disjoint, and capture refuses them otherwise: an exclusion names one archive prefix, so a root containing the other would carry an excluded file in under that other prefix. Capture also refuses a hardlink that would carry an excluded file's contents out under another name, for as long as the excluded path itself exists; once the original is deleted a surviving link cannot be told from an ordinary file, so break such links rather than relying on the exclusion. Ignored and untracked workspace files are included. Safe relative symlinks, file permissions and modification times survive; hardlinked source files become separate files. Symlinks to absolute paths, such as a virtualenv's interpreter link, are stored verbatim and recreated only by a restore inside a computer; a host-side restore leaves them out. Special files, escaping/cyclic links and malicious archives are rejected with `CheckpointContentError`. Archives are gzip-compressed by default; `CheckpointArchive(compress=False)` writes plain tar, and either stored representation is read back whatever the reader's own setting is. Archive limits bound bytes, entry counts and metadata. The byte limit measures the expanded archive, entry framing included, on write as much as on read: a capture that succeeds is one restore accepts, and a decompression bomb is rejected before it is written. The digest and size in a reference always describe the stored bytes. Restore validates all paths before materializing into a new directory. Restore never updates a running workspace in place.

The object directory and restore parent must be trusted coordinator-owned paths, never mounted into sandbox compute or exposed to agent tools. Production storage must survive the intended failure domain, for example a suitably configured shared filesystem; a service-local directory does not provide host-loss recovery. The demo uses temporary local disk and proves filesystem semantics only. Objects are not deleted when compute is destroyed; `delete` exists for a retention reconciler, which is separate and does not ship here.

### Required filesystem capabilities

Checkpoint file reads require `os.O_NOFOLLOW`; the implementation refuses to read without it instead of following a symlink. `FileCheckpointStore` also requires hard links for immutable publication and reader leases, file and directory `fsync` for durability, and atomic rename for archive restore. Restoring symlinks requires symlink creation and timestamp updates with `follow_symlinks=False`. These requirements apply to the host running the checkpoint code and its filesystem, regardless of the Docker container image.

A missing `O_NOFOLLOW`, or an explicitly unsupported hard-link or directory-sync operation, raises an actionable `SandboxError`. The underlying operation error is retained as its cause. Permission, disk-full and other I/O errors propagate unchanged; no protection or durability step is silently skipped. Capabilities are checked when used, not certified at construction: a failed directory sync can occur after an object has been linked or deleted, so an error does not mean nothing changed. Do not publish a checkpoint reference from a failed upload.

Windows support has not been established or tested for this checkpoint implementation. These checks report unavailable primitives; they do not add a Windows fallback. Use a host and filesystem that provide the required capabilities.

An upload is not a completed run. A following coordinator transaction must publish the checkpoint reference together with authoritative conversation/native metadata and terminal run state, fenced against the current session generation. These archive/store primitives do not implement that transaction, SDK capture, Docker transport or automatic session recovery. Async cancellation waits for in-progress filesystem work to finish, so cleanup does not race a background writer; callers must reconcile whether that operation completed.

## How a turn completes

The store is internal: the coordinator builds it from the agent's `PostgresDb`. Its lease table lives in that same database, named by `PostgresDb(sandbox_table=...)` (default `<session_table>_sandbox_bindings`, since each bindings table has a foreign key to exactly one session table), and is created on first use like every other agno table, so there is no setup call. Async methods support both Postgres adapters; synchronous methods require `PostgresDb`.

A runtime result is staged first. A verified checkpoint reference and provider-confirmed compute cleanup are required before one transaction publishes the run and session recovery reference. Lease epochs and queue attempts fence previous coordinators. Native session data is nested under `session_data.sandbox.native`. The run takes only runtime output fields (content, messages, tools, metrics, media, events, status) from the result; identity, input, lineage and service metadata stay as stored, and runtime metadata is nested under `metadata.sandbox.native_metadata`. The store keeps nothing it depends on in `session_data`, so editing a session mid-run is safe. The binding row has a foreign key to its session with `ON DELETE CASCADE`: deleting a session deletes its binding, a recreated session (even with the same id, `created_at` and run id) starts from a fresh binding, and every lease carries its binding's incarnation, so a coordinator still holding a lease for the deleted session is refused. The store then no longer tracks a computer that was running for the deleted session; providers should sweep orphaned computers by their labels. The binding's `checkpoint` is the authoritative recovery point. `session_data.sandbox` is a copy for readers, and a stale session upsert can overwrite it.

The store has no public API of its own, so these steps are walked against a real Postgres by `test_durable_completion_walkthrough` in `libs/agno/tests/integration/sandbox/test_postgres.py`: the run stays RUNNING after its result is staged, a session edit mid-turn keeps the lease, a coordinator that stops renewing is fenced by its successor, and a cancelled turn keeps the previous turn's checkpoint.

## Session coordinator

`SandboxCoordinator` runs a session's turns on sandbox computers with durable recovery. Build the runtime image and start PostgreSQL for the following fixture examples.

```bash
./cookbook/scripts/run_pgvector.sh
.venv/bin/python cookbook/06_coding_agents/06_sandbox/build_image.py
```

| Cookbook | What it shows |
|----------|---------------|
| [session_computer.py](docker/session_computer.py) | Compare warm reuse, a retry with the same run ID and a cold restore after retiring the computer. |
| [resume_after_disconnect.py](docker/resume_after_disconnect.py) | The caller drops mid-turn, the turn keeps running in its container, and another coordinator reattaches to it |
| `cancel_turn.py` | A cancelled turn publishes nothing; the next turn continues from the last completed one |
| `open_checkpoint.py` | A completed run's checkpoint opened on the host through the agent (`checkpoint_store`, `open_run_checkpoint`) and restored to a directory; unknown, unfinished and other agents' runs are refused |
| `warm_turns.py` | Four turns on Docker or AgentCore (`--provider agentcore`): which path each takes, what it costs, and the cold fallback after the warm window; counts create and restore on the provider rather than guessing from timing |

```python
coordinator = SandboxCoordinator(db, DockerSandbox(image), transfer)
coordinator.run(
    "session-id",
    agent_id="coder",
    run_id="turn-1",
    input="...",
    sdk="claude",
    env={"ANTHROPIC_API_KEY": key},
)
```

`db` is the agent's `PostgresDb`; the coordinator keeps its leases there, with no setup call. Image and resource limits belong to the provider, and `env` is the per-session runtime environment. A real SDK also needs network access, for example `DockerSandbox(image, network="bridge")`.

Each commit records the native conversation id the checkpoint holds (Claude's session id, Codex's thread id) on the session's binding. The next turn passes it as `native_session_id`, so a restore that did not bring the native state back fails with `native_state_missing` before the model runs, instead of completing on a new conversation. The turn ends as a retryable error and the previous checkpoint stays the recovery point.

`SandboxCoordinator` stages the execution result before capturing an archive, persists that reference before removing compute, and atomically publishes conversation plus recovery metadata afterwards. A reconnect uses the same execution identity; a finalization retry never starts another model turn. Missing compute before capture fails visibly and preserves the previous checkpoint. A missing cleanup or commit acknowledgement can be reconciled with the same run ID and input. `run()` requires PostgresDb; `arun()` supports both Postgres adapters.

Provider mutation operations hold the session ownership rows until their bounded transport calls drain. Takeover waits for an in-flight restore/capture instead of racing it. This costs a database connection and can delay cancellation until a transfer finishes. After a completed turn the computer is kept for `warm_computer_seconds` (default 300), paused on Docker and idle on AgentCore, and the next turn resumes it with nothing to restore. The checkpoint is still captured after every turn and remains the recovery point: a kept computer that is gone, expired, differently configured or past the provider's lifetime is retired and the turn runs on a fresh generation restored from the checkpoint, which is the only path with `warm_computer_seconds=0`. Cancellation and failures always retire the computer. A warm computer is retired by its session's next claim; one whose session never returns is retired by `SandboxCoordinator.asweep_warm()`, which AgentOS's queue worker runs every few minutes on every replica (each release is a compare-and-set). Without AgentOS, run it periodically.

Each active turn costs the database: one held connection during a provider call, a lease check per poll page, and a heartbeat renewal every third of the lease. Polls long-poll inside the container for up to `poll_wait` seconds (default 5) and return as soon as there are events, so an idle turn makes about one poll and one lease check per `poll_wait`. `poll_wait` also bounds how long a cancellation can go unnoticed while a turn emits nothing. Size the `PostgresDb` connection pool for the number of concurrently active sessions plus the rest of the application; the default pool is small.

Use storage accessible to every coordinator replica for checkpoint bytes. The session and disconnect examples persist checkpoints in `~/.agno/sandbox/checkpoints`. That directory is local to one machine. Restoring a workspace recovers files and native state. It cannot reverse remote effects or recover a running process. Direct stream reconnection can repeat provisional events.


## Repository workspaces

`repository_workspace.py` configures `repositories=[Repository(url)]` on a sandboxed Codex
agent; ClaudeAgent takes the same field. `repository=` still works but is deprecated: it is
merged in as the first item. A URL listed twice with different branches is refused.
A sandbox starts empty and the agent clones what the work needs with git. The listed
repositories are cloned for it first, each at one branch and one commit deep, under
`/workspace/<name>`. With no branch named, a repository is cloned at its own default branch. With one listed the harness starts inside it; with none or several it
starts in `/workspace`. The list does not limit the agent: it clones any other repository
its GitHub token reaches. A listed repository that cannot be cloned is noted to the agent
and the turn goes on. Later turns retain commits and uncommitted files, even after
restoring a checkpoint on a replacement computer. A session keeps what it was given:
changing the list affects new sessions. Passing `repository=` to `run()` or `arun()` is
refused.

### Inspect a public checkout with Codex

Use [repository_workspace.py](repository_workspace.py) only with a trusted public repository and trusted Docker image. Build the runtime image, start a dedicated PostgreSQL database and export a limited `OPENAI_API_KEY`. Docker provides the isolation boundary. The example forwards the model key to that container and supplies no GitHub token. The container can reach external services.

The `--allow-container-commands` flag explicitly grants Codex command access inside Docker. This runtime cannot create the Linux namespaces required by the nested Codex command sandbox. The script therefore uses `sandbox_mode="full-access"` inside Docker and denies approval requests. Its prompt asks for read-only inspection of the README and Git metadata. That request cannot prevent file changes, commands or network use. Keep sensitive files and credentials out of the image and repository. There is no host execution fallback.

```bash
python cookbook/06_coding_agents/06_sandbox/build_image.py --tag agno-sandbox:local
./cookbook/scripts/run_pgvector.sh
python cookbook/06_coding_agents/06_sandbox/repository_workspace.py --allow-container-commands
```

Expect a summary and the checkout's branch and commit. The default is `https://github.com/octocat/Hello-World`. Set `REPOSITORY_URL` and optionally `REPOSITORY_BRANCH` for a different public repository. Use `SANDBOX_DATABASE_URL`, `SANDBOX_IMAGE` and `SANDBOX_CHECKPOINTS` to change storage or image. Checkpoints remain in `tmp/repository-workspace` by default. The example retires its own new session's warm container on exit. Set `ENGINEER_SESSION_ID` to continue an existing session you control, which can keep its computer warm for the next turn.

### Inspect a repository through Super Agent's tools

[Clone a public repository](clone_any_repository.py) uses one Claude agent. It needs Docker, a disposable PostgreSQL database, `ANTHROPIC_API_KEY` and an image built from this checkout. Model calls cost money. GitHub and Anthropic must be reachable from the sandbox. No GitHub token is needed.

Set `SANDBOX_DATABASE_URL` or use the local cookbook database on port 5532. Each invocation creates a new schema and session. Run data stays in PostgreSQL and checkpoints stay in `tmp/clone-any-repository`. Use `SANDBOX_CHECKPOINTS` and `SANDBOX_IMAGE` to change the directory or image.

```bash
.venvs/demo/bin/python cookbook/06_coding_agents/06_sandbox/build_image.py --tag agno-sandbox:local
.venvs/demo/bin/python cookbook/06_coding_agents/06_sandbox/clone_any_repository.py
```

The default mode gives Claude only the Read tool. Look for the first line of the Hello-World README, then compare its default branch and revision with Spoon-Knife on `main`. The script gets the paths and revisions from saved run metadata.

Try one of these options on the second command.

- `--mode on-demand` starts empty. It enables Bash and preapproves one specific public clone command. Check for the resulting Hello-World path.
- `--mode missing` requests a nonexistent repository. The run can complete and still report a clone failure.
- `--mode edit` enables Read and Edit. A second turn restores the workspace and edits the README. Inspect the uncommitted diff from `read_sandbox_changes`. The agent has no shell tool in this mode.

### GitHub access for other repositories

Public GitHub repositories need no token. For a private repository, or for the agent to
push, set a token in the sandbox's `env`: `GH_TOKEN`, `GITHUB_TOKEN` or `GITHUB_READ_TOKEN`.
One is enough. It is read only from the sandbox environment; the host environment is not
forwarded automatically. The clone step gives git the token through its child environment,
with redirects and interactive prompting disabled, and never stores it in the clone or the
checkpoint. The agent's own git is given the same token for github.com by a credential
helper that reads it from the environment each time git asks, so it is written nowhere
either. With more than one token set, the clone step takes `GITHUB_READ_TOKEN` first, and
the agent's own git takes `GH_TOKEN` first, since it also pushes: a write token that
reaches fewer repositories than the read token cannot fetch in a repository only the read
token reaches. The two files git's storing credential helper writes by default
(`.git-credentials` and `.config/git/credentials` in the harness home) are left out of every
checkpoint; a helper an image points at another file is the image's to keep out. Model and tools running inside the sandbox can read its environment: give the
token only the repositories and rights you mean the agent to have.

The completed run exposes three things at `run.metadata["sandbox"]`, alongside its
checkpoint and resumed status: `repository`, the `{url, branch, commit}` the first listed
repository was cloned at; `repositories`, every repository in the workspace as the turn
left it (folder, remote, branch and last commit), cloned for the agent or by it; and
`repositories_not_cloned`, each listed repository that could not be cloned, with the
reason. A clone that fails does not fail the run: the agent is told, and clones it itself
when the work needs it. Each git command of the clone step has a 300-second limit. Run
attachments are staged under `.agno/uploads/` in the folder the agent starts in; inside a
clone, `.git/info/exclude` keeps them out of `git status` and `git add`.

Sandboxed agents require PostgreSQL and an explicit checkpoint store. Redis is optional
for AgentOS durable queue deployments; it adds live streams and resume from any replica
(see `docker/README.md` for how clients recover a stream without it). Docker needs
`network="isolated"` (or another network with GitHub/model egress); AgentCore needs
egress. Size `workspace_mb` for the shallow checkout and generated files, within the
1 GiB checkpoint cap. With more than one host, use `S3CheckpointStore` or
`PostgresCheckpointStore` so every replica can restore every checkpoint.

A first turn may select a specific commit or another branch through run metadata:

```python
result = engineer.run(
    "Inspect this revision.",
    session_id="revision-review",
    metadata={"repository": {"commit": "<40-hex commit SHA>"}},
)
# Alternatively: metadata={"repository": {"branch": "release"}}
```

The override applies to the agent's first listed repository. Its URL always comes from
the agent; a metadata override containing `url` is refused, even when it matches. Supply
exactly one of `commit` or `branch`. AgentOS middleware can provide the same value through
`request.state.metadata`; the durable queue carries it to the runtime. After the session's
first turn, valid overrides are ignored: the clone the session has and the agent's changes
win. Invalid overrides still fail validation without network access.

The published `repository` has `url`, `branch`, and `commit`. For a commit override,
`branch` remains the agent's configured branch when one is named; for a branch override, it
is the branch that was cloned.

Other inbound metadata is retained in the service run record. The `sandbox`,
`warnings`, `attempts`, `retryable`, and `error_type` keys are reserved for execution
and recovery results. A turn interrupted while its repositories are being cloned is
retryable, since the harness has not started; timeouts after it starts remain terminal.
