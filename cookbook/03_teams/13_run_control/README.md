# Control a team run

Start by [inspecting model inheritance](model_inheritance.py) without a model key. For generated answers, run from the repository root in an activated environment with `OPENAI_API_KEY` set. Leader and member calls can incur charges.

```bash
uv pip install -e libs/agno openai sqlalchemy
python cookbook/03_teams/13_run_control/model_inheritance.py
```

For a pause that waits for approval, see [human review](../20_human_in_the_loop/). To control a run through HTTP, see [the AgentOS run lifecycle](../../05_agent_os/04_run_lifecycle/).

## Retry a failed run

[Draft a library notice](retries.py) with a writer and an editor. Check for the closing time and the garden entrance. A healthy run needs no retry. On a retryable failure the team waits one, two and then four seconds before trying again. A retry can repeat member work and incur additional charges.

```bash
python cookbook/03_teams/13_run_control/retries.py
```

## Cancel from a timer

[Interrupt a story](cancel_run.py) after two seconds. Compare the cancellation request with the final run event. A short answer may finish before the timer fires.

```bash
python cookbook/03_teams/13_run_control/cancel_run.py
```

## Poll a background run

[Start a lesson in the background](background_execution.py) and poll for the result. Add `--cancel` to request cancellation after one second. The script checks up to 90 times and reports the stored outcome. The in-memory database lasts until the script exits.

```bash
python cookbook/03_teams/13_run_control/background_execution.py
python cookbook/03_teams/13_run_control/background_execution.py --cancel
```

## Read a saved cancellation

Install `agno`, `sqlalchemy` and `openai` and set `OPENAI_API_KEY`. The example makes paid requests. It saves a new session in `tmp/team_cancellation.db` each time.

```bash
python cookbook/03_teams/13_run_control/cancel_run_persistence.py
```

After 60 characters of the leader’s answer, the script requests cancellation. Compare the printed text with the saved run status, message count and text. A fast response may finish before cancellation. Raise the threshold to compare outcomes.

For PostgreSQL, install `psycopg`, set `COOKBOOK_DB_URL` to a disposable PostgreSQL database and add `--postgres`. This writes session records and leaves them for inspection.

## Stop during a member’s answer

[Cancel the parent team](team_cancel_while_member_runs.py) when its researcher has streamed at least 60 characters. Use the same OpenAI and SQLAlchemy setup as above. Each run makes paid requests and saves a new session in `tmp/member_cancellation.db`. The same `--postgres` option is available.

```bash
python cookbook/03_teams/13_run_control/team_cancel_while_member_runs.py
```

Compare the printed text with both saved statuses and the member’s parent ID. The texts can differ. In route mode the saved team answer can repeat the last visible fragment, and the member may retain a further fragment. Treat both as partial drafts. Raise the threshold to let a short answer finish. If the team does not delegate, the cancellation trigger never fires.

## Inspect model inheritance and background usage

Use the same setup above. [Inspect model inheritance](model_inheritance.py) to see which agents inherit a model and which choose their own. The inspection makes no provider requests. Add `--run` to generate an update. The leader uses `gpt-6.1-terra`, Editor uses `gpt-5.4-mini` and the Analysis team uses `gpt-5-mini`. The run can involve multiple paid calls.

```bash
python cookbook/03_teams/13_run_control/model_inheritance.py
python cookbook/03_teams/13_run_control/model_inheritance.py --run
```

[Read background usage](background_execution_metrics.py) for a fictional quote. Only the model calls use a provider. A local tool supplies the price. Watch the status change, then compare the leader, analyst and session token counts. The process polls up to 60 times. A timeout stops polling without requesting cancellation. The in-memory database lasts until the script exits.

```bash
python cookbook/03_teams/13_run_control/background_execution_metrics.py
```

## Run a team over HTTP

[remote_team.py](remote_team.py) includes both sides of the example. Use a fresh terminal with `OPENAI_API_KEY` set and no other service on port 7778. Keep this unauthenticated server on loopback. Each question can trigger several paid model calls.

```bash
uv pip install -e 'libs/agno[os]' openai
python cookbook/03_teams/13_run_control/remote_team.py --serve
```

In a second terminal with the same environment, ask why a metal spoon feels cold. The client needs no model key.

```bash
python cookbook/03_teams/13_run_control/remote_team.py
python cookbook/03_teams/13_run_control/remote_team.py --stream
```

The first command prints a complete explanation. The second makes a new request and prints only the coordinator's text as it arrives. Change the question in the client to try another material. Stop the server with Ctrl+C.

## Cache a repeated request

### [response_caching.py](response_caching.py)

Compare the file counts on the two identical requests. Each role uses a separate temporary folder. Editing the prompt can cause a new request. The leader and writer each save replies in a separate temporary folder. Both folders are removed on exit.

```bash
python cookbook/03_teams/13_run_control/response_caching.py
```
