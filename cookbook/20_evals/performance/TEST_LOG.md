# performance test log

## 2026-12-24 · Offline checks

Used the demo environment with a temporary working directory, network access blocked and provider keys unset. Paid paths used simulated model responses. Database writes stayed in temporary SQLite files.

### [async_function.py](async_function.py)

**PASS** One awaited answer produced a runtime sample.

### [db_logging.py](db_logging.py)

**PASS** Two runs persisted two performance records in temporary SQLite.

### [instantiate_agent.py](instantiate_agent.py)

**PASS** Local agent construction returned timing and memory statistics.

### [instantiate_agent_with_tool.py](instantiate_agent_with_tool.py)

**PASS** Local agent construction with a tool returned timing and memory statistics.

### [instantiate_team.py](instantiate_team.py)

**PASS** Team construction reused the member and reported timing and memory statistics.

### [response_with_memory_updates.py](response_with_memory_updates.py)

**PASS** The response and memory tool completed with temporary SQLite and no warm-ups.

### [response_with_storage.py](response_with_storage.py)

**PASS** Two turns completed with shared SQLite session state.

### [simple_response.py](simple_response.py)

**PASS** Exactly one model fixture request produced the timing sample.

### [team_response_with_memory_and_reasoning.py](team_response_with_memory_and_reasoning.py)

**PASS** Two memory trials completed four coordinator turns. The reasoning tools were available.

### [team_response_with_memory_multi_user.py](team_response_with_memory_multi_user.py)

**PASS** Two concurrent users each completed one coordinator turn.

### [team_response_with_memory_simple.py](team_response_with_memory_simple.py)

**PASS** One coordinator response and its memory extraction completed.

---

## Earlier results

These results predate the current examples. Paths have been updated to the current layout.

> Tests not yet run. Run each file and update this log.

### async_function.py

**Status:** PENDING

**Description:** Benchmarks an async agent call path.

---

### db_logging.py

**Status:** PENDING

**Description:** Benchmarks runtime while persisting eval output to PostgreSQL.

---

### instantiate_agent.py

**Status:** PENDING

**Description:** Measures base agent instantiation cost.

---

### instantiate_agent_with_tool.py

**Status:** PENDING

**Description:** Measures instantiation cost for an agent configured with tools.

---

### instantiate_team.py

**Status:** PENDING

**Description:** Measures team object instantiation performance.

---

### response_with_memory_updates.py

**Status:** PENDING

**Description:** Benchmarks response path with memory updates enabled.

---

### response_with_storage.py

**Status:** PENDING

**Description:** Benchmarks response path with stored chat history.

---

### simple_response.py

**Status:** PENDING

**Description:** Baseline single-response runtime benchmark.

---

### team_response_with_memory_simple.py

**Status:** PENDING

**Description:** Benchmarks memory impact for a single-team scenario.

---

### team_response_with_memory_multi_user.py

**Status:** PENDING

**Description:** Benchmarks multi-user concurrent team memory behavior.

---

### team_response_with_memory_and_reasoning.py

**Status:** PENDING

**Description:** Benchmarks team memory growth with reasoning tools and large tool payloads.

---
