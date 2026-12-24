# TEST_LOG for cookbook/04_workflows/05_conditional_branching

### selector_media_pipeline.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Route a scene to an image or a video storyboard. Run `.venvs/demo/bin/python cookbook/04_workflows/05_conditional_branching/selector_media_pipeline.py` from the repository root.

**Result:** The default route sent the draft to the editor with no image calls. The image route wrote the exact test bytes once. An editor failure and an empty image result each failed the run. The image was available to the save step even though the router exposed no top-level images. Ran twice in both environments with scripted model replies and placeholder bytes. No image or video was generated.

---

Generated: 2026-02-08 16:39:09

### loop_in_choices.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. ┃ Jupyter, in particular, is exceptional for data visualization and ┃

---

### nested_choices.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. Completed in 2.8s

---

### router_basic.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. DEBUG ********************** TOOL METRICS **********************

---

### router_with_loop.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. DEBUG Creating new async OpenAI client for model gpt-5.6-luna

---

### selector_media_pipeline.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. DEBUG Running: generate_image(prompt=...)

---

### selector_types.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. Completed in 2.4s

---

### step_choices_parameter.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. Completed in 1.7s

---

### string_selector.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. Completed in 8.4s

---
