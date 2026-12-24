# WebSocket workflow checks

## 24 December 2026

**Status** PASS for the local server, helper and all three clients in both the development and demo environments.

From the repository root, checked the [server](server.py) and [frame decoder](_workflow_socket.py) with a real Uvicorn server running the AgentOS app on a temporary loopback port. Each client ran as a separate Python process twice against the same server in each environment. The harness substituted the temporary port, cleared credentials and blocked network access outside loopback.

| Client | Observed events |
| --- | --- |
| [websocket_reconnect.py](websocket_reconnect.py) | Received 0–1, restored 2–4, then followed 5–7 after `subscribed`. |
| [disruption_catchup.py](disruption_catchup.py) | Received 0–1, requested the full history, rebuilt 0–4 and followed 5–7. |
| [events_replay.py](events_replay.py) | Received 0–7, then replayed 0–7 after completion with the final cursor. |

All 12 runs reached `WorkflowCompleted` with `/guides/how-to-start-a-community-garden`. Both servers rejected a reconnect with an unknown run ID. The clients surfaced the error without waiting for further events. The server logged normal WebSocket disconnects with code 1000 at error level.

To repeat manually, follow the [two-terminal commands](README.md) on port 7777. The automated checks used temporary ports. No external service, model, durable storage or authentication flow was tested.

```bash
python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/04_workflows/06_advanced_concepts/long_running
ruff check cookbook/04_workflows/06_advanced_concepts/long_running
ruff check --select I cookbook/04_workflows/06_advanced_concepts/long_running
ruff format --check cookbook/04_workflows/06_advanced_concepts/long_running
```

All four checks passed for five Python files.

## Earlier checks

The 8 February 2026 startup checks stopped all three previous clients after two seconds, before they connected. They verified process startup only.
