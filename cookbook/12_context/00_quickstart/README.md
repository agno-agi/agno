# Query a local FAQ

Run these commands from the repository root in the [demo environment](../README.md).
The [FAQ provider](faq.py) uses a dictionary and works offline.

```bash
.venvs/demo/bin/python cookbook/12_context/00_quickstart/faq.py
.venvs/demo/bin/python cookbook/12_context/00_quickstart/faq.py "What are your hours?"
.venvs/demo/bin/python cookbook/12_context/00_quickstart/faq.py "What is the warranty?"
```

Look for the 30-day return policy, the weekday hours and a message that
the FAQ has no warranty entry. Add a new entry to `FAQ` and ask again.
The provider looks for a keyword in the question.

## Let the agent choose the tool

Install `openai` and set `OPENAI_API_KEY`. These two runs call OpenAI and can incur charges.

```bash
.venvs/demo/bin/python cookbook/12_context/00_quickstart/faq.py --agent "How long do I have to return an order?"
.venvs/demo/bin/python cookbook/12_context/00_quickstart/filesystem.py
```

The first agent uses `query_faq` to read the same dictionary. The
[filesystem example](filesystem.py) gives a reader access to this folder.
Look for an explanation of how to build a provider, with citations to
`faq.py` and this README. The reader can send file contents to the model.

Next, [separate reads and writes](../01_local_sources/) in a temporary database.
