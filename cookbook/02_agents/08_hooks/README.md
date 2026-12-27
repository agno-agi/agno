# Agent hooks

Run from the repository root in an activated environment. Install the dependencies and set `OPENAI_API_KEY`. Model requests can incur charges. Use sample data.

```bash
uv pip install -e libs/agno openai
```

## Rewrite the question before planning

```bash
python cookbook/02_agents/08_hooks/input_transformation_pre_hook.py
```

Compare the original meeting notes with the question that reaches the planner. The editor makes a separate model request. The pre-hook replaces the input only if it gets a nonempty question.

## Format the result after planning

```bash
python cookbook/02_agents/08_hooks/output_transformation_post_hook.py
python cookbook/02_agents/08_hooks/output_transformation_post_hook.py --outline
```

The post-hook adds a heading and a dated review note. With `--outline`, another agent extracts supplies and timed steps first. If that optional step fails, the handout uses the original plan.

## Review a draft before displaying it

```bash
python cookbook/02_agents/08_hooks/post_hook_output.py
python cookbook/02_agents/08_hooks/post_hook_output.py --review
```

A length check runs first. With `--review`, a second agent checks the draft for completeness, tone and safety. A rejected draft can remain in the run output, so check the status before printing the text. Model reviews can miss problems.

## Review a budget question before answering

Run from the Agno repository root in an activated environment with `OPENAI_API_KEY` set. Each script below can make multiple paid model requests. Use sample data. Expect validation errors for the rejected examples.

```bash
uv pip install -e libs/agno openai
```

[pre_hook_input.py](pre_hook_input.py) · Check a budget question with a second agent before answering it. Compare the accepted question with the vague, unrelated and unsafe examples. Check the returned statuses. A model can classify an input differently on another run.

```bash
python cookbook/02_agents/08_hooks/pre_hook_input.py
```

## Track topics with a pre-hook

Run `python cookbook/02_agents/08_hooks/session_state_hooks.py` with `agno`, `openai` and `OPENAI_API_KEY`. Before each answer a second agent extracts topics from the new question. The hook adds new topics to the same in-memory session. Compare the list after each answer, then change the second question. Starting the script again clears the list. Each question makes two model requests and can incur charges.

## Inspect tool calls and streamed answers

[Message History Hooks](message_history_hooks.py) · Compare the two lists. The post-hook can read the tool result before the tool message appears in the history. Try asking about another city. The weather data is fictional.

```bash
python cookbook/02_agents/08_hooks/message_history_hooks.py
```

[Stream Hook](stream_hook.py) · Look for one local preview with the final summary. Remove the recipient metadata to skip it. No email is sent.

```bash
python cookbook/02_agents/08_hooks/stream_hook.py
```

[Tool Hooks](tool_hooks.py) · The first hook logs the argument names. The second prints the time spent on the local lookup. Try Oak and compare the seat count.

```bash
python cookbook/02_agents/08_hooks/tool_hooks.py
```

## Run a hook in the background

Install the AgentOS dependencies and start the local editor.

```bash
uv pip install -e 'libs/agno[os]' openai
python cookbook/02_agents/08_hooks/background_hook.py
```

In another terminal, send sample notes. This makes a model request.

```bash
curl -sS http://127.0.0.1:7777/agents/editor/runs -F stream=false -F 'message=Monday meeting moved to Tuesday'
```

The regular hook checks the reply. Match the response's `run_id` with the background hook's `Recorded run` line in the server terminal. Stop the server with Ctrl+C.
