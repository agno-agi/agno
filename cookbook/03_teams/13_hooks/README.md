# Team hooks

Run from the repository root in an activated environment. Install the dependencies and set `OPENAI_API_KEY`. Model requests can incur charges. Use sample data.

```bash
uv pip install -e libs/agno openai
```

## Turn a question into a shared brief

```bash
python cookbook/03_teams/13_hooks/pre_hook_input.py
python cookbook/03_teams/13_hooks/pre_hook_input.py --simple
```

The intake agent checks whether a request needs both a designer and an engineer. On approval, both receive the rewritten brief. Compare the printed brief and plan with the short question about fonts. That question may stop at intake with `ERROR`. The intake call itself uses a model, and its decisions can vary.

## Check who contributed before sharing a plan

```bash
python cookbook/03_teams/13_hooks/post_hook_output.py
python cookbook/03_teams/13_hooks/post_hook_output.py --review
```

The post-hook requires completed responses from both specialists and a plan of at least 100 characters. Look for both names beneath the plan. The `--review` option adds a model check and replaces an accepted plan with a summary and action list. Check the run status before displaying content. Model reviews can miss problems.

See [stream hooks](stream_hook.py) to follow events as they arrive.
