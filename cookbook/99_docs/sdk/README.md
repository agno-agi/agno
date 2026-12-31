# SDK guides

Run these commands from the repository root with an activated virtual environment. Keep the files together so the examples can import the same agent or team.

## Start with a local file

```bash
uv pip install -e "libs/agno[sqlite]"
python cookbook/99_docs/sdk/notes.py
```

Look for `releases/api.md` and the matching text. The note lives in `tmp/sdk-notes.db`. Run the script again to read the same note. Try changing the search term.

## Read a folder of sample files

Try the [setup guide](setup/) to propose a folder tree and ask a follow-up about travel costs.

## Extract and serve a package version

Set `OPENAI_API_KEY` for the remaining examples. Model calls and embeddings send sample data to OpenAI and can incur charges.

```bash
uv pip install -e "libs/agno[openai,os]"
python cookbook/99_docs/sdk/extract.py
python cookbook/99_docs/sdk/serve.py
```

Expect `agno 3.3.3` in the terminal. Open [the API docs](http://127.0.0.1:8001/docs) and try `POST /agents/{agent_id}/runs` with `agent_id` set to `package-extractor`, `message` set to `Installed agno==3.3.3` and `stream` set to `false`. Compare the two fields in the response with the terminal output. Stop the server with Ctrl+C.

## Look up a meeting

```bash
python cookbook/99_docs/sdk/meeting_notes.py
python cookbook/99_docs/sdk/stream_notes.py
python cookbook/99_docs/sdk/conversation.py
```

Look for Sam and the May 12 deadline. The stream shows when the agent calls the lookup tool. The follow-up uses the same session as the first question. Each invocation of `conversation.py` saves a new session in `tmp/sdk-meetings.db`.

## Review an API change

```bash
python cookbook/99_docs/sdk/review_team.py
python cookbook/99_docs/sdk/member_responses.py
python cookbook/99_docs/sdk/async_review.py
```

Compare the compatibility and migration reviews with the team's combined guide. The last script runs the reviewers concurrently. Try the same change in all three scripts.

## Follow data through a workflow

```bash
python cookbook/99_docs/sdk/summarize_logs.py
```

Compare the two errors selected by Python with the counts in the model's summary. Add another API error and look for the count to increase.

## Carry a preference across sessions

```bash
python cookbook/99_docs/sdk/memory.py
```

Check the saved memories before judging the second answer. The model decides whether to save the preference. Both sessions share one temporary SQLite database that goes away when the script exits.

## Filter a policy search

```bash
uv pip install chromadb
python cookbook/99_docs/sdk/trial_policy.py
```

The script embeds two short policies in memory and prints the onboarding rule about sample data. Change the search filter to `billing` to see the payment policy instead.
