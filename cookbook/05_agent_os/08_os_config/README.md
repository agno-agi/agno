# AgentOS configuration

`AgentOSConfig` controls how a running OS presents its components and data
domains to the control plane. These examples define the same concepts in
Python and YAML, then read `GET /config` to see the result.

## Files

| File | What it teaches |
|---|---|
| `config_basics.py` | Set labels, prompts and names for session and memory data in Python. |
| `yaml_config.py` | Load those fields from [config.yaml](config.yaml) and inspect the same response. |
| `config.yaml` | Declarative AgentOSConfig values whose IDs match the Python runtime objects. |
| `configuration_report.py` | Read the `authorization` block and the feature blocks of `GET /config` as an administrator and as a member, on an AgentOS with managed roles, a user directory and audit. |

## Prerequisites

Configuration inspection needs no external credentials. Set `OPENAI_API_KEY`
only when you also want to run the configured agent. Model requests can incur charges.
Use an activated environment in both terminals at the repository root. Leave `AGENT_OS_BASE_URL` unset to read from the local server.

```bash
uv pip install -e "libs/agno[os,sqlite]" openai httpx pyyaml
```

The Python and YAML servers store local SQLite files at `tmp/os_config.db` and
`tmp/yaml_os_config.db`. Both use `127.0.0.1:7777`. Stop one with Ctrl+C before
starting the other.

## Run the Python configuration

Start the server.

```bash
python cookbook/05_agent_os/08_os_config/config_basics.py
```

In another terminal, inspect the configuration.

```bash
python cookbook/05_agent_os/08_os_config/config_basics.py --demo
```

The manifest key is the explicit agent ID `operations-agent`. Labels appear on
the component card and `quick_prompts` appear in chat. `GET /config` builds `available_models` from the registered agents and teams.
The demo prints the provider and ID from each entry. Look for `OpenAI` and
`gpt-6.1-terra` in both examples.

The session and memory entries name how the same real SQLite database appears
in the control plane. An explicit domain entry takes precedence for its
`db_id`; AgentOS auto-discovers and appends only databases that do not already
have an entry.

## Run the YAML configuration

Start the server.

```bash
python cookbook/05_agent_os/08_os_config/yaml_config.py
```

In another terminal, inspect the configuration.

```bash
python cookbook/05_agent_os/08_os_config/yaml_config.py --demo
```

Change the first quick prompt in `config.yaml`, restart this server, then rerun
`--demo` to see the new text. Keep `yaml-operations-agent` as the manifest key.

YAML is useful when operators should change UI metadata without editing Python.
Python is preferable when configuration is assembled conditionally or shared
with typed application constants. In both cases, Python still creates the
runtime agents and databases: YAML configures their presentation, so its
manifest keys and `db_id` values must match those objects. Passing a YAML path
as `config=` selects the YAML values; passing an `AgentOSConfig` object selects
the in-code values.

This example intentionally registers no messaging interfaces. Interfaces are
runtime objects passed to `AgentOS(interfaces=[...])`, not phantom YAML
declarations.

## Compare two views of the same configuration

[configuration_report.py](configuration_report.py) stores managed roles and audit records in `tmp/configuration_report.db`. The local example lists the agent without running it. No model key is needed.

From the repository root in a fresh terminal, create a temporary signing key and start the server in the background.

```bash
export JWT_VERIFICATION_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
python cookbook/05_agent_os/08_os_config/configuration_report.py &
```

Once the server is ready, run these commands in the same shell. The server assigns Alice the admin role and Bob the member role. The token identifies the user and the intended server. The managed roles determine access.

```bash
report_token() {
  python -c '
import os, sys
from agno.os import create_dev_token
print(create_dev_token(sys.argv[1], secret=os.environ["JWT_VERIFICATION_KEY"], audience="configuration-report-os"))
' "$1"
}
curl -s http://127.0.0.1:7777/config -H "Authorization: Bearer $(report_token alice)"
curl -s http://127.0.0.1:7777/config -H "Authorization: Bearer $(report_token bob)"
curl -s http://127.0.0.1:7777/authz/audit -H "Authorization: Bearer $(report_token alice)"
curl -i http://127.0.0.1:7777/authz/audit -H "Authorization: Bearer $(report_token bob)"
```

Compare the `authorization` blocks. Bob sees `enabled`, `mode` and `user_isolation`. Alice also sees how roles are assigned, whether token scopes count and whether AgentOS verifies the audience. Look for `audit` and `user_directory` at the top level of Alice's report. Bob cannot read the audit log. Both users can see feature settings such as `scheduler` and `queue`.

Use `fg` and Ctrl+C to stop the server. Run `unset JWT_VERIFICATION_KEY` before trying another AgentOS in this shell. Leaving the key set can enable authentication on subsequent servers.

## Input schemas and the chat form

An Agent, Team, or Workflow can define an `input_schema`. The chat UI discovers
components through `/config`, fetches the selected component's detail response,
and uses its JSON schema to render a structured form. See
[`09_serving_workflows/with_input_schema.py`](../09_serving_workflows/with_input_schema.py)
for a workflow and a live `GET /workflows/{id}` check.
