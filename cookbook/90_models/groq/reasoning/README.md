# Groq reasoning

Set `GROQ_API_KEY` for the model. Requests may incur charges. Install the Python packages and run the examples from the repository root.

```shell
uv pip install agno groq openai lancedb
```

See [the Groq guide](../README.md) for other examples.

The file names retain older model names for existing links. The scripts select Qwen 3.6 or GPT-OSS. Check availability in your Groq account.

## Check a deadline with GPT-OSS

[The basic example](basic.py) asks whether a workshop fits into two hours. Three sessions and two breaks take 125 minutes, so the finish time should be 11:15. Try `--effort low`, `--effort medium` or `--effort high` one at a time. Add `--stream` to print the answer as it arrives.

```shell
python cookbook/90_models/groq/reasoning/basic.py --effort medium
```

## Check a workshop schedule

Two Qwen calls test whether the talks and breaks fit. The second receives the first stage’s text. Look for an 11:20 finish, five minutes past the deadline. Shorten one break and compare.

```shell
python cookbook/90_models/groq/reasoning/demo_deepseek_qwen.py
```

## Recipe search with Qwen

Set `OPENAI_API_KEY` for the OpenAI embedder. Embedding and model requests can incur charges. The script indexes a short curry recipe in a temporary LanceDB folder. Starting at 18:40, the agent should recommend turning off the heat at 18:51 before adding lime zest. Change the simmer time and check the answer.

```shell
python cookbook/90_models/groq/reasoning/demo_qwen_2_5_32B.py
```

## Combine three Yahoo Finance tools

GPT-OSS can request the current price, stock fundamentals and analyst recommendations. The script contacts Yahoo Finance. Quotes can be delayed. Check that all three sections have data or explain what was missing.

```shell
uv pip install yfinance
python cookbook/90_models/groq/reasoning/finance_agent.py
```
