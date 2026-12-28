# Code and browser execution

Inspect the permissions for a command, sandbox or browser session. Run the examples from the repository root.

## Review a tool's permissions

Run from the repository root with Agno installed. Only the Airflow and shell lessons use an OpenAI model. Set `OPENAI_API_KEY` for them. They send sample file content or names to OpenAI and may incur charges. Use disposable accounts and trusted service endpoints for remote examples.

| Example | Additional packages | What to try |
| --- | --- | --- |
| [Airflow](airflow_tools.py) | `openai` | Python saves a DAG in a temporary directory. The agent can only read. Check the schedule and task order. No Airflow installation is needed. |
| [Shell](shell_tools.py) | `openai sqlalchemy` | On macOS or Linux, approve a fixed `/bin/ls -1` in a temporary folder or press Enter to decline. Look for `report.txt` on approval. The working directory alone cannot restrict a command. |
| [AWS Lambda](aws_lambda_tools.py) | `boto3` | Configure a profile with `lambda:ListFunctions`. Inspect one page of names in `us-east-1`, or choose `--region eu-west-1`. Invocation is disabled. |
| [Docker](docker_tools.py) | `docker` | Use a trusted test daemon. Compare running counts with `--all`. The toolkit connects to a local socket with your permissions. |
| [Web browser](webbrowser_tools.py) | `ddgs` for search | Preview the fixed MCP introduction. Try `--search` for related results. Only `--open tab` or `--open window` requests a desktop browser, always for the fixed URL. |
| [Local Python](python_tools.py) | None | Review the Fibonacci loop before adding `--run`. It runs with your process permissions. Never pass untrusted source. |
| [Browserbase](browserbase_tools.py) | `browserbase playwright` | Set `BROWSERBASE_API_KEY` and `BROWSERBASE_PROJECT_ID`. Use `--run` to read two public pages in one hosted browser. The script disconnects in a finally block. |
| [Daytona](daytona_tools.py) | `"daytona<1"` | Set `DAYTONA_API_KEY`. Use `--run` to sort numbers in a new JavaScript sandbox. Auto-stop leaves the sandbox in your account. Review its ID and remove the example resource when done. |
| [E2B](e2b_tools.py) | `e2b-code-interpreter` with `Sandbox.create` | Set `E2B_API_KEY`. Use `--run` to return a sequence, sum and mean from a new Python sandbox. |
| [Superserve](superserve_tools.py) | `superserve` | Set `SUPERSERVE_API_KEY`. Use `--run` to inspect stdout and the exit status of the same calculation in a new microVM. |

Browserbase and the hosted code examples preview their inputs by default. Remote runs can incur charges. E2B and Superserve request shutdown in a finally block. Check your provider for remaining resources if a run is interrupted.

```bash
python cookbook/91_tools/execution/airflow_tools.py
python cookbook/91_tools/execution/aws_lambda_tools.py
python cookbook/91_tools/execution/browserbase_tools.py
python cookbook/91_tools/execution/daytona_tools.py
python cookbook/91_tools/execution/docker_tools.py
python cookbook/91_tools/execution/e2b_tools.py
python cookbook/91_tools/execution/python_tools.py
python cookbook/91_tools/execution/shell_tools.py
python cookbook/91_tools/execution/superserve_tools.py
python cookbook/91_tools/execution/webbrowser_tools.py
```
