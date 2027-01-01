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

For automation, pass the project name and optional template explicitly:

```bash
uvx agno create my-agentos --template agentos-railway --json
```

### Refresh knowledge

In a Compose project with a registered `DocsKnowledge` or `WebsiteKnowledge` collection, run

```sh
agno up
agno knowledge refresh
```

With only Docker installed, use the API service name from your Compose file.

```sh
docker compose up -d --build
docker compose exec agentos-api agno knowledge refresh
```

If multiple collections are eligible, choose the ID from the server's list and
run `agno knowledge refresh <knowledge_id>`. The CLI prints the run ID, shows
progress and waits up to 40 minutes. Interrupting the wait leaves the run intact.
Use `--json` for a single result. Failed, partial, cancelled and incomplete waits
return a nonzero exit code.

- `--force` accepts an intentional drop below half the published page count.
  Verify discovery first. An empty index still fails and incomplete scans cannot prune.
- `--reindex` regenerates embeddings even for unchanged pages and can incur
  additional costs. It preserves deletion safeguards.

An exported `AGENTOS_URL` selects the target for refresh. Without one,
refresh requires the current project's live Compose port. It never guesses a
write target from localhost probes or reads a deployment URL from an env file.
