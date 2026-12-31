# Structured input and output for teams

Validate a brief locally, then try changing the type of answer a team returns.

## Check a research brief without an API key

From the repository root in an activated environment, run

```bash
uv pip install -e libs/agno
python cookbook/03_teams/03_structured_input_output/input_schema.py --validate-only
```

The validated JSON includes the default `include_recent_only` setting. Add `--max-sources 2` to see why the brief fails validation. The allowed range is 3 to 20. This check does not start a team or contact search services.

## Override the output for one run

Run from the repository root in an activated environment with `OPENAI_API_KEY` set. Each example can send multiple paid requests to OpenAI. Use sample data. The table lists other services the tools can contact.

```bash
uv pip install -e libs/agno openai
python cookbook/03_teams/03_structured_input_output/output_schema_override.py
```

The first call asks for a book. The next call returns the author using the team’s default schema. Change the publication year in the note. Look for the new year in the book line and the same age in the author line.

## Choose an example

Install `ddgs` for web search or `yfinance` for Yahoo Finance. The parser and output model examples use `gpt-5-mini` for the second model. All examples use `gpt-6.1-terra` for the team leader.

| Example | What to try | Other services |
| --- | --- | --- |
| [Input formats](input_formats.py) | Add `strings` to send two strings or `conversation` to ask a follow-up. | None |
| [Pydantic input](pydantic_input.py) | Pass a typed request directly to the researcher. | Hacker News |
| [Input schema](input_schema.py) | Validate a dictionary before broadcasting. Use `--model-input` to construct the model first. | Hacker News and web search |
| [Expected output](expected_output.py) | Ask for three sections in plain text. | None |
| [Schema override](output_schema_override.py) | Change the schema for just one team run. | None |
| [Pydantic output](pydantic_output.py) | Read named fields from a typed report. | Web search |
| [JSON schema](json_schema_output.py) | Read the same fields as dictionary keys. | Web search |
| [Routed responses](response_as_variable.py) | Format each member's result by type. Pass `AAPL MSFT` to run two requests per symbol. | Yahoo Finance |
| [Structured streaming](structured_output_streaming.py) | Read the nested report on completion. Use `--async` for the async stream. | Yahoo Finance |
| [Parser model](parser_model.py) | Extract trail details from an itinerary. | None |
| [Output model](output_model.py) | Give the final writing model its own instructions. | Web search |

To send the validated brief to both researchers, install the search dependency and run

```bash
uv pip install ddgs
python cookbook/03_teams/03_structured_input_output/input_schema.py --model-input
```

## Read the final result

To use the team's answer in your own program, replace the final `team.print_response(...)` in [input_schema.py](input_schema.py) with these lines inside the main block.

```python
result = team.run(input=brief)
result.raise_for_status()
print(result.content)
```

This validates the input and returns an answer as text. To read a typed answer instead, see [structured_output_streaming.py](structured_output_streaming.py). Wait for the team's `RunCompletedEvent` before accessing `event.content.quote` and `event.content.news`. The team can stream progress events even if the model returns its structured report in one response.
