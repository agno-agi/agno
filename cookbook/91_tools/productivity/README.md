# Tasks and scheduling

Find an issue, list meetings or inspect a paused schedule. Run the examples from the repository root.

## Inspect a schedule

Install `agno openai` and set `OPENAI_API_KEY`.

### [Review paused schedules](scheduler_tools.py)

Install `agno[scheduler]` and `sqlalchemy` too. Ask an agent to inspect a paused Friday recap in temporary SQLite. Its only tool lists schedules. The model call can incur charges. No scheduler runs.

```bash
python cookbook/91_tools/productivity/scheduler_tools.py
```

Look for Friday at 16:00 UTC. Change the cron expression to try another time. To create a schedule from a request, run the [AgentOS scheduling preview](../../05_agent_os/12_scheduler/README.md#schedulertools).

## Read calendars, issues and tasks

Pick one row and run its script from the repository root. Each example gives the model one read tool. Use a test account with access only to data you can share. A tool filter limits operations. The provider credentials determine which records the tool can access.

Install `agno openai` and set `OPENAI_API_KEY` for all examples except Todoist, which uses `agno google-genai` and `GOOGLE_API_KEY`. Add the packages and environment variables in the table. Live runs send prompts and results to the model provider and can incur charges. Keep credentials in your environment and out of prompts.

| Example | Additional packages | Environment | What to try |
| --- | --- | --- | --- |
| [Cal.com](calcom_tools.py) | `requests pytz` | `CALCOM_API_KEY`, numeric `CALCOM_EVENT_TYPE_ID` | Show upcoming bookings in New York time. The query covers the account's upcoming bookings, including titles and identifiers. |
| [Jira](jira_tools.py) | `jira` | `JIRA_SERVER_URL`, `JIRA_USERNAME`, `JIRA_TOKEN` | Pass a key such as `DEMO-42`. Draft a question from the issue type and summary. |
| [Linear](linear_tools.py) | `requests` | `LINEAR_API_KEY` | Group one page of results by priority. The GraphQL request reads IDs, titles and priorities. |
| [Redmine](redmine_tools.py) | `python-redmine` | `REDMINE_SERVER_URL`, `REDMINE_TOKEN` | Pass a numeric issue ID. Compare the status with the percent complete. For password authentication, unset the token and set `REDMINE_USERNAME` and `REDMINE_PASSWORD`. |
| [Todoist](todoist_tools.py) | `todoist-api-python` | `TODOIST_API_TOKEN` | Pass a task ID. Gemini sees its title and due date, or an indication that it is unscheduled. |
| [Trello](trello_tools.py) | `py-trello` | `TRELLO_API_KEY`, `TRELLO_API_SECRET`, `TRELLO_TOKEN` | Pass a board ID. The toolkit fetches cards for each list. The agent sees list names and counts. |

Run from the repository root.

```bash
python cookbook/91_tools/productivity/calcom_tools.py
python cookbook/91_tools/productivity/jira_tools.py DEMO-42
python cookbook/91_tools/productivity/linear_tools.py
python cookbook/91_tools/productivity/redmine_tools.py 42
python cookbook/91_tools/productivity/todoist_tools.py TASK_ID
python cookbook/91_tools/productivity/trello_tools.py BOARD_ID
```

## Read from a test account

Use test accounts with read permissions. Provider calls can incur charges. For the agent examples, install `openai` and set `OPENAI_API_KEY` as well. Those examples send the tool results to the model, which can include workspace or repository data.

| Example | Mode | Additional package | Settings | What to try |
| --- | --- | --- | --- | --- |
| [List ClickUp spaces](clickup_tools.py) | Agent | `requests` | `CLICKUP_API_KEY`, `MASTER_SPACE_ID` | Use the workspace ID for `MASTER_SPACE_ID`. Compare the IDs with the spaces in your workspace. |
| [Find Confluence spaces](confluence_tools.py) | Agent | `atlassian-python-api` | `CONFLUENCE_URL`, `CONFLUENCE_USERNAME`, `CONFLUENCE_API_KEY` | Use a test site with a small number of spaces. Compare the returned keys with your space directory. |
| [List scheduled meetings](zoom_tools.py) | Direct | `requests` | `ZOOM_ACCOUNT_ID`, `ZOOM_CLIENT_ID`, `ZOOM_CLIENT_SECRET`, `ZOOM_USER_ID` | Use a Server-to-Server OAuth app with meeting read access. Set `ZOOM_USER_ID` to the target user ID or email. Compare meeting topics and start times. |

## Search Notion by tag

Install `agno openai notion-client`. Set `OPENAI_API_KEY`, `NOTION_API_KEY` and `NOTION_DATABASE_ID`. Use a dedicated database with a single data source, a title property called `Name` and a select property called `Tag` with a `travel` option. Share it with a read-only integration for the default [Notion example](notion_tools.py). Model calls can incur charges. Results sent to the model can include page IDs, titles, tags and URLs.

```bash
.venvs/demo/bin/python cookbook/91_tools/productivity/notion_tools.py
```

The agent sees only the search tool. It returns one page of matches from the legacy database API. Change `travel` in the prompt to another tag.

For a write demonstration, use a disposable database with insert access. Each run with `--add-sample` creates a new travel page and appends one paragraph to that page before searching. The URL prints as soon as the page is created. A later failure can leave it in the database.
