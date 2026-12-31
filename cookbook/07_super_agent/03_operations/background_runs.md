# Keep chatting during an investigation

Use the [chapter setup](../README.md#start-locally) and run commands from the repository root.

[The Investigator](background_runs.py) simulates 20 seconds of work. Set `OPENAI_API_KEY` for Super Agent. Chat messages use the model and the workflow itself just waits. The server keeps chats in `tmp/super_agent_background.db`. Stopping it interrupts unfinished work. Use PostgreSQL and a durable queue for work that needs to survive a restart.

```bash
python cookbook/07_super_agent/03_operations/background_runs.py
```

In a second terminal, start the workflow. Look for a receipt from `start_background_run` with a run ID. The workflow runs in its own session.

```bash
session="export-$(date +%s)"
ask_super_agent() {
  curl -s http://127.0.0.1:7777/teams/superagent/runs \
    -F 'user_id=sam' -F "session_id=$session" -F 'stream=false' \
    --form-string "message=$1"
}
ask_super_agent "Run the Investigator on last night's export failure in the background. Do not wait."
ask_super_agent "What is 17 times 23?"
```

After 20 seconds, run `ask_super_agent "What did the Investigator find?"`. Look for `check_background_run` and the old IAM role in the answer.

## Let Super Agent report back

Stop the server with Ctrl+C and restart it with automatic reports enabled. This is the framework default. The example turns it off for the first exercise because each report uses another model call.

```bash
REPORT_FINISHED_WORK=1 python cookbook/07_super_agent/03_operations/background_runs.py
```

In the second terminal, start a new conversation and send just the first message.

```bash
session="report-$(date +%s)"
ask_super_agent "Run the Investigator on last night's export failure in the background. Do not wait."
```

Allow time for both the workflow and the report. Read the saved turns without sending another message.

```bash
curl -s "http://127.0.0.1:7777/sessions/$session/runs?type=team&user_id=sam"
```

Look for a second turn with `metadata.agno_finished_work_report`. It reads and reports the result once the conversation is idle. It cannot start or approve work. Super Agent can send up to three consecutive reports before the person speaks again.

[All Super Agent examples](../README.md)
