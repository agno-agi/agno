# AgentOS configuration

`AgentOSConfig` controls how a running OS presents its components and data
domains to the control plane. These examples define the same concepts in
Python and YAML, then read `GET /config` to prove what AgentOS rendered.

## Files

| File | What it teaches |
|---|---|
| `config_basics.py` | Define available models, per-agent manifest metadata, quick prompts, and named session/memory domains in Python. |
| `yaml_config.py` | Load those fields from `config.yaml` and verify the rendered configuration. |
| `config.yaml` | Declarative AgentOSConfig values whose IDs match the Python runtime objects. |
| `configuration_report.py` | Read the `authorization` block and the feature blocks of `GET /config` as an administrator and as a member, on an AgentOS with managed roles, a user directory and audit. |

## Prerequisites

Configuration inspection needs no external credentials. Set `OPENAI_API_KEY`
only when you also want to run the configured agent.

## Run the Python configuration

Terminal 1:

```bash
.venvs/demo/bin/python cookbook/05_agent_os/08_os_config/config_basics.py
```

Terminal 2:

```bash
.venvs/demo/bin/python cookbook/05_agent_os/08_os_config/config_basics.py --demo
```

The manifest key is the explicit agent ID `operations-agent`. Labels appear on
the component card and `quick_prompts` appear in chat. `available_models`
controls the model choices presented by the UI; it does not replace the model
configured on the Agent itself.

The session and memory entries name how the same real SQLite database appears
in the control plane. An explicit domain entry takes precedence for its
`db_id`; AgentOS auto-discovers and appends only databases that do not already
have an entry.

## Run the YAML configuration

Terminal 1:

```bash
.venvs/demo/bin/python cookbook/05_agent_os/08_os_config/yaml_config.py
```

Terminal 2:

```bash
.venvs/demo/bin/python cookbook/05_agent_os/08_os_config/yaml_config.py --demo
```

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
export JWT_VERIFICATION_KEY="$(.venvs/demo/bin/python -c 'import secrets; print(secrets.token_hex(32))')"
.venvs/demo/bin/python cookbook/05_agent_os/08_os_config/configuration_report.py &
```

Once the server is ready, run these commands in the same shell. The server assigns Alice the admin role and Bob the member role. The token identifies the user and the intended server. The managed roles determine access.

```bash
report_token() {
  .venvs/demo/bin/python -c '
import os, sys
from agno.os import create_dev_token
print(create_dev_token(sys.argv[1], secret=os.environ["JWT_VERIFICATION_KEY"], audience="configuration-report-os"))
' "$1"
}
curl -s http://127.0.0.1:7777/config -H "Authorization: Bearer $(report_token alice)"
curl -s http://127.0.0.1:7777/config -H "Authorization: Bearer $(report_token bob)"
curl -s http://127.0.0.1:7777/authz/audit -H "Authorization: Bearer $(report_token alice)"
```

Compare the `authorization` blocks. Bob sees `enabled`, `mode` and `user_isolation`. Alice also sees how roles are assigned, whether token scopes count and whether AgentOS verifies the audience. Look for `audit` and `user_directory` in Alice's report. Both users can see feature settings such as `scheduler` and `queue`.

Use `fg` and Ctrl+C to stop the server. Run `unset JWT_VERIFICATION_KEY` before trying another AgentOS in this shell. Leaving the key set can enable authentication on subsequent servers.

## Input schemas and the chat form

An Agent, Team, or Workflow can define an `input_schema`. The chat UI discovers
components through `/config`, fetches the selected component's detail response,
and uses its JSON schema to render a structured form. See
[`09_serving_workflows/with_input_schema.py`](../09_serving_workflows/with_input_schema.py)
for a workflow and a live `GET /workflows/{id}` check.
