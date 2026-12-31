# Reconnect to a running workflow

Start a workflow, close the WebSocket, then reconnect to the same run. The [local AgentOS server](server.py) creates a guide title and suggests a URL path. Short pauses give the clients time to disconnect between steps. This example runs without API keys, model calls or a database service.

## Start the server

From the repository root, install the local Agno packages with the AgentOS dependencies in an activated virtual environment. Use a clean shell without AgentOS authentication settings. The server accepts unauthenticated connections on loopback only. Sessions and events live in memory and disappear when the process stops.

```bash
uv pip install -e libs/agnoctl -e 'libs/agno[os]' 'websockets>=15'
python cookbook/04_workflows/06_advanced_concepts/long_running/server.py
```

## Try the three clients

Leave the server running. In a second terminal, activate the same environment and run these commands from the repository root. Each starts a fresh run of `content-creation-workflow` at `ws://127.0.0.1:7777/workflows/ws`.

```bash
python cookbook/04_workflows/06_advanced_concepts/long_running/websocket_reconnect.py
python cookbook/04_workflows/06_advanced_concepts/long_running/disruption_catchup.py
python cookbook/04_workflows/06_advanced_concepts/long_running/events_replay.py
```

| Client | What to look for |
| --- | --- |
| [Resume after a disconnect](websocket_reconnect.py) | Keep the last event index. After event 1, `catch_up` restores events from 2 onward and `subscribed` marks the switch to live events. |
| [Rebuild a lost view](disruption_catchup.py) | Send `last_event_index=None` to rebuild from buffered event 0, then keep following the run. |
| [Replay a completed run](events_replay.py) | Wait for `WorkflowCompleted`. The server sends `replay` and the whole buffered run even when the client sends its final index. Persisted events loaded from a database can follow different cursor rules. |

The [shared helper](_workflow_socket.py) starts each run, reads its session and run IDs, and decodes the initial event stream and subsequent JSON messages. Each receive has a ten-second timeout. Look for `/guides/how-to-start-a-community-garden` at completion.

Change the one-second pause in the first client to three seconds. If the run finishes while disconnected, expect `replay` instead of `catch_up`. Scheduling can also affect how many events arrive before reconnecting.

Press Ctrl+C in the server terminal to stop. AgentOS can log `WebSocketDisconnect: (1000, '')` when a client deliberately closes a socket. Code 1000 denotes a normal close. Check the client for `WorkflowCompleted` and the final path.
