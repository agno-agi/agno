# Coding agent

[Preview a change](coding_agent.py) creates a fresh Python module and test file in a temporary directory. The agent can read and edit the two files. It gets no shell or general file-writing tool. OpenAI receives fixture text and edits. Requests can incur charges.

From the repository root, activate a virtual environment and set `OPENAI_API_KEY`.

```bash
uv pip install -e 'libs/agno[openai]'
python cookbook/99_docs/tutorials/coding/coding_agent.py
```

Review the printed files for a negative-input check, the existing positive test and a new regression test. The temporary project is removed on exit.

## Run a reviewed change

Only use this mode in a disposable, isolated environment you trust. Each invocation generates a new edit. The files can execute arbitrary Python with your account's filesystem and network permissions. Python's isolated mode and the empty child environment do not provide a security boundary.

```bash
python cookbook/99_docs/tutorials/coding/coding_agent.py --review
```

Inspect the two files in this run before typing `RUN`. Any other input skips the test command. In a noninteractive terminal the script only previews the files. A successful review run should pass both tests.
