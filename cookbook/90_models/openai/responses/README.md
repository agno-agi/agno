# OpenAI Responses

Install `openai`, set `OPENAI_API_KEY` and run commands from the repository root in the [demo environment](../../../README.md). Each script contacts a provider and can incur charges. Confirm model and tool access for your project.

```bash
.venvs/demo/bin/python cookbook/90_models/openai/responses/structured_output.py
```

Compare the three typed movie pitches. JSON mode requests a JSON object. Strict and guided modes send the schema with different strictness settings. The script makes three requests. Change the setting in the prompt and rerun.

## Try another request

| Example | What to look for |
| --- | --- |
| [Service tier](agent_flex_tier.py) | See a streamed story with the Flex tier. This requires a model and project that support Flex. |
| [Reasoning effort](reasoning_effort.py) | The bulb’s temperature helps identify the switch. Compare `xhigh` with `high`. |
| [Cited research](deep_research_agent.py) | Inspect the dates and sources. The built-in web search has a one-call budget. |
| [Save a web report](websearch_builtin_tool.py) | Open the printed path to `news.md` under a new temporary folder. The file remains after exit. |
| [Structured output with tools](structured_output_with_tools.py) | Install `ddgs`. Check whether the setting uses a landmark found by the external search tool. |
| [GPT-5](tool_use_gpt_5.py) and [o3](tool_use_o3.py) | Install `yfinance`. Both examples can send the ticker to Yahoo Finance. Quotes can be delayed. Set `cache_results=False` to bypass the tool cache. |

## Local files

Only send samples you can share with OpenAI. The [file path](image_agent.py) and [byte input](image_agent_bytes.py) examples use the same JPEG in [the sample folder](../../../11_knowledge/testing_resources/). Compare the items and total. The [local PDF](pdf_input_local.py) example sends a sample résumé and asks a follow-up without attaching the file again.

## Store responses without automatic chaining

`stored_responses_without_chaining.py` uses `store=True` to keep responses in
OpenAI's response logs and `use_previous_response_id=False` to send the context
assembled by Agno on every request. Agno's history limits and current instructions
therefore control the request even when prior messages contain response IDs.

```python
model=OpenAIResponses(
    id="gpt-5.6-luna",
    store=True,
    use_previous_response_id=False,
)
```

The option defaults to `True`, preserving automatic chaining for supported
reasoning models when `store` is not `False`. Setting `store=False` continues to
disable provider response storage and automatic chaining. History must still be
enabled on the agent if it should include previous turns.

When automatic chaining is disabled, Agno also preserves and replays encrypted
reasoning alongside tool calls. Low-level `request_params` overrides retain their
existing precedence; leave `previous_response_id` unset there when using this option.

See [OpenAI's conversation state guide](https://developers.openai.com/api/docs/guides/conversation-state)
for response storage and manual history management.

## Chat history

Use a temporary SQLite database to keep a workshop conversation together. Change the room in the first prompt and check the answer to the second.

```shell
uv pip install sqlalchemy
python cookbook/90_models/openai/responses/db.py
```

## Recipe search

Set `OPENAI_API_KEY` for the OpenAI embedder. Embedding and model requests can incur charges. The script indexes a short curry recipe in a temporary LanceDB folder. Change the cooking time and check the answer.

```shell
uv pip install lancedb openai
python cookbook/90_models/openai/responses/knowledge.py
```

## Memory across sessions

The agent uses saved preferences from one session in another. Memories and summaries can trigger extra model calls. The temporary SQLite database is removed when the script exits.

```shell
uv pip install sqlalchemy
python cookbook/90_models/openai/responses/memory.py
```

## Citations from a PDF and web search

The model reads a public recipe PDF and searches the web for a variation. Look for citations in the saved run before the temporary SQLite database closes.

```shell
uv pip install sqlalchemy
python cookbook/90_models/openai/responses/pdf_input_url.py
```

## Read a receipt or create an illustration

Set `OPENAI_API_KEY`. Both examples send paid requests. The first sends a sample receipt with a follow-up question. Change the number of diners and check the arithmetic. The second creates a new image file in the system temporary directory and prints the path.

```shell
python cookbook/90_models/openai/responses/image_agent_with_memory.py
python cookbook/90_models/openai/responses/image_generation_agent.py
```

## Compare image inputs and conversation storage

Set `OPENAI_API_KEY`. These examples send paid requests. The first sends the same sample receipt twice. Compare the totals when Agno infers the image type and when the script sets `image/jpeg` explicitly.

```shell
python cookbook/90_models/openai/responses/image_agent_file.py
python cookbook/90_models/openai/responses/zdr_reasoning_agent.py
```

The second uses three turns to plan seating. Agno replays the conversation from memory with `store=False`. That setting alone does not establish Zero Data Retention for an account. Change the initial guest count and check the final calculation.

## Verbosity and token usage

Install `openai` and set `OPENAI_API_KEY`. These examples make paid requests.

- Compare low and high verbosity on the same library question. Change the question to see how the level affects a different answer.
- Watch a story stream, then read the saved run's input, output and total token counts. Ask for a longer story and compare the numbers.
- Follow the token counts for a local tool call and the final answer. The tool reports 14 seats, so six bookings should leave eight.

```shell
python cookbook/90_models/openai/responses/verbosity_control.py
python cookbook/90_models/openai/responses/basic_stream_metrics.py
python cookbook/90_models/openai/responses/metrics.py
```
