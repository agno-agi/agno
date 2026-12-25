# Ask another model for feedback

An agent can send a question and optional context to one advisor with `ask_advisor` or poll several with `ask_all_advisors`. The advisor receives the brief and any included context. The primary model decides how to use the review.

## Run one example

Use an activated environment from the repository root. Install `agno openai` and set `OPENAI_API_KEY`. For Gemini, install `google-genai` and set `GOOGLE_API_KEY`. For Claude, install `anthropic` and set `ANTHROPIC_API_KEY`. Check access to each selected model. All providers can charge for requests. Use public examples because drafts and context cross provider boundaries.

```bash
python cookbook/91_tools/advisor_tools/01_basic.py
```

The [DNS example](01_basic.py) asks Gemini to check the role of the cache. Read the review and the final answer. Each example allows one tool call. Polling two advisors makes two separate model requests.

| Script | Extra providers | What to try |
| --- | --- | --- |
| [Compare reviews](02_multi_advisor.py) | Claude and Gemini | Change the team size and see which architectural tradeoffs change. |
| [Choose a reviewer](03_escalation.py) | Claude | GPT-5 mini picks Claude or GPT-6.1 Terra. Check how the solution treats intervals that share an endpoint. Read generated code before using it. |
| [Set a reviewer brief](04_custom_system_message.py) | Gemini | Omit the time zone from the sample maintenance notice. Does the reviewer catch it? |
| [Request reviews concurrently](05_async.py) | Claude and Gemini | Compare both reviews with the final explanation of a network partition. |

```bash
python cookbook/91_tools/advisor_tools/02_multi_advisor.py
python cookbook/91_tools/advisor_tools/03_escalation.py
python cookbook/91_tools/advisor_tools/04_custom_system_message.py
python cookbook/91_tools/advisor_tools/05_async.py
```

## Configuration

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `advisors` | `List[Union[Model, str]]` | required | Advisor models. Strings like `"openai:gpt-6.1-terra"` are resolved via `get_model` |
| `descriptions` | `Dict[str, str]` | `None` | Advisor id to description, shown to the agent so it can pick the right advisor |
| `system_message` | `str` | Built-in advisor prompt | System message sent to advisors. Set to `None` to send none |
| `instructions` | `str` | Built-in instructions | Override the toolkit instructions shown to the agent |
| `add_instructions` | `bool` | `True` | Whether to add the toolkit instructions to the agent |
| `ask_all_advisors` | `bool` | `True` | Whether to register the `ask_all_advisors` tool |

## Advisor IDs

Each advisor is listed by its model id (e.g. `gemini-3.7-flash`). If two advisors share a model id, the later one is listed as `provider:model-id`. Exact duplicates raise an error.
