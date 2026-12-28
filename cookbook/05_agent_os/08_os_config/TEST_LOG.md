# Test Log: 08_os_config

## 28 December 2026 · Compare configuration reports

**PASS** Rendered both Python and YAML examples against the local server. Checked the admin and member reports with synthetic credentials in both interpreters. The unauthenticated request returned 401. Alice saw audit and user_directory at the top level. Bob saw the shorter authorization block and received 403 for the audit route. No provider requests.

### config_basics.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Configure AgentOS in Python. Run `python cookbook/05_agent_os/08_os_config/config_basics.py`.

**Result:** The response listed OpenAI and gpt-6.1-terra along with both data domains for os-config-db. Two --demo calls passed against the real loopback server with isolated SQLite. The in-process configuration test passed without an API key.

---

### yaml_config.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Load AgentOS settings from YAML. Run `python cookbook/05_agent_os/08_os_config/yaml_config.py`.

**Result:** The response included the YAML labels, all three prompts and both domains for yaml-os-config-db. The demo printed the model provider and ID. Two --demo calls passed against the real loopback server with isolated SQLite. The in-process configuration test passed without an API key.

---

### configuration_report.py (2026-12-24)

**PASS offline** — Started the [documented example](README.md) twice on isolated loopback ports with external connections blocked. Both starts returned full configuration and HTTP 200 for Alice’s audit request. Bob saw the three public authorization fields and no directory or audit detail. Real signed tokens, disposable SQLite, no model calls.

## Earlier checks

Tested on 2026-07-24 against Agno source commit
`37496c5ccd3be632cdbb97a9111a4a09999850fb`.

### config_basics.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the checked-in Python-configured AgentOS on
port 7787 (via the `AGENT_OS_PORT`/`AGENT_OS_BASE_URL` environment
overrides; the checked-in default is 7777),
then ran the checked-in `--demo` client against its health and configuration
routes.

**Result:** `GET /health` returned `ok`. `GET /config` returned OS ID
`python-config-os`, agent ID `operations-agent`, available model `gpt-5.5`,
both manifest labels, all three quick prompts, and the explicit
`os-config-db` session and memory domains named `Operations conversations` and
`Operations preferences`.

---

### yaml_config.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Started the checked-in YAML-configured AgentOS on
port 7787 (via the `AGENT_OS_PORT`/`AGENT_OS_BASE_URL` environment
overrides; the checked-in default is 7777),
then ran its checked-in `--demo` client.

**Result:** `GET /health` returned `ok`. `GET /config` preserved the YAML
manifest and `gpt-5.5` model list, linked `yaml-operations-agent` to the
registered Agent, and returned only the real `yaml-os-config-db` in the named
session and memory domains. The interface list was empty.

---

### configuration_report.py

**Status:** PASS

**Test mode:** LOCAL (in-process client, no model call)

**Description:** Tested on 2026-11-26. Built the checked-in AgentOS with managed
roles, a user directory and audit on SQLite, then read `GET /config` as the
admin `alice` and as the member `bob`, and `GET /authz/audit` as `alice`.

**Result:** `alice` received the full `authorization` block (`enabled` true,
`mode` `jwt`, `managed_roles` true, `default_role` `member`,
`roles_from_token` false, `token_scopes_trusted` false, `audience_verified`
true) and every feature block: user directory on with `auto_provision` and
`fail_closed` true, audit on with both trails readable, the public surface,
scheduler, MCP, OS Manager and media storage off, telemetry on (the AgentOS
default), `traces.enabled` false, and `queue` with `durable`,
`queue_per_session` and `cross_container` false. `bob` received only
`enabled`, `mode` and `user_isolation` in `authorization`, and no
`user_directory`, `audit` or `public` block. `GET /authz/audit` returned 200,
matching `changes_readable`.

---

## Validation

- Both Python files imported and constructed their AgentOS apps with this
  worktree's `libs/agno` on `PYTHONPATH`.
- Recursive pattern validation checked exactly 2 Python files with 0
  violations.
- Targeted Ruff format and check passed.
- Stale-model, emoji, deprecated-interface, and non-PASS status scans returned
  no target hits.
- `git diff --check` passed for the lesson.
