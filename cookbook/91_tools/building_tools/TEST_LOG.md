# Test log

## 31 December 2026 · Offline checks

### tool_progress.py

**Status:** PASS

**Description:** Ran resize_images with a recorder for progress messages and skipped the simulated delays.

**Result:** The tool reported three updates for three images. No model was called.

---

### tool_progress.py

**Status:** PASS

**Description:** Ran `cookbook/91_tools/building_tools/tool_progress.py` with `gpt-5.6-luna`. The agent called `resize_images` for 3 images, and the tool reported its progress once per image with `report_tool_progress`. Run on 2026-12-29.

**Result:** The stream printed "Resizing image 1 of 3", "2 of 3" and "3 of 3" as `ToolCallUpdated` events before `ToolCallCompleted` ("Resized 3 images to 200x200 thumbnails."). The run's tool call kept the last progress: status `working`, message "Resizing image 3 of 3", data `{"done": 2, "total": 3}`.

---

## 28 December 2026 · Catalog paths

**PASS** Imported the following scripts with network access blocked and API keys unset in development and demo Python. Checked the guide links and command paths. No live services were tested. Earlier provider checks are in the [chapter log](../TEST_LOG.md).

[agent_dependencies.py](agent_dependencies.py), [async_generator_tool_with_pydantic_args.py](async_generator_tool_with_pydantic_args.py), [calculator_tools.py](calculator_tools.py), [custom_tool_events.py](custom_tool_events.py), [custom_tools.py](custom_tools.py), [direct_invocation.py](direct_invocation.py), [python_function_as_tool.py](python_function_as_tool.py), [sleep_tools.py](sleep_tools.py).

Ran [direct_invocation.py](direct_invocation.py) without a key. Both sync and async calls returned the London forecast and a dictionary containing 18 degrees Celsius. The batch preview selected only this script.
