# Run Control

Controlling a team run: cancelling one mid-flight, running one in the background
and polling it, retrying transient errors, inheriting a model across members, and
calling a team hosted on another AgentOS.

Seven of these drive the team object in process; `remote_team.py` is the one that
goes over HTTP. Pausing a team for a human decision lives in
[`../20_human_in_the_loop/`](../20_human_in_the_loop/), and the same run control
driven through AgentOS routes lives in
[`cookbook/05_agent_os/04_run_lifecycle`](../../05_agent_os/04_run_lifecycle/).

## Prerequisites

- Load environment variables (for example, OPENAI_API_KEY) via direnv allow.
- Use .venvs/demo/bin/python to run cookbook examples.
- Some examples require additional services (for example PostgreSQL, LanceDB, or Infinity server) as noted in file docstrings.

## Read a saved cancellation

Install `agno`, `sqlalchemy` and `openai` and set `OPENAI_API_KEY`. The example makes paid requests. It saves a new session in `tmp/team_cancellation.db` each time.

```bash
python cookbook/03_teams/14_run_control/cancel_run_persistence.py
```

After 60 characters of the leader’s answer, the script requests cancellation. Compare the printed text with the saved run status, message count and text. A fast response may finish before cancellation. Raise the threshold to compare outcomes.

For PostgreSQL, install `psycopg`, set `COOKBOOK_DB_URL` to a disposable PostgreSQL database and add `--postgres`. This writes session records and leaves them for inspection.

## Stop during a member’s answer

[Cancel the parent team](team_cancel_while_member_runs.py) when its researcher has streamed at least 60 characters. Use the same OpenAI and SQLAlchemy setup as above. Each run makes paid requests and saves a new session in `tmp/member_cancellation.db`. The same `--postgres` option is available.

```bash
python cookbook/03_teams/14_run_control/team_cancel_while_member_runs.py
```

Compare the printed text with both saved statuses and the member’s parent ID. The texts can differ. In route mode the saved team answer can repeat the last visible fragment, and the member may retain a further fragment. Treat both as partial drafts. Raise the threshold to let a short answer finish. If the team does not delegate, the cancellation trigger never fires.

## Examples

| Example | What it shows | Needs |
|---|---|---|
| [`cancel_run.py`](./cancel_run.py) | Cancel an in-flight team run from a separate thread. | — |
| [`cancel_run_persistence.py`](./cancel_run_persistence.py) | Inspect the leader’s saved text after cancellation. | SQLite or PostgreSQL |
| [`team_cancel_while_member_runs.py`](./team_cancel_while_member_runs.py) | Cancel the parent during a member stream and compare both saved runs. | SQLite or PostgreSQL |
| [`background_execution.py`](./background_execution.py) | Start a run that returns immediately as `PENDING`, then poll for completion or request cancellation. | In-memory database |
| [`background_execution_metrics.py`](./background_execution_metrics.py) | Compare leader, member and session usage after a background run. | In-memory database |
| [`model_inheritance.py`](./model_inheritance.py) | Member models inherit from the parent team's model. | — |
| [`remote_team.py`](./remote_team.py) | Call and stream a team hosted on a remote AgentOS instance. | AgentOS on `:7778` |
| [`retries.py`](./retries.py) | Team retry configuration for transient run errors. | — |

## Running

```bash
.venvs/demo/bin/python cookbook/03_teams/14_run_control/cancel_run.py
.venvs/demo/bin/python cookbook/03_teams/14_run_control/model_inheritance.py
.venvs/demo/bin/python cookbook/03_teams/14_run_control/retries.py
```

## Check the actual cancellation outcome

Run from the Agno repository root in an activated environment with `OPENAI_API_KEY` set. Each script below can make multiple paid model requests. Use sample data.

```bash
uv pip install -e libs/agno openai
```

[cancel_run.py](cancel_run.py) · Request cancellation from a timer and read the parent team's terminal event. The timer requests cancellation after two seconds. Read the first terminal team event for the outcome. A fast run can finish before the timer fires.

```bash
python cookbook/03_teams/14_run_control/cancel_run.py
```

## Poll a background run

[background_execution.py](background_execution.py) uses an in-memory database in the current process. No server or database setup is required. Use the same OpenAI setup as above. The team can make several paid model calls, even when you request cancellation.

```bash
python cookbook/03_teams/14_run_control/background_execution.py
```

Look for `PENDING`, then the stored status and answer. Add `--cancel` to request cancellation after one second. A fast run can complete first. The example polls once per second for up to 90 attempts and discards its database on exit.

## Inspect model inheritance and background usage

Use the same setup above. [Inspect model inheritance](model_inheritance.py) to see which agents inherit a model and which choose their own. The inspection makes no provider requests. Add `--run` to generate an update. The leader uses `gpt-6.1-terra`, Editor uses `gpt-5.4-mini` and the Analysis team uses `gpt-5-mini`. The run can involve multiple paid calls.

```bash
python cookbook/03_teams/14_run_control/model_inheritance.py
python cookbook/03_teams/14_run_control/model_inheritance.py --run
```

[Read background usage](background_execution_metrics.py) for a fictional quote. Only the model calls use a provider. A local tool supplies the price. Watch the status change, then compare the leader, analyst and session token counts. The process polls up to 60 times. A timeout stops polling without requesting cancellation. The in-memory database lasts until the script exits.

```bash
python cookbook/03_teams/14_run_control/background_execution_metrics.py
```

## Run a team over HTTP

[remote_team.py](remote_team.py) includes both sides of the example. Use a fresh terminal with `OPENAI_API_KEY` set and no other service on port 7778. Keep this unauthenticated server on loopback. Each question can trigger several paid model calls.

```bash
uv pip install -e 'libs/agno[os]' openai
python cookbook/03_teams/14_run_control/remote_team.py --serve
```

In a second terminal with the same environment, ask why a metal spoon feels cold. The client needs no model key.

```bash
python cookbook/03_teams/14_run_control/remote_team.py
python cookbook/03_teams/14_run_control/remote_team.py --stream
```

The first command prints a complete explanation. The second makes a new request and prints only the coordinator's text as it arrives. Change the question in the client to try another material. Stop the server with Ctrl+C.
