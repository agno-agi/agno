# Complete applications

Choose a project by the question you want to answer. Each example includes sample data or a prompt you can change.

| Project | First question | What to look for |
| --- | --- | --- |
| [Metrics Desk](metrics_desk/) | Which region led sales on July 21? | A SQL query and three totals, led by the US at 512.00 |
| [Second Brain](second_brain/) | Can another session recall a project decision? | The reason for using advisory locks and the saved Quill note |
| [Team Brain](team_brain/) | Who chose Postgres for the queue? | One entry attributed to Alice, even after a second run |
| [Wiki](wiki/) | Can an agent file a page and find it again? | A local Markdown page and a separate agent for searching the checkout |

## Run an application

Activate the [demo environment](../../scripts/demo_setup.sh) with `source .venvs/demo/bin/activate` and set `OPENAI_API_KEY` in your shell. Model calls can cost money and send prompts, query results or selected files to the provider. Use sample data. Run one of these commands from the repository root.

```bash
python cookbook/01_examples/metrics_desk/run.py
python cookbook/01_examples/second_brain/run.py
python cookbook/01_examples/team_brain/run.py
```

These scripts print a result and exit. Each project also has an AgentOS server that uses the same SQLite files. Run its server from the same working directory to pick up the saved data.

## Serve an application

Start one server at a time. Use the project README for a request to try. The wiki starts directly as a server and has its own [setup](wiki/README.md#get-started). Check which wiki backends are enabled before starting it. Git and Notion can write to shared workspaces.

| Server | Interface | Local data |
| --- | --- | --- |
| [Metrics Desk](metrics_desk/metrics_desk.py) | MCP tool `ask_metrics` | `tmp/metrics_desk/orders.db` and `tmp/metrics_desk.db` |
| [Second Brain](second_brain/second_brain.py) | MCP tool `run_agent` | `tmp/second_brain.db` |
| [Team Brain](team_brain/team_brain.py) | Authenticated MCP tools `remember` and `recall` | `tmp/team_brain.db` |
| [Wiki](wiki/run.py) | AgentOS chat | `cookbook/01_examples/wiki/data/` |

The default port is 7777. Keep these examples on localhost. Stop the server with Ctrl+C. To start fresh, use a new working directory with absolute script paths for the first three projects. For the wiki, use a fresh checkout with the remote backends disabled.

[See the offline checks](TEST_LOG.md) or [build a single agent](../02_agents/).
