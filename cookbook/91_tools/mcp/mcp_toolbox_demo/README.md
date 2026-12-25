# Search sample hotels with MCP Toolbox

Run a search against the included 33-row [hotel catalog](config/init.sql), then try the same data in a typed agent, an AgentOS app or a workflow. The dates are fixed examples. They do not indicate current availability.

## Start the demo

Use Docker Compose or Podman Compose and a separate virtual environment. From the repository root, install the local framework with its current MCP and AgentOS extras. The older project lock does not include all current MCP dependencies.

```bash
uv pip install -e "libs/agno[mcp,os,openai]" toolbox-core
cd cookbook/91_tools/mcp/mcp_toolbox_demo
docker compose up -d
docker compose ps
docker compose exec db psql -U toolbox_user -d toolbox_db -c "SELECT COUNT(*) FROM hotels;"
```

For Podman, substitute `podman compose`. Use a clean demo volume. PostgreSQL loads the sample data when the volume is first initialized. The database is private to the Compose network. The Toolbox endpoint listens on `127.0.0.1:5001`. Use this stack only with disposable data on a trusted local machine. Other local clients can reach the server’s update tools.

Set `OPENAI_API_KEY` before running a client. Model calls can incur charges and selected records go to the model. Keep the services running and use the demo directory for the following commands.

## Try each client

| Command | What to check |
| --- | --- |
| `python agent.py` | The first question asks for boutique hotels in Zurich. Look for Hotel Widder Zurich. Try `Find hotels with Hilton in the name`, then type `exit`. The chat exposes only the three search tools. |
| `python hotel_management_typesafe.py` | Only the tier and location lookup is enabled. Look for a count and each hotel’s ID, name, location and tier. Change the `HotelSearch` input to Basel and Economy for another sample. |
| `python agent_os.py` | Open `http://127.0.0.1:7777/docs` and try `POST /agents/hotel-assistant/runs` with `message` set to `Find hotels in Basel` and `stream` set to `false`. Look for Hilton Basel. Import the `create_app` factory if using a separate ASGI runner. |
| `python hotel_management_workflows.py` | Preview the sample luxury hotels in Zurich. Check the ID and name before considering an update. |

Try [the filter comparison](../mcp_toolbox_for_db.py) with `python ../mcp_toolbox_for_db.py`. By default the agent can search by hotel name or location. Compare the printed tools with `--single-tool` for a named location lookup or `--manual` to load that function after connecting. All three modes search for Basel hotels.

## Confirm one sample update

Run the workflow without arguments to preview luxury hotels in Zurich. The model summarizes rows and receives no database tools. Only the terminal user can select an ID and confirm an update. Use `--book-id 4` only on the disposable sample database after reviewing the preview. Check the returned name and type `BOOK 4` to change that row. Any other answer declines. The conditional update returns an ID only if the hotel was unbooked. Verify the table before retrying an unconfirmed request.

```bash
docker compose exec db psql -U toolbox_user -d toolbox_db -c "SELECT id, name, booked FROM hotels WHERE id = 4;"
```

The [tool definitions](config/tools.yaml) separate `hotel-management` searches from `booking-system` updates. The workflow opens the named `book-hotel` tool only after the terminal confirmation. The interactive agent, typed agent and AgentOS app have no booking tools. Enforce permissions on the server too.

## Troubleshooting

Check that the Toolbox service exposes both its MCP endpoint and compatible tool discovery. Agno uses `toolbox-core` to select registered functions. If a manifest or named lookup is unavailable, verify the installed Toolbox server and client versions. Keep the database credentials in the sample configuration local to this demo. See the [MCP Toolbox configuration guide](https://mcp-toolbox.dev/documentation/configuration).

Stop these services from this directory with `docker compose down`. The named database volume persists.
