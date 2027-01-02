# agnoctl

The CLI for [AgentOS](https://docs.agno.com), built for humans and coding agents.

Create a new AgentOS interactively:

```bash
uvx agno create
```

Choose from nine maintained starters—Docker, AWS, Azure, Fly, GCP, Helm, Modal,
Railway, and Render—using the arrow keys or `1`–`9`, then name your project.
Press Enter to use `agentos-docker` and `agent-platform`. The CLI clones the
template and copies `example.env` to `.env`.

Then enter the project and choose a setup path:

```bash
cd agent-platform
```

Recommended: open the project in your coding agent and ask it to **run the
`setup-platform` skill in `.agents/skills/`**. The skill configures the project,
starts it, verifies it, connects the AgentOS UI, and helps build your first agent.

Or set it up manually: add your secrets to `.env`, then run:

```bash
uvx agno up
```

### Verify a platform

Run `agno up` to start Compose and check the project's published API and MCP endpoint.
Repeat the read-only check with `agno check` or `agno check --json`. A failed check
leaves containers running. Inspect `docker compose logs` and retry. An empty index
is healthy. Verification initializes MCP and lists tools without running them.
OAuth servers can answer with a sign-in challenge.

For Compose discovery the API service's `AGENTOS_URL` must use loopback and the
container port. For example, with `8100:8000`, use `http://127.0.0.1:8000` inside
the service. The CLI checks port 8100 on the host. If the service needs a public
origin for OAuth, start it with Docker Compose, then export the desired URL in
your shell and run `agno check`.

Inside an API container, `agno check` uses the exported `AGENTOS_URL` directly.
Outside Compose, export that variable to select a deployment. Startup always checks
the project it started. Use `agno check -f other.yml` to repeat the check for a
specific Compose file, even when a different URL is exported.

Checks try MCP anonymously first. To use credentials with a trusted server,
export `AGENTOS_URL` with the exact URL printed by the check and set
`AGNO_ADMIN_TOKEN` or `OS_SECURITY_KEY` for that server. Then run
`agno check --use-env-credentials` or `agno up --use-env-credentials`.
Both commands require the flag because different projects can reuse the same
local port. Remote credentials require HTTPS.

The CLI checks the path advertised in `/info` as `readiness_path` (currently
`/readyz`). It skips readiness when the field is missing or null.
Public-only deployments keep `/info` closed and advertise MCP through `/readyz`.
If `/readyz` lacks `agentos_mcp`, upgrade agno in the API image and rebuild it.

With only Docker installed, run `docker compose up -d --build` and then
`docker compose exec agentos-api agno check`. Use your API service's name.

For automation, pass the project name and optional template explicitly:

```bash
uvx agno create my-agentos --template agentos-railway --json
```

### Inspect and refresh knowledge

In a Compose project with a registered `DocsKnowledge` or `WebsiteKnowledge` collection, run

```sh
agno up
agno knowledge status
agno knowledge refresh --dry-run
agno knowledge refresh --verify
```

`agno knowledge status` lists readable collections, their public source, published
page count, latest successful refresh, latest attempt, active runs and available
actions. When a local development site has no separate `public_url`, status and
preview hide the fetch URL and return an empty `source` in JSON.
History covers AgentOS runs. Pages published directly by the SDK count
toward the total even when there is no recorded run. Status reads the catalog
and history without contacting the site. If either read fails, the CLI reports
the available data and exits nonzero. An unavailable count is `null` in JSON.

By default, AgentOS prepares storage for managed collections at startup without
fetching or embedding pages. The health checks in `agno up` and `agno check` skip
collection status and indexing.

Select one collection by its AgentOS ID and use `--json` for automation.

```sh
agno knowledge status "$KNOWLEDGE_ID" --json
agno knowledge refresh "$KNOWLEDGE_ID" --dry-run --json
```

A dry run reads the site's indexes and compares paths. For example, if 4,100
pages are published and 4,120 are discovered, 30 paths might be new, 10 might
have disappeared and 4,090 still need inspection. A matching path tells you
nothing about changes to its content or the final embedding cost.

The preview skips HTML crawling, full-site exports, page downloads and removal
probes. A real refresh may find additional pages or encounter redirects. The
shrink check applies to the preview count. A real refresh checks again under
the collection lock. Incomplete discovery leaves potential removals unknown
(`null`). When published pages depend on a skipped website export or HTML
navigation, the shrink decision is also unknown. An empty documentation index
blocks refresh even with `--force`. A blocked or incomplete preview exits nonzero
and includes its counts in JSON. Even with `--reindex`, a dry run never queues
a job or generates embeddings.

With only Docker installed, use the API service name from your Compose file.

```sh
docker compose up -d --build
docker compose exec agentos-api agno knowledge status
docker compose exec agentos-api agno knowledge refresh --dry-run
```

If multiple collections are eligible, choose the ID from the server's list and
run `agno knowledge refresh <knowledge_id>`. The CLI prints the run ID, shows
progress and waits up to 40 minutes. Interrupting the wait leaves the run intact.
Use `--json` for a single result. Failed, partial, cancelled and incomplete waits
return a nonzero exit code.

- `--verify` checks for at least one published page after a successful refresh.
  AgentOS checks read access before submitting the job. This flag cannot be
  combined with `--dry-run`.
- `--force` accepts an intentional drop below half the published page count.
  Verify discovery first. An empty index still fails and incomplete scans cannot prune.
- `--reindex` regenerates embeddings even for unchanged pages and can incur
  additional costs. It preserves deletion safeguards.

Export `AGNO_ADMIN_TOKEN` or `OS_SECURITY_KEY` for a protected server.
Status needs `knowledge:<id>:read`. Previews and real refreshes need
`knowledge:<id>:refresh`. Both require the corresponding additional grant for
`--force` or `--reindex`.

An exported `AGENTOS_URL` selects the target. Otherwise, the CLI requires the current project's live Compose port. It never guesses a
write target from localhost probes or reads a deployment URL from an env file.

## Run sandboxes on AWS AgentCore

Run these commands from the root of an agent platform. You need a Dockerfile
with a `sandbox` stage that serves the AgentCore HTTP protocol. The base
image provides the entrypoint. Install the same Agno version as your API
in the sandbox stage. If your `requirements.txt` pins Agno and its dependencies,
add this stage before the API stage.

```dockerfile
FROM agnohq/sandbox:3.14 AS sandbox
COPY requirements.txt /tmp/requirements.txt
RUN uv pip sync --system /tmp/requirements.txt
```

Install the AWS extra, then preview the deployment:

```bash
pip install 'agnoctl[aws]'
agno sandbox aws plan
```

You can also run `uvx --from 'agnoctl[aws]' agno sandbox aws plan`.

Use an AWS profile or the default AWS credential chain. For SSO, sign in
with `aws sso login --profile <profile>` first. The provisioning identity
needs access to STS, CloudFormation, ECR, S3, IAM and AgentCore. Before
creating a runtime, `plan` and `apply` use `cloudformation:DescribeType`
to check that the region supports the AgentCore runtime resource.
For `apply`, start Docker with Linux ARM64 build support. The project root is
the build context. Exclude `.env` and other secrets in `.dockerignore`.

### Configure the deployment

Usually you only need two settings in the project's `.env`:

```dotenv
AWS_PROFILE=personal
AWS_REGION=us-east-1
```

CLI flags take precedence over exported variables, then `.env`, then defaults.
Exported AWS credentials take precedence over a profile in `.env`. To use
a particular profile instead, pass `--profile`. Flags apply to one command.
Check the account and region in the plan and use the same flags for `apply`.

| Option | Environment variable | Default |
| --- | --- | --- |
| `--profile` | `AWS_PROFILE` | AWS credential chain |
| `--region` | `AWS_REGION`, then `AWS_DEFAULT_REGION` | AWS session region, then `us-east-1` |
| `--name` | `DEPLOYMENT_NAME` | Lowercase project name plus `-sandbox` |
| `--bucket` | `BUCKET_NAME` | `<deployment>-<account>-<region>` |
| `--checkpoint-prefix` | `CHECKPOINT_PREFIX` | `agentos/checkpoints/` |

The project name comes from `[project].name` in `pyproject.toml`, or the
directory name if absent. For a new deployment, use 2–32 lowercase letters,
digits or single hyphens, starting with a letter and ending with a letter or digit.
Set a distinct deployment name for each environment in the same account and region.

For a new deployment, `apply` creates the checkpoint bucket. Leave `BUCKET_NAME`
unset or choose an unused bucket name. End the checkpoint prefix with a single
slash.

If you previously used `scripts/aws.py`, keep the original account, region,
deployment name, bucket and prefix. The CLI recognizes both legacy ownership
tags and preserves them on update. Confirm that the plan finds your existing
stacks before applying. The default names remain `docs-agent-sandbox`
and `agentos-sandbox` for projects named `docs-agent` and `AgentOS`.
If you renamed the project, set `DEPLOYMENT_NAME` to its original deployment name.

### Deploy and connect your API

`plan` checks the Dockerfile, stack ownership, state and migration-sensitive
parameters. It previews changes by comparing stack templates. CloudFormation
determines the exact updates during deployment. Both `plan` and `status` are
read-only.

```bash
agno sandbox aws plan
agno sandbox aws apply
agno sandbox aws status
```

**Apply creates billable resources.** The `<deployment>-foundation` stack
provides an ECR repository, private S3 checkpoint bucket and execution role.
Every apply builds and pushes a new ARM64 image. The `<deployment>-runtime`
stack provisions the runtime and a restricted IAM user for your API. Sessions
expire after 15 idle minutes or four hours total. CloudFormation retains the
bucket and repository if the foundation stack is deleted.

`apply` waits for the runtime and its DEFAULT endpoint to serve the version
reported by CloudFormation. Copy the settings it prints to your API host.
Run `status` to retrieve them again, even without Docker. The bucket and
prefix shown by `status` come from AWS.

```dotenv
SANDBOX_PROVIDER=agentcore
AWS_REGION=us-east-1
AGENTCORE_RUNTIME_ARN=<runtime-arn>
AGENTCORE_CHECKPOINT_BUCKET=<checkpoint-bucket>
AGENTCORE_CHECKPOINT_PREFIX=agentos/checkpoints/
```

Give the API host the permissions of the displayed application user. Use
an IAM role if the host supports one. If the host needs access keys, create
an access key for that user in IAM. Set `AWS_ACCESS_KEY_ID` and
`AWS_SECRET_ACCESS_KEY` in the API host's secret settings. The CLI never
creates access keys or prints credentials. Keep provisioning credentials
off the API host.

All three commands accept `--json` for automation. For example,
`agno sandbox aws status --json` returns the stack and runtime states and
the application's `environment` in one JSON document.

### Retry a failed first deployment

If a stack reaches `ROLLBACK_COMPLETE`, check its CloudFormation events and
fix the cause. Delete only the failed stack, wait for deletion to finish,
then run `agno sandbox aws apply` again. If an earlier setup left a bucket
or repository behind, check its contents before reusing the name.

### Remove a deployment

Stop the API from using the sandbox and delete any access keys you created
for the application user. In CloudFormation, delete `<deployment>-runtime`
first, then `<deployment>-foundation`. AWS retains the S3 bucket and ECR
repository. When you no longer need the checkpoints or images, empty and
delete the bucket and remove the repository manually.
