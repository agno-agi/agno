# Run a workflow in the background

Try polling a library report or watch events from a local book club workflow. Both run without model keys, external data or a database service. Run commands from the repository root in an active virtual environment.

## Poll for a report

```bash
uv pip install -U "agno[sqlite]"
python cookbook/04_workflows/06_advanced_concepts/background_execution/background_poll.py
```

[background_poll.py](./background_poll.py) prints the run and session IDs. It uses both to look up the saved status while the background task runs. The five daily counts should give 80 checkouts. Change the numbers and rerun to see a different total.

The script waits up to ten seconds. Closing the event loop stops any unfinished task. Each run gets a temporary SQLite database that disappears on exit.

## Watch WebSocket events

Open two terminals in the same environment. Install the dependencies once.

```bash
uv pip install -U "agno[os]" "websockets>=15"
```

Use a temporary random value of at least 24 characters from a password manager. Set `WORKFLOW_DEMO_KEY` to the same value in both terminals. In Bash, run the following in each terminal, paste the value when the shell waits for input and press Enter. The value stays hidden.

```bash
read -rs WORKFLOW_DEMO_KEY
export WORKFLOW_DEMO_KEY
```

Start [websocket_server.py](./websocket_server.py) in the first terminal. Keep the server on loopback. Its custom `ws://127.0.0.1:8000/ws` connection is unencrypted and intended only for this local demonstration.

```bash
python cookbook/04_workflows/06_advanced_concepts/background_execution/websocket_server.py
```

Run [websocket_client.py](./websocket_client.py) in the second terminal. It waits for authentication before asking the server to start the workflow. Look for `WorkflowStarted`, the Prepare and Announce steps, then `WorkflowCompleted` and the title you supplied.

```bash
python cookbook/04_workflows/06_advanced_concepts/background_execution/websocket_client.py --message "Treasure Island"
```

For several titles, add `--interactive` in place of `--message`. Press Enter on a blank line to quit. Every title opens a new connection and starts a fresh run. A disconnect can leave the background task running until it finishes, and this example does not replay missed events.

The client waits up to ten seconds. The server limits each wait for authentication, a request or a disconnect to 15 seconds. Stop the server with Ctrl+C. In each terminal, run `unset WORKFLOW_DEMO_KEY` when finished.
