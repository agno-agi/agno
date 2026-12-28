# Perplexity

Set `PERPLEXITY_API_KEY` for an account with access to `sonar-pro`. Activate your environment and run the commands from the repository root. Hosted requests can incur charges.

## Write a short story

```bash
uv pip install -e libs/agno openai
python cookbook/90_models/perplexity/basic.py
```

The default streams a single story. Use `--async` for the asynchronous client, `--no-stream` for a complete reply, or both. Change the setting and compare the ending.

## Search recent headlines

Ask Sonar Pro to search recent US headlines. Compare the dates and open the two source links. Set `--month` to expand the search from a day to a month. The script passes both search controls through `request_params` to Sonar.

```bash
python cookbook/90_models/perplexity/web_search.py
python cookbook/90_models/perplexity/web_search.py --month
```

## Validate a movie pitch

Generate a mystery set in New York. Check the printed JSON for its setting, characters and ending.

```bash
python cookbook/90_models/perplexity/structured_output.py
```

## Search a recipe

Set `OPENAI_API_KEY` for embeddings. Index a short recipe in a temporary LanceDB directory. Check for an 11-minute simmer and lime zest added after turning off the heat. Agno adds the retrieved recipe to the prompt. Both embedding and model calls can incur charges.

```bash
uv pip install lancedb
python cookbook/90_models/perplexity/knowledge.py
```

## Memory across sessions

Set `OPENAI_API_KEY` for memory extraction. Sonar answers the user and summarizes each session. The OpenAI memory model also receives the conversation. Check that the dinner request recalls a preference from lunch. SQLite data lasts for one run. Both services can incur charges.

```bash
uv pip install sqlalchemy
python cookbook/90_models/perplexity/memory.py
```

## Decisions API

Choose an account with access to `pplx-decider-latest`. The [first example](decisions.py) sends three questions about a checkout outage in a single request. Compare the urgency probability, team and severity rating.

```shell
python cookbook/90_models/perplexity/decisions.py
```

The [agent example](decisions_agent.py) routes a duplicate charge. Compare the fields on the filled ticket with the probabilities in `run.decisions`.

```shell
python cookbook/90_models/perplexity/decisions_agent.py
```

## Limit retries

The [retry example](retry.py) asks for a workshop title. It disables SDK retries and lets Agno retry temporary errors after one, two and four seconds. Add `--no-retries` to allow a single attempt.

```bash
python cookbook/90_models/perplexity/retry.py sonar-pro
```
