# 09_hooks

Examples for pre-hooks, post-hooks, tool hooks, and stream lifecycle hooks.

## Files
- `post_hook_output.py` - Run a hook after the agent responds.
- `pre_hook_input.py` - Run a hook before the agent processes input.
- `session_state_hooks.py` - Hooks that read and modify session state.
- `stream_hook.py` - Hook into the streaming lifecycle.
- `tool_hooks.py` - Middleware hooks that wrap every tool call.

## Prerequisites
- Load environment variables with `direnv allow` (including `OPENAI_API_KEY`).
- Create the demo environment with `./scripts/demo_setup.sh`, then run cookbooks with `.venvs/demo/bin/python`.
- Some examples require optional local services (for example pgvector) or provider-specific API keys.

## Run
- `.venvs/demo/bin/python cookbook/02_agents/09_hooks/<file>.py`

## Review a budget question before answering

Run from the Agno repository root in an activated environment with `OPENAI_API_KEY` set. Each script below can make multiple paid model requests. Use sample data. Expect validation errors for the rejected examples.

```bash
uv pip install -e libs/agno openai
```

[pre_hook_input.py](pre_hook_input.py) · Check a budget question with a second agent before answering it. Compare the accepted question with the vague, unrelated and unsafe examples. Check the returned statuses. A model can classify an input differently on another run.

```bash
python cookbook/02_agents/09_hooks/pre_hook_input.py
```

## Track topics with a pre-hook

Run `python cookbook/02_agents/09_hooks/session_state_hooks.py` with `agno`, `openai` and `OPENAI_API_KEY`. Before each answer a second agent extracts topics from the new question. The hook adds new topics to the same in-memory session. Compare the list after each answer, then change the second question. Starting the script again clears the list. Each question makes two model requests and can incur charges.
