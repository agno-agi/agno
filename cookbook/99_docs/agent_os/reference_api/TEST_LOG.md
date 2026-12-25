# AgentOS API reference checks

## 25 December 2026

Development and demo Python ran the scripts from a temporary directory. Network access was restricted to disposable loopback ports. Checks used real Uvicorn, AgentOS and SQLite. Startup was intercepted to replace port 7777 with assigned ports and verify the intended loopback binding. Each server imported without starting a listener or creating a database. Missing or blank keys and the old placeholder failed before database setup. Missing and incorrect credentials were rejected on each example route.

### [run_api.py](run_api.py)

**Status:** PASS with simulated model responses

**Description:** Submit agent and team requests, then restart with `--a2a`. OpenAI Responses requests were intercepted before leaving the process.

**Result:** The agent and team returned ordinary JSON, streaming events and background run IDs. The tests retrieved saved results after restarting. A2A cards, message sends, streams and task retrieval worked for the agent, team and workflow. Active cancellation succeeded on agent and team tasks. Completed tasks rejected cancellation. A separate workflow message echoed `Hello` without a provider key. No paid calls were made.

The demo environment's installed A2A SDK 0.3.26 failed with the expected dependency message. The A2A checks passed using cached SDK 1.4.1 and its dependencies on the demo interpreter's import path. Development already had 1.4.1. The regular HTTP checks used the original environments.

### [workflow_api.py](workflow_api.py)

**Status:** PASS

**Description:** Submit the echo as a form, then run the script with `--scheduler` using a separate temporary SQLite file.

**Result:** Direct, background and both streaming modes returned the input. A JSON body without form fields was rejected. A scheduled echo accepted the UTC cron expression, rejected a duplicate name and returned `Scheduled hello` on manual trigger. The disabled state survived restart. The daily clock trigger was not observed.

### [catalog_api.py](catalog_api.py)

**Status:** PASS

**Description:** Save a draft, inspect its first configuration and reopen its catalog.

**Result:** The API returned a component ID. The draft had no published version. Reusing the name was rejected and the original row remained available across startup. No model was called.
