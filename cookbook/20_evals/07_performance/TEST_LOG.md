# performance test log

## 28 December 2026

### async_function.py through team_response_with_memory_simple.py

**Status:** PASS (offline)

**Description:** Exercised all eleven top-level examples with temporary state, local constructors and scripted provider responses.

**Result:** The replay covered repeated runs, missing records and failed requests. Timing values from simulated responses do not measure provider latency.

---

## 2026-12-24 · Results and failure cases

The development and demo environments used temporary directories with network access blocked. Imports ran without credentials. Model responses came from local transport fixtures. All model examples raised a run error on a simulated provider rejection. SQLite files stayed in the temporary directories. The 49 focused performance and reliability unit tests passed in each environment.

### [async_function.py](async_function.py)

**PASS** One awaited answer produced one timing sample. A rejected request raised a run error.

### [db_logging.py](db_logging.py)

**PASS** Two keyless runs stored distinct IDs and ten sample pairs each. The printed median came from the requested row. A missing record raised a clear error.

### [instantiate_agent.py](instantiate_agent.py)

**PASS** With no key, the benchmark collected ten runtime and ten allocation samples.

### [instantiate_agent_with_tool.py](instantiate_agent_with_tool.py)

**PASS** The constructed agent retained the sample weather tool. Both cities returned the expected fixture values. Ten samples of each metric required no model calls.

### [instantiate_team.py](instantiate_team.py)

**PASS** The benchmark reused one member, collected ten samples per metric and made no requests.

### [response_with_memory_updates.py](response_with_memory_updates.py)

**PASS** An actual memory tool call stored one memory. A separate run without a tool call printed zero for the fresh user.

### [response_with_storage.py](response_with_storage.py)

**PASS** The second request included the first answer in its context. Both requests disabled provider storage. SQLite retained two turns and the script printed the second answer.

### [team_response_with_memory_simple.py](team_response_with_memory_simple.py)

**PASS** The coordinator delegated to the weather member, which ran the local tool. The report showed peak allocations and the separate memory count changed from one to zero across fresh users.

### [simple_response.py](simple_response.py)

**PASS** One synchronous answer produced one timing sample. A rejected request raised a run error.

---

## 2026-12-24 · Earlier offline checks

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

### instantiate_agent.py

**Status:** PASS (local, 2026-12-25)

**Description:** Measure construction of ten agent instances after warmup.

**Result:** The example produced a performance summary without calling a provider. Verified with the development and demo interpreters with external connections blocked.

---
