# External memory providers

Use the [demo environment](../../../scripts/demo_setup.sh) and install the SDK for your example in that environment. Use dedicated test accounts containing only sample data. Running a model sends recalled facts to OpenAI and can incur charges.

| Example | Package and setup | Data and side effects |
| --- | --- | --- |
| [inspeximus](inspeximus_integration.py) | `inspeximus` | Correct and revert a key in a fresh temporary JSON file. Only `--run` uses OpenAI |
| [Mem0](mem0_integration.py) | `mem0ai`, `MEM0_API_KEY` | Writes sample facts for `agno-cookbook-concert` with `--seed`. Reads the first ten results for that user |
| [Membase](membase_integration.py) | `unibaseio-membase`, `MEMBASE_API_KEY` scoped to one test Memory | Writes two notes with `--seed`. Search can include other facts accessible to the key |
| [Mnemoverse](mnemoverse_integration.py) | `mnemoverse`, `MNEMOVERSE_API_KEY` | Writes three notes with `--seed`. Reads the ten newest notes under `agno-cookbook`. Selecting helpful notes changes their ranking |
| [Zep](zep_integration.py) | `zep-cloud`, `ZEP_API_KEY` | Initializing the toolkit can create a user and thread. `--seed` adds two messages. The agent can read context and search |
| [Memori](memori_integration.py) | `memori`, `sqlalchemy`, `OPENAI_API_KEY` | Makes two model requests and stores conversation data in `tmp/memori_agno.db` or `DATABASE_PATH`. Background processing can delay recall |

## Try a temporary store

With `inspeximus` installed, run this from the repository root. Look for
`db-7.example` after the correction and `db-3.example` after the revert.
Only add `--run` if you want to send the recalled facts to OpenAI.

```bash
python cookbook/14_memory/05_integrations/inspeximus_integration.py
```

## Try Mem0

Run from the repository root. The first command writes to Mem0. Records persist and repeating the command may add duplicate facts.

```bash
.venvs/demo/bin/python cookbook/14_memory/05_integrations/mem0_integration.py --seed
```

Wait for the service to process the sample. Set `OPENAI_API_KEY`, then run the script without the flag. Look for the city and concert preference in the answer. Repeat the read to check recall without submitting the sample again.

```bash
.venvs/demo/bin/python cookbook/14_memory/05_integrations/mem0_integration.py
```

## Try another provider

Choose one script and follow its setup in the table. Add `--seed` on the first
run to write the sample. Wait for processing, then run the command below to
read it with `OPENAI_API_KEY` set. In the Mnemoverse prompt, leave the selection
blank to skip feedback.

```bash
python cookbook/14_memory/05_integrations/membase_integration.py
python cookbook/14_memory/05_integrations/mnemoverse_integration.py
python cookbook/14_memory/05_integrations/zep_integration.py
```

## Try Memori

Set `OPENAI_API_KEY` and choose an unused SQLite file with `DATABASE_PATH` to isolate the sample. From the repository root, run the following commands. Model calls may incur charges and background processing may send additional requests.

```bash
uv pip install --python .venvs/demo/bin/python memori openai sqlalchemy
.venvs/demo/bin/python cookbook/14_memory/05_integrations/memori_integration.py
```

The same OpenAI client handles both calls. Check that the second reply mentions Python and the morning. Change the sample schedule, then try a new database. Local conversation history can supply the answer before background fact extraction finishes. The database persists after exit.

## Historical example

The [archived Dakera client](https://github.com/agno-agi/agno/blob/8f36eaf2d18e91afa7b327eec66a3cd3685dcb87/cookbook/11_memory/integrations/dakera_integration.py) predates the server's authentication, storage and recall API changes. Its self-hosted store still sent recalled facts to OpenAI. For a runnable local alternative, try [direct memory operations](../00_quickstart/edit_profile.py). See [other integrations](../../92_integrations/README.md) for the SurrealDB examples.
