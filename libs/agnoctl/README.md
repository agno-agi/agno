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
actions. History covers AgentOS runs. Pages published directly by the SDK count
toward the total even when there is no recorded run. Status reads the catalog
and history without contacting the site. If either read fails, the CLI reports
the available data and exits nonzero. An unavailable count is `null` in JSON.

`agno up` and `agno check` do not inspect or index collections.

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
navigation, the shrink decision is also unknown. A blocked or incomplete preview exits nonzero and includes its counts
in JSON. Even with `--reindex`, a dry run never queues a job or generates embeddings.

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
