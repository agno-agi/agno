# Background workflow tests

## 28 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### websocket_client.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/06_advanced_concepts/background_execution/websocket_client.py` from the repository root.

**Result:** A client followed two book club runs over loopback on a temporary port. Both received completion events and the expected titles.

---

### websocket_server.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/04_workflows/06_advanced_concepts/background_execution/websocket_server.py` from the repository root.

**Result:** The server normalized whitespace in the title and closed a connection with an incorrect key. No external service was used.

---

## 25 December 2026

Development and demo Python ran the examples with temporary state, synthetic inputs and external connections blocked. The WebSocket checks used disposable loopback ports. No provider credentials or live services were needed.

### [background_poll.py](./background_poll.py)

**Status:** PASS

**Description:** Start a background workflow, read its SQLite run by both IDs and check the terminal status.

**Result:** Two runs reported 80 checkouts over five days with independent run and session IDs. Another fixture reported 30 over three. A malformed count failed. Stand-ins covered a missing record, timeout, missing identifiers, failed step, cancellation, pause and error. The temporary databases were removed after each run.

### [websocket_server.py](./websocket_server.py)

**Status:** PASS

**Description:** Require a fresh authentication decision before starting one local workflow per connection.

**Result:** Missing configuration, invalid credentials, malformed frames, invalid requests and idle connections started no workflow. Four concurrent requests had distinct IDs and isolated output. A disconnect followed by a new connection required authentication again. The startup check confirmed loopback binding and no printed key.

### [websocket_client.py](./websocket_client.py)

**Status:** PASS

**Description:** Wait for authentication and a run ID, then follow the matching workflow events.

**Result:** Single-title and interactive runs printed the expected announcements. A second local server simulated denial, delayed acknowledgement, wrong IDs, malformed events, premature close, empty completion and terminal errors. The client rejected these responses or timed out. Deadline checks used shorter waits in temporary copies.

## Earlier checks

On 8 February 2026 the old poller timed out. The client could not connect and the server check covered startup only. Those checks did not verify a successful exchange.
