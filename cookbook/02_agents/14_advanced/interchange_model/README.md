# Switch models in a conversation

Start with [a saved Chat Completions exchange](openai_chat_responses.py).
It needs a single OpenAI key. The remaining examples switch models on one
agent and keep the conversation in memory. No database server is needed.

Install the packages for your example and use the credentials below. Each
provider receives conversation history, including previous tool results.
Model calls can incur charges. The temperatures come from a local Python
function and stay the same across runs.

| Example | Packages in addition to Agno | Credentials |
| --- | --- | --- |
| [Continue a Chat Completions exchange with Responses](openai_chat_responses.py) | `openai` | Set `OPENAI_API_KEY`. |
| [Switch between OpenAI Responses and Claude](openai_claude.py) | `openai anthropic` | Set `OPENAI_API_KEY` and `ANTHROPIC_API_KEY`. |
| [Switch between OpenAI Responses and Gemini](openai_gemini.py) | `openai google-genai` | Set `OPENAI_API_KEY` and `GOOGLE_API_KEY`. |
| [Switch between Claude and Gemini](claude_gemini.py) | `anthropic google-genai` | Set `ANTHROPIC_API_KEY` and `GOOGLE_API_KEY`. |
| [Compare forecasts across four providers](all_providers.py) | `openai "anthropic[bedrock]" boto3 google-genai` | Set `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` and `GOOGLE_API_KEY`. For Claude on Amazon Bedrock set `AWS_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` and, for temporary credentials, `AWS_SESSION_TOKEN`. Use a region and identity with access to the configured model. |

From the repository root, run one of the following examples.

```bash
.venvs/demo/bin/python cookbook/02_agents/14_advanced/interchange_model/openai_chat_responses.py
.venvs/demo/bin/python cookbook/02_agents/14_advanced/interchange_model/openai_claude.py
.venvs/demo/bin/python cookbook/02_agents/14_advanced/interchange_model/all_providers.py
```

## What to look for

A saved exchange supplies the Paris temperature and its original tool call. The Responses agent looks up London. Look for Paris at 18 C, London at 12 C and a difference of 6 C. Change the London sample to try a warmer day.

With two providers, the agent keeps one in-memory session while the model changes. Each turn prints the model name and question. Look for Tokyo at 25 C, Paris at 18 C and London at 12 C in the final ranking. Change a sample to check that the ranking follows it.

In [all_providers.py](all_providers.py), the final request needs four earlier
turns. Try lowering `num_history_runs` to three. Which reading disappears?
The OpenAI model uses `store=False` so Agno sends the conversation history
from the session when returning from another provider.
