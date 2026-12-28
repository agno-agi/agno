# Workflow router checks

## 28 December 2026 · Local replay

**PASS** · Checked all eight routers using the focused router tests and offline script runs. The media example used the storyboard branch. No image was generated.

## 24 December 2026 · Workflow checks

The development and demo environments used isolated directories with network access blocked.

### [string_selector.py](string_selector.py)

**PASS** Each of three tickets used its intended desk.

### [selector_types.py](selector_types.py)

**PASS** All four selector types returned the intended label.

### [nested_choices.py](nested_choices.py)

**PASS** Pickup skipped the estimate. Standard and express delivery returned three days and one day.

---

## Earlier checks

## 24 December 2026

Imported all seven scripts with credentials cleared. Ran every case twice in both development and demo. The first three scripts ran directly. For the others, the real workflow and tool execution used scripted model responses, Hacker News fixtures and a local substitute for the search backend. Live search, provider availability and answer quality were untested.

### string_selector.py

**Status:** PASS (offline)

**Description:** Route a support ticket by name. Run `.venvs/demo/bin/python cookbook/04_workflows/05_conditional_branching/string_selector.py`.

**Result:** Billing, account access and general support each returned the expected reply.

---

### nested_choices.py

**Status:** PASS (offline)

**Description:** Choose a single step or a sequence. Run `.venvs/demo/bin/python cookbook/04_workflows/05_conditional_branching/nested_choices.py`.

**Result:** Pickup skipped the estimate. Standard and express delivery printed three days and one day with the right units.

---

### selector_types.py

**Status:** PASS (offline)

**Description:** Compare four selector results. Run `.venvs/demo/bin/python cookbook/04_workflows/05_conditional_branching/selector_types.py`.

**Result:** The separate title and price matched the combined label from both paths.

---

### step_choices_parameter.py

**Status:** PASS (offline)

**Description:** Select editors from the available steps. Run `.venvs/demo/bin/python cookbook/04_workflows/05_conditional_branching/step_choices_parameter.py`.

**Result:** The writer received the facts and the reviewer received the draft. Each shorter request called only the selected editor.

---

### loop_in_choices.py

**Status:** PASS (offline)

**Description:** Choose a draft and a loop together. Run `.venvs/demo/bin/python cookbook/04_workflows/05_conditional_branching/loop_in_choices.py`.

**Result:** The first editor saw the draft and the second saw its revision. The draft route made one request and the quick reply made none.

---

### router_basic.py

**Status:** PASS (offline)

**Description:** Choose a research source. Run `.venvs/demo/bin/python cookbook/04_workflows/05_conditional_branching/router_basic.py`.

**Result:** A software topic used Hacker News. A train query used web search with a three-result limit. Both supplied the findings to the writer.

---

### router_with_loop.py

**Status:** PASS (offline)

**Description:** Stop researching after two links. Run `.venvs/demo/bin/python cookbook/04_workflows/05_conditional_branching/router_with_loop.py`.

**Result:** Two links ended the loop immediately. A repeated link led to another pass with the first result. A shortage stopped at the limit. A train query ran only the web search step before writing.

---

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

### selector_types.py

**Status:** PASS (local, 2026-12-25)

**Description:** Select a label by name, object, list and group.

**Result:** The individual modes printed the title or price. Both multi-step selections returned the combined label. Verified with the development and demo interpreters with external connections blocked.

---
