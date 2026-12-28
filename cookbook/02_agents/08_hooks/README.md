# Agent hooks

Start with the same workshop request in two forms. A pre-hook turns rough notes into a question before the planner sees them. A post-hook turns the planner’s answer into a handout.

Run from the repository root in an activated environment with `OPENAI_API_KEY` set. Use sample data. Several examples call a second model to edit, classify or review text. Each call can incur charges.

```bash
uv pip install -e libs/agno openai
```

## Rewrite the question before planning

```bash
python cookbook/02_agents/08_hooks/input_transformation_pre_hook.py
```

In [the pre-hook](input_transformation_pre_hook.py), compare the original meeting notes with the question that reaches the planner. The editor makes a separate model request. The pre-hook replaces the input only if it gets a nonempty question.

## Format the result after planning

```bash
python cookbook/02_agents/08_hooks/output_transformation_post_hook.py
python cookbook/02_agents/08_hooks/output_transformation_post_hook.py --outline
```

The [post-hook](output_transformation_post_hook.py) adds a heading and a dated review note. With `--outline`, another agent extracts supplies and timed steps first. If that optional step fails, the handout uses the original plan.

## Review a draft before displaying it

```bash
python cookbook/02_agents/08_hooks/post_hook_output.py
python cookbook/02_agents/08_hooks/post_hook_output.py --review
```

The [draft checker](post_hook_output.py) first checks for 20 to 5,000 characters. With `--review`, a second agent checks the draft for completeness, tone and safety. A rejected draft can remain in the run output, so check the status before printing the text. Model reviews can miss problems.

## Review a budget question before answering

[Check a budget question](pre_hook_input.py) with a second agent before answering it. Look for a $5 limit per lunch box on the first request. The other requests are vague, unrelated or unsafe. Expect validation errors for rejected questions. Model assessments can vary.

```bash
python cookbook/02_agents/08_hooks/pre_hook_input.py
```

## Track topics with a pre-hook

The [topic tracker](session_state_hooks.py) makes two model requests per turn. A second agent extracts topics before the main agent answers. Compare the list after the gardening and cooking questions. Change the second question and rerun the script to start with a fresh session.

```bash
python cookbook/02_agents/08_hooks/session_state_hooks.py
```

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

Install the AgentOS dependencies and start the [local editor](background_hook.py).

```bash
uv pip install -e 'libs/agno[os]' openai
python cookbook/02_agents/08_hooks/background_hook.py
```

In another terminal, send sample notes. This makes a model request.

```bash
curl -sS http://127.0.0.1:7777/agents/editor/runs -F stream=false -F 'message=Monday meeting moved to Tuesday'
```

The regular hook checks the reply. Match the response's `run_id` with the background hook's `Recorded run` line in the server terminal. Stop the server with Ctrl+C.
