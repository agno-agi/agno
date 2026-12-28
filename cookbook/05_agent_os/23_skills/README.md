# Serve a local skill with AgentOS

Ask an agent to count support tickets. The agent reads [the skill instructions](sample_skills/ticket-summary/SKILL.md), runs [a small Python script](sample_skills/ticket-summary/scripts/count_tickets.py) and explains the result.

## Count the tickets directly

The ticket counter works without AgentOS or an API key.

```bash
python cookbook/05_agent_os/23_skills/sample_skills/ticket-summary/scripts/count_tickets.py
```

Look for `{"open": 2, "closed": 1}`. The server uses this same script.

## Ask the agent

Start from the repository root in an activated virtual environment. Set `OPENAI_API_KEY` in the server terminal. Each question can incur model charges. Only the sample ticket skill is loaded. Review scripts before letting an agent execute them.

```bash
uv pip install -e 'libs/agno[os]' openai httpx
python cookbook/05_agent_os/23_skills/basic.py
```

In another terminal, ask for the counts.

```bash
python cookbook/05_agent_os/23_skills/basic.py --demo
```

Look for `get_skill_instructions`, then `get_skill_script` with `execute=True`. A successful script returns exit code zero and JSON in `stdout`. Compare the answer with the two open tickets and one closed ticket in the sample. With `execute=False` the tool returns the script source.

Change T103 to closed, restart the server and try again. If the run fails, the client exits with the run status and message. Use `AGENT_OS_PORT` in both terminals to change the default port of 7777. Use `AGENT_OS_BASE_URL` to override the client URL. Stop the server with Ctrl+C.

## Inspect the separate system-info skill

The separate [system-info skill](sample_skills/system-info/SKILL.md) reads actual host information or directory names. The example server does not load it. Run these scripts locally only if you want to inspect this information.

```bash
python \
  cookbook/05_agent_os/23_skills/sample_skills/system-info/scripts/get_system_info.py

python \
  cookbook/05_agent_os/23_skills/sample_skills/system-info/scripts/list_directory.py \
  cookbook/05_agent_os/23_skills/sample_skills/system-info
```

Each successful command exits `0` and writes one JSON document. The directory
script writes a JSON error to standard error and exits nonzero if the supplied
path cannot be read.

## Local skill contract

Point `LocalSkills` at either one skill directory or a parent containing
multiple skill directories. Validation is enabled by default, so each skill
must contain a valid `SKILL.md` whose lowercase `name` matches its directory.
Wrapping the loader in `Skills` eagerly loads the packages and registers the
three skill tools on the Agent.

Script names are resolved only from the skill's `scripts/` directory. Execution
uses the skill directory as the working directory, rejects traversal outside
that package, and returns structured `stdout`, `stderr`, and `returncode`
fields. Treat loaded skills as executable code: review and control who can
write them before enabling script execution in a production AgentOS.
