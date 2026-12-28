# Test log

## 28 December 2026 · Catalog paths

**PASS** Imported the following scripts with network access blocked and API keys unset in development and demo Python. Checked the guide links and command paths. No live services were tested.

[add_tool_after_initialization.py](add_tool_after_initialization.py), [cache_tool_calls.py](cache_tool_calls.py), [complex_input_types.py](complex_input_types.py), [human_in_the_loop.py](human_in_the_loop.py), [include_exclude_tools.py](include_exclude_tools.py), [include_exclude_tools_custom_toolkit.py](include_exclude_tools_custom_toolkit.py), [session_state_tool.py](session_state_tool.py), [stop_after_tool_call.py](stop_after_tool_call.py), [stop_after_tool_call_dual_inheritance.py](stop_after_tool_call_dual_inheritance.py), [stop_after_tool_call_in_toolkit.py](stop_after_tool_call_in_toolkit.py).

## 25 December 2026 · Guide checks

Both development and demo ran in isolated directories. External requests were blocked and model responses were simulated where needed. Live services remain unverified.

### include_exclude_tools.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/91_tools/tool_configuration/include_exclude_tools.py`. Use a web lookup and a restricted calculator for a distance conversion.

**Result:** Verified the five permitted names, a simulated web lookup and division of 42.195 by two.

---

## 24 December 2026

Imported without API keys and ran the following examples twice in both environments with scripted model replies. Provider behavior and live data remain unverified.

### add_tool_after_initialization.py

**Status:** PASS (offline)

**Description:** Add a tool after the first question. Run `.venvs/demo/bin/python cookbook/91_tools/tool_configuration/add_tool_after_initialization.py`.

**Result:** The first request carried no tools. The second exposed only get_weather, returned the forecast and ended without another model call.

---

### stop_after_tool_call_in_toolkit.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/91_tools/tool_configuration/stop_after_tool_call_in_toolkit.py` in development and demo with scripted model responses. Let the agent check availability before it books a seat.

**Result:** The model received the available count of eight. The reservation returned seven seats left directly.

---

### stop_after_tool_call_dual_inheritance.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/91_tools/tool_configuration/stop_after_tool_call_dual_inheritance.py` in development and demo with scripted model responses. Use inherited settings to switch a sample display from a grid to a list.

**Result:** The view changed from grid to list in one model request.

---

### stop_after_tool_call.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/91_tools/tool_configuration/stop_after_tool_call.py` in development and demo with scripted model responses and simulated data sources. Show the search tool’s response without a model summary.

**Result:** One simulated search returned a sample title and URL with no further model request.

---

### cache_tool_calls.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/91_tools/tool_configuration/cache_tool_calls.py` in development and demo with scripted model responses and simulated data sources. Reuse a stock price while keeping news searches fresh.

**Result:** Two market reports used one simulated price lookup and two independent news searches per fresh directory.

---

### complex_input_types.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/91_tools/tool_configuration/complex_input_types.py` in development and demo with scripted responses and no network access.

**Result:** The tool received validated Python objects and printed the assignee, skills, priority and date.

---

### human_in_the_loop.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/91_tools/tool_configuration/human_in_the_loop.py` in development and demo with scripted responses and no network access.

**Result:** Blank input and n stopped the lookup with a visible message. Both y and Yes fetched two sample headlines.

---

### include_exclude_tools.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/91_tools/tool_configuration/include_exclude_tools.py` in development and demo with scripted responses and no network access.

**Result:** The request offered five functions. The agent divided the sample race distance by two after one simulated search.

---

### include_exclude_tools_custom_toolkit.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/91_tools/tool_configuration/include_exclude_tools_custom_toolkit.py` in development and demo with scripted responses and no network access.

**Result:** Only lookup reached the model. The sample profile remained in memory.

---

### session_state_tool.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/91_tools/tool_configuration/session_state_tool.py` in development and demo with scripted responses and no network access.

**Result:** Three calls in one session showed Paris, Berlin and an empty last answer in order.

---
