# Follow calls between agents

## 28 December 2026

### [wiki_events.py](wiki_events.py), [wiki_agent_os.py](wiki_agent_os.py), [multiple_wikis.py](multiple_wikis.py)

**Status:** PASS (offline)

**Description:** Read event streams and exercise both AgentOS servers in process.

**Result:** The CLI emitted the reader's tool call and the parent answer. Both configuration endpoints returned HTTP 200. Run streams included one or two wiki queries and the matching file reads. Both runs cleaned up temporary files. No public server started.
