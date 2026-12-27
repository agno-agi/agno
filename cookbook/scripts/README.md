# Run cookbook examples

From the repository root, preview a folder before running it.

~~~bash
python cookbook/scripts/cookbook_runner.py cookbook/08_company_os -r --dry-run
python cookbook/scripts/cookbook_runner.py cookbook/08_company_os -r --batch
~~~

A folder needs an explicit mode. Use `--dry-run` to see each decision and its reason, or `--list` to print only the selected paths. Neither mode imports or executes the examples. Use `-r` for subfolders and `--pattern '*.py'` to filter filenames. A pattern can only narrow the selection.

`--batch` runs the reviewed local scripts in [batch.txt](batch.txt). Add `--include-models` to include reviewed examples that may incur charges. Preview the same selection first.

~~~bash
python cookbook/scripts/cookbook_runner.py cookbook/02_agents/00_quickstart --dry-run --include-models
python cookbook/scripts/cookbook_runner.py cookbook/02_agents/00_quickstart --batch --include-models --json-report /tmp/agents.json
~~~

For a single reviewed script, pass its path directly. This bypasses the batch list and can make paid calls or change data. Run interactive examples directly with Python because the runner closes standard input.

~~~bash
python cookbook/scripts/cookbook_runner.py cookbook/08_company_os/02_goals/manage_goals.py
~~~

## Results

The runner prefers `.venvs/demo/bin/python` when present and otherwise uses its own interpreter. Override it with `--python-bin`. By default, each script gets one attempt and 1,800 seconds. Retries can repeat calls and writes.

An execution with no eligible files, a timeout, a failed process, or a recognized Agno run error returns a nonzero exit code. Some examples print errors and exit successfully. The runner checks for known Agno agent, team, evaluation and OpenAI failure messages. Review the output when an example handles errors itself.

`--json-report` records results, skipped files, and the last 40 output lines for each failure. Review reports for sensitive output before sharing.

## Review a new batch entry

1. Check the script and its imports. Keep helpers, tests, archives, servers, interactive prompts, external writes and persistent changes out of the list.
2. Add one line per script to [batch.txt](batch.txt). Use `local` for offline scripts with disposable state or `model` for bounded model calls. Follow the mode with a path relative to `cookbook/` and a short description of expected effects.
3. Run the preview and `python -m pytest cookbook/scripts/tests/test_cookbook_runner.py`. The tests check listed paths and use temporary scripts for execution.

Keep in-process clients such as FastAPI's `TestClient` and HTTPX's `ASGITransport` in `libs/agno/tests`. The offline tooling tests check for both across the cookbook. Client tutorials can still use a real SDK or send requests to a running server.

The same offline suite parses active examples without importing them. It flags
syntax errors, empty main guards and direct calls that would run a demo or
access external data on import. Historical examples in `11_knowledge/09_archive`
still get the client check. Run the suite from the repository root with
`python -m pytest -q cookbook/scripts/tests`.

Recheck the list whenever a script or dependency changes. The runner and pattern checker detect common operations at import time,
including model runs, file writes, HTTP requests, knowledge inserts,
provider uploads and calls that clear memories or delete sessions. They inspect source code and cannot follow every alias
or helper call. Review those calls too. Scripts inherit access to your
environment, files and network.
