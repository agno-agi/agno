# Test Log

### toolkit_per_tool_instructions.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/91_tools/tool_decorator/toolkit_per_tool_instructions.py` in development and demo with scripted model responses. Combine a standalone function with two toolkit methods to plan seating.

**Result:** The three instructions reached the model. The tool results were 48, 41 and 7.

---

### stop_after_tool_call.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/91_tools/tool_decorator/stop_after_tool_call.py` in development and demo with scripted model responses. End a run when the decorated function returns a gate.

**Result:** Gate B12 appeared with no second model call.

---

### tool_decorator_on_class_method.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/91_tools/tool_decorator/tool_decorator_on_class_method.py` in development and demo with scripted model responses. Count the seats and open the workshop tables.

**Result:** The methods used the same table count. The last announcement ended the second run.

---

### tool_decorator.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/91_tools/tool_decorator/tool_decorator.py` in development and demo with scripted model responses and simulated data sources. Yield one Hacker News headline at a time.

**Result:** The synchronous generator read only the first two items and passed both titles to the model.

---

### async_tool_decorator.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/91_tools/tool_decorator/async_tool_decorator.py` in development and demo with scripted model responses and simulated data sources. Use an async generator to stream Hacker News titles.

**Result:** The async generator fetched two items and sent both titles to the model.

---

### tool_decorator_with_hook.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/91_tools/tool_decorator/tool_decorator_with_hook.py` in development and demo with scripted model responses and simulated data sources. Wrap a headline lookup in a timing hook.

**Result:** The hook printed elapsed time and returned both sample titles.

---

### tool_decorator_with_instructions.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/91_tools/tool_decorator/tool_decorator_with_instructions.py` in development and demo with scripted model responses and simulated data sources. Give the model directions for citing Hacker News.

**Result:** The request included the tool instructions and its public name. Both story links reached the model.

---

### cache_tool_calls.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/91_tools/tool_decorator/cache_tool_calls.py` in development and demo with scripted model responses and simulated data sources. Reuse two headlines across identical requests.

**Result:** Two requests produced two identical results and one headline lookup per fresh directory.

---

### tool_decorator.py

**Status:** PASS (local, 2026-12-25)

**Description:** Limit the streamed headlines to two.

**Result:** The HTTP fixture provided three IDs. The generator loaded only the first two stories and the next model request contained the titles. Verified with the development and demo interpreters with external connections blocked.

---
