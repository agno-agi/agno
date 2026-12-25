# Agent input and output

Run from the Agno repository root in an activated virtual environment. Set `OPENAI_API_KEY` privately. Provider requests can incur charges. Use sample data you have permission to send.

## Validate the input

```bash
uv pip install -e libs/agno openai
python cookbook/02_agents/02_input_output/input_schema.py
python cookbook/02_agents/02_input_output/input_schema.py --model-input
```

[Check a research request](input_schema.py) using a dictionary or a Pydantic model. The agent reads stories from the public Hacker News API. Add `--sources 0` to see validation fail before any provider request.

## Shape the answer

```bash
python cookbook/02_agents/02_input_output/output_schema.py
python cookbook/02_agents/02_input_output/output_model.py
python cookbook/02_agents/02_input_output/parser_model.py
```

- [Output schema](output_schema.py) constrains the news summary to a typed object. Change the bulletin and compare the JSON.
- [Output model](output_model.py) asks a second model to write the final recipe using the conversation and pantry tool result.
- [Parser model](parser_model.py) sends the first answer to a second model to extract a trip plan. Check the park name and number of days.

The last two require access to both `gpt-5-mini` and `gpt-6.1-terra` and make extra model calls.

## Suggest follow-up questions

```bash
python cookbook/02_agents/02_input_output/followup_suggestions.py
python cookbook/02_agents/02_input_output/followup_suggestions_streaming.py
```

Compare [the completed result](followup_suggestions.py) with [the asynchronous stream](followup_suggestions_streaming.py). Each asks for three suggestions in an additional call. The streaming example uses `gpt-5-mini` for that step.

## More examples

- [Expected output](expected_output.py) gives the model a hint about the response.
- [Input formats](input_formats.py) passes an image URL with text.
- [Response as a variable](response_as_variable.py) inspects the returned object.
- [Save to a file](save_to_file.py) writes the answer locally.
- [Streaming](streaming.py) displays the answer as it arrives.
