# LiteLLM

Use the LiteLLM Python SDK to call the provider named by a model ID. For a local proxy, see [LiteLLM OpenAI](../litellm_openai/README.md).

Start in the Agno repository root with a virtual environment active. Leave `LITELLM_API_KEY` unset. It overrides provider-specific credentials and could send the wrong key when you switch providers. Each hosted request can incur charges.

## Start with GPT

Set `OPENAI_API_KEY` for an account with access to GPT-6.1 Terra. Run [basic_gpt.py](basic_gpt.py) and check that the story has two sentences. The `openai/` prefix selects the provider. Setting `temperature=None` and `top_p=None` omits sampling options the model may reject.

```sh
uv pip install -U agno "litellm>=1.83.0" openai
python cookbook/90_models/litellm/basic_gpt.py
```

## Change the provider

- [Hugging Face](basic.py) uses `HUGGINGFACE_API_KEY` with inference permission for a provider serving `openai/gpt-oss-120b`. If you also set `HF_TOKEN`, check that it has the same access. Look for two books and one reason for each.
- [Claude](append_trailing_user_message.py) uses `ANTHROPIC_API_KEY`. The sample conversation ends with an assistant message. The adapter appends a final user message so Claude can continue. Expect 42. Omit `--follow-up` to use `continue`.
- [DeepSeek](reasoning_agent.py) uses `DEEPSEEK_API_KEY` for DeepSeek V4 Flash. Look for an explanation of why 9.90 is greater than 9.11. Reasoning events appear if the provider returns them.

Run only the command for the provider you configured.

```sh
python cookbook/90_models/litellm/basic.py --async --stream
python cookbook/90_models/litellm/append_trailing_user_message.py --follow-up "Give only the number."
python cookbook/90_models/litellm/reasoning_agent.py
```

## Call a tool

The remaining examples use `OPENAI_API_KEY`. A tool result can trigger a second paid request. The [local ticket tool](tool_use.py) returns a fixed price. Check the total for three tickets, then change the price.

```sh
python cookbook/90_models/litellm/tool_use.py
```

The [quote example](stock_price.py) sends a ticker to Yahoo Finance. Check the symbol and price. Data can be delayed.

```sh
uv pip install yfinance
python cookbook/90_models/litellm/stock_price.py --async
```

These two examples and the Hugging Face example accept `--stream` and `--async`. Use either flag or combine them. With no flags, each waits for the full answer synchronously.

## Inspect the response

| Script | What to try |
| --- | --- |
| [structured_output.py](structured_output.py) | Compare two requests with the same movie script schema. The first asks for a JSON object. The second sends the schema. Choose a model that accepts both formats. |
| [metrics.py](metrics.py) | Check available seats with a local tool. Compare tokens for the tool request and answer with the run total. |
| [retry.py](retry.py) | Supply a provider-prefixed ID such as `python cookbook/90_models/litellm/retry.py openai/gpt-6.1-terra`. Add `--no-retries` to disable Agno retries. LiteLLM can also retry requests. |
| [memory.py](memory.py) | Inspect two turns of a story as the history grows. Closing the script discards the conversation. |

## Add context

[SQLite history](db.py) keeps the workshop details between two turns. Change the room in the first prompt and check the follow-up. The temporary database disappears on exit.

```sh
uv pip install sqlalchemy
python cookbook/90_models/litellm/db.py
```

[Recipe search](knowledge.py) also sends the recipe and question to OpenAI for embeddings. These can incur additional charges. Check for 11 minutes of simmering and lime zest after the heat is off. The LanceDB index is temporary.

```sh
uv pip install lancedb
python cookbook/90_models/litellm/knowledge.py
```

## Send a file

Review the [sample files](../../11_knowledge/testing_resources/) first. Use only data you can share with OpenAI. The image and local PDF examples use GPT-5.6 Luna. The recording uses `gpt-audio`. Confirm the selected model supports your input type. A follow-up can send the file again in the history.

| Script | What to check |
| --- | --- |
| [image_agent.py](image_agent.py) and [image_agent_bytes.py](image_agent_bytes.py) | Compare the total on the same receipt provided by path or bytes. |
| [audio_input_agent.py](audio_input_agent.py) | Check the transcript and one-sentence summary against the sample MP3. |
| [pdf_input_bytes.py](pdf_input_bytes.py) and [pdf_input_local.py](pdf_input_local.py) | Check two skills against the CV. The path example asks a follow-up interview question. |
| [pdf_input_url.py](pdf_input_url.py) | Download a public recipe PDF once. Compare the ingredients with the shopping list in the second answer. |

```sh
python cookbook/90_models/litellm/image_agent_bytes.py
```
