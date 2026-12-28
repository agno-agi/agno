# Compare framework construction

Each script builds an agent with a sample weather tool and reports runtime and peak Python allocations. It runs one warm-up, ten timing samples and ten separate allocation samples. The constructors that require credentials receive an unused placeholder. The scripts make no model requests.

Use the separate comparison environment. Review [the setup script](../../../../scripts/perf_setup.sh) before running it. The script replaces any existing `.venvs/perfenv` and installs the optional frameworks. Use a dedicated environment. Run these commands from the repository root.

For an offline comparison, keep provider keys unset and disable framework telemetry before running the examples.

```bash
export OTEL_SDK_DISABLED=true CREWAI_DISABLE_TELEMETRY=true
export HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 LITELLM_LOCAL_MODEL_COST_MAP=True
```

```bash
.venvs/perfenv/bin/python cookbook/20_evals/07_performance/comparison/openai_agents_instantiation.py
```

Compare the median with [the Agno tool example](../instantiate_agent_with_tool.py) in the same environment. Constructors perform different amounts of work. For instance, LangGraph compiles a graph. Keep package versions fixed when comparing runs. The LangGraph example uses the LangGraph 1.x prebuilt agent and may print its deprecation warning.

## Examples

- [autogen_instantiation.py](autogen_instantiation.py) · Measure AutoGen agent construction with a local weather tool and no model requests.
- [crewai_instantiation.py](crewai_instantiation.py) · Measure CrewAI agent construction with a local weather tool and no model requests.
- [langgraph_instantiation.py](langgraph_instantiation.py) · Measure LangGraph agent construction with a local weather tool and no model requests.
- [openai_agents_instantiation.py](openai_agents_instantiation.py) · Measure OpenAI Agents SDK agent construction with a local weather tool and no model requests.
- [pydantic_ai_instantiation.py](pydantic_ai_instantiation.py) · Measure PydanticAI agent construction with a local weather tool and no model requests.
- [smolagents_instantiation.py](smolagents_instantiation.py) · Measure smolagents agent construction with a local weather tool and no model requests.
