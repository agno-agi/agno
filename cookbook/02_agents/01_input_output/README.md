# Agent input and output

Run from the Agno repository root in an activated virtual environment. Set `OPENAI_API_KEY` privately. Provider requests can incur charges. Use sample data you have permission to send.

## Validate the input

```bash
uv pip install -e libs/agno openai
python cookbook/02_agents/01_input_output/input_schema.py
python cookbook/02_agents/01_input_output/input_schema.py --model-input
```

[Check a research request](input_schema.py) using a dictionary or a Pydantic model. The agent reads stories from the public Hacker News API. Try `--sources 0` to see the validation error before any provider request.

## Shape the answer

```bash
python cookbook/02_agents/01_input_output/output_schema.py
python cookbook/02_agents/01_input_output/output_model.py
python cookbook/02_agents/01_input_output/parser_model.py
```

- [Output schema](output_schema.py) constrains the news summary to a typed object. Change the bulletin and compare the JSON.
- [Output model](output_model.py) asks a second model to write the final recipe using the conversation and pantry tool result.
- [Parser model](parser_model.py) sends the first answer to a second model to extract a trip plan. Check the park name and number of days.

The last two require access to both `gpt-5-mini` and `gpt-6.1-terra` and make extra model calls.

## Suggest follow-up questions

```bash
python cookbook/02_agents/01_input_output/followup_suggestions.py
python cookbook/02_agents/01_input_output/followup_suggestions_streaming.py
```

Compare [the completed result](followup_suggestions.py) with [the asynchronous stream](followup_suggestions_streaming.py). Each asks for three suggestions in an additional call. The streaming example uses `gpt-5-mini` for that step.

## Read and save the result

[Expected Output](expected_output.py) · Look for five numbered checks. Change five to three and compare the reply. The model can miss this target. Use `output_schema` when your program needs to validate the result.

```bash
python cookbook/02_agents/01_input_output/expected_output.py
```

[Input Formats](input_formats.py) · The model receives a public photo URL and a question about the buildings. Try asking about the sky. Use only images you can share with the provider.

```bash
python cookbook/02_agents/01_input_output/input_formats.py
```

[Response as a Variable](response_as_variable.py) · The program checks the status and prints the subject above the original body. Change the venue in the sample email. Nothing is sent.

```bash
python cookbook/02_agents/01_input_output/response_as_variable.py
```

[Save to a File](save_to_file.py) · Run twice and compare the two Markdown files in `tmp/guides/`. The files persist after the script exits. Agno can write error text before you check the status. The script stages each response in a temporary folder and keeps the file only after a successful run and a matching readback. Change the question to save a different guide.

```bash
python cookbook/02_agents/01_input_output/save_to_file.py
```

[Streaming](streaming.py) · Watch the kitchen analogy appear. Set `stream=False` to display the answer after the request finishes.

```bash
python cookbook/02_agents/01_input_output/streaming.py
```

## Check a stock quote

Yahoo Finance receives the ticker symbols. Quotes may be delayed.

- [Validate the quote](structured_quote.py). The schema rejects a missing price on an available quote and a price on an unavailable quote. Python calculates the cost of ten shares only when a price is present. A valid format alone cannot confirm the price.
- [Validate a research request](typed_research_request.py). Compare the two reports, then try an invalid ticker to trigger validation.

```bash
uv pip install yfinance
python cookbook/02_agents/01_input_output/structured_quote.py
python cookbook/02_agents/01_input_output/typed_research_request.py
```
