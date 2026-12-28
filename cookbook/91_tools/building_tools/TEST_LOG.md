# Test log

## 28 December 2026 · Catalog paths

**PASS** Imported the following scripts with network access blocked and API keys unset in development and demo Python. Checked the guide links and command paths. No live services were tested. Earlier provider checks are in the [chapter log](../TEST_LOG.md).

[agent_dependencies.py](agent_dependencies.py), [async_generator_tool_with_pydantic_args.py](async_generator_tool_with_pydantic_args.py), [calculator_tools.py](calculator_tools.py), [custom_tool_events.py](custom_tool_events.py), [custom_tools.py](custom_tools.py), [direct_invocation.py](direct_invocation.py), [python_function_as_tool.py](python_function_as_tool.py), [sleep_tools.py](sleep_tools.py).

Ran [direct_invocation.py](direct_invocation.py) without a key. Both sync and async calls returned the London forecast and a dictionary containing 18 degrees Celsius. The batch preview selected only this script.
