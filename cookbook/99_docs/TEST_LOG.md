# Documentation guide runs

### 99_docs/related.json and INDEX.md

**Status:** PASS (offline, 24 December 2026)

**Description:** Moved the existing guide mappings into a data file and checked that the index was unchanged. Added 47 AgentOS routes, 11 state guides and one approvals overview. Regenerated the index from the pinned docs.

**Result:** All 53 generator tests passed, including validation of the checked-in links. All 2,030 route associations matched the local docs proposals. The new links also resolved without the 59 corresponding fallback entries. These checks cover script paths and example code. They do not exercise live services.

---

24 December 2026 · Agno 3.3.6 · Live OpenAI runs with temporary local storage.
The servers ran on separate loopback ports. Both returned a healthy status and
listed the expected agent in `/config`. Each received one non-streaming request
to `POST /agents/{agent_id}/runs` and shut down cleanly.

### sorting_hat.py

**Status:** PASS

**Description:** Ran `python cookbook/99_docs/sorting_hat.py` with the three sample files.

**Result:** The response proposed a folder structure covering ideas.md, itinerary.md and receipts.csv.

---

### workbench.py

**Status:** PASS

**Description:** Ran `python cookbook/99_docs/workbench.py` and asked when the return train leaves and how much lunch cost.

**Result:** The agent listed and read the sample files. It answered 17:10 and £12, citing itinerary.md and receipts.csv. This check covered file access and one response. It did not test memory across sessions.

---

### agno_assist.py

**Status:** PASS

**Description:** Ran `python cookbook/99_docs/agno_assist.py` and asked how to set up a basic agent with a link to the docs.

**Result:** The agent called `search_docs` via MCP and included an Agno documentation link. The generated code in its answer was not executed.

---

### 99_docs/INDEX.md

**Status:** PASS (offline, 24 December 2026)

**Description:** Checked 45 inline examples against their existing cookbook scripts at `30154b8393`. Compared Python syntax trees after removing module docstrings and lifting the main guard. Four blocks appeared inside other documentation components.

**Result:** All 45 guides resolved to one active script each. They are listed as related guides because they do not declare a source. The index check passed against the pinned docs revision and all 52 generator tests passed. This check verified the mapping only. Other code blocks on a guide page can cover separate tasks.
